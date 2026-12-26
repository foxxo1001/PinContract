// T0.5 · Reopen a saved real .eprj3, export the JLCEDA schematic netlist file,
// and collect native ERC/DRC evidence (read-only except the requested export).
//
// Invoked via:
//   lceda-pro invoke --session <repo-session> --code-file scripts/real_eda_js/verify_export.js \
//       --args '{"uri":"<project-dir>/exports/","fileName":"esp32s3-real-Schematic.enet"}'
const A = __CLI__.args;
if (!A || !A.uri || !A.fileName) throw new Error("args.uri and args.fileName are required");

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
const out = { projectId: proj.uuid, friendlyName: proj.friendlyName, schematic: {}, pcb: {} };

// ---- schematic: netlist export + native ERC ---------------------------------
const schTab = await eda.dmt_EditorControl.openDocument(pages[0].uuid);
await eda.dmt_EditorControl.activateDocument(schTab);
await eda.dmt_EditorControl.waitForDocumentReady(schTab, 120000);
out.schematic.consistent = await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 180000 });
out.schematic.netlistName = pages[0].name;

const file = await eda.sch_ManufactureData.getNetlistFile("Schematic", ESYS_NetlistType.JLCEDA_PRO);
if (!file) throw new Error("sch_ManufactureData.getNetlistFile returned undefined");
out.schematic.exportFile = { name: file.name, size: file.size, type: file.type };
out.schematic.wrote = await eda.sys_FileSystem.saveFileToFileSystem(A.uri, file, A.fileName);
if (out.schematic.wrote !== true) throw new Error("saveFileToFileSystem returned " + out.schematic.wrote);
out.schematic.existsViaApi = await eda.sys_FileSystem.existsPathInFileSystem(A.uri + A.fileName);
if (out.schematic.existsViaApi !== true) throw new Error("exported netlist not visible via existsPathInFileSystem");

out.schematic.erc = await eda.sch_Drc.check(true, false, true);
const protel = await eda.sch_Netlist.getNetlist(ESYS_NetlistType.PROTEL2);
out.schematic.protel2 = protel;

// ---- pcb: designators + native DRC ------------------------------------------
const pcbTab = await eda.dmt_EditorControl.openDocument(pcbs[0].uuid);
await eda.dmt_EditorControl.activateDocument(pcbTab);
await eda.dmt_EditorControl.waitForDocumentReady(pcbTab, 120000);
out.pcb.components = (await eda.pcb_PrimitiveComponent.getAll()).map(c => c.getState_Designator()).sort();
const drc = await eda.pcb_Drc.checkDetailed({ includeGroups: true });
out.pcb.drc = {
  state: drc.state,
  totalCount: drc.totalCount,
  failedItems: drc.failedItems,
  byErrorType: (drc.violations || []).reduce((acc, v) => {
    const key = String(v.errorType || v.ruleName || "?");
    acc[key] = (acc[key] || 0) + 1;
    return acc;
  }, {}),
};
out.edaVersion = await eda.sys_Environment.getEditorCurrentVersion();
return out;
