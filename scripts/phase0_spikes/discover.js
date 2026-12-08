// Phase 0 spike · semantic discovery of the re-pin anchors.
// Runs inside the JLCEDA Pro editor command space via:
//   lceda-pro invoke --session <id> --code-file scripts/phase0_spikes/discover.js
// No arguments.
//
// Everything the re-pin needs is resolved from *meaning* (net name, designator,
// pin number) instead of hard-coded primitive ids, so the driver can assert that
// the design on disk is the one it planned for.

await eda.dmt_Project.waitForReady();
let pages = [];
for (let i = 0; i < 40; i++) {
  pages = (await eda.dmt_Schematic.getAllSchematicPagesInfo()) || [];
  if (pages.length) break;
  await new Promise(r => setTimeout(r, 250));
}
if (!pages.length) throw new Error("no schematic page (project tree never became ready)");
const page = pages[0];
const proj = await eda.dmt_Project.getCurrentProjectInfo();

// schematicName / pageName are required by every Source-layer call.
const pageName = page.name;
const schematicName = (page.titleBlockData && page.titleBlockData["@Schematic Name"] && page.titleBlockData["@Schematic Name"].value) || "Schematic1";

const schTab = await eda.dmt_EditorControl.openDocument(page.uuid);
await eda.dmt_EditorControl.activateDocument(schTab);
await eda.dmt_EditorControl.waitForDocumentReady(schTab, 120000);
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 180000 });

// ---- source-layer part/pin identities --------------------------------------
const canvasComps = await eda.sch_PrimitiveComponent.getAll();
const parts = {};
for (const c of canvasComps) {
  if (c.getState_ComponentType() !== "part") continue;
  const designator = c.getState_Designator();
  const raw = await eda.sch_SourcePrimitiveComponent.get({ projectId: proj.uuid, schematicName, pageName, primitiveId: c.getState_PrimitiveId() });
  if (!raw || raw.ok === false) throw new Error("source get failed for " + designator + ": " + JSON.stringify(raw));
  parts[designator] = {
    componentId: raw.value.primitiveId,
    pins: raw.value.pins.map(p => ({ pinId: p.pinId, pinNumber: p.pinNumber, pinName: p.pinName, x: p.x, y: p.y }))
  };
}

// ---- wires + net labels ----------------------------------------------------
const wires = await eda.sch_PrimitiveWire.getAll();
const wireInfo = [];
const netLabels = [];
for (const w of wires) {
  const wireId = w.getState_PrimitiveId();
  wireInfo.push({ id: wireId, net: w.getState_Net() || "", line: w.getState_Line() });
  const attrs = await eda.sch_PrimitiveAttribute.getAll(wireId);
  for (const a of attrs) {
    const k = a.getState_Key();
    if (k !== "NET" && k !== "Name") continue;
    const v = a.getState_Value();
    if (!v || !v.length || v.startsWith("[]")) continue;
    netLabels.push({
      attrId: a.getState_PrimitiveId(), wireId, net: v,
      x: a.getState_X(), y: a.getState_Y(), rotation: a.getState_Rotation(),
      parentId: a.getState_ParentPrimitiveId()
    });
  }
}
const netlist = await eda.sch_Netlist.getNetlist(ESYS_NetlistType.PROTEL2);

return { projectId: proj.uuid, schematicName, pageName, parts, wireInfo, netLabels, netlist };
