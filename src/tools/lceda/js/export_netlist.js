// Phase 0 · T0.4 file-level export: `.enet` netlist files + native check results.
//
// Runs inside the JLCEDA Pro editor command space via:
//   lceda-pro invoke --session <id> \
//       --code-file scripts/phase0_spikes/export_netlist.js \
//       --args '{"uri":"<absolute dir>/","badDir":"<absolute dir that does not exist>/"}'
//
// WHY THIS FILE EXISTS
// --------------------
// T0.4's acceptance line asks for a *file-level* `.enet` export plus the native
// check JSON on a temporary copy.  Until this probe existed the spike only had
// `sch_Netlist.getNetlist(PROTEL2)` (a string in memory) and ERC/DRC objects, so
// the "file" half of that line was unproven.  The only headless-capable chain is:
//
//   sch_ManufactureData.getNetlistFile(name, ESYS_NetlistType.JLCEDA_PRO) -> File
//   pcb_ManufactureData.getNetlistFile(name, ESYS_NetlistType.JLCEDA_PRO) -> File
//   sys_FileSystem.saveFileToFileSystem("<abs dir>/", File, "<name>.enet") -> bool
//
// `sys_FileSystem.saveFile(File)` is deliberately NOT used: its own doc marks it
// `notRecommendedFor cli` because it opens an interactive save dialog.
// `saveFileToFileSystem` is the unattended writer; a CLI-opened window carries a
// session id with which it may bypass the client path whitelist, and a trailing
// separator in `uri` makes it treat the path as a folder.
//
// The returned boolean is NOT proof the bytes landed (same rule as
// `pcb_Document.save()`, pitfall 1 of the report): the Python driver hashes the
// file on disk afterwards and compares the byte size with `File.size`.  This
// probe additionally
//   * asks `sys_FileSystem.existsPathInFileSystem` for the written path,
//   * runs a NEGATIVE CONTROL (writing into a directory that does not exist must
//     return false), so a "returns true and writes nothing" API cannot pass, and
//   * compares the PROTEL2 file's text with `sch_Netlist.getNetlist(PROTEL2)`
//     read in the same session.
//
// Read-back is NOT used: `sys_FileSystem.readFileFromFileSystem` can only read
// inside the client whitelist (it happily reads the project's own `.eprj3` but
// returns `undefined` for a file this very session just wrote into the repo's
// tmp dir), so on-disk proof has to come from the driver side.

const A = __CLI__.args;
if (!A || !A.uri) throw new Error("args.uri is required (absolute directory, trailing slash)");
if (!A.badDir) throw new Error("args.badDir is required (a directory path that must not exist)");

const FILES = {
  schJlcEda: "sch-JLCEDA.enet",     // 原理图网表 · 嘉立创 EDA 专业版格式（与样本 exports/*.enet 同格式）
  schProtel2: "sch-PROTEL2.enet",   // 原理图网表 · Protel2 文本格式（换脚判据一直用的是这份）
  pcbJlcEda: "pcb-JLCEDA.enet"      // PCB 网表 · 嘉立创 EDA 专业版格式
};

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

const out = { projectId: proj.uuid, files: {} };

// Fetch a netlist File, write it under `uri`, and describe what happened.
async function exportFile(key, factory) {
  const fileName = FILES[key];
  const rec = { fileName, api: null };
  const file = await factory();
  if (!file) {
    rec.api = "undefined";
    throw new Error("getNetlistFile returned undefined for " + fileName);
  }
  const text = await file.text();
  rec.api = {
    name: file.name, size: file.size, type: file.type,
    textLength: text.length,
    textUtf8Bytes: new TextEncoder().encode(text).length,
    head: text.slice(0, 120),
    tail: text.slice(-60)
  };
  rec.wrote = await eda.sys_FileSystem.saveFileToFileSystem(A.uri, file, fileName);
  rec.existsViaApi = await eda.sys_FileSystem.existsPathInFileSystem(A.uri + fileName);
  out.files[key] = rec;
  return text;
}

// ---- schematic: netlist files + native ERC ---------------------------------
const schTab = await eda.dmt_EditorControl.openDocument(pages[0].uuid);
await eda.dmt_EditorControl.activateDocument(schTab);
await eda.dmt_EditorControl.waitForDocumentReady(schTab, 120000);
out.schConsistent = await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 180000 });

await exportFile("schJlcEda",
  () => eda.sch_ManufactureData.getNetlistFile("Schematic", ESYS_NetlistType.JLCEDA_PRO));
const schProtelText = await exportFile("schProtel2",
  () => eda.sch_ManufactureData.getNetlistFile("Schematic", ESYS_NetlistType.PROTEL2));

// the exported file must carry exactly what the read API hands back in memory
const protelInMemory = await eda.sch_Netlist.getNetlist(ESYS_NetlistType.PROTEL2);
out.protel2 = {
  inMemoryLength: protelInMemory.length,
  exportedLength: schProtelText.length,
  fileMatchesInMemory: schProtelText === protelInMemory,
  inMemoryHead: protelInMemory.slice(0, 60)
};

out.erc = await eda.sch_Drc.check(true, false, true);

// ---- negative control: the write API must not silently claim success ------
// Writing into a directory that does not exist must be reported as a failure.
// This build can surface it as `false` or as a thrown error, so the control
// accepts either — what it forbids is "returned true and nothing is on disk".
// It runs while the *schematic* is the active document on purpose: the sch
// netlist API belongs to that document.
const negFile = await eda.sch_ManufactureData.getNetlistFile("negative-control", ESYS_NetlistType.PROTEL2);
out.negativeControl = { target: A.badDir, wrote: null, existsViaApi: null };
try {
  out.negativeControl.wrote = await eda.sys_FileSystem.saveFileToFileSystem(
    A.badDir, negFile, "negative-control.enet");
} catch (e) {
  out.negativeControl.threw = String((e && e.message) || e);
}
try {
  out.negativeControl.existsViaApi = await eda.sys_FileSystem.existsPathInFileSystem(
    A.badDir + "negative-control.enet");
} catch (e) {
  out.negativeControl.existsError = String((e && e.message) || e);
}
out.negativeControl.ok = out.negativeControl.wrote !== true
  && out.negativeControl.existsViaApi !== true;

// ---- pcb: netlist file + native DRC ---------------------------------------
const pcbTab = await eda.dmt_EditorControl.openDocument(pcbs[0].uuid);
await eda.dmt_EditorControl.activateDocument(pcbTab);
await eda.dmt_EditorControl.waitForDocumentReady(pcbTab, 120000);
await exportFile("pcbJlcEda",
  () => eda.pcb_ManufactureData.getNetlistFile("PCB", ESYS_NetlistType.JLCEDA_PRO));

// DRC first, then read the native result: getDrcResult() only reports the last
// check, so calling it before checkDetailed() returns state "notChecked".
const detailed = await eda.pcb_Drc.checkDetailed({ includeGroups: true });
out.drcResult = await eda.pcb_Drc.getDrcResult();
out.drcDetailed = {
  state: detailed.state, totalCount: detailed.totalCount,
  failedItems: detailed.failedItems,
  violations: (detailed.violations || []).map(v => ({
    ruleName: v.ruleName, errorType: v.errorType,
    obj1: v.obj1, obj1Type: v.obj1Type, obj2: v.obj2, obj2Type: v.obj2Type,
    position: v.position
  }))
};

// ---- informational: which document must be active for a netlist export ----
// Recorded, not asserted: it explains why each export runs while its own
// document is active instead of batching everything at the end. The measured
// fact is that `getNetlistFile` returns **undefined** when the other document is
// active; handing that undefined to the writer is what surfaces the downstream
// `FileReader: parameter 1 is not of type 'Blob'`. Both halves are recorded so
// the report cannot mis-attribute the cause.
out.crossDocumentProbe = { requestedWhile: "pcb" };
try {
  const f = await eda.sch_ManufactureData.getNetlistFile("cross-document", ESYS_NetlistType.PROTEL2);
  out.crossDocumentProbe.apiReturned = f !== undefined && f !== null;
  out.crossDocumentProbe.writerInput = out.crossDocumentProbe.apiReturned ? "File" : "undefined";
  // Intentionally still handed to the writer when undefined: that is the observed
  // symptom, and it is what the probe must not mistake for "the File was broken".
  out.crossDocumentProbe.saved = await eda.sys_FileSystem.saveFileToFileSystem(
    A.uri, f, "cross-document-probe.txt");
} catch (e) {
  out.crossDocumentProbe.threw = String((e && e.message) || e);
}

try {
  const stale = await eda.sys_FileSystem.readFileFromFileSystem(A.uri + "cross-document-probe.txt");
  out.crossDocumentProbe.onDisk = !!stale;
} catch (e) {
  out.crossDocumentProbe.onDisk = "unreadable: " + String((e && e.message) || e);
}

out.edaVersion = await eda.sys_Environment.getEditorCurrentVersion();

// Field-by-field guards (outer ok:true only means the code ran).
for (const [key, rec] of Object.entries(out.files)) {
  if (rec.error) throw new Error(key + " export failed after steps " + JSON.stringify(rec.steps) + ": " + rec.error);
  if (rec.wrote !== true) throw new Error("saveFileToFileSystem returned " + rec.wrote + " for " + rec.fileName);
  if (rec.existsViaApi !== true) throw new Error("written file not visible via existsPathInFileSystem: " + rec.fileName);
}
if (!out.protel2.fileMatchesInMemory) throw new Error("PROTEL2 file text differs from sch_Netlist.getNetlist(PROTEL2)");
if (!out.drcResult || !out.drcResult.state || out.drcResult.state === "notChecked") {
  throw new Error("native DRC result carries no check state: " + JSON.stringify(out.drcResult));
}
if (out.negativeControl.wrote === true) throw new Error("negative control: writing into a missing directory reported true");
if (out.negativeControl.existsViaApi === true) throw new Error("negative control: a non-existent path reported as existing");

return out;
