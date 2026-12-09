// Kopiert Python-Laufzeit (Pyodide), Bibliotheken und den Desktop-Kern in www/.
import fs from "node:fs";
import path from "node:path";
import https from "node:https";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const www = path.join(root, "www");
const nm = path.join(root, "node_modules");
const cp = (src, dst) => { fs.mkdirSync(path.dirname(dst), { recursive: true }); fs.copyFileSync(src, dst); };

// 1) Pyodide (Python 3.14 als WebAssembly)
for (const f of ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]) {
  cp(path.join(nm, "pyodide", f), path.join(www, "vendor/pyodide", f));
}
// 2) MP3-Encoder
cp(path.join(nm, "@breezystack/lamejs/dist/lamejs.iife.js"), path.join(www, "vendor/lamejs.iife.js"));

// 3) Desktop-Kern: neueste Fassung aus ../piano-songwriter-studio übernehmen, falls vorhanden
const desktop = path.resolve(root, "..", "piano-songwriter-studio", "piano_songwriter_studio.py");
if (fs.existsSync(desktop)) {
  cp(desktop, path.join(www, "py", "piano_songwriter_studio.py"));
  console.log("Kern übernommen:", desktop);
}

// 4) Python-Pakete (reine Python-Wheels von PyPI), nur wenn sie fehlen
const wheels = {
  "mido-1.3.3-py3-none-any.whl": "https://files.pythonhosted.org/packages/py3/m/mido/mido-1.3.3-py3-none-any.whl",
  "packaging-26.4-py3-none-any.whl": "https://files.pythonhosted.org/packages/py3/p/packaging/packaging-26.4-py3-none-any.whl",
};
const get = (url, dst) => new Promise((res, rej) => {
  https.get(url, (r) => {
    if (r.statusCode >= 300 && r.headers.location) return get(r.headers.location, dst).then(res, rej);
    if (r.statusCode !== 200) return rej(new Error(url + " " + r.statusCode));
    const out = fs.createWriteStream(dst); r.pipe(out); out.on("finish", res);
  }).on("error", rej);
});
for (const [name, url] of Object.entries(wheels)) {
  const dst = path.join(www, "vendor/wheels", name);
  if (!fs.existsSync(dst)) { fs.mkdirSync(path.dirname(dst), { recursive: true }); await get(url, dst); console.log("geladen:", name); }
}
console.log("www/ ist bereit.");
