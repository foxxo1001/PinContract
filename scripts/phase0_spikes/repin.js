// Phase 0 spike · single-signal re-pin (换脚) on the schematic.
// Runs inside the JLCEDA Pro editor command space via:
//   lceda-pro invoke --session <id> --code-file scripts/phase0_spikes/repin.js \
//       --args '{"projectId":"..","schematicName":"..","pageName":"..",
//                "targetComponentId":"..","targetPinId":"..",
//                "wireId":"..","newLine":[[..]],"labelId":"..",
//                "labelAnchor":{"x":0,"y":0,"rotation":0},
//                "repairStub":{"line":[[..]],"anchor":{"x":0,"y":0},"net":".."}}'
//
// Operation (a signal moves from its old pin onto a new pin):
//   1. sch_SourcePrimitiveWire.removePinWires(target pin)  -- detach the *new*
//      pin from the net it currently sits on.  This is mandatory: step 3 draws a
//      wire ending on that pin, and this EDA silently *merges* touching wires
//      (verified), so attaching first would fuse the two signals instead of
//      re-pinning.  The whole wire primitive of that net goes away, and since a
//      net label is an attribute *child of its wire* it is cascade-deleted too.
//   2. sch_PrimitiveWire.setState_Line + done()  -- reshape the signal's own
//      wire so it ends on the new pin and no longer reaches the old pin.  The
//      wire keeps its primitive id, so its net label survives and keeps naming
//      the signal.
//   3. sch_SourcePrimitiveAttribute.updateNetLabel  -- move the net label anchor
//      onto the new geometry (this is the "改一个网络标号" step proper).
//   4. Repair the donor net: a stub wire on its remaining pin + a re-created net
//      label, so that pin keeps its net name.
//
// Returns before/after evidence; throws on any failed guard so the CLI reports
// ok:false rather than a silent partial write.

const A = __CLI__.args;
if (!A) throw new Error("args required");
const P = { projectId: A.projectId, schematicName: A.schematicName, pageName: A.pageName };
await eda.dmt_Project.waitForReady();
let pages = [];
for (let i = 0; i < 40; i++) {
  pages = (await eda.dmt_Schematic.getAllSchematicPagesInfo()) || [];
  if (pages.length) break;
  await new Promise(r => setTimeout(r, 250));
}
if (!pages.length) throw new Error("no schematic page (project tree never became ready)");
const schTab = await eda.dmt_EditorControl.openDocument(pages[0].uuid);
await eda.dmt_EditorControl.activateDocument(schTab);
await eda.dmt_EditorControl.waitForDocumentReady(schTab, 120000);
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 180000 });

const steps = {};

async function settle() {
  const p = await eda.sch_SourceDocument.waitForPersistReady({ projectId: P.projectId, timeoutMs: 180000 });
  await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 180000 });
  return p;
}

// --- pre-state --------------------------------------------------------------
const w0 = await eda.sch_PrimitiveWire.get(A.wireId);
if (!w0) throw new Error("signal wire not found: " + A.wireId);
const l0 = await eda.sch_PrimitiveAttribute.get(A.labelId);
if (!l0) throw new Error("net label not found: " + A.labelId);
steps.before = {
  wire: { id: A.wireId, net: w0.getState_Net(), line: w0.getState_Line() },
  label: { id: A.labelId, value: l0.getState_Value(), x: l0.getState_X(), y: l0.getState_Y(), parent: l0.getState_ParentPrimitiveId() }
};

// --- 1. detach the new pin from its current net ------------------------------
steps.removePinWires = await eda.sch_SourcePrimitiveWire.removePinWires({
  ...P, primitiveId: A.targetComponentId, pinId: A.targetPinId
});
if (!steps.removePinWires || steps.removePinWires.ok === false) {
  throw new Error("removePinWires failed: " + JSON.stringify(steps.removePinWires));
}
steps.afterRemovePinWires = await settle();

// --- 2. reshape the signal wire onto the new pin -----------------------------
const ap = await eda.sch_PrimitiveWire.get(A.wireId);
ap.setState_Line(A.newLine);
steps.reshaped = await ap.done();
steps.afterReshape = await settle();
const wAfterShape = await eda.sch_PrimitiveWire.get(A.wireId);
steps.wireAfterReshape = { net: wAfterShape.getState_Net(), line: wAfterShape.getState_Line() };

// --- 3. move the net label onto the new geometry -----------------------------
steps.updateNetLabel = await eda.sch_SourcePrimitiveAttribute.updateNetLabel({
  ...P, primitiveId: A.labelId, net: A.signalNet,
  x: A.labelAnchor.x, y: A.labelAnchor.y, rotation: A.labelAnchor.rotation
});
if (!steps.updateNetLabel || steps.updateNetLabel.ok === false) {
  throw new Error("updateNetLabel failed: " + JSON.stringify(steps.updateNetLabel));
}

// --- 4. repair the donor net (stub + re-created label) -----------------------
steps.repairStubWire = await eda.sch_SourcePrimitiveWire.add({ ...P, line: A.repairStub.line, net: "" });
if (!steps.repairStubWire || steps.repairStubWire.ok === false) {
  throw new Error("repair stub wire failed: " + JSON.stringify(steps.repairStubWire));
}
steps.repairLabel = await eda.sch_SourcePrimitiveAttribute.addNetLabel({
  ...P, net: A.repairStub.net, x: A.repairStub.anchor.x, y: A.repairStub.anchor.y, rotation: 0
});
if (!steps.repairLabel || steps.repairLabel.ok === false) {
  throw new Error("repair net label failed: " + JSON.stringify(steps.repairLabel));
}
steps.finalSettle = await settle();

// --- final state ------------------------------------------------------------
const w1 = await eda.sch_PrimitiveWire.get(A.wireId);
const l1 = await eda.sch_PrimitiveAttribute.get(A.labelId);
steps.after = {
  wire: w1 ? { net: w1.getState_Net(), line: w1.getState_Line() } : "GONE",
  label: l1 ? { value: l1.getState_Value(), x: l1.getState_X(), y: l1.getState_Y(), parent: l1.getState_ParentPrimitiveId() } : "MISSING"
};
steps.erc = await eda.sch_Drc.check(true, false, true);
steps.netlist = await eda.sch_Netlist.getNetlist(ESYS_NetlistType.PROTEL2);
try { steps.schSave = await eda.sch_Document.save(); } catch (e) { steps.schSave = "ERR " + e.message; }
return steps;
