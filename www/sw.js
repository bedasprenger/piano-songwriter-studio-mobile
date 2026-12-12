// Offline-Cache: Nach dem ersten Laden läuft die App ohne Internet (KI-Modus ausgenommen).
const CACHE = "pss-v1.5.0-1";
const FILES = [
  "./", "index.html", "app.css", "app.js", "synth.js", "engine.worker.js", "render.worker.js", "manifest.webmanifest",
  "icons/icon-192.png", "icons/icon-512.png", "icons/apple-touch-icon.png",
  "py/piano_songwriter_studio.py", "py/web_bridge.py",
  "vendor/lamejs.iife.js", "vendor/wheels/mido-1.3.3-py3-none-any.whl", "vendor/wheels/packaging-26.4-py3-none-any.whl",
  "vendor/pyodide/pyodide.mjs", "vendor/pyodide/pyodide.asm.mjs", "vendor/pyodide/pyodide.asm.wasm",
  "vendor/pyodide/python_stdlib.zip", "vendor/pyodide/pyodide-lock.json",
];
self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILES)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;   // z. B. Gemini-API
  e.respondWith(caches.match(e.request, { ignoreSearch: true }).then((hit) => hit || fetch(e.request)));
});
