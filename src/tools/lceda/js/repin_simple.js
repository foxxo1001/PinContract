// Production generic single-signal re-pin (idle target pin): reshape the signal
// wire onto the target MCU pin, move the net label anchor onto the new geometry,
// and save the schematic. Target pin must currently have no wire (guardrail
// treats occupied pins as CLARIFY), so no donor-net repair is needed.
//
// args: { projectId, schematicName, pageName, signalNet, targetComponentId,
//         targetPinId, targetPinNumber, targetPinX, targetPinY,
//         wireId, newLine, labelId, labelAnchor:{x,y,rotation} }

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

async function settle() {
  const p = await eda.sch_SourceDocument.waitForPersistReady({ projectId: P.projectId, timeoutMs: 180000 });
  await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 180000 });
  return p;
}

// Guard: never re-pin onto a NO_CONNECT pin.
const pins = (await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(A.targetComponentId)) || [];
const want = String(A.targetPinNumber);
const candidates = pins.filter(p => String(typeof p.getState_PinNumber === "function" ? p.getState_PinNumber() : "") === want);
if (!candidates.length) throw new Error("NO_CONNECT_PRECHECK_FAILED: target pin not found: " + want);
const pick = candidates.reduce((best, c) => {
  const d = Math.abs(c.getState_X() - A.targetPinX) + Math.abs(c.getState_Y() - A.targetPinY);
  const bd = Math.abs(best.getState_X() - A.targetPinX) + Math.abs(best.getState_Y() - A.targetPinY);
  return d < bd ? c : best;
}, candidates[0]);
if (typeof pick.getState_NoConnected === "function" && pick.getState_NoConnected() === true) {
  throw new Error("NO_CONNECT_BLOCKED: target pin " + want + " is marked No-Connect");
}

const steps = {};
const w0 = await eda.sch_PrimitiveWire.get(A.wireId);
if (!w0) throw new Error("signal wire not found: " + A.wireId);
steps.before = { wire: { id: A.wireId, net: w0.getState_Net(), line: w0.getState_Line() } };

// No wire may already touch the target pin (occupied target would merge nets).
const allWires = await eda.sch_PrimitiveWire.getAll();
function touches(line, x, y) {
  const tol = 1.5;
  return (line || []).some(pt => Math.abs(pt[0] - x) <= tol && Math.abs(pt[1] - y) <= tol);
}
for (const w of allWires) {
  if (w.getState_PrimitiveId() === A.wireId) continue;
  if (touches(w.getState_Line(), A.targetPinX, A.targetPinY)) {
    throw new Error("TARGET_PIN_OCCUPIED: another wire already touches target pin " + A.targetPinNumber);
  }
}

// 1. reshape the signal wire onto the new pin (old pin end moves away -> detached)
const wire = await eda.sch_PrimitiveWire.get(A.wireId);
wire.setState_Line(A.newLine);
steps.reshaped = await wire.done();
steps.afterShape = await settle();
const w1 = await eda.sch_PrimitiveWire.get(A.wireId);
steps.wireAfterReshape = { net: w1.getState_Net(), line: w1.getState_Line() };
if (!w1.getState_Net() || w1.getState_Net() !== A.signalNet) {
  throw new Error("SIGNAL_WIRE_NET_MISMATCH: " + w1.getState_Net() + " != " + A.signalNet);
}

// 2. move the net label onto the new geometry
steps.updateNetLabel = await eda.sch_SourcePrimitiveAttribute.updateNetLabel({
  ...P, primitiveId: A.labelId, net: A.signalNet,
  x: A.labelAnchor.x, y: A.labelAnchor.y, rotation: A.labelAnchor.rotation
});
if (!steps.updateNetLabel || steps.updateNetLabel.ok === false) {
  throw new Error("updateNetLabel failed: " + JSON.stringify(steps.updateNetLabel));
}
steps.finalSettle = await settle();

// 3. save schematic and return evidence
steps.netlist = await eda.sch_Netlist.getNetlist(ESYS_NetlistType.PROTEL2);
steps.erc = await eda.sch_Drc.check(true, false, true);
steps.schSave = await eda.sch_Document.save();
if (steps.schSave !== true) {
  throw new Error("sch_Document.save returned " + steps.schSave);
}
return steps;
