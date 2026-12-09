// Rechenkern im Hintergrund: Python (Pyodide/WebAssembly) mit dem unveränderten Desktop-Kern.
import { loadPyodide } from "./vendor/pyodide/pyodide.mjs";

const base = new URL("./", import.meta.url).href;
let py = null;
let bridge = null;

async function fetchBytes(path) {
  const r = await fetch(base + path);
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
  return new Uint8Array(await r.arrayBuffer());
}

async function init() {
  postMessage({ type: "progress", text: "Python wird geladen …" });
  py = await loadPyodide({ indexURL: base + "vendor/pyodide/" });
  postMessage({ type: "progress", text: "Bibliotheken werden eingerichtet …" });
  const site = py.runPython("import sysconfig; sysconfig.get_paths()['purelib']");
  for (const w of ["mido-1.3.3-py3-none-any.whl", "packaging-26.4-py3-none-any.whl"]) {
    py.unpackArchive(await fetchBytes("vendor/wheels/" + w), "wheel", { extractDir: site });
  }
  py.FS.mkdirTree("/app");
  for (const f of ["piano_songwriter_studio.py", "web_bridge.py"]) {
    py.FS.writeFile("/app/" + f, await fetchBytes("py/" + f));
  }
  postMessage({ type: "progress", text: "Songwriter-Kern startet …" });
  py.runPython("import sys; sys.path.insert(0, '/app'); import web_bridge");
  bridge = py.pyimport("web_bridge");
  return JSON.parse(bridge.constants());
}

const ready = init();

onmessage = async (e) => {
  const { id, fn, args } = e.data;
  try {
    if (fn === "init") {
      postMessage({ id, ok: true, result: await ready });
      return;
    }
    await ready;
    const res = bridge[fn](...(args || []));
    postMessage({ id, ok: true, result: JSON.parse(res) });
  } catch (err) {
    let msg = String(err && err.message ? err.message : err);
    const m = msg.match(/(\w+Error: [^\n]+)\s*$/);
    if (m) msg = m[1];
    postMessage({ id, ok: false, error: msg });
  }
};
