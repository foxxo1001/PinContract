// Phase 0 spike · non-interactive full PCB update from the schematic.
// Runs inside the JLCEDA Pro editor command space via:
//   lceda-pro invoke --session <id> --code-file scripts/phase0_spikes/pcb_sync.js
// No arguments.
//
// The working API is pcb_Document.importChanges(undefined, force=true):
// "从原理图导入变更", where force=true skips the confirmation dialog, imports the
// full diff and only returns once the import finished.  importChanges only
// touches the editor's in-memory document model, so pcb_Document.save() is
// required to reach pcb/*.epcb2 — and save()'s true value is explicitly
// documented as "not proof the file changed", which is why the driver hashes the
// file on disk afterwards.
//
// Contrast (measured, see docs/phase0 report): pcb_Net.setNetlist() returns true
// but changes nothing on this build — it is NOT the design-sync entry point.

await eda.dmt_Project.waitForReady();
let pcbs = [];
for (let i = 0; i < 40; i++) {
  pcbs = (await eda.dmt_Pcb.getAllPcbsInfo()) || [];
  if (pcbs.length) break;
  await new Promise(r => setTimeout(r, 250));
}
if (!pcbs.length) throw new Error("no pcb (project tree never became ready)");
const pcbTab = await eda.dmt_EditorControl.openDocument(pcbs[0].uuid);
await eda.dmt_EditorControl.activateDocument(pcbTab);
await eda.dmt_EditorControl.waitForDocumentReady(pcbTab, 120000);

async function padMap() {
  // Composite key: a multi-pad footprint (SW1-4 has four physical pads) shares a
  // designator-padNumber key, so keying by that alone silently collapses pads.
  const comps = await eda.pcb_PrimitiveComponent.getAll();
  const m = {};
  for (const c of comps) {
    const des = c.getState_Designator();
    const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(c.getState_PrimitiveId());
    for (const p of pins) {
      const k = des + "-" + p.getState_PadNumber() + "@" + p.getState_X() + "," + p.getState_Y();
      m[k] = p.getState_Net() || "";
    }
  }
  return m;
}

const out = {};
out.padsBefore = await padMap();
out.netsBefore = await eda.pcb_Net.getAllNetsName();

// force=true => skip the dialog, import the whole diff, wait for completion.
// The boolean is a business result, not a transport detail: a false here means the
// design sync did not happen, so fail inside the JS instead of letting the driver
// carry on and report a re-pin that never reached the PCB.
out.importChanges = await eda.pcb_Document.importChanges(undefined, true);
if (out.importChanges !== true) {
  throw new Error("pcb_Document.importChanges returned " + out.importChanges +
                  " — the PCB was not updated from the schematic");
}
out.padsAfterImport = await padMap();
out.netsAfterImport = await eda.pcb_Net.getAllNetsName();

// Ratline computation is asynchronous and the page is cursor-based: settle it,
// then page to the end. Settling must not mean waiting out the deadline:
// `getCalculatingRatlineStatus()` returns `EPCB_DocumentRatlineCalculatingActiveStatus`
// (`{"ACTIVE":"active","INACTIVE":"inactive"}`; `lceda-pro doc api` describes it as
// the state of the ratline-calculation *feature*), and this build was measured
// to keep answering "active" long after getRatlines() already returned the final
// list (committed fixtures: status "active", total 1), so the loop below leaves
// as soon as the status leaves "active" OR the gathered list stops changing.
// The 20 s deadline stays as the hard cap and is reported as such
// (settledBy "deadline" + timedOut true), never as "settled".
const RATLINE_DEADLINE_MS = 20000;
const RATLINE_POLL_MS = 250;
// consecutive identical lists needed for "unchanged": a list that is still
// growing changes every 250 ms, so 3 equal pairs (~1 s of quiet) is the signal.
const RATLINE_SETTLE_SAMPLES = 3;

out.ratlineStarted = await eda.pcb_Document.startCalculatingRatline();
async function gatherRatlines() {
  const items = [];
  let cursor, total = 0, pages = 0;
  do {
    const page = await eda.pcb_Document.getRatlines({ limit: 1000, cursor });
    items.push(...(page.items || []));
    total = page.total;
    cursor = page.cursor;
    pages += 1;
  } while (cursor && pages < 50);
  const signature = total + "|" + pages + "|" + items.map(r =>
    r.primitiveId || ((r.start ? r.start.x : "?") + "," + (r.start ? r.start.y : "?"))
  ).join(",");
  return { items, total, pages, signature };
}
async function collectRatlines() {
  const startedAt = Date.now();
  const deadline = startedAt + RATLINE_DEADLINE_MS;
  // the status may come back as a string or as {status: "..."} — accept both
  const norm = v => String(v && typeof v === "object" ? v.status : v).toLowerCase();
  let status = await eda.pcb_Document.getCalculatingRatlineStatus();
  let polls = 0, stable = 0;
  let settledBy = norm(status) === "active" ? null : "status";
  let snapshot = null;
  while (settledBy === null && Date.now() < deadline) {
    await new Promise(r => setTimeout(r, RATLINE_POLL_MS));
    polls += 1;
    status = await eda.pcb_Document.getCalculatingRatlineStatus();
    const next = await gatherRatlines();
    if (norm(status) !== "active") {
      settledBy = "status";
      snapshot = next;
      break;
    }
    stable = (snapshot && snapshot.signature === next.signature) ? stable + 1 : 0;
    snapshot = next;
    if (stable >= RATLINE_SETTLE_SAMPLES - 1) {
      settledBy = "ratlines-unchanged";
      break;
    }
  }
  if (settledBy === null) settledBy = "deadline";
  const data = snapshot || await gatherRatlines();
  return {
    status, settledBy, timedOut: settledBy === "deadline",
    polls, waitedMs: Date.now() - startedAt,
    items: data.items, total: data.total, pages: data.pages
  };
}
const ratlines = await collectRatlines();
out.ratlineStatus = ratlines.status;
out.ratlineSettledBy = ratlines.settledBy;
out.ratlineTimedOut = ratlines.timedOut;
out.ratlinePolls = ratlines.polls;
out.ratlineWaitedMs = ratlines.waitedMs;
out.ratlines = ratlines.items;
out.ratlineTotal = ratlines.total;
out.ratlinePages = ratlines.pages;

const drc = await eda.pcb_Drc.checkDetailed({ includeGroups: true });
out.drc = {
  totalCount: drc.totalCount,
  state: drc.state,
  failedItems: drc.failedItems,
  violations: (drc.violations || []).map(v => ({
    ruleName: v.ruleName, errorType: v.errorType,
    explanation: v.explanation,
    obj1: v.obj1, obj1Type: v.obj1Type, obj2: v.obj2, obj2Type: v.obj2Type,
    position: v.position, layerIds: v.layerIds
  })),
  groups: drc.groups || []
};

// persist the in-memory model to pcb/*.epcb2. save()'s true value is documented
// as "not proof the file changed", so the driver still hashes the file; but a
// false here means the write failed and must not be reported as success.
out.save = await eda.pcb_Document.save();
if (out.save !== true) {
  throw new Error("pcb_Document.save returned " + out.save + " — the PCB was not persisted");
}
out.padsAfterSave = await padMap();
return out;
