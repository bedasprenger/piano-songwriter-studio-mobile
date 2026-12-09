// MP3-Export: Konzertflügel-Synthese wie PianoRenderer der Desktop-App, danach MP3 (LAME, lamejs).
importScripts("vendor/lamejs.iife.js");

const SR = 44100;

function interp(x, xs, ys) {
  if (x <= xs[0]) return ys[0];
  for (let i = 1; i < xs.length; i++) {
    if (x <= xs[i]) {
      const f = (x - xs[i - 1]) / (xs[i] - xs[i - 1]);
      return ys[i - 1] + f * (ys[i] - ys[i - 1]);
    }
  }
  return ys[ys.length - 1];
}

function mulberry32(a) {
  return function () {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function gauss(rnd) {
  const u = Math.max(1e-12, rnd()), v = rnd();
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
}

const layerCache = new Map();

/** Drei Klangschichten (Grund-, Mittel-, Obertöne); Sinus per Rotation (schnell). */
function noteLayers(m) {
  if (layerCache.has(m)) return layerCache.get(m);
  const f0 = 440 * Math.pow(2, (m - 69) / 12);
  const t2 = interp(m, [21, 48, 72, 108], [9.0, 5.5, 2.6, 0.7]);
  const length = Math.min(t2 * 1.6, 7.0);
  const n = Math.floor(SR * length);
  const B = 0.00004 * Math.pow(2, (m - 60) / 15);
  const detune = Math.pow(2, interp(m, [21, 108], [0.6, 1.4]) / 1200);
  const layers = [new Float32Array(n), new Float32Array(n), new Float32Array(n)];
  const kmax = Math.floor(Math.min(28, Math.max(4, 7000 / f0)));
  const rnd = mulberry32(m * 7919 + 13);
  for (let k = 1; k <= kmax; k++) {
    const fk = k * f0 * Math.sqrt(1 + B * k * k);
    if (fk > 9500) break;
    let amp = 1 / Math.pow(k, 1.05);
    if (k === 1 && m < 40) amp *= 0.6;
    const tau1 = (0.35 * t2) / (1 + 0.25 * (k - 1));
    const tau2 = t2 / (1 + 0.12 * (k - 1) * Math.min(4, f0 / 220));
    const d1 = Math.exp(-1 / (SR * tau1)), d2 = Math.exp(-1 / (SR * tau2));
    const ph = rnd() * 2 * Math.PI;
    // Oszillator 1 und 2 (zweite Saite leicht verstimmt) als komplexe Rotation
    const w1 = (2 * Math.PI * fk) / SR, w2 = (2 * Math.PI * fk * detune) / SR;
    const c1 = Math.cos(w1), s1 = Math.sin(w1), c2 = Math.cos(w2), s2 = Math.sin(w2);
    let x1 = Math.cos(ph), y1 = Math.sin(ph), x2 = Math.cos(ph * 1.3), y2 = Math.sin(ph * 1.3);
    let e1 = 0.65 * amp, e2 = 0.35 * amp;
    const L = layers[k <= 2 ? 0 : k <= 6 ? 1 : 2];
    for (let i = 0; i < n; i++) {
      L[i] += (e1 + e2) * (y1 + 0.8 * y2);
      const nx1 = x1 * c1 - y1 * s1; y1 = x1 * s1 + y1 * c1; x1 = nx1;
      const nx2 = x2 * c2 - y2 * s2; y2 = x2 * s2 + y2 * c2; x2 = nx2;
      e1 *= d1; e2 *= d2;
      if ((i & 4095) === 0) { // Rundungsfehler der Rotation ausgleichen
        const r1 = 1 / Math.hypot(x1, y1), r2 = 1 / Math.hypot(x2, y2);
        x1 *= r1; y1 *= r1; x2 *= r2; y2 *= r2;
      }
    }
  }
  // Hammer: kurzes, gefiltertes Rauschen
  const nh = Math.floor(0.012 * SR);
  const noise = new Float32Array(nh);
  for (let i = 0; i < nh; i++) noise[i] = gauss(rnd);
  for (let i = 0; i < nh; i++) {
    let s = 0;
    for (let j = -2; j <= 1; j++) { const q = i + j; if (q >= 0 && q < nh) s += noise[q]; }
    layers[2][i] += (s / 4) * Math.exp(-i / (0.003 * SR)) * 0.25;
  }
  const na = 0.002 * SR;
  let peak = 1e-6;
  for (let i = 0; i < n; i++) {
    const a = Math.min(1, i / na);
    layers[0][i] *= a; layers[1][i] *= a; layers[2][i] *= a;
    const s = Math.abs(layers[0][i] + layers[1][i] + layers[2][i]);
    if (s > peak) peak = s;
  }
  const norm = 1 / peak;
  for (const l of layers) for (let i = 0; i < n; i++) l[i] *= norm;
  layerCache.set(m, layers);
  return layers;
}

function addNote(mixL, mixR, total, st, du, m, vel) {
  const [low, mid, high] = noteLayers(m);
  const v = Math.max(1, Math.min(127, vel)) / 127;
  const gain = Math.pow(v, 1.6) * 0.9 + 0.02;
  const gm = 0.45 + 0.6 * v, gh = 0.15 + 0.95 * v * v;
  const nOn = Math.floor(Math.max(0.03, du) * SR);
  const rel = m >= 89 ? 0.6 : interp(m, [21, 60, 88], [0.18, 0.12, 0.08]);
  const nRel = Math.floor(rel * 4 * SR);
  const len = Math.min(low.length, nOn + nRel);
  const s0 = Math.floor(st * SR);
  const pan = Math.max(-0.45, Math.min(0.45, ((m - 64) / 64) * 0.5));
  const gl = (0.5 - pan * 0.5) * 1.4 * gain, gr = (0.5 + pan * 0.5) * 1.4 * gain;
  const dRel = Math.exp(-1 / (rel * SR));
  let r = 1;
  for (let i = 0; i < len && s0 + i < total; i++) {
    let x = low[i] + mid[i] * gm + high[i] * gh;
    if (i >= nOn) { x *= r; r *= dRel; }
    mixL[s0 + i] += x * gl;
    mixR[s0 + i] += x * gr;
  }
}

// ---------------------------------------------------------------- FFT-Faltung (Raumhall)
function fft(re, im, inverse) {
  const n = re.length;
  for (let i = 1, j = 0; i < n; i++) {
    let bit = n >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
    if (i < j) { let t = re[i]; re[i] = re[j]; re[j] = t; t = im[i]; im[i] = im[j]; im[j] = t; }
  }
  for (let len = 2; len <= n; len <<= 1) {
    const ang = ((inverse ? 2 : -2) * Math.PI) / len;
    const wr = Math.cos(ang), wi = Math.sin(ang);
    const half = len >> 1;
    for (let i = 0; i < n; i += len) {
      let cr = 1, ci = 0;
      for (let j = 0; j < half; j++) {
        const a = i + j, b = a + half;
        const xr = re[b] * cr - im[b] * ci, xi = re[b] * ci + im[b] * cr;
        re[b] = re[a] - xr; im[b] = im[a] - xi;
        re[a] += xr; im[a] += xi;
        const ncr = cr * wr - ci * wi; ci = cr * wi + ci * wr; cr = ncr;
      }
    }
  }
  if (inverse) for (let i = 0; i < n; i++) { re[i] /= n; im[i] /= n; }
}

function reverb(mixL, mixR, progress) {
  const irLen = Math.floor(1.4 * SR);
  const rnd = mulberry32(7);
  const block = 1 << 16;
  let nfft = 1;
  while (nfft < block + irLen) nfft <<= 1;
  const outs = [];
  const chans = [mixL, mixR];
  for (let c = 0; c < 2; c++) {
    const raw = new Float64Array(irLen);
    for (let i = 0; i < irLen; i++) raw[i] = i < 0.012 * SR ? 0 : gauss(rnd) * Math.exp(-i / SR / 0.32);
    const ir = new Float64Array(irLen);
    let e = 0;
    for (let i = 0; i < irLen; i++) {
      let s = 0;
      for (let j = -3; j <= 2; j++) { const q = i + j; if (q >= 0 && q < irLen) s += raw[q]; }
      ir[i] = s / 6; e += ir[i] * ir[i];
    }
    const hr = new Float64Array(nfft), hi = new Float64Array(nfft);
    const sc = 1 / Math.sqrt(e);
    for (let i = 0; i < irLen; i++) hr[i] = ir[i] * sc;
    fft(hr, hi, false);
    const x = chans[c];
    const out = new Float32Array(x.length);
    const blocks = Math.ceil(x.length / block);
    for (let b = 0; b < blocks; b++) {
      const s0 = b * block;
      const re = new Float64Array(nfft), im = new Float64Array(nfft);
      for (let i = 0; i < block && s0 + i < x.length; i++) re[i] = x[s0 + i];
      fft(re, im, false);
      for (let i = 0; i < nfft; i++) {
        const r = re[i] * hr[i] - im[i] * hi[i];
        im[i] = re[i] * hi[i] + im[i] * hr[i];
        re[i] = r;
      }
      fft(re, im, true);
      for (let i = 0; i < nfft && s0 + i < out.length; i++) out[s0 + i] += re[i];
      progress(0.7 + 0.2 * (c * blocks + b + 1) / (2 * blocks));
    }
    outs.push(out);
  }
  return outs;
}

function render(notes, end, progress) {
  const total = Math.floor((end + 3) * SR);
  const L = new Float32Array(total), R = new Float32Array(total);
  const uniq = [...new Set(notes.map((n) => n[2]))].sort((a, b) => a - b);
  uniq.forEach((m, i) => { noteLayers(m); progress(0.5 * (i + 1) / uniq.length); });
  notes.forEach(([st, du, m, v], i) => {
    addNote(L, R, total, st, du, m, v);
    if (i % 100 === 0) progress(0.5 + 0.2 * i / notes.length);
  });
  const [wl, wr] = reverb(L, R, progress);
  let peak = 1e-9;
  for (let i = 0; i < total; i++) {
    L[i] = L[i] * 0.82 + wl[i] * 0.22;
    R[i] = R[i] * 0.82 + wr[i] * 0.22;
    peak = Math.max(peak, Math.abs(L[i]), Math.abs(R[i]));
  }
  const th = Math.tanh(1.1);
  let last = 0;
  for (let i = 0; i < total; i++) {
    L[i] = Math.tanh((L[i] / peak) * 0.95 * 1.1) / th;
    R[i] = Math.tanh((R[i] / peak) * 0.95 * 1.1) / th;
    if (Math.abs(L[i]) > 1e-4 || Math.abs(R[i]) > 1e-4) last = i;
  }
  const len = Math.min(total, last + Math.floor(0.5 * SR));
  return [L.subarray(0, len), R.subarray(0, len)];
}

function encodeMp3(L, R, progress) {
  const enc = new lamejs.Mp3Encoder(2, SR, 192);
  const chunks = [];
  const blk = 1152 * 20;
  const l16 = new Int16Array(blk), r16 = new Int16Array(blk);
  for (let i = 0; i < L.length; i += blk) {
    const n = Math.min(blk, L.length - i);
    for (let j = 0; j < n; j++) {
      l16[j] = Math.max(-1, Math.min(1, L[i + j])) * 32767;
      r16[j] = Math.max(-1, Math.min(1, R[i + j])) * 32767;
    }
    const out = enc.encodeBuffer(l16.subarray(0, n), r16.subarray(0, n));
    if (out.length) chunks.push(new Uint8Array(out));
    if ((i / blk) % 20 === 0) progress(0.9 + 0.1 * i / L.length);
  }
  const fin = enc.flush();
  if (fin.length) chunks.push(new Uint8Array(fin));
  return new Blob(chunks, { type: "audio/mpeg" });
}

onmessage = (e) => {
  const { id, notes, end } = e.data;
  try {
    let lastP = -1;
    const progress = (x) => {
      const p = Math.floor(x * 100);
      if (p !== lastP) { lastP = p; postMessage({ id, progress: x }); }
    };
    const [L, R] = render(notes, end, progress);
    const blob = encodeMp3(L, R, progress);
    postMessage({ id, ok: true, blob, seconds: L.length / SR });
  } catch (err) {
    postMessage({ id, ok: false, error: String(err && err.message || err) });
  }
};
