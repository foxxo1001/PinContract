// T0.5 · Build a real single-page ESP32-S3 sample project inside a fresh bare
// lceda-pro session, purely through the editor API (no hand-written EDA files).
//
// Invoked via:
//   lceda-pro invoke --session <bare-session> --code-file scripts/real_eda_js/build_sample.js \
//       --args '{"friendly":"esp32s3-real","name":"esp32s3_real","components":[...],"connections":[...]}'
//
// Every placement/wire/label is created with the Source-layer API:
//   sch_SourcePrimitiveComponent.add / sch_SourcePin.getGeometry /
//   sch_SourcePrimitiveWire.add / sch_SourcePrimitiveAttribute.addNetLabel
// then the schematic is saved, the PCB is updated with pcb_Document.importChanges(undefined, true)
// and saved. All geometry is derived from the live pin geometry, never hard-coded.
//
// args: {
//   friendly, name, description,
//   components: [{designator, name, libraryUuid, x, y, rotation?, mirror?}],
//   connections: [
//     {type:"stub", net, pins:[[designator,pinNumber],...]},
//     {type:"wire", net, a:[designator,pinNumber], b:[designator,pinNumber]}
//   ]
// }
const A = __CLI__.args;
if (!A || !A.components || !A.connections) throw new Error("args.components / args.connections required");
const log = { steps: [] };
function step(k, v) { log.steps.push({ k, v }); }

await eda.dmt_Project.waitForReady();
const friendly = A.friendly || ("PC-Real-" + Date.now());
const name = A.name || friendly.replace(/[^A-Za-z0-9_]/g, "_");
const projectId = await eda.dmt_Project.createProject(
  friendly, name, undefined, undefined, A.description || "PinContract real ESP32-S3 sample", undefined,
  EDMT_ProjectFileFormat.EPRJ3
);
step("createProject", { friendly, name, projectId });
const opened = await eda.dmt_Project.openProject(projectId);
step("openProject", opened);
await eda.dmt_Project.waitForReady();

async function treeReady(fn, what) {
  for (let i = 0; i < 80; i++) {
    const v = await fn();
    if (v && v.length) return v;
    await new Promise(r => setTimeout(r, 250));
  }
  throw new Error("no " + what + " in project (project tree never became ready)");
}
const pages = await treeReady(() => eda.dmt_Schematic.getAllSchematicPagesInfo(), "schematic page");
const pcbs = await treeReady(() => eda.dmt_Pcb.getAllPcbsInfo(), "pcb");
const proj = await eda.dmt_Project.getCurrentProjectInfo();
const page = pages[0];
const pageName = page.name;
const schematicName = (page.titleBlockData && page.titleBlockData["@Schematic Name"] && page.titleBlockData["@Schematic Name"].value) || "Schematic1";
const P = { projectId: proj.uuid, schematicName, pageName };
const projectsPaths = (await eda.sys_FileSystem.getProjectsPaths()) || [];
step("project", { projectId: proj.uuid, friendly: proj.friendlyName, schematicName, pageName, pageUuid: page.uuid, pcbUuid: pcbs[0].uuid, projectsPaths });

// ---- place components ------------------------------------------------------
const placed = {};
for (const c of A.components) {
  const r = await eda.sch_SourcePrimitiveComponent.add({
    ...P, libraryUuid: c.libraryUuid, name: c.name,
    x: c.x, y: c.y, designator: c.designator,
    rotation: c.rotation || 0, mirror: !!c.mirror,
  });
  if (!r || r.ok === false) throw new Error("add component " + c.designator + " failed: " + JSON.stringify(r));
  placed[c.designator] = r.value;
}
step("placed", placed);
const persist1 = await eda.sch_SourceDocument.waitForPersistReady({ projectId: P.projectId, timeoutMs: 30000 });
step("persist_after_place", persist1);

// ---- pin geometries (live, absolute) ---------------------------------------
const pinGeom = {};
for (const c of A.components) {
  const got = await eda.sch_SourcePrimitiveComponent.get({ ...P, designator: c.designator });
  if (!got || got.ok === false) throw new Error("source component get failed for " + c.designator + ": " + JSON.stringify(got));
  const pid = got.value.primitiveId;
  const geo = await eda.sch_SourcePin.getGeometry({ ...P, primitiveId: pid });
  if (!geo || geo.ok === false) throw new Error("pin geometry failed for " + c.designator + ": " + JSON.stringify(geo));
  const list = geo.value || geo;
  const m = {};
  for (const p of list) m[String(p.pinNumber)] = { pinId: p.pinId, pinNumber: p.pinNumber, pinName: p.pinName, x: p.x, y: p.y, side: p.side };
  pinGeom[c.designator] = { primitiveId: pid, pins: m };
}
step("pinGeom_parts", Object.fromEntries(Object.entries(pinGeom).map(([d, g]) => [d, Object.fromEntries(Object.entries(g.pins).map(([n, p]) => [n, [p.pinName, p.x, p.y, p.side]]))])));

function pinOf(des, num) {
  const part = pinGeom[des];
  if (!part) throw new Error("unknown designator " + des);
  const p = part.pins[String(num)];
  if (!p) throw new Error("unknown pin " + des + "." + num + " available=" + Object.keys(part.pins).join(","));
  return p;
}
const STUB = 30;
function outward(p) {
  switch (String(p.side || "").toLowerCase()) {
    case "left": return [-STUB, 0];
    case "right": return [STUB, 0];
    case "bottom": return [0, -STUB];
    case "top": return [0, STUB];
    default: return [0, -STUB];
  }
}

const wires = [];
const labels = [];
async function addWireAndLabel(net, line, lx, ly, rotation) {
  const w = await eda.sch_SourcePrimitiveWire.add({ ...P, line, net: "" });
  if (!w || w.ok === false) throw new Error("wire add failed for " + net + ": " + JSON.stringify(w));
  const l = await eda.sch_SourcePrimitiveAttribute.addNetLabel({ ...P, net, x: lx, y: ly, rotation: rotation || 0 });
  if (!l || l.ok === false) throw new Error("label add failed for " + net + ": " + JSON.stringify(l));
  wires.push({ net, line, primitiveId: w.value && w.value.primitiveId });
  labels.push({ net, x: lx, y: ly, primitiveId: l.value && l.value.primitiveId });
}

for (const conn of A.connections) {
  if (conn.type === "stub") {
    for (const pin of conn.pins) {
      const p = pinOf(pin[0], pin[1]);
      const [dx, dy] = outward(p);
      const end = [p.x + dx, p.y + dy];
      await addWireAndLabel(conn.net, [[p.x, p.y], end], end[0], end[1], 0);
    }
  } else if (conn.type === "wire") {
    const a = pinOf(conn.a[0], conn.a[1]);
    const b = pinOf(conn.b[0], conn.b[1]);
    const horizontal = Math.abs(a.y - b.y) < 1e-6;
    const vertical = Math.abs(a.x - b.x) < 1e-6;
    if (!horizontal && !vertical) {
      throw new Error("wire connection must be axis-aligned: " + conn.net + " " + JSON.stringify([a, b]));
    }
    // guard: no other pin may lie strictly inside the segment or on its endpoints
    const x1 = Math.min(a.x, b.x), x2 = Math.max(a.x, b.x);
    const y1 = Math.min(a.y, b.y), y2 = Math.max(a.y, b.y);
    for (const [des, part] of Object.entries(pinGeom)) {
      for (const [num, p] of Object.entries(part.pins)) {
        if ((des === conn.a[0] && num === String(conn.a[1])) || (des === conn.b[0] && num === String(conn.b[1]))) continue;
        const onSeg = horizontal
          ? (Math.abs(p.y - a.y) < 1e-6 && p.x > x1 && p.x < x2)
          : (Math.abs(p.x - a.x) < 1e-6 && p.y > y1 && p.y < y2);
        if (onSeg) throw new Error("wire segment crosses pin " + des + "." + num + " on net " + conn.net);
        const atEnd = Math.abs(p.x - a.x) + Math.abs(p.y - a.y) < 1e-6 || Math.abs(p.x - b.x) + Math.abs(p.y - b.y) < 1e-6;
        if (atEnd) throw new Error("pin " + des + "." + num + " coincides with wire endpoint on net " + conn.net);
      }
    }
    await addWireAndLabel(conn.net, [[a.x, a.y], [b.x, b.y]], (a.x + b.x) / 2, (a.y + b.y) / 2, 0);
  } else {
    throw new Error("unknown connection type " + conn.type);
  }
}
step("wires", wires);
step("labels", labels);

await new Promise(r => setTimeout(r, 1000));
const persist2 = await eda.sch_SourceDocument.waitForPersistReady({ projectId: P.projectId, timeoutMs: 30000 });
step("persist_after_wire", persist2);

// ---- open schematic, verify netlist, ERC, save -----------------------------
const schTab = await eda.dmt_EditorControl.openDocument(page.uuid);
await eda.dmt_EditorControl.activateDocument(schTab);
await eda.dmt_EditorControl.waitForDocumentReady(schTab, 120000);
const consistent = await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 });
step("consistent", consistent);
const netlist = await eda.sch_Netlist.getNetlist(ESYS_NetlistType.PROTEL2);
step("netlist", netlist);
const erc = await eda.sch_Drc.check(true, false, true);
step("erc", erc);
const schSave = await eda.sch_Document.save();
if (schSave !== true) throw new Error("sch_Document.save returned " + schSave);
step("schSave", schSave);

// ---- PCB import + save -----------------------------------------------------
const pcbTab = await eda.dmt_EditorControl.openDocument(pcbs[0].uuid);
await eda.dmt_EditorControl.activateDocument(pcbTab);
await eda.dmt_EditorControl.waitForDocumentReady(pcbTab, 120000);
const importChanges = await eda.pcb_Document.importChanges(undefined, true);
step("importChanges", importChanges);
if (importChanges !== true) throw new Error("pcb importChanges returned " + importChanges);
const pcbSave = await eda.pcb_Document.save();
if (pcbSave !== true) throw new Error("pcb save returned " + pcbSave);
step("pcbSave", pcbSave);
const drc = await eda.pcb_Drc.checkDetailed({ includeGroups: true });
step("drc", { state: drc.state, totalCount: drc.totalCount, failedItems: drc.failedItems });
const pcbComps = (await eda.pcb_PrimitiveComponent.getAll()).map(c => c.getState_Designator()).sort();
step("pcbComps", pcbComps);

return {
  projectId: proj.uuid, friendly: proj.friendlyName,
  schematicName, pageName, pageUuid: page.uuid, pcbUuid: pcbs[0].uuid,
  projectsPaths, log,
};
