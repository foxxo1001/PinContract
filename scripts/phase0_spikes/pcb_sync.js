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
  const comps = await eda.pcb_PrimitiveComponent.getAll();
  const m = {};
  for (const c of comps) {
    const des = c.getState_Designator();
    const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(c.getState_PrimitiveId());
    for (const p of pins) m[des + "-" + p.getState_PadNumber()] = p.getState_Net() || "";
  }
  return m;
}

const out = {};
out.padsBefore = await padMap();
out.netsBefore = await eda.pcb_Net.getAllNetsName();

// force=true => skip the dialog, import the whole diff, wait for completion.
out.importChanges = await eda.pcb_Document.importChanges(undefined, true);
out.padsAfterImport = await padMap();
out.netsAfterImport = await eda.pcb_Net.getAllNetsName();

out.ratlineStarted = await eda.pcb_Document.startCalculatingRatline();
out.ratlineStatus = await eda.pcb_Document.getCalculatingRatlineStatus();
const rl = await eda.pcb_Document.getRatlines({ limit: 1000 });
out.ratlines = rl.items || [];
out.ratlineTotal = rl.total;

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

// persist the in-memory model to pcb/*.epcb2
out.save = await eda.pcb_Document.save();
out.padsAfterSave = await padMap();
return out;
