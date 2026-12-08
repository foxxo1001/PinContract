// Phase 0 spike · full design-state read (schematic + PCB).
// Runs inside the JLCEDA Pro editor command space via:
//   lceda-pro invoke --session <id> --code-file scripts/phase0_spikes/read_state.js
// No arguments. Returns a plain object; the Python driver persists it as JSON.
//
// Read-only: opens the schematic page + PCB, activates each in turn, and reads
// ERC / netlist / net labels / pads / ratlines / DRC.
// NOTE: canvas-layer getters (sch_*, pcb_*) only answer for the *active*
// document, and only after openDocument() — that is why the doc is opened here
// rather than reusing tab ids from a previous render.

// The project tree is not ready the instant the render comes up: wait for it,
// then retry the tree queries briefly before giving up.
await eda.dmt_Project.waitForReady();
async function treeReady(fn, what) {
  for (let i = 0; i < 40; i++) {
    const v = await fn();
    if (v && v.length) return v;
    await new Promise(r => setTimeout(r, 250));
  }
  throw new Error("no " + what + " in project (project tree never became ready)");
}
const pages = await treeReady(() => eda.dmt_Schematic.getAllSchematicPagesInfo(), "schematic page");
const pcbs = await treeReady(() => eda.dmt_Pcb.getAllPcbsInfo(), "pcb");
const proj = await eda.dmt_Project.getCurrentProjectInfo();

const schTab = await eda.dmt_EditorControl.openDocument(pages[0].uuid);
const pcbTab = await eda.dmt_EditorControl.openDocument(pcbs[0].uuid);
if (!schTab || !pcbTab) throw new Error("openDocument failed");

// ---- schematic -------------------------------------------------------------
await eda.dmt_EditorControl.activateDocument(schTab);
await eda.dmt_EditorControl.waitForDocumentReady(schTab, 120000);
const consistent = await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 180000 });
const erc = await eda.sch_Drc.check(true, false, true);

const wires = await eda.sch_PrimitiveWire.getAll();
const wireInfo = [];
const netLabels = [];
for (const w of wires) {
  const wireId = w.getState_PrimitiveId();
  wireInfo.push({ id: wireId, net: w.getState_Net() || "", line: w.getState_Line() });
  // Net labels are attribute primitives parented to the wire that carries them.
  // (On disk they serialize as key "NET"; the API reports key "Name".)
  const attrs = await eda.sch_PrimitiveAttribute.getAll(wireId);
  for (const a of attrs) {
    if (a.getState_Key() === "NET" || a.getState_Key() === "Name") {
      const v = a.getState_Value();
      if (v && v.length && !v.startsWith("[]")) {
        netLabels.push({
          attrId: a.getState_PrimitiveId(), wireId, net: v,
          x: a.getState_X(), y: a.getState_Y(),
          rotation: a.getState_Rotation(), parentId: a.getState_ParentPrimitiveId()
        });
      }
    }
  }
}
const netlist = await eda.sch_Netlist.getNetlist(ESYS_NetlistType.PROTEL2);

// ---- pcb -------------------------------------------------------------------
await eda.dmt_EditorControl.activateDocument(pcbTab);
await eda.dmt_EditorControl.waitForDocumentReady(pcbTab, 120000);
const ratlineStarted = await eda.pcb_Document.startCalculatingRatline();

// Ratline computation is asynchronous: polling right after the trigger returns
// status "active" and a possibly short list. Wait for it to settle (bounded),
// then page through the cursor so a larger board is never silently truncated.
async function collectRatlines() {
  const deadline = Date.now() + 20000;
  // the status may come back as a string or as {status: "..."} — accept both
  const norm = v => String(v && typeof v === "object" ? v.status : v).toLowerCase();
  let status = await eda.pcb_Document.getCalculatingRatlineStatus();
  while (norm(status) === "active" && Date.now() < deadline) {
    await new Promise(r => setTimeout(r, 250));
    status = await eda.pcb_Document.getCalculatingRatlineStatus();
  }
  const items = [];
  let cursor, total = 0, pages = 0;
  do {
    const page = await eda.pcb_Document.getRatlines({ limit: 1000, cursor });
    items.push(...(page.items || []));
    total = page.total;
    cursor = page.cursor;
    pages += 1;
  } while (cursor && pages < 50);
  return { status, items, total, pages };
}
const ratlines = await collectRatlines();

const comps = await eda.pcb_PrimitiveComponent.getAll();
const pads = [];
for (const c of comps) {
  const designator = c.getState_Designator();
  const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(c.getState_PrimitiveId());
  for (const p of pins) {
    // Primitive id lets DRC violations be resolved back to a physical pad; a
    // multi-pad footprint (e.g. SW1-4 has four pads) must stay 4 entries, so the
    // pad key alone is not a unique index.
    const primitiveId = (typeof p.getState_PrimitiveId === "function")
      ? p.getState_PrimitiveId() : null;
    pads.push({
      key: designator + "-" + p.getState_PadNumber(),
      designator, pad: p.getState_PadNumber(), primitiveId,
      net: p.getState_Net() || "",
      x: p.getState_X(), y: p.getState_Y()
    });
  }
}
const nets = await eda.pcb_Net.getAllNetsName();
const drc = await eda.pcb_Drc.checkDetailed({ includeGroups: true });
const lines = (await eda.pcb_PrimitiveLine.getAll()).map(l => ({
  primitiveId: (typeof l.getState_PrimitiveId === "function") ? l.getState_PrimitiveId() : null,
  net: l.getState_Net() || "", layer: l.getState_Layer(),
  x1: l.getState_StartX(), y1: l.getState_StartY(),
  x2: l.getState_EndX(), y2: l.getState_EndY()
}));

return {
  proj: { uuid: proj.uuid, friendlyName: proj.friendlyName },
  schPage: { uuid: pages[0].uuid, name: pages[0].name },
  pcb: pcbs[0].uuid,
  tabIds: { sch: schTab, pcb: pcbTab },
  sch: { consistent, erc, netlist, wires: wireInfo, netLabels },
  pcbState: {
    ratlineStarted, ratlineStatus: ratlines.status,
    ratlines: ratlines.items,
    ratlineTotal: ratlines.total,
    ratlinePages: ratlines.pages,
    pads, nets, lines,
    drc: {
      totalCount: drc.totalCount,
      failedItems: drc.failedItems,
      state: drc.state,
      violations: (drc.violations || []).map(v => ({
        ruleName: v.ruleName, errorType: v.errorType,
        explanation: v.explanation,
        obj1: v.obj1, obj1Type: v.obj1Type, obj2: v.obj2, obj2Type: v.obj2Type,
        position: v.position, layerIds: v.layerIds
      })),
      groups: drc.groups || []
    }
  }
};
