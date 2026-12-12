// Piano Songwriter Studio – Web-/Android-/iPad-Oberfläche.
// Die Musiklogik ist der unveränderte Python-Kern der Desktop-App (engine.worker.js, Pyodide).
import { Synth } from "./synth.js";

const $ = (id) => document.getElementById(id);
const PART_COLORS = { Intro: "#4b5563", Verse: "#2563eb", "Pre-Chorus": "#7c3aed", Chorus: "#c2410c", Bridge: "#047857", Outro: "#52525b" };
const FORM_SUGGEST = "Vorschlag für Stil";
const CFG_KEY = "pss-config-v1";
const DEFAULTS = {
  api_key: "", model: "gemini-3.8-flash", use_ai: false, style: "Pop", key: "C-Dur", ts: "4/4", bpm: 96,
  language: "Hochdeutsch", play_mode: "Blockakkord", transitions: "Wenig", pattern: "Stilpassend",
  contour: "Zufall", rhythm: "Zufall", leadsheet_format: "A4 hoch", variant: "Mit Melodie", play_melody: true,
};
const native = !!(window.Capacitor && window.Capacitor.isNativePlatform && window.Capacitor.isNativePlatform());
const Plugins = (window.Capacitor && window.Capacitor.Plugins) || {};

// ------------------------------------------------------------------ Rechenkern (Web Worker)
const worker = new Worker(new URL("./engine.worker.js", import.meta.url), { type: "module" });
let rpcId = 0;
const pending = new Map();
worker.onmessage = (e) => {
  const m = e.data;
  if (m.type === "progress") { $("splash-text").textContent = m.text; return; }
  const p = pending.get(m.id);
  if (!p) return;
  pending.delete(m.id);
  m.ok ? p.resolve(m.result) : p.reject(new Error(m.error));
};
worker.onerror = (e) => { $("splash-text").textContent = "Fehler beim Start: " + (e.message || e); };
function call(fn, ...args) {
  return new Promise((resolve, reject) => {
    const id = ++rpcId;
    pending.set(id, { resolve, reject });
    worker.postMessage({ id, fn, args });
  });
}

// ------------------------------------------------------------------ Zustand
const synth = new Synth();
let C = null;             // Konstanten aus Python
let cfg = loadCfg();
let view = null;          // Ansicht des aktuellen Songs
let activeChord = null;   // [si, ci]
let formSel = null;
let busy = false;
let play = null;          // laufende Wiedergabe
let clickGen = 0;
const kb = { lo: 36, hi: 83, lh: new Set(), rh: new Set(), mel: new Set(), keys: [] };

function loadCfg() {
  try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(CFG_KEY) || "{}") }; } catch { return { ...DEFAULTS }; }
}
function saveCfg() {
  const json = JSON.stringify(cfg);
  try { localStorage.setItem(CFG_KEY, json); } catch { /* privater Modus */ }
  // Android-App: zusätzlich in den App-Einstellungen des Systems (übersteht auch das Leeren des WebView-Speichers)
  if (Plugins.Preferences) Plugins.Preferences.set({ key: CFG_KEY, value: json }).catch(() => {});
}
/** Holt in der Android-App die Einstellungen aus dem System-Speicher, falls der Browser-Speicher leer ist. */
async function restoreNativeCfg() {
  if (!Plugins.Preferences) return;
  try {
    const { value } = await Plugins.Preferences.get({ key: CFG_KEY });
    if (!value) return;
    const stored = JSON.parse(value);
    let local = {};
    try { local = JSON.parse(localStorage.getItem(CFG_KEY) || "{}"); } catch { /* leer */ }
    cfg = { ...DEFAULTS, ...stored, ...local };
    if (!cfg.api_key && stored.api_key) cfg.api_key = stored.api_key;
  } catch { /* egal */ }
}
/** Liest das Key-Feld direkt (auch wenn Autofill kein Ereignis auslöst) und speichert. */
function syncApiKey(fromButton = false) {
  const v = $("api_key").value.trim();
  if (v === cfg.api_key && !fromButton) return;
  const wasEmpty = !cfg.api_key;
  cfg.api_key = v;
  if (v && wasEmpty) { cfg.use_ai = true; $("use_ai").checked = true; }   // wer einen Key einträgt, will die KI nutzen
  saveCfg();
  updateModeLabel();
}
function params(extra = {}) {
  return JSON.stringify({ ...cfg, title: $("title").value, theme: $("theme").value, ...extra });
}
function setStatus(t) { $("status").textContent = t; }

let toastTimer = null;
function toast(text, actionLabel, action) {
  const el = $("toast");
  el.innerHTML = "";
  const s = document.createElement("span");
  s.textContent = text;
  el.appendChild(s);
  if (actionLabel) {
    const b = document.createElement("button");
    b.className = "btn primary";
    b.textContent = actionLabel;
    b.onclick = () => { el.hidden = true; action(); };
    el.appendChild(b);
  }
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.hidden = true), actionLabel ? 9000 : 4000);
}

// ------------------------------------------------------------------ Einstellungen (Seitenleiste)
function fillSelect(id, values) {
  const s = $(id);
  s.innerHTML = "";
  for (const v of values) { const o = document.createElement("option"); o.value = o.textContent = v; s.appendChild(o); }
  s.value = cfg[id] ?? values[0];
  if (s.value !== cfg[id]) cfg[id] = s.value;
}
function fillSeg(id, values, onChange) {
  const box = $(id);
  box.innerHTML = "";
  for (const v of values) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = v;
    b.className = v === cfg[id] ? "on" : "";
    b.onclick = () => {
      cfg[id] = v; saveCfg();
      [...box.children].forEach((c) => c.classList.toggle("on", c === b));
      onChange && onChange(v);
    };
    box.appendChild(b);
  }
}
function updateModeLabel() {
  const ai = cfg.use_ai && cfg.api_key.trim();
  $("key-saved").textContent = cfg.api_key ? `✓ Key auf diesem Gerät gespeichert (…${cfg.api_key.slice(-4)})` : "Noch kein Key gespeichert.";
  $("key-saved").style.color = cfg.api_key ? "var(--mel)" : "";
  const el = $("mode-label");
  el.textContent = ai ? "Modus: KI (Gemini). Bei fehlender Verbindung automatisch Offline-Generator."
    : "Modus: Offline-Generator (Stufenlehre, Kadenzen, Voice Leading).";
  el.style.color = ai ? "var(--mel)" : "";
}

function buildSettings() {
  fillSelect("style", C.styles);
  fillSelect("key", C.keys);
  fillSeg("ts", C.time_signatures);
  fillSeg("transitions", C.transitions);
  fillSelect("language", C.languages);
  fillSelect("contour", C.contours);
  fillSelect("rhythm", C.rhythms);
  fillSelect("play_mode", C.play_modes);
  fillSeg("variant", C.variants, () => refreshView());
  fillSelect("pattern", C.patterns);
  fillSeg("leadsheet_format", C.leadsheet_formats);
  $("models").innerHTML = C.models.map((m) => `<option value="${m}">`).join("");
  $("model").value = cfg.model;
  $("api_key").value = cfg.api_key;
  $("use_ai").checked = !!cfg.use_ai;
  $("play_melody").checked = !!cfg.play_melody;
  $("bpm").value = cfg.bpm;
  $("bpm-label").textContent = `${cfg.bpm} BPM`;
  $("version-label").textContent = `Version ${C.version} (Web/Android/iPad)`;
  updateModeLabel();

  for (const id of ["key", "language", "contour", "rhythm"]) $(id).onchange = () => { cfg[id] = $(id).value; saveCfg(); };
  $("style").onchange = () => {
    cfg.style = $("style").value;
    cfg.bpm = C.style_bpm[cfg.style] || 96;
    $("bpm").value = cfg.bpm; $("bpm-label").textContent = `${cfg.bpm} BPM`;
    saveCfg();
  };
  $("bpm").oninput = () => { cfg.bpm = +$("bpm").value; $("bpm-label").textContent = `${cfg.bpm} BPM`; };
  $("bpm").onchange = saveCfg;
  $("play_mode").onchange = () => { cfg.play_mode = $("play_mode").value; saveCfg(); refreshView(); };
  $("pattern").onchange = () => { cfg.pattern = $("pattern").value; saveCfg(); reroll(); };
  $("btn-reroll").onclick = reroll;
  $("play_melody").onchange = () => { cfg.play_melody = $("play_melody").checked; saveCfg(); };
  $("use_ai").onchange = () => { cfg.use_ai = $("use_ai").checked; saveCfg(); updateModeLabel(); };
  for (const ev of ["input", "change", "blur", "keyup", "paste"]) $("api_key").addEventListener(ev, () => setTimeout(() => syncApiKey(), 0));
  $("btn-save-key").onclick = () => { syncApiKey(true); toast(cfg.api_key ? "API-Key gespeichert ✓" : "API-Key entfernt"); };
  // Sicherheitsnetz: beim Verlassen/Wegwechseln alles speichern
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") { syncApiKey(); saveCfg(); } });
  window.addEventListener("pagehide", () => { syncApiKey(); saveCfg(); });
  $("model").onchange = () => { cfg.model = $("model").value.trim() || DEFAULTS.model; saveCfg(); };
  $("btn-eye").onclick = () => { const k = $("api_key"); k.type = k.type === "password" ? "text" : "password"; };

  $("btn-open-side").onclick = () => $("app").classList.add("side-open");
  $("btn-close-side").onclick = $("side-backdrop").onclick = () => $("app").classList.remove("side-open");
}

// ------------------------------------------------------------------ Generierung
function setBusy(b, text) {
  busy = b;
  document.body.classList.toggle("busy", b);
  if (text) setStatus(text);
}
async function runJob(fn, text, ...args) {
  if (busy) return;
  stopPlayback();
  setBusy(true, text);
  try {
    const res = await call(fn, ...args);
    await refreshView();
    if (res && res.status) setStatus(res.status);
    if (view) showChord(0, 0, false);
  } catch (err) {
    setStatus("Fehler: " + err.message);
  } finally {
    setBusy(false);
  }
}
function generateSong(forceOffline = false) {
  const ai = cfg.use_ai && cfg.api_key && !forceOffline;
  $("app").classList.remove("side-open");
  return runJob("generate_song", `Generiere ${cfg.style}-Song (${ai ? "Gemini " + cfg.model : "Offline-Generator"}) …`,
    params({ force_offline: forceOffline }));
}
function generateLyrics() { if (view) runJob("generate_lyrics", "Schreibe neuen Text und neue Melodie …", params()); }
function regenerateMelody() { if (view) runJob("regenerate_melody", "Erzeuge neue Melodie …" + (cfg.use_ai && cfg.api_key ? " (Gemini)" : ""), params()); }
function stepMelody(d) { if (view && !busy) runJob("step_melody", "", d); }
async function reroll() {
  if (!view) return;
  if (cfg.play_mode === "Blockakkord") {
    cfg.play_mode = "Arpeggio"; $("play_mode").value = "Arpeggio"; saveCfg();
  }
  const res = await call("reroll_patterns", params());
  await refreshView();
  setStatus(res.status);
}

async function refreshView() {
  view = await call("view", params());
  if (!view) return;
  $("info").textContent = view.info;
  $("hist-label").textContent = view.hist;
  renderTimeline();
  renderForm();
  setKbRange(view.kb_range[0], view.kb_range[1]);
}

// ------------------------------------------------------------------ Timeline
const chordEls = new Map();
const melEls = new Map();
function renderTimeline() {
  const tl = $("timeline");
  tl.innerHTML = "";
  chordEls.clear(); melEls.clear();
  activeChord = null;
  view.sections.forEach((sec, si) => {
    const box = document.createElement("section");
    box.className = "section";
    const head = document.createElement("div");
    head.className = "sec-head";
    const occ = sec.occ ? `${sec.occ}× im Ablauf` : "nicht im Ablauf";
    head.innerHTML = `<span class="sec-name"></span><span class="${sec.occ ? "muted" : "not-in-form"} small">${sec.bars} Takte · ${occ}</span>`;
    head.firstChild.textContent = sec.name;
    if (sec.lines.length) {
      const l = document.createElement("span");
      l.className = "sec-lines";
      l.textContent = "„" + sec.lines.slice(0, 2).join(" / ") + (sec.lines.length > 2 ? " …" : "") + "“";
      head.appendChild(l);
    }
    const pl = document.createElement("span");
    pl.className = "sec-pattern" + (cfg.play_mode !== "Blockakkord" ? " on" : "");
    pl.textContent = "🎹 " + sec.pattern_label;
    head.appendChild(pl);
    const pb = document.createElement("button");
    pb.className = "btn";
    pb.textContent = "▶ Teil";
    pb.onclick = () => startPlayback([si]);
    head.appendChild(pb);
    box.appendChild(head);

    const bars = document.createElement("div");
    bars.className = "bars";
    for (let b = 0; b < sec.bars; b++) {
      const bar = document.createElement("div");
      bar.className = "bar";
      const top = document.createElement("div");
      top.className = "bar-top";
      top.innerHTML = `<span class="bar-no">${b + 1}</span>`;
      const inBar = sec.chords.map((c, ci) => [c, ci]).filter(([c]) => c.bar === b);
      if (!inBar.length) top.insertAdjacentHTML("beforeend", `<span class="repeat">%</span>`);
      for (const [c, ci] of inBar) {
        const btn = document.createElement("button");
        btn.className = `chord ${c.func}${c.passing ? " passing" : ""}`;
        btn.innerHTML = `<span></span><small></small>`;
        btn.firstChild.textContent = (c.passing ? "→ " : "") + c.symbol;
        btn.lastChild.textContent = c.degree;
        btn.onclick = () => { synth.ensure(); showChord(si, ci, true); };
        top.appendChild(btn);
        chordEls.set(`${si}:${ci}`, btn);
      }
      bar.appendChild(top);
      const mel = sec.melody.map((n, mi) => [n, mi]).filter(([n]) => n.bar === b);
      if (mel.length) {
        const row = document.createElement("div");
        row.className = "mel";
        for (const [n, mi] of mel) {
          const cell = document.createElement("span");
          cell.className = "mn";
          const nm = document.createElement(n.stressed ? "b" : "span");
          nm.textContent = n.name;
          const sy = document.createElement(n.stressed ? "b" : "span");
          sy.textContent = n.syl;
          cell.append(nm, document.createElement("br"), sy);
          cell.onclick = () => playMelNote(si, mi);
          row.appendChild(cell);
          melEls.set(`${si}:${mi}`, cell);
        }
        bar.appendChild(row);
      }
      bars.appendChild(bar);
    }
    box.appendChild(bars);
    tl.appendChild(box);
  });
}

let activeMel = null;
function highlightMel(key, on) {
  if (activeMel && melEls.get(activeMel)) melEls.get(activeMel).classList.remove("on");
  activeMel = null;
  if (key && on) {
    activeMel = key;
    const el = melEls.get(key);
    if (el) el.classList.add("on");
    const [si, mi] = key.split(":").map(Number);
    kb.mel = new Set([view.sections[si].melody[mi].midi]);
  } else {
    kb.mel = new Set();
  }
  drawKeyboard();
}

let chordReq = 0;
async function showChord(si, ci, doPlay) {
  if (!view || !view.sections[si] || !view.sections[si].chords[ci]) return;
  if (activeChord) chordEls.get(activeChord.join(":"))?.classList.remove("active");
  activeChord = [si, ci];
  const el = chordEls.get(`${si}:${ci}`);
  if (el) {
    el.classList.add("active");
    scrollIntoViewIfNeeded(el);
  }
  const req = ++chordReq;
  const info = await call("chord_info", si, ci, params());
  if (req !== chordReq) return;
  kb.lh = new Set(info.lh); kb.rh = new Set(info.rh);
  kb.mel = new Set(play && !doPlay ? [] : info.mel);
  ensureKbContains([...info.lh, ...info.rh, ...info.mel]);
  drawKeyboard();
  $("chord-label").textContent = info.label;
  if (doPlay) playClick(info);
}
function scrollIntoViewIfNeeded(el) {
  const r = el.getBoundingClientRect();
  const main = $("main").getBoundingClientRect();
  const bottom = $("kb-panel").getBoundingClientRect().top;
  if (r.top < main.top + 90 || r.bottom > bottom - 10) el.scrollIntoView({ block: "center", behavior: play ? "smooth" : "auto" });
}

function playClick(info) {
  stopPlayback(false);
  synth.stopAll(0.2);
  const gen = ++clickGen;
  const ctx = synth.ensure();
  const now = ctx.currentTime + 0.03;
  for (const [t, d, m, voice, vel] of info.events) synth.note(m, voice, vel, now + t, d, 0.16);
  for (const [t, m] of info.marks) {
    setTimeout(() => { if (gen === clickGen) { kb.mel = new Set([m]); drawKeyboard(); } }, t * 1000);
  }
}
async function playMelNote(si, mi) {
  synth.ensure();
  const n = await call("mel_note", si, mi);
  synth.note(n.midi, "lead", 90, synth.ctx.currentTime + 0.01, n.dur, 0.12);
  kb.mel = new Set([n.midi]);
  ensureKbContains([n.midi]);
  drawKeyboard();
}

// ------------------------------------------------------------------ Song-Builder
function renderForm() {
  const sel = $("form-preset");
  if (!sel.options.length) {
    for (const v of [FORM_SUGGEST, ...C.form_presets]) { const o = document.createElement("option"); o.value = o.textContent = v; sel.appendChild(o); }
    sel.onchange = async () => {
      const res = await call("apply_form_preset", sel.value);
      formSel = null;
      stopPlayback();
      await refreshView();
      setStatus(res.status);
    };
    const add = $("form-add");
    for (const name of C.section_names) {
      const b = document.createElement("button");
      b.textContent = "+ " + C.section_short[name];
      b.style.background = PART_COLORS[name];
      b.onclick = () => formEdit("add", name);
      add.appendChild(b);
    }
    $("btn-form-left").onclick = () => formEdit("move", -1);
    $("btn-form-right").onclick = () => formEdit("move", 1);
    $("btn-form-dup").onclick = () => formEdit("dup");
    $("btn-form-del").onclick = () => formEdit("del");
  }
  const strip = $("form-strip");
  strip.innerHTML = "";
  view.form.forEach((name, k) => {
    const chip = document.createElement("button");
    chip.className = "chip" + (k === formSel ? " sel" : "");
    chip.style.background = PART_COLORS[name] || "var(--card)";
    chip.textContent = `${k + 1}  ${view.form_labels[k]}`;
    chip.onclick = () => {
      formSel = formSel === k ? null : k;
      renderForm();
      if (formSel !== null) {
        const si = view.sections.findIndex((s) => s.name === name);
        if (si >= 0) showChord(si, 0, false);
      }
    };
    strip.appendChild(chip);
  });
  $("form-info").textContent = view.form_info;
}
function highlightForm(pos) {
  [...$("form-strip").children].forEach((c, k) => c.classList.toggle("playing", k === pos));
  const chip = $("form-strip").children[pos];
  if (chip) chip.scrollIntoView({ block: "nearest", inline: "center", behavior: "smooth" });
}
async function formEdit(op, arg) {
  if (!view) return;
  const form = [...view.form];
  let msg = "";
  if (op === "add") {
    const pos = formSel !== null ? formSel + 1 : form.length;
    form.splice(pos, 0, arg);
    formSel = pos;
    msg = `${arg} an Position ${pos + 1} eingefügt – gleiche Akkorde wie die anderen ${arg}-Teile.`;
  } else {
    if (formSel === null) { setStatus("Zuerst einen Teil im Ablauf antippen."); return; }
    if (op === "move") {
      const j = formSel + arg;
      if (j < 0 || j >= form.length) return;
      [form[formSel], form[j]] = [form[j], form[formSel]];
      formSel = j;
      msg = `${form[j]} verschoben auf Position ${j + 1}.`;
    } else if (op === "dup") {
      form.splice(formSel + 1, 0, form[formSel]);
      formSel += 1;
      msg = `${form[formSel]} verdoppelt.`;
    } else if (op === "del") {
      if (form.length <= 1) return;
      const [name] = form.splice(formSel, 1);
      formSel = Math.min(formSel, form.length - 1);
      msg = `${name} aus dem Ablauf entfernt.`;
    }
  }
  stopPlayback();
  await call("set_form", JSON.stringify(form));
  $("form-preset").value = FORM_SUGGEST;
  await refreshView();
  setStatus(msg);
}

// ------------------------------------------------------------------ Wiedergabe
async function startPlayback(sections = null) {
  if (!view) return;
  const ctx = synth.ensure();   // im Tipp-Ereignis entsperren (iOS)
  if (play && sections === null) { stopPlayback(); return; }
  stopPlayback();
  clickGen++;
  const gen = clickGen;
  setStatus("Wiedergabe wird vorbereitet …");
  const ev = await call("playback", params({ sections }));
  if (gen !== clickGen) return;
  const uniq = new Map();
  for (const n of ev.notes) uniq.set(n[3] + n[2], [n[2], n[3]]);
  synth.prewarm([...uniq.values()]);
  const t0 = ctx.currentTime + 0.15;
  play = { ev, t0, ni: 0, ui: 0, gen, timer: null };
  $("btn-play").textContent = "❚❚ Läuft …";
  setStatus(sections === null ? "Wiedergabe des gesamten Songs entlang des Song-Ablaufs."
    : `Wiedergabe: ${view.sections[sections[0]].name}`);
  const tick = () => {
    if (!play || play.gen !== gen) return;
    const now = ctx.currentTime - t0;
    const notes = play.ev.notes;
    while (play.ni < notes.length && notes[play.ni][0] < now + 0.6) {
      const [st, du, m, voice, vel] = notes[play.ni++];
      if (st + du > now) synth.note(m, voice, vel, t0 + st, du);
    }
    const ui = play.ev.ui;
    while (play.ui < ui.length && ui[play.ui][0] <= now) {
      const [, kind, data] = ui[play.ui++];
      if (kind === "ui_chord") showChord(data[0], data[1], false);
      else if (kind === "ui_mel") highlightMel(`${data[0]}:${data[1]}`, true);
      else if (kind === "ui_mel_off") highlightMel(`${data[0]}:${data[1]}`, false);
      else if (kind === "ui_form") highlightForm(data);
    }
    if (now > play.ev.end) { stopPlayback(); setStatus("Wiedergabe beendet."); }
  };
  play.timer = setInterval(tick, 30);
  tick();
}
function stopPlayback(fade = true) {
  if (play) {
    clearInterval(play.timer);
    play = null;
    if (fade) synth.stopAll(0.1);
    highlightMel(null, false);
    highlightForm(-1);
  }
  $("btn-play").textContent = "▶ Song abspielen";
}

// ------------------------------------------------------------------ Klaviatur
const canvas = $("keyboard");
const isWhite = (n) => [0, 2, 4, 5, 7, 9, 11].includes(n % 12);
function setKbRange(lo, hi) {
  kb.lo = Math.max(21, Math.floor(Math.min(lo, 36) / 12) * 12);
  kb.hi = Math.min(108, Math.floor(Math.max(hi, 83) / 12) * 12 + 11);
  drawKeyboard(true);
}
function ensureKbContains(notes) {
  if (!notes.length) return;
  const lo = Math.min(...notes), hi = Math.max(...notes);
  if (lo < kb.lo || hi > kb.hi) setKbRange(Math.min(lo, kb.lo), Math.max(hi, kb.hi));
}
function drawKeyboard(scrollToNotes = false) {
  const wrap = $("kb-scroll");
  const whites = [];
  for (let n = kb.lo; n <= kb.hi; n++) if (isWhite(n)) whites.push(n);
  const cssW = Math.max(wrap.clientWidth, whites.length * 16);
  const cssH = canvas.clientHeight || 120;
  const dpr = window.devicePixelRatio || 1;
  canvas.style.width = cssW + "px";
  if (canvas.width !== Math.round(cssW * dpr) || canvas.height !== Math.round(cssH * dpr)) {
    canvas.width = Math.round(cssW * dpr);
    canvas.height = Math.round(cssH * dpr);
  }
  const g = canvas.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, cssW, cssH);
  const pad = 4, ww = (cssW - 2 * pad) / whites.length, wh = cssH - 4, bw = ww * 0.62, bh = wh * 0.62;
  const names = (view && view.names) || {};
  const colorOf = (n, def) => kb.mel.has(n) ? "#10b981" : kb.rh.has(n) ? "#f5a524" : kb.lh.has(n) ? "#3b82f6" : def;
  kb.keys = [];
  const xpos = {};
  g.font = `${Math.min(11, ww * 0.42)}px system-ui, sans-serif`;
  g.textAlign = "center";
  whites.forEach((n, i) => {
    const x = pad + i * ww;
    xpos[n] = x;
    const fill = colorOf(n, "#f4f4f2");
    g.fillStyle = fill;
    g.fillRect(x, 0, ww - 1, wh);
    g.strokeStyle = "#444";
    g.strokeRect(x + 0.5, 0.5, ww - 1, wh - 1);
    if (n % 12 === 0 && fill === "#f4f4f2") { g.fillStyle = "#666"; g.fillText(`C${n / 12 - 1}`, x + ww / 2, wh - 6); }
    if (fill !== "#f4f4f2") { g.fillStyle = "#111"; g.font = `bold ${Math.min(11, ww * 0.42)}px system-ui`; g.fillText(names[n] || "", x + ww / 2, wh - 22); g.font = `${Math.min(11, ww * 0.42)}px system-ui`; }
    kb.keys.push([x, 0, x + ww - 1, wh, n, false]);
  });
  for (let n = kb.lo; n <= kb.hi; n++) {
    if (isWhite(n) || xpos[n - 1] === undefined) continue;
    const x = xpos[n - 1] + ww - bw / 2;
    const fill = colorOf(n, "#1b1b1f");
    g.fillStyle = fill;
    g.fillRect(x, 0, bw, bh);
    if (fill !== "#1b1b1f") { g.fillStyle = "#111"; g.font = `bold ${Math.min(10, bw * 0.45)}px system-ui`; g.fillText(names[n] || "", x + bw / 2, bh - 8); }
    kb.keys.push([x, 0, x + bw, bh, n, true]);
  }
  if (scrollToNotes || kb.lh.size || kb.rh.size) {
    const all = [...kb.lh, ...kb.rh, ...kb.mel];
    if (all.length && wrap.scrollWidth > wrap.clientWidth) {
      const xs = all.map((n) => xpos[n] ?? xpos[n - 1]).filter((x) => x !== undefined);
      const mid = (Math.min(...xs) + Math.max(...xs)) / 2;
      const target = mid - wrap.clientWidth / 2;
      if (Math.min(...xs) < wrap.scrollLeft || Math.max(...xs) > wrap.scrollLeft + wrap.clientWidth - ww) wrap.scrollLeft = target;
    }
  }
}
canvas.addEventListener("pointerdown", (e) => {
  const r = canvas.getBoundingClientRect();
  const x = e.clientX - r.left, y = e.clientY - r.top;
  const hit = [...kb.keys].sort((a, b) => b[5] - a[5]).find(([x0, y0, x1, y1]) => x >= x0 && x <= x1 && y >= y0 && y <= y1);
  if (!hit) return;
  const ctx = synth.ensure();
  synth.note(hit[4], "ep", 85, ctx.currentTime + 0.005, 0.9, 0.25);
  setStatus(`Taste ${(view && view.names[hit[4]]) || hit[4]} (MIDI ${hit[4]})`);
});
window.addEventListener("resize", () => drawKeyboard());

// ------------------------------------------------------------------ Dateien speichern
function b64ToBytes(b64) {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}
function blobToB64(blob) {
  return new Promise((res, rej) => {
    const r = new FileReader();
    r.onload = () => res(String(r.result).split(",")[1]);
    r.onerror = rej;
    r.readAsDataURL(blob);
  });
}
const MIME = { mid: "audio/midi", mp3: "audio/mpeg", txt: "text/plain;charset=utf-8", html: "text/html;charset=utf-8" };

/** Speichert Dateien: Android-App → Ordner „Dokumente/PianoSongwriterStudio“ (+ Teilen), Browser → Download. */
async function saveFiles(files) {
  // files: [{name, blob}]
  if (native && Plugins.Filesystem) {
    const uris = [];
    let where = "Dokumente/PianoSongwriterStudio";
    for (const f of files) {
      const data = await blobToB64(f.blob);
      let r;
      try {
        r = await Plugins.Filesystem.writeFile({ path: "PianoSongwriterStudio/" + f.name, data, directory: "DOCUMENTS", recursive: true });
      } catch (_) {
        r = await Plugins.Filesystem.writeFile({ path: f.name, data, directory: "CACHE", recursive: true });
        where = "";
      }
      uris.push(r.uri);
    }
    const names = files.map((f) => f.name).join(", ");
    const share = () => Plugins.Share && Plugins.Share.share({ title: names, files: uris }).catch(() => {});
    if (!where) { share(); return `Bereit zum Teilen: ${names}`; }
    toast(`Gespeichert in ${where}`, "Teilen", share);
    return `Gespeichert in ${where}: ${names}`;
  }
  const fileObjs = files.map((f) => new File([f.blob], f.name, { type: f.blob.type }));
  const canShare = navigator.canShare && navigator.canShare({ files: fileObjs }) && matchMedia("(pointer: coarse)").matches;
  const download = () => {
    for (const f of files) {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(f.blob);
      a.download = f.name;
      document.body.appendChild(a);
      a.click();
      setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 4000);
    }
  };
  if (canShare) {
    toast(files.length > 1 ? `${files.length} Dateien bereit` : `${files[0].name} bereit`, "Teilen / Sichern",
      () => navigator.share({ files: fileObjs }).catch(() => {}));
    download();
    return `Heruntergeladen: ${files.map((f) => f.name).join(", ")}`;
  }
  download();
  return `Heruntergeladen: ${files.map((f) => f.name).join(", ")}`;
}

async function saveMidi() {
  if (!view) return;
  try {
    const res = await call("export_midi", params());
    const msg = await saveFiles(res.files.map((f) => ({ name: f.name, blob: new Blob([b64ToBytes(f.b64)], { type: MIME.mid }) })));
    setStatus((cfg.play_mode === "Pianist" ? "MIDI (Pianist, 2 Varianten) – " : "MIDI – ") + msg);
  } catch (err) { setStatus("MIDI-Export fehlgeschlagen: " + err.message); }
}

let renderWorker = null;
function renderMp3(job, onProgress) {
  renderWorker = renderWorker || new Worker(new URL("./render.worker.js", import.meta.url));
  return new Promise((resolve, reject) => {
    const id = Math.random();
    const h = (e) => {
      if (e.data.id !== id) return;
      if (e.data.progress !== undefined) { onProgress(e.data.progress); return; }
      renderWorker.removeEventListener("message", h);
      e.data.ok ? resolve(e.data.blob) : reject(new Error(e.data.error));
    };
    renderWorker.addEventListener("message", h);
    renderWorker.postMessage({ id, notes: job.notes, end: job.end });
  });
}
async function saveMp3() {
  if (!view || busy) return;
  setBusy(true, "Rendere MP3 mit Klavierklang … (je nach Songlänge und Gerät 10–90 Sekunden)");
  try {
    const { jobs } = await call("mp3_jobs", params());
    const files = [];
    for (let i = 0; i < jobs.length; i++) {
      const job = jobs[i];
      files.push({ name: job.base + ".mid", blob: new Blob([b64ToBytes(job.midi_b64)], { type: MIME.mid }) });
      const blob = await renderMp3(job, (x) => setStatus(`Rendere MP3 ${i + 1}/${jobs.length} … ${Math.floor(x * 100)} %`));
      files.push({ name: job.base + ".mp3", blob });
    }
    setStatus("Audio – " + (await saveFiles(files)));
  } catch (err) {
    setStatus("MP3-Export fehlgeschlagen: " + err.message);
  } finally { setBusy(false); }
}
async function saveTxt() {
  if (!view) return;
  const res = await call("lyrics_txt", params());
  setStatus("Textvorlage – " + (await saveFiles([{ name: res.name, blob: new Blob([res.text], { type: MIME.txt }) }])));
}

// ------------------------------------------------------------------ Übergabe an Suno
// Suno hat keine Schnittstelle zum Vorbefüllen: Die App öffnet suno.com/create mit den Daten im Anker (#pss=…)
// und legt sie zusätzlich in die Zwischenablage. Das Lesezeichen „Suno füllen“ fügt sie dort in die Felder ein.
let sunoInfo = null;

/** Kopiert synchron (innerhalb des Tipp-Ereignisses, auch iOS/Android-WebView), sonst über die Clipboard-API. */
function copyText(text) {
  let ok = false;
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.cssText = "position:fixed;top:0;left:0;opacity:0;";
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  ta.setSelectionRange(0, text.length);
  try { ok = document.execCommand("copy"); } catch { ok = false; }
  ta.remove();
  if (!ok && navigator.clipboard) { navigator.clipboard.writeText(text).catch(() => {}); ok = true; }
  return ok;
}
function b64url(str) {
  const bytes = new TextEncoder().encode(str);
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
function sunoPayload() {
  const m = sunoInfo.max;
  let l = $("suno-lyrics").value.trim();
  return { s: $("suno-style").value.trim().slice(0, m.s), l: (l ? l + "\n" : "").slice(0, m.l),
           t: $("suno-title").value.trim().slice(0, m.t) };
}
async function openSuno() {
  if (!view) return;
  stopPlayback();
  sunoInfo = await call("suno", params());
  $("suno-title").value = sunoInfo.payload.t;
  $("suno-style").value = sunoInfo.payload.s;
  $("suno-lyrics").value = sunoInfo.payload.l;
  $("suno-bm-link").href = sunoInfo.bookmarklet;
  $("suno-msg").textContent = "";
  $("suno").hidden = false;
  $("app").classList.remove("side-open");
}
function sunoGo() {
  const enc = b64url(JSON.stringify(sunoPayload()));
  copyText(sunoInfo.clip_prefix + enc);
  const a = document.createElement("a");
  a.href = sunoInfo.create_url + "#pss=" + enc;
  a.target = "_blank";
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  a.remove();
  $("suno-msg").textContent = "Suno ist geöffnet: dort das Lesezeichen „Suno füllen“ aufrufen – Songtext, Style und Titel " +
    "werden eingefügt. Die Daten liegen auch in der Zwischenablage: Öffnet sich Suno in einem Fenster ohne Lesezeichen, " +
    "Suno im normalen Browser öffnen und das Lesezeichen dort aufrufen.";
  setStatus("Song an Suno übergeben.");
}

let sheet = null;
async function openLeadsheet() {
  if (!view) return;
  stopPlayback();
  setStatus("Leadsheet wird erstellt …");
  sheet = await call("leadsheet", params({ orientation: cfg.leadsheet_format }));
  $("sheet-frame").srcdoc = sheet.html;
  $("sheet").hidden = false;
  $("app").classList.remove("side-open");
  setStatus(`Leadsheet „${view.title}“ (${cfg.leadsheet_format}). Drucken oder als PDF sichern über „Drucken / PDF“.`);
}
function sheetHtml() {
  try {
    const d = $("sheet-frame").contentDocument;
    return "<!DOCTYPE html>\n" + d.documentElement.outerHTML;
  } catch { return sheet.html; }
}
async function printSheet() {
  if (native && Plugins.Printer) {
    try { await Plugins.Printer.printHtml({ name: sheet.name.replace(/\.html$/, ""), html: sheetHtml() }); return; }
    catch (err) { setStatus("Drucken nicht möglich: " + err.message); }
  }
  try { $("sheet-frame").contentWindow.focus(); $("sheet-frame").contentWindow.print(); }
  catch (err) { setStatus("Drucken nicht möglich: " + err.message); }
}

// ------------------------------------------------------------------ Start
function wire() {
  $("btn-generate").onclick = () => { synth.ensure(); generateSong(); };
  $("btn-lyrics").onclick = generateLyrics;
  $("btn-melody").onclick = regenerateMelody;
  $("btn-hist-prev").onclick = () => stepMelody(-1);
  $("btn-hist-next").onclick = () => stepMelody(1);
  $("btn-play").onclick = () => startPlayback(null);
  $("btn-stop").onclick = $("btn-stop2").onclick = () => { clickGen++; stopPlayback(); synth.stopAll(0.1); };
  $("btn-play2").onclick = () => startPlayback(null);
  $("btn-midi").onclick = saveMidi;
  $("btn-mp3").onclick = saveMp3;
  $("btn-txt").onclick = saveTxt;
  $("btn-leadsheet").onclick = openLeadsheet;
  $("btn-suno").onclick = openSuno;
  $("btn-suno-close").onclick = () => { $("suno").hidden = true; };
  $("btn-suno-open").onclick = sunoGo;
  $("btn-suno-copy-style").onclick = () => {
    copyText($("suno-style").value.trim());
    $("suno-msg").textContent = "Style kopiert – in Suno ins Feld „Style of Music“ einfügen.";
  };
  $("btn-suno-copy-lyrics").onclick = () => {
    copyText($("suno-lyrics").value.trim() + "\n");
    $("suno-msg").textContent = "Songtext kopiert – in Suno ins Feld „Lyrics“ einfügen.";
  };
  $("btn-suno-bm").onclick = () => {
    copyText(sunoInfo.bookmarklet);
    $("suno-msg").textContent = "Lesezeichen-Code kopiert. Jetzt ein Lesezeichen „Suno füllen“ anlegen und den Code als Adresse einfügen.";
  };
  $("suno-bm-link").onclick = (e) => { e.preventDefault(); $("suno-msg").textContent = "Diesen Knopf in die Lesezeichenleiste ziehen (nicht antippen)."; };
  $("btn-sheet-close").onclick = () => { $("sheet").hidden = true; $("sheet-frame").srcdoc = ""; };
  $("btn-sheet-print").onclick = printSheet;
  $("btn-sheet-save").onclick = async () =>
    setStatus("Leadsheet – " + (await saveFiles([{ name: sheet.name, blob: new Blob([sheetHtml()], { type: MIME.html }) }])));
}

(async function main() {
  try {
    await restoreNativeCfg();
    if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {});
    C = await call("init");
    buildSettings();
    wire();
    $("splash-text").textContent = "Erster Song wird erstellt …";
    await call("generate_song", params({ force_offline: true }));
    await refreshView();
    showChord(0, 0, false);
    setStatus("Bereit. Tippe auf einen Akkord, um ihn zu hören.");
    $("splash").remove();
  } catch (err) {
    $("splash-text").textContent = "Start fehlgeschlagen: " + err.message;
  }
  if ("serviceWorker" in navigator && !native && (location.protocol === "https:" || location.hostname === "localhost")) {
    navigator.serviceWorker.register("sw.js").catch(() => {});
  }
})();
