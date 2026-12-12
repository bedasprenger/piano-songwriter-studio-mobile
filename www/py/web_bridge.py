# -*- coding: utf-8 -*-
"""
Brücke zwischen der Web-Oberfläche (JavaScript) und dem unveränderten Desktop-Kern
piano_songwriter_studio.py, der im Browser über Pyodide (Python als WebAssembly) läuft.

Alle Funktionen nehmen und liefern JSON-Text. Der aktuelle Song bleibt hier im Python-Speicher,
die Oberfläche bekommt nur eine Ansicht davon (view()).
"""
from __future__ import annotations

import base64
import json
import random
import re

import piano_songwriter_studio as P

STATE = {"song": None, "custom_form": None}


# --------------------------------------------------------------------------- Gemini (Browser)
def _gemini_generate_web(api_key: str, model: str, prompt: str, schema: dict) -> dict:
    """Ersetzt gemini_generate des Desktop-Kerns: REST-Aufruf per synchronem XMLHttpRequest
    (im Web Worker erlaubt), gleiche Parameter wie das google-genai-SDK."""
    if not api_key:
        raise P.GeminiError("Kein API-Key hinterlegt.")
    try:
        import js  # nur in Pyodide vorhanden
    except ImportError as exc:  # pragma: no cover
        raise P.GeminiError("Kein Browser-Umfeld.") from exc
    body = {
        "systemInstruction": {"parts": [{"text": P.SYSTEM_INSTRUCTION}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": schema,
                             "temperature": 0.9},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    try:
        xhr = js.XMLHttpRequest.new()
        xhr.open("POST", url, False)
        xhr.setRequestHeader("Content-Type", "application/json")
        xhr.setRequestHeader("x-goog-api-key", api_key)
        xhr.timeout = 0
        xhr.send(json.dumps(body))
    except Exception as exc:  # Netzwerkfehler, offline …
        raise P.GeminiError(f"Keine Verbindung: {exc}") from exc
    status = int(xhr.status)
    raw = str(xhr.responseText or "")
    if status != 200:
        msg = raw
        try:
            msg = json.loads(raw).get("error", {}).get("message", raw)
        except Exception:
            pass
        raise P.GeminiError(f"HTTP {status}: {msg[:300]}")
    try:
        data = json.loads(raw)
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    except Exception as exc:
        raise P.GeminiError(f"Unerwartete Antwort: {raw[:200]}") from exc
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise P.GeminiError(f"Antwort ist kein gültiges JSON: {exc}") from exc


P.gemini_generate = _gemini_generate_web


# --------------------------------------------------------------------------- Hilfen
def _j(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def _song():
    s = STATE["song"]
    if s is None:
        raise RuntimeError("Noch kein Song vorhanden.")
    return s


def _model(p: dict) -> str:
    return (p.get("model") or "").strip() or "gemini-2.5-flash"


def _use_ai(p: dict) -> bool:
    return bool(p.get("use_ai") and (p.get("api_key") or "").strip())


def _snapshot(song):
    return [dict(melody=[dict(n) for n in sec["melody"]], lines=list(sec.get("lines", [])),
                 syl_lines=[list(l) for l in sec.get("syl_lines", [])]) for sec in song["sections"]]


def _push_history(song):
    hist = song.setdefault("mel_history", [])
    hist.append(_snapshot(song))
    del hist[:-30]
    song["mel_index"] = len(hist) - 1


def _flats(song):
    return (song["tonic"], song["mode"])


def _with_melody(p: dict) -> bool:
    return p.get("variant", "Mit Melodie") == "Mit Melodie"


# --------------------------------------------------------------------------- Konstanten
def constants() -> str:
    return _j({
        "app_name": P.APP_NAME, "version": P.APP_VERSION,
        "styles": P.STYLES, "keys": P.KEY_LABELS, "time_signatures": P.TIME_SIGNATURES,
        "transitions": list(P.TRANSITION_LEVELS.keys()), "languages": P.LANGUAGES,
        "contours": P.CONTOURS, "rhythms": P.RHYTHMS, "play_modes": P.PLAY_MODES,
        "variants": P.PIANIST_VARIANTS, "patterns": P.PATTERN_CHOICES,
        "form_presets": list(P.FORM_PRESETS.keys()), "section_names": P.SECTION_NAMES,
        "section_short": P.SECTION_SHORT, "style_bpm": P.STYLE_DEFAULT_BPM, "models": P.DEFAULT_MODELS,
        "leadsheet_formats": P.LEADSHEET_FORMATS, "style_form": P.STYLE_FORM,
    })


# --------------------------------------------------------------------------- Generierung
def _song_params(p: dict):
    key_label = p.get("key", "C-Dur")
    if key_label == P.KEY_RANDOM:
        _, tonic, mode = random.choice(P.KEYS)
    else:
        _, tonic, mode = next((k for k in P.KEYS if k[0] == key_label), P.KEYS[0])
    return P.new_song(p.get("style", "Pop"), tonic, mode, p.get("ts", "4/4"), int(p.get("bpm", 96)),
                      p.get("language", "Hochdeutsch"), p.get("theme", ""), (p.get("title") or "").strip())


def generate_song(params: str) -> str:
    p = json.loads(params)
    force_offline = bool(p.get("force_offline"))
    song = _song_params(p)
    song["transitions_label"] = p.get("transitions", "Wenig")
    density = P.TRANSITION_LEVELS.get(p.get("transitions", "Wenig"), 0.2)
    custom_form = list(STATE["custom_form"]) if STATE["custom_form"] else None
    variant = P.make_variant(random.Random(), p.get("contour", "Zufall"), p.get("rhythm", "Zufall"))
    use_ai = _use_ai(p) and not force_offline
    api_key, model = (p.get("api_key") or "").strip(), _model(p)
    rng = random.Random()
    note = ""
    if use_ai:
        try:
            data = P.gemini_generate(api_key, model, P.build_song_prompt(song), P.song_schema(True))
            rep_h = P.apply_gemini_harmony(song, data)
            rep_l = P.apply_gemini_lyrics(song, data, rng, variant=variant)
            song["source"] = f"Gemini {model}"
            song["title"] = song["title"] or str(data.get("title", "")).strip() or P.offline_title(song, rng)
            song["concept"] = str(data.get("concept", "")).strip()
            gform = P.clean_gemini_form(song, data.get("form"))
            if gform:
                song["form"] = gform
            if rep_h or rep_l:
                note = " Offline ergänzt: " + ", ".join(sorted(set(rep_h + rep_l))) + "."
        except P.GeminiError as exc:
            note = f" Gemini nicht verfügbar ({str(exc)[:120]}) – Offline-Generator verwendet."
            song["source"] = "Offline"
            song["sections"] = []
            song.pop("form", None)
    if not song["sections"]:
        P.generate_harmony_offline(song, rng, density)
        P.generate_lyrics_melody_offline(song, rng, variant)
        song["title"] = song["title"] or P.offline_title(song, rng)
        song["source"] = "Offline"
    P.assign_patterns(song, p.get("pattern", "Stilpassend"), rng)
    if custom_form:
        song["form"] = list(custom_form)
    elif not song.get("form"):
        song["form"] = P.suggest_form(song["style"])
    song["mel_history"], song["mel_index"] = [], -1
    song["pianist_seed"] = random.randrange(1_000_000)
    _push_history(song)
    STATE["song"] = song
    n_pass = sum(1 for sec in song["sections"] for c in sec["chords"] if c.get("passing"))
    extra = f" {n_pass} Übergangsakkorde." if n_pass else ""
    return _j({"status": f"Song „{song['title']}“ erstellt ({song['source']}).{extra}{note}"})


def generate_lyrics(params: str) -> str:
    p = json.loads(params)
    song = _song()
    song["language"] = p.get("language", song.get("language"))
    song["theme"] = p.get("theme", "")
    if (p.get("title") or "").strip():
        song["title"] = p["title"].strip()
    variant = P.make_variant(random.Random(), p.get("contour", "Zufall"), p.get("rhythm", "Zufall"))
    rng = random.Random()
    note, done = "", False
    if _use_ai(p):
        try:
            data = P.gemini_generate(p["api_key"].strip(), _model(p), P.build_lyrics_prompt(song),
                                     P.song_schema(False))
            rep = P.apply_gemini_lyrics(song, data, rng, variant=variant)
            if rep:
                note = " Offline ergänzt: " + ", ".join(rep) + "."
            done = True
        except P.GeminiError as exc:
            note = f" Gemini nicht verfügbar ({str(exc)[:120]}) – Offline-Generator verwendet."
    if not done:
        P.generate_lyrics_melody_offline(song, rng, variant)
    _push_history(song)
    return _j({"status": f"Neuer Text und neue Melodie für „{song['title']}“.{note}"})


def regenerate_melody(params: str) -> str:
    p = json.loads(params)
    song = _song()
    variant = P.make_variant(random.Random(), p.get("contour", "Zufall"), p.get("rhythm", "Zufall"))
    rng = random.Random()
    note, done = "", False
    if _use_ai(p):
        try:
            data = P.gemini_generate(p["api_key"].strip(), _model(p), P.build_melody_prompt(song, variant),
                                     P.song_schema(False))
            rep = P.apply_gemini_lyrics(song, data, rng, keep_text=True, variant=variant)
            if rep:
                note = " Offline ergänzt: " + ", ".join(rep) + "."
            done = True
        except P.GeminiError as exc:
            note = f" Gemini nicht verfügbar ({str(exc)[:120]}) – Offline-Generator verwendet."
    if not done:
        P.regenerate_melody_offline(song, rng, variant)
    _push_history(song)
    desc = f" Kontur: {variant['contour']}, Rhythmik: {variant['rhythm']}."
    return _j({"status": f"Neue Melodie für „{song['title']}“.{note}{desc}"})


def step_melody(direction: int) -> str:
    song = _song()
    hist = song.get("mel_history") or []
    idx = song.get("mel_index", -1) + int(direction)
    if not 0 <= idx < len(hist):
        return _j({"status": ""})
    song["mel_index"] = idx
    for sec, snap in zip(song["sections"], hist[idx]):
        sec["melody"] = [dict(n) for n in snap["melody"]]
        sec["lines"] = list(snap["lines"])
        sec["syl_lines"] = [list(l) for l in snap["syl_lines"]]
    return _j({"status": f"Melodie-Version {idx + 1} von {len(hist)} geladen."})


# --------------------------------------------------------------------------- Song-Builder
def set_form(form_json: str) -> str:
    song = _song()
    form = [n for n in json.loads(form_json) if n in P.SECTION_NAMES]
    if not form:
        return _j({"status": ""})
    song["form"] = form
    STATE["custom_form"] = list(form)
    return _j({"status": "ok"})


def apply_form_preset(choice: str) -> str:
    song = _song()
    if choice not in P.FORM_PRESETS:
        song["form"] = P.suggest_form(song["style"])
        STATE["custom_form"] = None
        return _j({"status": f"Vorschlag für {song['style']}: {P.STYLE_FORM.get(song['style'])}."})
    song["form"] = list(P.FORM_PRESETS[choice])
    STATE["custom_form"] = list(song["form"])
    return _j({"status": f"Form übernommen: {choice}."})


def reroll_patterns(params: str) -> str:
    p = json.loads(params)
    song = _song()
    P.assign_patterns(song, p.get("pattern", "Stilpassend"), random.Random())
    song["pianist_seed"] = random.randrange(1_000_000)
    if p.get("play_mode") == "Pianist":
        return _j({"status": "Pianist: neue Interpretation (andere Figuren, Variationen und Füllungen)."})
    pats = ", ".join(f"{k}: {v}" for k, v in song["patterns"].items())
    return _j({"status": f"Begleitmuster – {pats}"})


# --------------------------------------------------------------------------- Ansicht
def view(params: str) -> str:
    p = json.loads(params)
    song = STATE["song"]
    if song is None:
        return _j(None)
    mode = p.get("play_mode", "Blockakkord")
    flats = _flats(song)
    bq = P.bar_quarters(song["ts"])
    form = P.form_of(song)
    secs_out = []
    notes_all = []
    for si, sec in enumerate(song["sections"]):
        occ = form.count(sec["name"])
        pat = song.get("patterns", {}).get(sec["name"], "")
        if mode == "Pianist":
            try:
                plabel = "Pianist · LH: " + P.LH_FIGURE_NAMES[P.lh_figure_for(song, sec["name"], 0)]
            except Exception:
                plabel = "Pianist"
        elif mode == "Arpeggio":
            plabel = pat
        else:
            plabel = f"Block  ({pat})"
        chords = []
        for c in sec["chords"]:
            chords.append({"symbol": c["symbol"], "degree": c["degree"], "func": c["func"],
                           "passing": bool(c.get("passing")), "start": c["start"], "dur": c["dur"],
                           "bar": int((c["start"] + 1e-6) // bq)})
            notes_all += list(c["lh"]) + list(c["rh"])
        mel = []
        for n in sec["melody"]:
            mel.append({"name": P.note_name(n["midi"], flats), "syl": n.get("syl", ""),
                        "stressed": bool(n.get("stressed")), "start": n["start"],
                        "bar": max(0, int((n["start"] + 1e-6) // bq)), "midi": n["midi"]})
            notes_all.append(n["midi"])
        if mode == "Pianist":
            for wm in (False, True):
                notes_all += [e[2] for e in P.pianist_section_events(song, si, 0, False, wm)]
        secs_out.append({"name": sec["name"], "bars": sec["bars"], "occ": occ, "lines": sec.get("lines", []),
                         "pattern_label": plabel, "chords": chords, "melody": mel})
    bars = sum(song["sections"][P.section_index(song, n)]["bars"] for n in form)
    secs = bars * bq * P.quarter_seconds(song["bpm"], song["ts"])
    src = "eigener Ablauf" if STATE["custom_form"] else "Vorschlag: " + P.STYLE_FORM.get(song["style"], "")
    hist = song.get("mel_history") or []
    names = {n: P.note_name(n, flats) for n in range(21, 109)}
    return _j({
        "title": song["title"], "style": song["style"], "key": P.key_german(song["tonic"], song["mode"]),
        "ts": song["ts"], "bpm": song["bpm"], "bars": bars, "source": song.get("source", ""),
        "info": f"{song['title']}  ·  {song['style']}  ·  {P.key_german(song['tonic'], song['mode'])}  ·  "
                f"{song['ts']}  ·  {song['bpm']} BPM  ·  {bars} Takte",
        "sections": secs_out, "form": song.get("form") or form, "form_labels": P.form_labels(song.get("form") or form),
        "form_info": f"{len(form)} Teile · {bars} Takte · {int(secs // 60)}:{int(secs % 60):02d} min · {src}",
        "custom_form": STATE["custom_form"] is not None,
        "bar_quarters": bq, "qs": P.quarter_seconds(song["bpm"], song["ts"]),
        "kb_range": [min(notes_all), max(notes_all)] if notes_all else [36, 83],
        "hist": f"Melodie {song.get('mel_index', 0) + 1}/{len(hist)}" if hist else "Melodie –",
        "names": names,
    })


def chord_info(si: int, ci: int, params: str) -> str:
    """Tasten, Beschriftung und Klick-Wiedergabe eines Akkords (wie show_chord/_play_chord_click)."""
    p = json.loads(params)
    song = _song()
    mode = p.get("play_mode", "Blockakkord")
    sec = song["sections"][si]
    ch = sec["chords"][ci]
    flats = _flats(song)
    qs = P.quarter_seconds(song["bpm"], song["ts"])
    mel_notes = [n for n in sec["melody"] if ch["start"] - 1e-6 <= n["start"] < ch["start"] + ch["dur"] - 1e-6]
    lh, rh = list(ch["lh"]), list(ch["rh"])
    play_mel = bool(p.get("play_melody", True))
    events = []   # [zeit_s, dauer_s, midi, stimme, velocity]
    marks = []    # [zeit_s, midi]
    if mode == "Pianist":
        lh_n, rh_n = set(), set()
        for st, du, n, vel, hand in P.pianist_section_events(song, si, 0, False, _with_melody(p)):
            if ch["start"] - 0.05 <= st < ch["start"] + ch["dur"] - 0.05:
                (lh_n if hand == "L" else rh_n).add(n)
        lh, rh = sorted(lh_n) or lh, sorted(rh_n) or rh
        for st, du, n, vel, hand in P.pianist_section_events(song, si, 0, False, bool(mel_notes) and play_mel):
            if ch["start"] - 0.05 <= st < ch["start"] + ch["dur"] - 0.02:
                events.append([max(0.0, st - ch["start"]) * qs, du * qs + 0.03, n, "ep", vel])
        if play_mel:
            for n in mel_notes[:8]:
                marks.append([max(0.0, n["start"] - ch["start"]) * qs, n["midi"]])
    else:
        if mode == "Arpeggio":
            for st, du, n, vel in P.piano_events(song, sec, ch, "Arpeggio"):
                events.append([st * qs, du * qs + 0.06, n, "ep", vel])
        else:
            dur = ch["dur"] * qs
            events += [[0.0, dur, n, "ep", 85] for n in ch["lh"]]
            events += [[0.0, dur, n, "ep", 74] for n in ch["rh"]]
        if play_mel:
            for n in mel_notes[:8]:
                t = max(0.0, n["start"] - ch["start"]) * qs + 0.03
                events.append([t, max(0.08, n["dur"] * qs), n["midi"], "lead", 88])
                marks.append([t, n["midi"]])
    func_name = {"T": "Tonika", "S": "Subdominante", "D": "Dominante"}.get(ch["func"], "")
    mtxt = ""
    if mel_notes:
        mtxt = "  |  Melodie: " + " ".join(f"{P.note_name(n['midi'], flats)}({n['syl']})" for n in mel_notes[:6])
    label = (f"{sec['name']} · {ch['symbol']}  ({ch['degree']}, {func_name})  |  "
             f"LH: {' '.join(P.note_name(n, flats) for n in ch['lh'])}  |  "
             f"RH: {' '.join(P.note_name(n, flats) for n in ch['rh'])}{mtxt}")
    return _j({"lh": lh, "rh": rh, "mel": [mel_notes[0]["midi"]] if mel_notes else [], "label": label,
               "events": events, "marks": marks})


def mel_note(si: int, mi: int) -> str:
    song = _song()
    n = song["sections"][si]["melody"][mi]
    qs = P.quarter_seconds(song["bpm"], song["ts"])
    return _j({"midi": n["midi"], "dur": max(0.25, n["dur"]) * qs})


def playback(params: str) -> str:
    """Ereignisse für die Wiedergabe (aus Sequencer.build_events): Noten und UI-Markierungen."""
    p = json.loads(params)
    song = _song()
    sections = p.get("sections")
    ev = P.Sequencer.build_events(None, song, sections, p.get("play_mode", "Blockakkord"), _with_melody(p))
    on = {}
    notes, ui = [], []
    end = 0.0
    for t, _prio, kind, data in ev:
        if kind == "on":
            on[data[0]] = (t, data[1], data[2], data[3])
        elif kind == "off":
            st = on.pop(data, None)
            if st:
                notes.append([round(st[0], 4), round(max(0.03, t - st[0]), 4), st[1], st[2], st[3]])
        elif kind == "end":
            end = t
        else:
            ui.append([round(t, 4), kind, data])
    for st in on.values():
        notes.append([st[0], max(0.03, end - st[0]), st[1], st[2], st[3]])
    return _j({"notes": notes, "ui": ui, "end": end})


# --------------------------------------------------------------------------- Export
def _midi_jobs(p: dict):
    song = _song()
    mode = p.get("play_mode", "Blockakkord")
    stem = P.export_filename(song, "")
    if mode == "Pianist":
        return [(stem + "-begleitung", False), (stem + "-mit-melodie", True)]
    return [(stem, _with_melody(p))]


def export_midi(params: str) -> str:
    p = json.loads(params)
    song = _song()
    mode = p.get("play_mode", "Blockakkord")
    files = []
    for base, wm in _midi_jobs(p):
        path = "/tmp/" + base + ".mid"
        P.export_midi(song, path, mode, with_melody=wm)
        with open(path, "rb") as fh:
            files.append({"name": base + ".mid", "b64": base64.b64encode(fh.read()).decode()})
    return _j({"files": files})


def mp3_jobs(params: str) -> str:
    """MIDI-Dateien wie beim MP3-Export der Desktop-App, plus Notenliste (Start s, Dauer s, Ton, Velocity)
    inklusive Haltepedal – daraus rendert die Oberfläche den Klavierklang."""
    p = json.loads(params)
    song = _song()
    mode = p.get("play_mode", "Blockakkord")
    jobs = []
    for base, wm in _midi_jobs(p):
        path = "/tmp/" + base + ".mid"
        P.export_midi(song, path, mode, with_melody=wm)
        notes, end = P.PianoRenderer._midi_notes(path)
        with open(path, "rb") as fh:
            midi_b64 = base64.b64encode(fh.read()).decode()
        jobs.append({"base": base, "midi_b64": midi_b64, "end": end,
                     "notes": [[round(s, 5), round(d, 5), n, v] for s, d, n, v in notes]})
    return _j({"jobs": jobs})


def lyrics_txt(params: str) -> str:
    p = json.loads(params)
    song = _song()
    return _j({"name": P.export_filename(song, ".txt"),
               "text": P.build_lyrics_template(song, p.get("play_mode", "Pianist"))})


def suno(params: str) -> str:
    """Felder für Suno (Style, Songtext, Titel) und das Lesezeichen, das sie dort einfügt."""
    song = _song()
    return _j({"payload": P.suno_payload(song), "bookmarklet": P.suno_bookmarklet(),
               "create_url": P.SUNO_CREATE_URL, "clip_prefix": P.SUNO_CLIP_PREFIX,
               "max": {"s": P.SUNO_STYLE_MAX, "l": P.SUNO_LYRICS_MAX, "t": P.SUNO_TITLE_MAX}})


def leadsheet(params: str) -> str:
    p = json.loads(params)
    song = _song()
    html = P.build_leadsheet_html(song, False, p.get("play_mode", "Blockakkord"),
                                  p.get("orientation", "A4 hoch"))
    return _j({"name": P.export_filename(song, ".html"), "html": html})
