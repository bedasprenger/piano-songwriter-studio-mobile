// Live-Klang wie in der Desktop-App (AudioEngine.render): weiches E-Piano (FM) und Melodie-Stimme.
export class Synth {
  constructor() {
    this.ctx = null;
    this.cache = new Map();
    this.voices = new Set();
  }

  ensure() {
    if (!this.ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      this.ctx = new AC({ latencyHint: "interactive" });
      this.master = this.ctx.createGain();
      this.master.gain.value = 0.9;
      const comp = this.ctx.createDynamicsCompressor();
      comp.threshold.value = -10;
      comp.ratio.value = 4;
      this.master.connect(comp).connect(this.ctx.destination);
    }
    if (this.ctx.state !== "running") this.ctx.resume();
    return this.ctx;
  }

  buffer(midi, voice) {
    const key = voice + midi;
    let b = this.cache.get(key);
    if (b) return b;
    const ctx = this.ensure();
    const sr = ctx.sampleRate;
    const f = 440 * Math.pow(2, (midi - 69) / 12);
    const dur = voice === "lead" ? 3.0 : 3.2;
    const n = Math.floor(sr * dur);
    const w = new Float32Array(n);
    const TWO_PI = 2 * Math.PI;
    if (voice === "lead") {
      let phase = 0;
      for (let i = 0; i < n; i++) {
        const t = i / sr;
        const vib = 1 + 0.004 * Math.sin(TWO_PI * 5.2 * t) * Math.min(1, Math.max(0, (t - 0.25) * 3));
        phase += (TWO_PI * f * vib) / sr;
        const wave = Math.sin(phase) + 0.22 * Math.sin(2 * phase) + 0.12 * Math.sin(3 * phase) + 0.05 * Math.sin(5 * phase);
        const env = Math.min(1, t / 0.035) * (0.75 + 0.25 * Math.exp(-t * 3)) * Math.exp(-t * 0.35);
        w[i] = wave * env * 0.2;
      }
    } else {
      const decay = 0.9 + f / 900;
      const tineOn = f * 7 < sr / 2.2;
      for (let i = 0; i < n; i++) {
        const t = i / sr;
        const index = 1.5 * Math.exp(-t * 7) + 0.22;
        const carrier = Math.sin(TWO_PI * f * t + index * Math.sin(TWO_PI * f * t));
        const tine = tineOn ? 0.18 * Math.sin(TWO_PI * f * 7 * t) * Math.exp(-t * 40) : 0;
        const tri = 0.12 * (2 / Math.PI) * Math.asin(Math.sin(TWO_PI * f * t));
        const env = Math.min(1, t / 0.006) * Math.exp(-t * decay);
        w[i] = (carrier + tine + tri) * env * 0.16;
      }
    }
    // sanfter Tiefpass (3-Tap) und Ausblenden
    let prev = 0;
    for (let i = 0; i < n - 1; i++) {
      const cur = w[i];
      w[i] = 0.25 * prev + 0.5 * cur + 0.25 * w[i + 1];
      prev = cur;
    }
    const fade = Math.floor(sr * 0.06);
    for (let i = 0; i < fade; i++) w[n - fade + i] *= 1 - i / fade;
    b = ctx.createBuffer(1, n, sr);
    b.copyToChannel(w, 0);
    this.cache.set(key, b);
    return b;
  }

  prewarm(list) {
    for (const [midi, voice] of list) this.buffer(midi, voice);
  }

  /** Spielt einen Ton zur AudioContext-Zeit `when` für `dur` Sekunden. */
  note(midi, voice, vel, when, dur, release = 0.14) {
    const ctx = this.ensure();
    const src = ctx.createBufferSource();
    src.buffer = this.buffer(midi, voice);
    const g = ctx.createGain();
    const vol = Math.max(0.05, Math.min(1, vel / 110));
    g.gain.setValueAtTime(vol, when);
    const off = when + Math.max(0.03, dur);
    g.gain.setValueAtTime(vol, off);
    g.gain.linearRampToValueAtTime(0, off + release);
    let node = g;
    if (ctx.createStereoPanner) {
      const p = ctx.createStereoPanner();
      p.pan.value = Math.max(-0.6, Math.min(0.6, (midi - 66) / 60));
      g.connect(p);
      node = p;
    }
    node.connect(this.master);
    src.connect(g);
    src.start(when);
    src.stop(Math.min(when + src.buffer.duration, off + release + 0.02));
    const v = { src, g };
    this.voices.add(v);
    src.onended = () => this.voices.delete(v);
    return v;
  }

  stopAll(fade = 0.1) {
    if (!this.ctx) return;
    const now = this.ctx.currentTime;
    for (const v of this.voices) {
      try {
        v.g.gain.cancelScheduledValues(now);
        v.g.gain.setValueAtTime(v.g.gain.value, now);
        v.g.gain.linearRampToValueAtTime(0, now + fade);
        v.src.stop(now + fade + 0.02);
      } catch (_) { /* schon beendet */ }
    }
    this.voices.clear();
  }
}
