// Production generic single-signal re-pin (idle target pin).
//
// Runs inside the JLCEDA Pro editor command space via:
//   lceda-pro invoke --session <id> --code-file src/tools/lceda/js/repin_simple.js --args '{...}'
//
// Measured on lceda-pro 4.1.128: `sch_PrimitiveWire.setState_Line` rejects every
// non-orthogonal segment ("modify failed!") and replaces the wire primitive id,
// while `sch_SourcePrimitiveWire.add` accepts an orthogonal polyline directly.
// So the re-pin is done as: remove the old signal wire (its net label goes with
// it) -> add the orthogonal route supplied by the Python driver -> add the net
// label on the new wire -> settle -> save. The Python driver computes the route
// from live pin geometry (see bridge._orthogonal_route).
//
// args: { projectId, schematicName, pageName, signalNet, targetComponentId,
//         targetPinId, targetPinNumber, targetPinX, targetPinY,
//         wireId, newLine: [[x,y],...], labelAnchor:{x,y,rotation} }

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

// Guard: normalize a wire line (flat [x1,y1,...] or nested [[x,y],...]) to points.
function toPoints(line) {
  const pts = [];
  if (!Array.isArray(line)) return pts;
  if (line.length && typeof line[0] === "number") {
    for (let i = 0; i + 1 < line.length; i += 2) pts.push([line[i], line[i + 1]]);
  } else {
    for (const pt of line) {
      if (Array.isArray(pt) && pt.length >= 2 && typeof pt[0] === "number") pts.push([pt[0], pt[1]]);
    }
  }
  return pts;
}
function touches(line, x, y) {
  const tol = 1.5;
  return toPoints(line).some(pt => Math.abs(pt[0] - x) <= tol && Math.abs(pt[1] - y) <= tol);
}

const steps = {};
const w0 = await eda.sch_PrimitiveWire.get(A.wireId);
if (!w0) throw new Error("signal wire not found: " + A.wireId);
steps.before = { wire: { id: A.wireId, net: w0.getState_Net(), line: w0.getState_Line() } };

// No wire may already touch the target pin (occupied target would merge nets).
const allWires = await eda.sch_PrimitiveWire.getAll();
for (const w of allWires) {
  if (w.getState_PrimitiveId() === A.wireId) continue;
  if (touches(w.getState_Line(), A.targetPinX, A.targetPinY)) {
    throw new Error("TARGET_PIN_OCCUPIED: another wire already touches target pin " + A.targetPinNumber);
  }
}

// 1. remove the old signal wire (its net label attribute is removed with it)
const removed = await eda.sch_SourcePrimitiveWire.remove({ ...P, primitiveId: A.wireId });
if (!removed || removed.ok === false) {
  throw new Error("removeSignalWire failed: " + JSON.stringify(removed));
}
steps.removeWire = removed;
steps.afterRemove = await settle();

// 2. add the orthogonal route from the target pin to the far endpoint
if (!Array.isArray(A.newLine) || A.newLine.length < 2) {
  throw new Error("newLine must contain at least two points");
}
const added = await eda.sch_SourcePrimitiveWire.add({ ...P, line: A.newLine, net: "" });
if (!added || added.ok === false) {
  throw new Error("addSignalWire failed: " + JSON.stringify(added));
}
steps.addWire = added;
steps.afterAdd = await settle();

// 3. attach the net label on the new wire geometry
const labelRes = await eda.sch_SourcePrimitiveAttribute.addNetLabel({
  ...P, net: A.signalNet,
  x: A.labelAnchor.x, y: A.labelAnchor.y, rotation: A.labelAnchor.rotation,
});
if (!labelRes || labelRes.ok === false) {
  throw new Error("addNetLabel failed: " + JSON.stringify(labelRes));
}
steps.addLabel = labelRes;
steps.finalSettle = await settle();

// 4. business assertions: the new wire must carry the requested net.
const newWid = added.value && added.value.primitiveId;
const wNew = newWid ? await eda.sch_PrimitiveWire.get(newWid) : null;
steps.wireAfter = wNew ? { id: newWid, net: wNew.getState_Net(), line: wNew.getState_Line() } : null;
if (!steps.wireAfter || steps.wireAfter.net !== A.signalNet) {
  throw new Error("SIGNAL_WIRE_NET_MISMATCH: " + JSON.stringify(steps.wireAfter));
}
steps.netlist = await eda.sch_Netlist.getNetlist(ESYS_NetlistType.PROTEL2);
steps.erc = await eda.sch_Drc.check(true, false, true);
steps.schSave = await eda.sch_Document.save();
if (steps.schSave !== true) {
  throw new Error("sch_Document.save returned " + steps.schSave);
}
return steps;
