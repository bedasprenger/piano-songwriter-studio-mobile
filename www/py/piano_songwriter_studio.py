# -*- coding: utf-8 -*-
"""
Piano Songwriter Studio
=======================

Eigenständige Desktop-Anwendung (Windows, läuft auch unter macOS/Linux), die drei
Songwriting-Werkzeuge in einer Oberfläche vereint:

  1. Piano Songwriter Engine  – stilgerechte Akkordfolgen mit Stimmführung (Voice Leading)
  2. Lyric & Melody Writer    – Songtext mit Prosodie und konkreter Gesangsmelodie
  3. MIDI & Leadsheet Export  – mehrspurige .mid-Datei und druckbares A4-Leadsheet

KI-Modus:      Google Gemini (google-genai SDK) mit strukturierter JSON-Ausgabe.
Offline-Modus: Eingebauter algorithmischer Generator (Stufenlehre, Kadenzen, Voice Leading).
Audio:         Synthetischer E-Piano-Klang über pygame-ce + numpy (keine Soundfonts nötig).

Start:  python piano_songwriter_studio.py
"""

from __future__ import annotations

import gc
import html
import itertools
import json
import math
import os
import queue
import random
import re
import sys
import threading
import time
import unicodedata
import webbrowser
from datetime import date
from pathlib import Path

# ----------------------------------------------------------------------------
# Optionale Abhängigkeiten (das Programm startet auch, wenn einzelne fehlen)
# ----------------------------------------------------------------------------
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

try:
    import pygame  # wird von "pygame-ce" bereitgestellt (gleicher Modulname wie das klassische pygame)
except ImportError:  # pragma: no cover
    pygame = None

try:
    import mido
except ImportError:  # pragma: no cover
    mido = None

try:
    import lameenc   # MP3-Encoder (LAME), fertige Wheels für Windows
except ImportError:  # pragma: no cover
    lameenc = None

try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:  # pragma: no cover
    genai = None
    genai_types = None

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox
    import customtkinter as ctk
except ImportError:  # pragma: no cover
    tk = None
    ctk = None
    filedialog = None
    messagebox = None


APP_NAME = "Piano Songwriter Studio"
APP_VERSION = "1.5.0"

# ============================================================================
# 1. MUSIKTHEORIE – Grundlagen
# ============================================================================

NOTE_NAMES_SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
NOTE_NAMES_FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

STYLES = ["Pop", "Jazz", "Blues", "Ballade", "Bossa Nova", "Fado", "Fusion", "Neo-Soul", "ECM", "Gospel",
          "Samba", "Tango", "Milonga", "Salsa/Son", "Choro", "Cumbia"]
SECTION_NAMES = ["Intro", "Verse", "Pre-Chorus", "Chorus", "Bridge", "Outro"]
SECTION_SHORT = {"Intro": "Intro", "Verse": "Verse", "Pre-Chorus": "Pre", "Chorus": "Chorus", "Bridge": "Bridge",
                 "Outro": "Outro"}
LEADSHEET_FORMATS = ["A4 hoch", "A4 quer"]
TIME_SIGNATURES = ["4/4", "3/4", "6/8", "5/4", "7/8"]
# Gruppierung ungerader Takte in Vierteln: 5/4 = 3+2, 7/8 = 2+2+3 Achtel
METER_GROUPS = {"5/4": [(0.0, 3.0), (3.0, 2.0)], "7/8": [(0.0, 1.0), (1.0, 1.0), (2.0, 1.5)]}
HALF_SPLIT = {"5/4": 3.0, "7/8": 2.0}                         # wo ein "halber Takt" geteilt wird
LANGUAGES = ["Hochdeutsch", "Schweizerdeutsch (Mundart)", "Englisch"]
PLAY_MODES = ["Blockakkord", "Arpeggio", "Pianist"]
DEFAULT_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-pro-preview",
]

STYLE_DEFAULT_BPM = {
    "Pop": 96, "Jazz": 132, "Blues": 84, "Ballade": 68, "Bossa Nova": 128, "Fado": 76,
    "Fusion": 108, "Neo-Soul": 76, "ECM": 64, "Gospel": 72,
    "Samba": 100, "Tango": 116, "Milonga": 104, "Salsa/Son": 104, "Choro": 100, "Cumbia": 92,
}
TRANSITION_LEVELS = {"Aus": 0.0, "Wenig": 0.2, "Viel": 0.5}
CONTOURS = ["Zufall", "Bogen", "Aufsteigend", "Absteigend", "Wellen"]
RHYTHMS = ["Zufall", "Gerade", "Synkopiert", "Laid-back", "Lang-kurz"]
# Stile mit erweiterter Harmonik (Melodie darf Optionstöne 9/11/13 nutzen)
COLOR_TONE_STYLES = ("Jazz", "Bossa Nova", "Fusion", "Neo-Soul", "ECM", "Samba")

# (Anzeige, Grundton-Pitchclass, Modus)
KEYS = [
    ("C-Dur", 0, "major"), ("Des-Dur (Db)", 1, "major"), ("D-Dur", 2, "major"),
    ("Es-Dur (Eb)", 3, "major"), ("E-Dur", 4, "major"), ("F-Dur", 5, "major"),
    ("Fis-Dur (F#)", 6, "major"), ("G-Dur", 7, "major"), ("As-Dur (Ab)", 8, "major"),
    ("A-Dur", 9, "major"), ("B-Dur (Bb)", 10, "major"), ("H-Dur (B)", 11, "major"),
    ("c-Moll", 0, "minor"), ("cis-Moll (C#m)", 1, "minor"), ("d-Moll", 2, "minor"),
    ("es-Moll (Ebm)", 3, "minor"), ("e-Moll", 4, "minor"), ("f-Moll", 5, "minor"),
    ("fis-Moll (F#m)", 6, "minor"), ("g-Moll", 7, "minor"), ("gis-Moll (G#m)", 8, "minor"),
    ("a-Moll", 9, "minor"), ("b-Moll (Bbm)", 10, "minor"), ("h-Moll (Bm)", 11, "minor"),
]
KEY_RANDOM = "Zufall"
KEY_LABELS = [KEY_RANDOM] + [k[0] for k in KEYS]

# Akkordqualitäten: Intervalle in Halbtönen über dem Grundton (>12 = Erweiterung)
QUALITIES = {
    "":      [0, 4, 7],
    "m":     [0, 3, 7],
    "dim":   [0, 3, 6],
    "aug":   [0, 4, 8],
    "sus2":  [0, 2, 7],
    "sus4":  [0, 5, 7],
    "add9":  [0, 4, 7, 14],
    "madd9": [0, 3, 7, 14],
    "6":     [0, 4, 7, 9],
    "m6":    [0, 3, 7, 9],
    "69":    [0, 4, 7, 9, 14],
    "maj7":  [0, 4, 7, 11],
    "maj9":  [0, 4, 7, 11, 14],
    "maj7#11": [0, 4, 7, 11, 18],
    "maj9#11": [0, 4, 11, 14, 18],
    "maj7#5":  [0, 4, 8, 11],
    "m69":     [0, 3, 7, 9, 14],
    "mmaj7": [0, 3, 7, 11],
    "7":     [0, 4, 7, 10],
    "9":     [0, 4, 7, 10, 14],
    "13":    [0, 4, 10, 14, 21],
    "7sus4": [0, 5, 7, 10],
    "9sus4": [0, 5, 10, 14],
    "7b9":   [0, 4, 7, 10, 13],
    "7#9":   [0, 4, 7, 10, 15],
    "7b13":  [0, 4, 10, 20],
    "7#11":  [0, 4, 10, 18],
    "7#5":   [0, 4, 8, 10],
    "7alt":  [0, 4, 10, 13, 20],
    "m7":    [0, 3, 7, 10],
    "m9":    [0, 3, 7, 10, 14],
    "m11":   [0, 3, 7, 10, 14, 17],
    "m7b5":  [0, 3, 6, 10],
    "dim7":  [0, 3, 6, 9],
}

# Aliase für das Einlesen von Akkordsymbolen (z. B. aus der Gemini-Antwort)
QUALITY_ALIASES = {
    "maj": "", "major": "", "M": "", "min": "m", "mi": "m", "-": "m",
    "M7": "maj7", "Maj7": "maj7", "Δ": "maj7", "Δ7": "maj7", "j7": "maj7", "ma7": "maj7",
    "M9": "maj9", "Maj9": "maj9", "Δ9": "maj9", "ma9": "maj9",
    "min7": "m7", "mi7": "m7", "-7": "m7", "min9": "m9", "-9": "m9", "min11": "m11",
    "ø": "m7b5", "ø7": "m7b5", "m7(b5)": "m7b5", "-7b5": "m7b5", "half-dim": "m7b5",
    "°": "dim", "o": "dim", "°7": "dim7", "o7": "dim7",
    "+": "aug", "aug7": "7#5", "+7": "7#5",
    "sus": "sus4", "7sus": "7sus4", "9sus": "9sus4",
    "add2": "add9", "2": "add9", "madd2": "madd9", "m(add9)": "madd9", "(add9)": "add9",
    "6/9": "69", "6add9": "69", "m(maj7)": "mmaj7", "mM7": "mmaj7",
    "7(b9)": "7b9", "7(#9)": "7#9", "7(b13)": "7b13", "7(#11)": "7#11",
    "11": "9sus4", "13sus": "9sus4", "7b9b13": "7alt", "7#9b13": "7alt", "alt": "7alt",
    "maj7(#11)": "maj7#11", "m7(11)": "m11", "dom7": "7",
    "maj9(#11)": "maj9#11", "Δ#11": "maj7#11", "maj7(#5)": "maj7#5", "Δ#5": "maj7#5", "+maj7": "maj7#5",
    "m6/9": "m69", "m6add9": "m69", "-6/9": "m69", "13sus4": "9sus4", "9sus": "9sus4",
}

ROMAN_BASE = {"I": 0, "II": 2, "III": 4, "IV": 5, "V": 7, "VI": 9, "VII": 11}
ROMAN_BY_INTERVAL = ["I", "bII", "II", "bIII", "III", "IV", "#IV", "V", "bVI", "VI", "bVII", "VII"]
MAJOR_SCALE = [0, 2, 4, 5, 7, 9, 11]
MINOR_SCALE = [0, 2, 3, 5, 7, 8, 10]

# Klangbereiche (MIDI)
KB_LOW, KB_HIGH = 48, 83          # Bildschirm-Klaviatur C3 … B5
BASS_LOW, BASS_HIGH = 36, 47      # linke Hand Grundton C2 … B2 (+ Oktave C3 … B3)
RH_LOW, RH_HIGH = 57, 79          # rechte Hand Voicing (Kernbereich C4 … G5)
MEL_LOW, MEL_HIGH = 60, 83        # Melodie


def bar_quarters(ts: str) -> float:
    num, den = (int(x) for x in ts.split("/"))
    return num * 4.0 / den


def quarter_seconds(bpm: float, ts: str) -> float:
    """BPM bezieht sich auf den Grundschlag: Viertel (4/4, 3/4) bzw. punktierte Viertel (6/8)."""
    if ts == "6/8":
        return 60.0 / bpm / 1.5
    return 60.0 / bpm


def use_flats(tonic: int, mode: str) -> bool:
    if mode == "major":
        return tonic in (5, 10, 3, 8, 1)
    return tonic in (2, 7, 0, 5, 10, 3)


def pc_name(pc: int, flats: bool) -> str:
    return (NOTE_NAMES_FLAT if flats else NOTE_NAMES_SHARP)[pc % 12]


def note_name(midi: int, flats=False) -> str:
    """flats: bool (b/#-Schreibweise) oder (Grundton, Modus) für tonartgerechte Schreibweise."""
    if isinstance(flats, tuple):
        return f"{spell_pc(midi % 12, flats[0], flats[1])}{midi // 12 - 1}"
    return f"{pc_name(midi, flats)}{midi // 12 - 1}"


def parse_pitch(text: str) -> int | None:
    """'E5' / 'Eb4' / 'F#3' / 'H4' -> MIDI-Nummer (C4 = 60)."""
    if not isinstance(text, str):
        return None
    m = re.match(r"^\s*([A-Ha-h])([#b♯♭]?)(-?\d)\s*$", text)
    if not m:
        return None
    letter, acc, octv = m.group(1).upper(), m.group(2), int(m.group(3))
    if letter == "H":
        letter = "B"
    pc = NOTE_NAMES_SHARP.index(letter)
    if acc in ("#", "♯"):
        pc += 1
    elif acc in ("b", "♭"):
        pc -= 1
    return (octv + 1) * 12 + pc


def parse_pc(name: str) -> int | None:
    m = re.match(r"^([A-Ha-h])([#b♯♭]?)$", name.strip())
    if not m:
        return None
    letter = m.group(1).upper()
    if letter == "H":
        letter = "B"
    pc = NOTE_NAMES_SHARP.index(letter)
    if m.group(2) in ("#", "♯"):
        pc += 1
    elif m.group(2) in ("b", "♭"):
        pc -= 1
    return pc % 12


def key_international(tonic: int, mode: str) -> str:
    return f"{pc_name(tonic, use_flats(tonic, mode))} {'Major' if mode == 'major' else 'Minor'}"


def key_german(tonic: int, mode: str) -> str:
    for label, pc, md in KEYS:
        if pc == tonic and md == mode:
            return label
    return key_international(tonic, mode)


def key_for_mido(tonic: int, mode: str) -> str:
    name = pc_name(tonic, use_flats(tonic, mode))
    return name + ("m" if mode == "minor" else "")


# ----------------------------------------------------------------------------
# Stufen-Token (z. B. "IVmaj7", "V7/vi", "Iadd9/3", "#ivdim7", "ii7*0.5")
# ----------------------------------------------------------------------------
ROMAN_RE = re.compile(r"^([b#]?)(VII|VI|V|IV|III|II|I|vii|vi|v|iv|iii|ii|i)(.*)$")


def _roman_interval(acc: str, numeral: str) -> int:
    iv = ROMAN_BASE[numeral.upper()]
    if acc == "b":
        iv -= 1
    elif acc == "#":
        iv += 1
    return iv % 12


def _quality_from_roman(numeral: str, suffix: str) -> str:
    lower = numeral.islower()
    s = suffix
    if s.startswith("ø"):
        return "m7b5"
    if s in ("°7", "dim7"):
        return "dim7"
    if s in ("°", "dim"):
        return "dim"
    if lower:
        if s.startswith("m") and not s.startswith("maj"):
            s = s[1:]                      # "im7" == "i7"
        table = {"": "m", "7": "m7", "9": "m9", "11": "m11", "6": "m6", "add9": "madd9", "69": "m69",
                 "maj7": "mmaj7", "7b5": "m7b5"}
        return table.get(s, "m" + s if ("m" + s) in QUALITIES else "m")
    return s if s in QUALITIES else QUALITY_ALIASES.get(s, "")


def parse_roman_token(token: str, tonic: int):
    """Liefert dict(root, quality, bass, degree, func, beats_factor)."""
    factor = 1.0
    if "*" in token:
        token, f = token.split("*", 1)
        factor = float(f)
    over = None
    if ">" in token:                       # "II>I" = D/C: Akkord über fremdem Basston (Stufe)
        token, over = token.split(">", 1)
    main, slash = token, None
    if "/" in token:
        main, slash = token.split("/", 1)
    m = ROMAN_RE.match(main)
    if not m:
        raise ValueError(f"Ungültiges Stufen-Token: {token}")
    acc, numeral, suffix = m.groups()
    quality = _quality_from_roman(numeral, suffix)
    interval = _roman_interval(acc, numeral)
    secondary = False
    bass_interval = None
    if slash:
        if slash.isdigit():
            # Umkehrung: /3 = Terz im Bass, /5 = Quinte, /7 = Septime
            ivs = QUALITIES[quality]
            idx = {"1": 0, "3": 1, "5": 2, "7": 3}.get(slash, 0)
            idx = min(idx, len(ivs) - 1)
            bass_interval = ivs[idx] % 12
        else:
            m2 = ROMAN_RE.match(slash)
            if m2:
                secondary = True
                target = _roman_interval(m2.group(1), m2.group(2))
                interval = (target + interval) % 12
    root = (tonic + interval) % 12
    bass = (root + bass_interval) % 12 if bass_interval is not None else root
    degree = token
    if over:
        m3 = ROMAN_RE.match(over)
        if m3:
            bass = (tonic + _roman_interval(m3.group(1), m3.group(2))) % 12
            degree = f"{token}/{over}"
    func = harmonic_function(interval, quality, secondary)
    return dict(root=root, quality=quality, bass=bass, degree=degree, func=func, factor=factor)


def harmonic_function(interval: int, quality: str, secondary: bool = False) -> str:
    """T = Tonika (Ruhe), S = Subdominante (Bewegung), D = Dominante (Spannung)."""
    if secondary:
        return "D"
    if interval in (7, 11) or (interval == 1 and quality.startswith("7")) or quality == "dim7":
        return "D"
    if interval == 6:
        return "D"
    if interval in (0, 9, 4, 3):
        return "T"
    return "S"


def spell_pc(pc: int, tonic: int, mode: str) -> str:
    """Enharmonisch sinnvolle Schreibweise: leitereigene Töne nach Tonart, bII/bIII/bVI/bVII als b, #IV als #."""
    pc %= 12
    if NOTE_NAMES_SHARP[pc] == NOTE_NAMES_FLAT[pc]:
        return NOTE_NAMES_SHARP[pc]
    iv = (pc - tonic) % 12
    scale = MAJOR_SCALE if mode == "major" else MINOR_SCALE
    if iv in scale:
        return pc_name(pc, use_flats(tonic, mode))
    if iv in (1, 3, 8, 10):
        return NOTE_NAMES_FLAT[pc]
    return NOTE_NAMES_SHARP[pc]


def chord_symbol(root: int, quality: str, bass: int, flats, tonic: int | None = None, mode: str | None = None) -> str:
    if tonic is not None:
        sym = spell_pc(root, tonic, mode) + quality
        if bass != root:
            sym += "/" + spell_pc(bass, tonic, mode)
        return sym
    sym = pc_name(root, flats) + quality
    if bass != root:
        sym += "/" + pc_name(bass, flats)
    return sym


def parse_chord_symbol(symbol: str):
    """'Cmaj7', 'F#m7b5', 'Eb/G', 'Bbmaj9', 'G7(b9)' -> (root, quality, bass) oder None."""
    if not isinstance(symbol, str):
        return None
    s = symbol.strip().replace("♭", "b").replace("♯", "#").replace(" ", "")
    m = re.match(r"^([A-Ha-h])([#b]?)(.*?)(?:/([A-Ha-h][#b]?))?$", s)
    if not m:
        return None
    root = parse_pc(m.group(1) + m.group(2))
    if root is None:
        return None
    q = m.group(3) or ""
    bass = parse_pc(m.group(4)) if m.group(4) else root
    if bass is None:
        bass = root
    if q in QUALITIES:
        return root, q, bass
    if q in QUALITY_ALIASES:
        return root, QUALITY_ALIASES[q], bass
    q2 = q.replace("(", "").replace(")", "").replace(",", "")
    q2 = q2.replace("min", "m").replace("Maj", "maj").replace("M7", "maj7").replace("Δ", "maj7")
    if q2 in QUALITIES:
        return root, q2, bass
    if q2 in QUALITY_ALIASES:
        return root, QUALITY_ALIASES[q2], bass
    # Grobe Rückfallebene
    minor = q2.startswith("m") and not q2.startswith("maj")
    if "dim" in q2 or "°" in q2:
        return root, "dim7" if "7" in q2 else "dim", bass
    if "b5" in q2 and minor:
        return root, "m7b5", bass
    if minor:
        return root, ("m9" if "9" in q2 else "m7" if ("7" in q2 or "11" in q2) else "m"), bass
    if "maj" in q2:
        return root, "maj9" if "9" in q2 else "maj7", bass
    if "sus" in q2:
        return root, "7sus4" if "7" in q2 else "sus4", bass
    if any(d in q2 for d in ("7", "9", "13")):
        return root, "9" if "9" in q2 else "13" if "13" in q2 else "7", bass
    if "add" in q2:
        return root, "add9", bass
    return root, "", bass


def roman_from_chord(root: int, quality: str, tonic: int) -> str:
    iv = (root - tonic) % 12
    num = ROMAN_BY_INTERVAL[iv]
    if quality.startswith("m") and not quality.startswith("maj") or quality in ("dim", "dim7"):
        num = num.lower()
        q = quality[1:] if quality.startswith("m") and quality != "mmaj7" else quality
        if quality == "m7b5":
            q = "ø7"
        elif quality == "dim":
            q = "°"
        elif quality == "dim7":
            q = "°7"
        return num + q
    return num + quality


# ============================================================================
# 2. PIANO SONGWRITER ENGINE – Stilvorlagen (Stufenlehre & Kadenzen)
# ============================================================================
# Jede Vorlage ist eine Liste von Stufen-Tokens; ein Token = 1 Takt,
# "*0.5" = halber Takt, "*2" = zwei Takte. "/3" = Terz im Bass, "V7/ii" = Zwischendominante.

TEMPLATES = {
    "Pop": {
        "major": {
            "Intro": [["Iadd9", "Vsus4", "vi7", "IVmaj7"], ["IVmaj7", "Iadd9/3", "Vsus4", "V"],
                      ["vi7", "IVadd9", "Iadd9", "Vsus4"]],
            "Verse": [["vi7", "IVmaj7", "Iadd9", "V"], ["I", "V/3", "vi7", "IVadd9"],
                      ["Iadd9", "iii7", "IVmaj7", "Vsus4"], ["vi7", "Iadd9/5", "IVmaj7", "Iadd9"]],
            "Pre-Chorus": [["ii7", "Iadd9/3", "IVmaj7", "Vsus4"], ["IV", "V", "vi7", "Vsus4"],
                           ["ii7", "iii7", "IVmaj7", "V7sus4"]],
            "Chorus": [["I", "V", "vi7", "IV"], ["IVadd9", "I", "V", "vi7"], ["I", "V/3", "vi7", "IVadd9"],
                       ["vi7", "IV", "I", "V"]],
            "Bridge": [["iii7", "vi7", "IVmaj7", "V"], ["bVII", "IV", "iv", "I"],
                       ["IVmaj7", "iv6", "Iadd9/3", "Vsus4"]],
        },
        "minor": {
            "Intro": [["i", "bVI", "bIII", "bVII"], ["im7", "bVImaj7", "bVIIadd9", "Vsus4"]],
            "Verse": [["i", "bVI", "bIII", "bVII"], ["im7", "iv7", "bVImaj7", "bVII"],
                      ["i", "bVII", "bVI", "V"]],
            "Pre-Chorus": [["iv7", "bVI", "bVII", "Vsus4"], ["bVI", "bVII", "i", "V7sus4"]],
            "Chorus": [["bVI", "bIII", "bVII", "i"], ["i", "bVII", "bVI", "bVII"],
                       ["bIII", "bVII", "i", "bVI"]],
            "Bridge": [["bVImaj7", "bVII", "bIIImaj7", "V7"], ["iv", "i", "bVI", "V"]],
        },
    },
    "Jazz": {
        "major": {
            "Intro": [["Imaj7", "vi7", "ii7", "V7"], ["iii7", "VI7b9", "ii9", "V7b9"],
                      ["Imaj7*0.5", "VI7b9*0.5", "ii9*0.5", "V13*0.5", "Imaj9*0.5", "bIII7*0.5",
                       "ii7*0.5", "bII7*0.5"]],
            "Verse": [["Imaj9", "vi9", "ii9", "V13"], ["ii9", "V7b9", "Imaj9", "Imaj7"],
                      ["iii7", "VI7b9", "ii9", "bII7"], ["IVmaj7", "iv7*0.5", "bVII9*0.5", "Imaj9", "VI7b9"]],
            "Pre-Chorus": [["ii7*0.5", "V7*0.5", "iii7*0.5", "VI7*0.5", "ii9", "V7b9"],
                           ["IVmaj7", "#ivø7", "iii7*0.5", "VI7b9*0.5", "ii9*0.5", "V13*0.5"]],
            "Chorus": [["Imaj9", "V7/ii", "ii9", "V13"], ["IVmaj7", "bVII9", "iii7", "VI7b9"],
                       ["ii9", "V7alt", "Imaj9", "VI7b9"], ["Imaj7", "I7", "IVmaj7", "iv7"]],
            "Bridge": [["V7/IV", "IVmaj7", "V7/V", "V7sus4"], ["bVImaj7", "bII7", "Imaj7", "V7alt"]],
        },
        "minor": {
            "Intro": [["im7", "iiø7", "V7b9", "im7"], ["im9", "bVImaj7", "iiø7", "V7alt"]],
            "Verse": [["im9", "iv9", "iiø7", "V7b9"], ["im7", "im7", "iv7", "bVII7"],
                      ["bIIImaj7", "bVImaj7", "iiø7", "V7alt"]],
            "Pre-Chorus": [["iv9", "bVII13", "bIIImaj7", "bVImaj7"], ["iiø7*0.5", "V7b9*0.5", "im9", "bII7", "V7#9"]],
            "Chorus": [["im9", "iv9", "bVII13", "bIIImaj7"], ["bVImaj7", "iiø7", "V7b9", "im9"],
                       ["im7", "bVI7", "iiø7", "V7alt"]],
            "Bridge": [["bVImaj7", "bII7", "im9", "V7alt"], ["iv7", "bVII9", "bIIImaj7", "V7b9"]],
        },
    },
    "Blues": {
        "major": {
            "Intro": [["V7", "IV7", "I7", "V7"], ["I7", "VI7", "ii7", "V7"],
                      ["I7*0.5", "IV7*0.5", "I7*0.5", "#ivdim7*0.5", "I7", "V7#9"]],
            "Verse": [["I7", "I7", "I7", "I7", "IV7", "IV7", "I7", "I7", "V7", "IV7", "I7", "V7"],
                      ["I7", "IV7", "I7", "I7", "IV9", "#ivdim7", "I7", "VI7", "ii7", "V7",
                       "I7*0.5", "VI7*0.5", "ii7*0.5", "V7*0.5"]],
            "Pre-Chorus": [["IV9", "IV9", "I7", "V7#9"], ["IV7", "#ivdim7", "I7", "V7"]],
            "Chorus": [["I9", "IV9", "I9", "I7", "IV9", "#ivdim7", "I13", "VI7", "ii7", "V7#9",
                        "I13*0.5", "IV9*0.5", "I7*0.5", "V7*0.5"],
                       ["I7", "IV7", "I7", "I7", "IV7", "IV7", "I7", "VI7", "II7", "V7", "I7", "V7"]],
            "Bridge": [["IV7", "IV7", "I7", "I7", "II7", "II7", "V7", "V7#9"],
                       ["VI7", "VI7", "II7", "II7", "V7", "V7", "I7", "V7#9"]],
        },
        "minor": {
            "Intro": [["bVI7", "V7#9", "im7", "V7#9"], ["im7", "iv7", "bVI7", "V7#9"]],
            "Verse": [["im7", "im7", "im7", "im7", "iv7", "iv7", "im7", "im7", "bVI7", "V7#9", "im7", "V7#9"],
                      ["im9", "iv9", "im9", "im7", "iv9", "iv7", "im7", "im7", "iiø7", "V7alt", "im7", "V7#9"]],
            "Pre-Chorus": [["iv7", "iv7", "bVI7", "V7#9"], ["bVI7", "bVI7", "V7", "V7#9"]],
            "Chorus": [["im7", "iv7", "im7", "im7", "iv7", "iv7", "im7", "im7", "bVI7", "V7#9", "im7", "V7#9"]],
            "Bridge": [["iv9", "iv9", "im7", "im7", "bVI7", "bVI7", "V7", "V7#9"]],
        },
    },
    "Ballade": {
        "major": {
            "Intro": [["Iadd9", "IVmaj7/3", "Iadd9", "Vsus4"], ["vi7", "IVadd9", "Iadd9/3", "Vsus4"]],
            "Verse": [["Iadd9", "Iadd9/3", "IVmaj7", "Vsus4"], ["Iadd9", "V/3", "vi7", "Iadd9/5"],
                      ["vi7", "IVadd9", "Iadd9/3", "Vsus4"], ["Iadd9", "IVadd9", "vi7", "Vsus4*0.5", "V*0.5"]],
            "Pre-Chorus": [["IV", "Iadd9/3", "ii7", "Vsus4*0.5", "V*0.5"], ["ii7", "iii7", "IVmaj7", "V7sus4"]],
            "Chorus": [["Iadd9", "V/3", "vi7", "Iadd9/5", "IVmaj7", "iv6", "Vsus4", "V"],
                       ["IVadd9", "Iadd9/3", "V", "vi7", "IVmaj7", "bVImaj7", "Vsus4", "Iadd9"]],
            "Bridge": [["vi7", "iii7", "IVmaj7", "bVII"], ["bVImaj7", "bVIIadd9", "Iadd9", "Vsus4"]],
        },
        "minor": {
            "Intro": [["imadd9", "bVImaj7", "bIIIadd9", "Vsus4"], ["im7", "iv7", "bVImaj7", "V7sus4"]],
            "Verse": [["imadd9", "im7/7", "bVImaj7", "Vsus4"], ["imadd9", "bIIIadd9", "iv7", "Vsus4*0.5", "V*0.5"]],
            "Pre-Chorus": [["iv7", "bIIIadd9/3", "bVImaj7", "V7sus4"], ["bVI", "bVII", "bIIIadd9", "V"]],
            "Chorus": [["bIIIadd9", "bVIIadd9", "imadd9", "bVImaj7", "iv7", "bIII", "V7sus4", "V7"]],
            "Bridge": [["bVImaj7", "bVII", "bIIImaj7", "bVImaj7", "iv7", "V7sus4", "V7", "V7b9"]],
        },
    },
    "Bossa Nova": {
        "major": {
            "Intro": [["Imaj7", "II7", "ii7", "V7b9"], ["ii9", "bII7", "Imaj9", "Imaj9"]],
            "Verse": [["Imaj7", "Imaj7", "II7", "II7", "ii7", "bII7", "Imaj9", "Imaj9"],
                      ["Imaj7", "vi7", "ii9", "V7b9", "iii7", "VI7b9", "ii9", "V13"]],
            "Pre-Chorus": [["IVmaj7", "iv7*0.5", "bVII9*0.5", "iii7", "VI7b9"], ["ii9", "V7b9", "iii7", "bIII7"]],
            "Chorus": [["Imaj9", "vi9", "ii9", "V13", "iii7", "VI7b9", "ii9", "bII7"],
                       ["IVmaj7", "IVmaj7", "iv7", "bVII9", "Imaj7", "VI7b9", "ii9", "V7b9"]],
            "Bridge": [["bVImaj7", "bVImaj7", "II7", "II7", "ii7", "V7alt", "Imaj9", "V7b9"]],
        },
        "minor": {
            "Intro": [["im7", "im6", "iiø7", "V7b9"]],
            "Verse": [["im9", "iv9", "bVII9", "bIIImaj7", "bVImaj7", "iiø7", "V7b9", "im6"],
                      ["im7", "im6", "iv9", "bVII13", "bIIImaj7", "bVImaj7", "iiø7", "V7b9"]],
            "Pre-Chorus": [["iv9", "bVII13", "bIIImaj7", "V7alt"]],
            "Chorus": [["bVImaj7", "bII7", "im9", "im6", "iv9", "bVII9", "iiø7", "V7b9"]],
            "Bridge": [["bIIImaj7", "bVImaj7", "iiø7", "V7b9"], ["iv7", "bVII7", "bIIImaj7", "V7alt"]],
        },
    },
    "Fado": {
        "major": {
            "Intro": [["I", "V7", "I", "V7"], ["IV", "I", "V7", "I"]],
            "Verse": [["I", "I", "V7", "V7", "V7", "V7", "I", "I"], ["I", "V7/IV", "IV", "IV", "I", "V7", "I", "I"]],
            "Pre-Chorus": [["vi", "ii", "V7", "V7"], ["IV", "iv", "I", "V7"]],
            "Chorus": [["i", "i", "V7", "V7", "iv", "i", "V7", "i"], ["IV", "I", "V7", "I", "IV", "I", "V7", "I"]],
            "Bridge": [["vi", "iii", "IV", "V7"], ["i", "iv", "bVI", "V7"]],
        },
        "minor": {
            "Intro": [["i", "iv", "V7", "i"], ["iv", "i", "V7", "i"]],
            "Verse": [["i", "i", "V7", "V7", "V7", "V7", "i", "i"], ["i", "V7/iv", "iv", "iv", "i", "V7", "i", "i"],
                      ["i", "iv", "V7", "i"]],
            "Pre-Chorus": [["iv", "i", "bII", "V7"], ["bVI", "iv", "V7", "V7"]],
            "Chorus": [["I", "I", "V7", "V7", "V7", "V7", "I", "I"], ["I", "V7/IV", "IV", "IV", "I", "V7", "I", "V7"]],
            "Bridge": [["bVI", "bIII", "iv", "V7"], ["iv", "bVII", "bIII", "V7"]],
        },
    },
    # Fusion: modale Mischklänge, maj7#11 auf nicht-diatonischen Stufen, 9sus4, 7#9, keine klassischen Kadenzen
    "Fusion": {
        "major": {
            "Intro": [["Imaj9", "bVIImaj9", "bVImaj7#11", "V9sus4"], ["ii11", "bIImaj7#11", "Imaj9", "bIII7#9"]],
            "Verse": [["Imaj7#11", "Imaj7#11", "bIIImaj7#11", "bIIImaj7#11", "bVImaj7#11", "bVImaj7#11", "V9sus4", "V7#9"],
                      ["ii11", "V9sus4", "iii11", "VI7#9", "ii11", "bII7#11", "Imaj9", "Imaj9"]],
            "Pre-Chorus": [["IVmaj9", "bVII9sus4", "bIIImaj7#11", "bII7#11"], ["iv11", "bVII13", "bVImaj7#11", "V7alt"]],
            "Chorus": [["Imaj9", "bVImaj7#11", "bVIImaj9", "V9sus4"],
                       ["IVmaj7#11", "iii11", "bIIImaj7#11", "bII7#11", "Imaj9", "VI7#9", "ii11", "V7alt"]],
            "Bridge": [["II>I", "bVII>I", "bVI>I", "V9sus4"], ["bVImaj7#5", "bVImaj7#5", "bVII9sus4", "V7#9"]],
        },
        "minor": {
            "Intro": [["im11", "bVImaj7#11", "bVIImaj9", "im11"], ["im9", "IV13", "im9", "IV13"]],
            "Verse": [["im11", "im11", "IV13", "IV13", "bVImaj7#11", "bVII9sus4", "im11", "V7#9"],
                      ["im9", "bIIImaj7#11", "bVImaj9", "bII7#11"]],
            "Pre-Chorus": [["iv11", "bVII13", "bIIImaj9", "bVImaj7#11"], ["bVImaj7#11", "bVII9sus4", "V7#9", "V7alt"]],
            "Chorus": [["im11", "bVImaj7#11", "bVIImaj9", "V7#9"], ["bIIImaj7#11", "bVImaj7#11", "iiø7", "V7alt"]],
            "Bridge": [["bII>I", "bVII>I", "im11", "V9sus4"], ["bVImaj7#5", "bVImaj7#5", "V7#9", "V7#9"]],
        },
    },
    # Neo-Soul: m9/maj9/13-Klänge, IV–iii–ii–I-Abgänge, chromatisches Planing, Moll-Subdominante, 7#9
    "Neo-Soul": {
        "major": {
            "Intro": [["IVmaj9", "iii9", "ii9", "Imaj9"], ["Imaj9", "vi9", "ii9", "V9sus4"]],
            "Verse": [["IVmaj9", "iii9", "ii9", "V13"], ["Imaj9", "VI7#9", "ii9", "V9sus4"],
                      ["ii11", "V13", "iii9", "VI7#9"], ["ii9", "bii9", "Imaj9", "VI7#9"]],
            "Pre-Chorus": [["IVmaj9", "#ivø7", "iii9", "VI7#9"], ["ii9", "iv9", "bVII13", "V9sus4"]],
            "Chorus": [["IVmaj9", "iii9", "ii9", "Imaj9", "IVmaj9", "iv9", "Imaj9", "VI7#9"],
                       ["ii9", "V13", "Imaj9", "VI7#9"], ["IVmaj9", "V13", "iii9", "vi9"]],
            "Bridge": [["bVImaj9", "bVII13", "Imaj9", "VI7#9"], ["iv9", "bVII13", "bIIImaj9", "bVImaj9"]],
        },
        "minor": {
            "Intro": [["im9", "iv9", "bVIImaj9", "bIIImaj9"], ["im11", "bVImaj9", "iiø7", "V7#9"]],
            "Verse": [["im9", "iv9", "bVII13", "bIIImaj9"], ["im11", "IV13", "im11", "IV13"],
                      ["bVImaj9", "v9", "iv9", "im9"]],
            "Pre-Chorus": [["bVImaj9", "bVII13", "bIIImaj9", "V7#9"], ["iv9", "bVII9sus4", "bVImaj9", "V7alt"]],
            "Chorus": [["bVImaj9", "bVII13", "im9", "im9"], ["iv9", "v9", "bVImaj9", "bVII13"]],
            "Bridge": [["bIIImaj9", "bVImaj9", "iiø7", "V7#9"]],
        },
    },
    # ECM: modal, Orgelpunkte, Slash-/Sus-Klänge, lydische Farben, schwebend statt kadenzierend
    "ECM": {
        "major": {
            "Intro": [["Iadd9", "II>I", "Iadd9", "bVII>I"], ["Imaj7#11", "Imaj7#11", "bVIIadd9>I", "bVIIadd9>I"]],
            "Verse": [["Iadd9", "II>I", "vi11", "IVmaj7#11", "Iadd9", "bVII>I", "IVmaj9", "V9sus4"],
                      ["vi11", "IVmaj7#11", "Iadd9/3", "V9sus4"]],
            "Pre-Chorus": [["IVmaj7#11", "V9sus4", "vi11", "bVIImaj7#11"], ["ii11", "IIIsus4", "IVmaj7#11", "V9sus4"]],
            "Chorus": [["IVmaj7#11", "Iadd9/3", "V9sus4", "vi11", "IVmaj9", "bVIIadd9", "Iadd9", "Iadd9"],
                       ["Imaj7#11", "bVImaj7#11", "bVIImaj9", "Isus2"]],
            "Bridge": [["bVImaj7#11", "bVImaj7#11", "bIIImaj7#11", "bIIImaj7#11"], ["vi11", "bVII>vi", "IVmaj7#11", "V9sus4"]],
        },
        "minor": {
            "Intro": [["im11", "IV>I", "im11", "bVII>I"], ["Isus2", "bVIadd9>I", "Isus2", "bVIIadd9>I"]],
            "Verse": [["im11", "im11", "bVImaj7#11", "bVImaj7#11", "iv11", "bVIImaj9", "im11", "V9sus4"],
                      ["Isus2", "bIIImaj7#11", "bVImaj7#11", "bVII9sus4"]],
            "Pre-Chorus": [["bVImaj7#11", "bVIImaj9", "bIIImaj7#11", "V9sus4"]],
            "Chorus": [["bVImaj9", "bIIIadd9", "bVIIadd9", "im11", "bVImaj7#11", "bIIImaj7#11", "iv11", "V9sus4"]],
            "Bridge": [["bIImaj7#11", "bIImaj7#11", "im11", "im11"], ["bVImaj7#5", "bVImaj7#5", "V9sus4", "V7b9"]],
        },
    },
    # Gospel: Plagalwendungen, #IVdim7-Durchgänge, I/5, Zwischendominanten, IV/V
    "Gospel": {
        "major": {
            "Intro": [["IVmaj7", "#ivdim7", "I/5", "VI7"], ["ii7", "V7", "I", "V7sus4"]],
            "Verse": [["I", "I7/3", "IV", "#ivdim7", "I/5", "VI7", "ii7", "V7"],
                      ["I", "iii7", "IV", "iv6", "I/5", "VI7b9", "ii9", "V13"]],
            "Pre-Chorus": [["IV", "I/3", "ii7", "V7sus4"], ["vi7", "II7", "IVmaj7>V", "V7"]],
            "Chorus": [["I", "V/3", "vi7", "I7/7", "IV", "iv6", "I/5", "V7"],
                       ["IV", "#ivdim7", "I/5", "VI7", "ii9", "V13", "I", "V7sus4"]],
            "Bridge": [["vi7", "III7", "vi7", "V7/V", "IVmaj7", "IV>V", "I", "V7"], ["bVI7", "bVII7", "I", "I"]],
        },
        "minor": {
            "Intro": [["im7", "iv7", "bVII7", "bIIImaj7"]],
            "Verse": [["im7", "iv7", "V7b9", "im7", "bVImaj7", "iiø7", "V7#9", "im7"]],
            "Pre-Chorus": [["bVI", "bVII", "bIII", "V7sus4"]],
            "Chorus": [["bVI", "bVII", "im7", "im7/7", "bVI", "bVII", "V7sus4", "V7"]],
            "Bridge": [["iv7", "bVII7", "bIIImaj7", "bVImaj7", "iiø7", "V7b9", "im7", "V7"]],
        },
    },
    # Samba: Bossa-verwandte Vierklänge, Zwischendominanten-Ketten, VI7b9-Turnarounds, Moll-Subdominante iv6
    "Samba": {
        "major": {
            "Intro": [["Imaj7", "VI7b9", "ii9", "V7b9"], ["ii7", "V7", "I69", "VI7"]],
            "Verse": [["Imaj7", "Imaj7", "V7/ii", "V7/ii", "ii9", "V7b9", "Imaj7", "VI7b9"],
                      ["ii7", "V7", "Imaj7", "VI7", "II7", "V7", "I69", "V7"]],
            "Pre-Chorus": [["IVmaj7", "iv6", "iii7", "VI7b9"], ["V7/IV", "IVmaj7", "II7", "V7"]],
            "Chorus": [["Imaj7", "VI7b9", "ii9", "V13", "Imaj7", "V7/IV", "IVmaj7", "iv6"],
                       ["iii7", "VI7", "ii7", "V7", "I69", "VI7", "ii7", "V7"]],
            "Bridge": [["III7", "vi7", "II7", "V7"], ["V7/vi", "vi7", "II7", "V7b9"]],
        },
        "minor": {
            "Intro": [["im7", "iv7", "V7b9", "im7"]],
            "Verse": [["im7", "im7", "iv7", "iv7", "bVImaj7", "iiø7", "V7b9", "im7"],
                      ["im6", "V7/iv", "iv7", "bVII7", "bIIImaj7", "bVImaj7", "iiø7", "V7b9"]],
            "Pre-Chorus": [["iv7", "bVII7", "bIIImaj7", "V7b9"]],
            "Chorus": [["im7", "V7/iv", "iv7", "bVII7", "bIIImaj7", "bVImaj7", "iiø7", "V7b9"]],
            "Bridge": [["bVImaj7", "bII7", "im7", "V7"]],
        },
    },
    # Tango: Moll mit harmonischer Dominante, Neapolitaner bII, verminderte Durchgänge, Wechsel nach Dur im Refrain
    "Tango": {
        "major": {
            "Intro": [["I", "V7", "I", "V7"], ["IV", "#ivdim7", "I/5", "V7"]],
            "Verse": [["I", "V7", "I", "I", "IV", "I", "V7", "I"], ["I", "#idim7", "ii", "V7", "V7", "V7", "I", "V7"]],
            "Pre-Chorus": [["IV", "iv", "I/5", "V7"]],
            "Chorus": [["vi", "III7", "vi", "vi", "ii", "V7", "I", "V7"], ["IV", "I", "V7", "I"]],
            "Bridge": [["V7/IV", "IV", "#ivdim7", "I/5", "VI7", "ii", "V7", "I"]],
        },
        "minor": {
            "Intro": [["i", "V7", "i", "V7"], ["iv", "i/5", "V7", "i"]],
            "Verse": [["i", "i", "V7", "V7", "V7", "V7", "i", "i"], ["i", "iv", "V7", "i", "bVI", "V7", "i", "V7"]],
            "Pre-Chorus": [["iv", "i/5", "bII", "V7"], ["iv", "viidim7", "i", "V7"]],
            "Chorus": [["bIII", "bVII7", "bIII", "bIII", "V7", "V7", "i", "i"], ["I", "I", "V7", "V7", "V7", "V7", "I", "V7"]],
            "Bridge": [["iv", "iv", "i", "i", "bII", "V7", "i", "V7"]],
        },
    },
    # Milonga: schlichte Tonika-Dominant-Pendel im Habanera-Rhythmus, IV als Farbe
    "Milonga": {
        "major": {
            "Intro": [["I", "I", "V7", "I"]],
            "Verse": [["I", "I", "V7", "V7", "V7", "V7", "I", "I"], ["I", "IV", "V7", "I"]],
            "Pre-Chorus": [["IV", "I", "V7", "V7"]],
            "Chorus": [["I", "V7/IV", "IV", "IV", "I", "V7", "I", "I"]],
            "Bridge": [["vi", "III7", "vi", "V7"]],
        },
        "minor": {
            "Intro": [["i", "i", "V7", "i"]],
            "Verse": [["i", "i", "V7", "V7", "V7", "V7", "i", "i"], ["i", "iv", "V7", "i"]],
            "Pre-Chorus": [["iv", "i", "V7", "V7"]],
            "Chorus": [["bIII", "bVII7", "bIII", "V7", "i", "iv", "V7", "i"]],
            "Bridge": [["bVI", "bIII", "iv", "V7"]],
        },
    },
    # Salsa / Son: "Largo" mit I–V7, dann Montuno-Vamps (I–IV–V7–IV), Mambo-Teil mit ii–V; Moll: andalusische Kadenz
    "Salsa/Son": {
        "major": {
            "Intro": [["I", "IV", "V7", "IV"], ["ii7", "V7", "I", "V7"]],
            "Verse": [["I", "V7", "V7", "I", "I", "V7", "V7", "I"], ["I", "IV", "V7", "I", "ii7", "V7", "I", "V7"]],
            "Pre-Chorus": [["IV", "V7", "I", "V7"]],
            "Chorus": [["I", "IV", "V7", "IV", "I", "IV", "V7", "IV"], ["ii7", "V7", "I", "IV"]],
            "Bridge": [["ii7", "V7", "I", "VI7", "ii7", "V7", "I", "V7"]],
        },
        "minor": {
            "Intro": [["i", "iv", "V7", "iv"]],
            "Verse": [["i", "V7", "V7", "i", "i", "V7", "V7", "i"], ["i", "bVII", "bVI", "V7"]],
            "Pre-Chorus": [["iv", "V7", "i", "V7"]],
            "Chorus": [["i", "iv", "V7", "iv", "i", "iv", "V7", "iv"], ["i", "bVII", "bVI", "V7"]],
            "Bridge": [["iv7", "bVII7", "bIIImaj7", "bVImaj7", "iiø7", "V7", "i", "V7"]],
        },
    },
    # Choro: klassisch-funktional, Zwischendominanten, verminderte Septakkorde, Rondo-Charakter, Modulation zur Parallele
    "Choro": {
        "major": {
            "Intro": [["V7/V", "V7", "I", "V7"], ["IV", "#ivdim7", "I/5", "V7"]],
            "Verse": [["I", "I", "V7", "V7", "V7", "V7", "I", "V7/IV"], ["IV", "iv", "I/5", "VI7", "ii", "V7", "I", "V7"]],
            "Pre-Chorus": [["V7/ii", "ii", "#iidim7", "I/3", "IV", "#ivdim7", "I/5", "V7"]],
            "Chorus": [["vi", "vi", "III7", "III7", "III7", "III7", "vi", "vi"], ["IV", "IV", "I", "VI7", "II7", "V7", "I", "V7"]],
            "Bridge": [["i", "i", "V7", "V7", "V7", "V7", "i", "V7"]],
        },
        "minor": {
            "Intro": [["iv", "i", "V7", "i"]],
            "Verse": [["i", "i", "V7", "V7", "V7", "V7", "i", "I7"], ["iv", "iv", "i", "i", "bII", "V7", "i", "V7"]],
            "Pre-Chorus": [["V7/iv", "iv", "viidim7", "i/5", "bVI", "V7", "i", "V7"]],
            "Chorus": [["bIII", "bIII", "bVII7", "bVII7", "bVII7", "bVII7", "bIII", "V7"], ["I", "I", "V7", "V7", "V7", "V7", "I", "V7"]],
            "Bridge": [["bVI", "bVI", "iv", "iv", "V7", "V7", "i", "V7"]],
        },
    },
    # Cumbia: Dreiklangs-Pendel I–V7 / I–IV–V7, Moll: i–bVII–bVI–V7 und i–iv–V7
    "Cumbia": {
        "major": {
            "Intro": [["I", "V7", "V7", "I"]],
            "Verse": [["I", "V7", "V7", "I"], ["I", "IV", "V7", "I"]],
            "Pre-Chorus": [["IV", "V7", "IV", "V7"]],
            "Chorus": [["I", "IV", "V7", "I"], ["I", "V7", "IV", "V7"]],
            "Bridge": [["vi", "IV", "V7", "V7"]],
        },
        "minor": {
            "Intro": [["i", "bVII", "bVI", "V7"]],
            "Verse": [["i", "bVII", "bVI", "V7"], ["i", "iv", "V7", "i"]],
            "Pre-Chorus": [["iv", "V7", "iv", "V7"]],
            "Chorus": [["i", "iv", "bVII", "bIII", "bVI", "iv", "V7", "i"]],
            "Bridge": [["bVI", "bVII", "i", "V7"]],
        },
    },
}

SECTION_TARGET_BARS = {"Intro": 4, "Verse": 8, "Pre-Chorus": 4, "Chorus": 8, "Bridge": 4, "Outro": 4}


def _template_bars(tokens) -> float:
    total = 0.0
    for t in tokens:
        total += float(t.split("*", 1)[1]) if "*" in t else 1.0
    return total


# Schlussakkord des Outros je Stil (Dur, Moll)
OUTRO_END = {
    "Pop": ("Iadd9", "imadd9"), "Jazz": ("Imaj9", "im9"), "Blues": ("I9", "im9"), "Ballade": ("Iadd9", "imadd9"),
    "Bossa Nova": ("Imaj9", "im6"), "Fado": ("I", "i"), "Fusion": ("Imaj7#11", "im11"), "Neo-Soul": ("Imaj9", "im11"),
    "ECM": ("Isus2", "Isus2"), "Gospel": ("I", "im7"), "Samba": ("I69", "im6"), "Tango": ("I", "i"),
    "Milonga": ("I", "i"), "Salsa/Son": ("I", "i"), "Choro": ("I", "i"), "Cumbia": ("I", "i"),
}


def build_section_tokens(style: str, mode: str, section: str, rng: random.Random) -> list[str]:
    if section == "Outro":
        # Outro: Intro-Material (3 Takte) und gehaltener Schlussakkord auf der Tonika
        src = TEMPLATES[style][mode].get("Outro") or TEMPLATES[style][mode]["Intro"]
        pick = rng.choice(src)
        tokens: list[str] = []
        for tok in pick:
            if _template_bars(tokens) >= 3 - 1e-6:
                break
            tokens.append(tok)
        end = OUTRO_END.get(style, ("I", "i"))[0 if mode == "major" else 1]
        return tokens + [end]
    cands = TEMPLATES[style][mode][section]
    target = SECTION_TARGET_BARS[section]
    if style == "Blues" and section in ("Verse", "Chorus"):
        target = 12
    if style == "Blues" and section == "Bridge":
        target = 8
    tokens: list[str] = []
    last = None
    while _template_bars(tokens) < target - 1e-6:
        pool = [c for c in cands if c is not last] or cands
        if section == "Chorus" and last is not None and rng.random() < 0.5:
            pick = last  # Hook-Wiederholung im Refrain
        else:
            pick = rng.choice(pool)
        tokens.extend(pick)
        last = pick
    return tokens


# ============================================================================
# 3. VOICE LEADING – Gesetz der minimalen Stimmbewegung
# ============================================================================

def rh_pitch_classes(root: int, quality: str, bass: int) -> list[int]:
    """Wählt max. 4 Töne für die rechte Hand: Guide Tones (3, 7) > Tensions > Quinte > Grundton."""
    ivs = QUALITIES.get(quality, QUALITIES[""])
    if len(ivs) <= 4:
        pcs = []
        for iv in ivs:
            pc = (root + iv) % 12
            if pc not in pcs:
                pcs.append(pc)
        return pcs

    def prio(iv: int) -> int:
        if iv in (3, 4) or (iv in (2, 5) and iv < 12 and "sus" in quality):
            return 0
        if iv in (10, 11):
            return 1
        if iv >= 12 or iv == 9:
            return 2
        if iv in (6, 7, 8):
            return 3
        return 4  # Grundton

    ordered = sorted(ivs, key=prio)
    pcs: list[int] = []
    for iv in ordered:
        pc = (root + iv) % 12
        if pc not in pcs:
            pcs.append(pc)
        if len(pcs) == 4:
            break
    return pcs


def _rh_candidates(pcs: list[int], floor: int) -> list[tuple[int, ...]]:
    from itertools import permutations
    cands = set()
    for order in permutations(pcs):
        for start in range(max(RH_LOW, floor + 1), RH_LOW + 16):
            if start % 12 != order[0]:
                continue
            notes = [start]
            for pc in order[1:]:
                n = notes[-1] + 1
                while n % 12 != pc:
                    n += 1
                notes.append(n)
            if notes[-1] > RH_HIGH or notes[-1] - notes[0] > 14:
                continue
            cands.add(tuple(notes))
    return sorted(cands)


def _movement(prev: tuple[int, ...], cand: tuple[int, ...]) -> float:
    if len(prev) == len(cand):
        return float(sum(abs(a - b) for a, b in zip(sorted(prev), sorted(cand))))
    a = sum(min(abs(c - p) for p in prev) for c in cand)
    b = sum(min(abs(p - c) for c in cand) for p in prev)
    return (a + b) / 2.0


def choose_voicing(root: int, quality: str, bass: int, prev_rh, prev_bass, style: str):
    """Berechnet (LH, RH) als MIDI-Listen nach den Voice-Leading-Regeln."""
    # Linke Hand: Basston im Bereich C2–B2, möglichst nahe am vorherigen Basston
    b_opts = [n for n in range(BASS_LOW, BASS_HIGH + 1) if n % 12 == bass]
    b_opts += [n + 12 for n in b_opts if n + 12 <= 52]
    if prev_bass is None:
        low = min(b_opts, key=lambda n: abs(n - 43))
    else:
        low = min(b_opts, key=lambda n: (abs(n - prev_bass), abs(n - 43)))
    ivs = QUALITIES.get(quality, QUALITIES[""])
    sevenths = [iv for iv in ivs if iv in (10, 11)]
    if style in ("Jazz", "Bossa Nova", "Neo-Soul") and bass == root and sevenths and low + sevenths[0] <= 59:
        lh = [low, low + sevenths[0]]            # Shell-Voicing 1 + 7
    elif style in ("ECM", "Fusion") and low + 19 <= 59:
        lh = [low, low + 7, low + 14] if style == "ECM" else [low, low + 7]   # offene Quinten / Quinte + None
    elif style in ("ECM", "Fusion"):
        lh = [low, low + 7]
    elif style == "Ballade" and bass == root and low + 19 <= 59:
        lh = [low, low + 7, low + 12]            # Grundton, Quinte, Oktave (Arpeggio-tauglich)
    else:
        lh = [low, low + 12]                     # Grundton + Oktave
    floor = max(lh)

    pcs = rh_pitch_classes(root, quality, bass)
    cands = _rh_candidates(pcs, floor)
    if not cands:
        cands = _rh_candidates(pcs, 50)
    best, best_cost = None, 1e9
    for cand in cands:
        cost = 0.0
        mean = sum(cand) / len(cand)
        top = cand[-1]
        if prev_rh is None:
            cost += abs(mean - 66) + abs(top - 71) * 0.5
        else:
            cost += _movement(prev_rh, cand)
            leap = abs(top - prev_rh[-1])
            if leap > 4:                                   # Oberstimme: max. große Terz
                cost += (leap - 4) * 3.0
            max_move = max(min(abs(c - p) for p in prev_rh) for c in cand)
            if max_move > 4:                               # max. 1–2 Ganztonschritte je Stimme
                cost += (max_move - 4) * 2.0
            cost += abs(mean - 66) * 0.25                  # Drift begrenzen
            if prev_bass is not None:                      # Parallele Quinten/Oktaven Bass–Oberstimme
                iv_prev = (prev_rh[-1] - prev_bass) % 12
                iv_now = (top - low) % 12
                same_dir = (top - prev_rh[-1]) * (low - prev_bass) > 0
                if iv_prev == iv_now and iv_now in (0, 7) and same_dir:
                    cost += 6.0
        cost += sum(2.0 for n in cand if n < 60)           # Kernlage C4–G5 bevorzugen
        if cand[1] - cand[0] == 1 and cand[0] < 62:        # Tiefe Halbton-Reibung vermeiden
            cost += 3.0
        if cost < best_cost:
            best, best_cost = cand, cost
    rh = list(best) if best else [60 + p for p in pcs]
    return lh, rh


def apply_voice_leading(song: dict) -> None:
    prev_rh, prev_bass = None, None
    for sec in song["sections"]:
        for ch in sec["chords"]:
            lh, rh = choose_voicing(ch["root"], ch["quality"], ch["bass"], prev_rh, prev_bass, song["style"])
            ch["lh"], ch["rh"] = lh, rh
            prev_rh, prev_bass = tuple(rh), lh[0]


# ============================================================================
# 4. SONG-DATENMODELL & OFFLINE-HARMONIEGENERATOR
# ============================================================================

def new_song(style, tonic, mode, ts, bpm, language, theme, title) -> dict:
    return dict(title=title, style=style, tonic=tonic, mode=mode, ts=ts, bpm=int(bpm),
                language=language, theme=theme, source="Offline", concept="", sections=[])


def make_chord(root, quality, bass, degree, func, start, dur, key) -> dict:
    """key = (tonic, mode) für die Schreibweise des Akkordsymbols."""
    return dict(root=root, quality=quality, bass=bass, degree=degree, func=func,
                symbol=chord_symbol(root, quality, bass, False, key[0], key[1]), start=start, dur=dur, lh=[], rh=[])


# ----------------------------------------------------------------------------
# Übergangsakkorde: halbtaktige Durchgangs-/Approach-Akkorde vor dem nächsten Akkord
# ----------------------------------------------------------------------------
TRANSITION_WEIGHTS = {
    "Pop":        {"sec": 3, "bass": 3, "sus": 2},
    "Jazz":       {"sec": 3, "tri": 3, "ii": 2, "dim": 1},
    "Blues":      {"sec": 2, "dim": 3, "tri": 1},
    "Ballade":    {"bass": 4, "sus": 2, "sec": 1, "ii": 1},
    "Bossa Nova": {"tri": 3, "sec": 2, "ii": 2, "dim": 1},
    "Fado":       {"sec": 4, "bass": 1, "dim": 1},
    "Fusion":     {"plan": 3, "tri": 2, "sus": 3},
    "Neo-Soul":   {"plan": 3, "sec": 2, "ii": 2, "tri": 1},
    "ECM":        {"sus": 3, "bass": 3, "plan": 1},
    "Gospel":     {"dim": 3, "sec": 3, "bass": 2},
    "Samba":      {"sec": 3, "dim": 2, "ii": 2, "tri": 1},
    "Tango":      {"sec": 3, "dim": 3, "bass": 2},
    "Milonga":    {"sec": 3, "dim": 1},
    "Salsa/Son":  {"sec": 3, "ii": 2},
    "Choro":      {"dim": 4, "sec": 3, "bass": 2},
    "Cumbia":     {"sec": 2, "bass": 1},
}
TRANSITION_LABEL = {"sec": "V7/{t}", "tri": "subV7/{t}", "ii": "ii/{t}", "dim": "vii°7/{t}",
                    "plan": "chr./{t}", "sus": "Vsus/{t}"}


def _label(kind: str, tn: str) -> str:
    base = TRANSITION_LABEL[kind]
    if tn in ("I", "i"):
        return base.replace("/{t}", "")       # Ziel ist die Tonika: einfach "V7", "subV7" …
    return base.format(t=tn)


def _numeral_of(ch: dict, tonic: int) -> str:
    m = ROMAN_RE.match(ch.get("degree", ""))
    if m:
        return m.group(1) + m.group(2)
    m = ROMAN_RE.match(roman_from_chord(ch["root"], ch["quality"], tonic))
    return (m.group(1) + m.group(2)) if m else "I"


def _is_minorish(q: str) -> bool:
    return q.startswith("m") and not q.startswith("maj")


def transition_chord(kind: str, cur: dict, nxt: dict, song: dict, rng: random.Random):
    """Liefert (root, quality, bass, degree) des Übergangsakkords oder None."""
    style, tonic = song["style"], song["tonic"]
    t = nxt["root"]
    tn = _numeral_of(nxt, tonic)
    minor_target = _is_minorish(nxt["quality"]) or nxt["quality"] in ("dim", "m7b5")
    if kind == "sec":
        q = {"Jazz": "7b9" if minor_target else "13", "Bossa Nova": "7b9" if minor_target else "9",
             "Neo-Soul": "7#9" if minor_target else "13", "Gospel": "7b9" if minor_target else "7",
             "Blues": "9", "Fado": "7"}.get(style, "7")
        return (t + 7) % 12, q, (t + 7) % 12, _label(kind, tn)
    if kind == "tri":
        q = "7#11" if style in ("Jazz", "Fusion", "Bossa Nova") else "9"
        return (t + 1) % 12, q, (t + 1) % 12, _label(kind, tn)
    if kind == "ii":
        q = "m7b5" if minor_target else ("m9" if style in COLOR_TONE_STYLES else "m7")
        return (t + 2) % 12, q, (t + 2) % 12, _label(kind, tn)
    if kind == "dim":
        return (t - 1) % 12, "dim7", (t - 1) % 12, _label(kind, tn)
    if kind == "plan":
        step = 1 if rng.random() < 0.7 else -1     # chromatische Parallelverschiebung von oben/unten
        return (t + step) % 12, nxt["quality"], (t + step) % 12, _label(kind, tn)
    if kind == "sus":
        q = "9sus4" if style in COLOR_TONE_STYLES else "7sus4"
        return (t + 7) % 12, q, (t + 7) % 12, _label(kind, tn)
    if kind == "bass":
        # Durchgangs-Basston zwischen aktuellem und nächstem Basston (z. B. C – C/B – Am)
        a, b = cur["bass"], nxt["bass"]
        diff = (b - a) % 12
        scale = scale_pcs(song)
        if diff in (3, 4):
            cands = [(a + k) % 12 for k in (1, 2) if (a + k) % 12 in scale]
        elif diff in (8, 9):
            cands = [(a - k) % 12 for k in (1, 2) if (a - k) % 12 in scale]
        else:
            return None
        if not cands:
            return None
        nb = cands[-1] if diff in (3, 4) else cands[-1]
        base = cur["degree"].split("/")[0].split(">")[0]
        return cur["root"], cur["quality"], nb, f"{base} {'↗' if diff in (3, 4) else '↘'}"
    return None


def add_transitions(song: dict, density: float, rng: random.Random) -> int:
    """Teilt lange Akkorde: die letzten 2 Schläge (4/4) werden zum Übergangsakkord. Gibt Anzahl zurück."""
    if density <= 0:
        return 0
    bq = bar_quarters(song["ts"])
    half = {"4/4": 2.0, "3/4": 1.0, "6/8": 1.5, "5/4": 2.0, "7/8": 1.5}.get(song["ts"], bq / 2)
    weights = TRANSITION_WEIGHTS.get(song["style"], {"sec": 1})
    key = (song["tonic"], song["mode"])
    flat = [(si, ci) for si, sec in enumerate(song["sections"]) for ci in range(len(sec["chords"]))]
    inserts = []
    for idx, (si, ci) in enumerate(flat[:-1]):
        cur = song["sections"][si]["chords"][ci]
        nsi, nci = flat[idx + 1]
        nxt = song["sections"][nsi]["chords"][nci]
        if cur["dur"] < bq - 1e-6 or cur.get("passing"):
            continue
        if (cur["root"], cur["bass"]) == (nxt["root"], nxt["bass"]):
            continue
        if rng.random() > density:
            continue
        kinds = list(weights.keys())
        w = list(weights.values())
        res = None
        for _ in range(4):
            kind = rng.choices(kinds, weights=w)[0]
            # Ist der aktuelle Akkord schon die Dominante des Ziels, keine zweite Dominante davor
            if kind in ("sec", "sus") and (cur["root"] - nxt["root"]) % 12 == 7:
                continue
            res = transition_chord(kind, cur, nxt, song, rng)
            if res and (res[0], res[1], res[2]) not in ((cur["root"], cur["quality"], cur["bass"]),
                                                        (nxt["root"], nxt["quality"], nxt["bass"])):
                break
            res = None
        if res:
            inserts.append((si, ci, kind, res))
    for si, ci, kind, (root, q, bass, deg) in reversed(inserts):
        sec = song["sections"][si]
        cur = sec["chords"][ci]
        cur["dur"] -= half
        func = cur["func"] if kind == "bass" else "D"
        new = make_chord(root, q, bass, deg, func, cur["start"] + cur["dur"], half, key)
        new["passing"] = True
        sec["chords"].insert(ci + 1, new)
    return len(inserts)


def tokens_to_chords(song: dict, tokens: list[str]) -> tuple[list[dict], float]:
    """Stufen-Tokens -> Akkordliste. Halbe Takte folgen bei 5/4 und 7/8 der Taktgruppierung (3+2 / 2+2+3)."""
    key = (song["tonic"], song["mode"])
    bq = bar_quarters(song["ts"])
    t, chords = 0.0, []
    for tok in tokens:
        info = parse_roman_token(tok, song["tonic"])
        dur = info["factor"] * bq
        if song["ts"] in HALF_SPLIT and abs(info["factor"] - 0.5) < 1e-6:
            pos = t % bq
            dur = HALF_SPLIT[song["ts"]] if pos < 1e-6 else bq - pos
        chords.append(make_chord(info["root"], info["quality"], info["bass"], info["degree"], info["func"],
                                 t, dur, key))
        t += dur
    return chords, t


def generate_harmony_offline(song: dict, rng: random.Random, transitions: float = 0.0) -> None:
    bq = bar_quarters(song["ts"])
    song["sections"] = []
    for name in SECTION_NAMES:
        tokens = build_section_tokens(song["style"], song["mode"], name, rng)
        chords, t = tokens_to_chords(song, tokens)
        song["sections"].append(dict(name=name, chords=chords, bars=int(round(t / bq)),
                                     melody=[], lines=[]))
    add_transitions(song, transitions, rng)
    apply_voice_leading(song)


def section_length(sec: dict) -> float:
    if not sec["chords"]:
        return 0.0
    last = sec["chords"][-1]
    return last["start"] + last["dur"]


def chord_at(sec: dict, t: float) -> dict:
    for ch in sec["chords"]:
        if ch["start"] - 1e-6 <= t < ch["start"] + ch["dur"] - 1e-6:
            return ch
    return sec["chords"][-1] if t >= 0 else sec["chords"][0]


# ============================================================================
# 5. LYRIC & MELODY WRITER – Offline-Textbausteine mit Betonungszeichen
# ============================================================================
# Notation: Silben durch "-" getrennt, betonte Silbe mit vorangestelltem "'".

LYRIC_BANK = {
    "Hochdeutsch": {
        "themes": ["Sehnsucht", "Heimweh", "Sommer", "Freiheit", "Fernweh"],
        "verse": [
            ("'Mor-gens 'liegt der 'Ne-bel 'still", "'Ü-ber 'al-lem, 'was ich 'will"),
            ("'Dei-ne 'Stim-me 'klingt noch 'nach", "'Hält mich 'nachts im 'Dun-keln 'wach"),
            ("Ich 'geh die 'Stra-ße ent-'lang", "Und 'hör den 'al-ten 'Klang"),
            ("Die 'Stadt ver-'liert ihr 'Licht", "Doch 'du ver-'gisst mich 'nicht"),
            ("'Zwi-schen 'Licht und 'Schat-ten 'stehn", "'Bil-der, 'die wir 'nie mehr 'sehn"),
            ("Der 'Re-gen 'malt am 'Fens-ter-'glas", "Ein 'Bild von 'uns, das 'ich ver-'gaß"),
        ],
        "pre": [
            ("Und 'je-der 'Schritt", "'Nimmt mich 'mit"),
            ("'Spürst du, 'wie es 'steigt", "'Was die 'Nacht ver-'schweigt"),
            ("'Hal-te 'mich, 'hal-te 'fest", "'Was uns 'nie-mals 'lässt"),
        ],
        "hooks": ["{T}, 'bleib bei 'mir", "'Nur {T} 'trägt mich 'heim", "{T} – 'hier und 'jetzt"],
        "chorus": [
            ("Wir 'flie-gen 'hoch, so 'weit es 'geht", "Bis 'dass der 'Mor-gen 'vor uns 'steht"),
            ("'Ich lass dich 'nie mehr 'los", "Das Ge-'fühl ist 'viel zu 'groß"),
            ("'Hör mein 'Herz, es 'schlägt für 'dich", "'Halt mich 'fest und 'lie-be 'mich"),
        ],
        "bridge": [
            ("Und 'wenn die 'Welt sich 'wei-ter-'dreht", "Bleibt 'das, was 'zwi-schen 'uns be-'steht"),
            ("'Ir-gend-'wann ver-'stehst du 'mich", "'Ir-gend-'wann ver-'steh auch 'ich"),
        ],
        "titles": ["Zwischen Licht und Schatten", "Nebel über der Stadt", "Bleib bei mir",
                   "Spuren im Regen", "Hier und jetzt"],
    },
    "Schweizerdeutsch (Mundart)": {
        "themes": ["Heiweh", "Summer", "Fernweh", "Freiheit", "Sehnsucht"],
        "verse": [
            ("Am 'Mor-ge 'liit de 'Ne-bel 'still", "'Ü-ber 'al-lem, 'wo-n-i 'will"),
            ("'Di-ni 'Stimm, die 'klingt no 'na", "'I ghör 'si no 'jetzt grad 'da"),
            ("'I lauf am 'See ent-'lang", "Und 'ghör de 'al-ti 'Klang"),
            ("'D'Stadt ver-'lüürt ihr 'Liecht", "Doch 'du bisch 'mis Ge-'sicht"),
            ("'Zwü-sched 'Liecht und 'Schat-te 'stah", "'Bil-der, 'wo mer 'nüm-me 'hä"),
            ("De 'Re-ge 'malt as 'Fens-ter-'glas", "Es 'Bild vo 'üs, wo 'i ver-'gass"),
        ],
        "pre": [
            ("Und 'je-de 'Schritt", "'Nimmt mi 'mit"),
            ("'Gspürsch du, 'wie's 'stiigt", "'Was d'Nacht ver-'schwiigt"),
            ("'Häb mi, 'häb mi 'fescht", "Das 'isch das 'Bescht"),
        ],
        "hooks": ["{T}, 'bliib bi 'mir", "'Nur {T} 'treit mi 'hei", "{T} – 'da und 'jetzt"],
        "chorus": [
            ("Mir 'flü-ged 'hoch, so 'wiit es 'gaht", "Bis 'dass de 'Mor-ge 'vor-n-is 'staht"),
            ("'I lah di 'nie meh 'los", "Das 'Gfühl isch 'eifach 'gross"),
            ("'Los, mis 'Herz, es 'schlaht für 'di", "'Häb mi 'fescht, du 'ghörsch zu 'mir"),
        ],
        "bridge": [
            ("Und 'wenn sich 'd'Wält no 'wii-ter-dräiht", "Blibt 'das, was 'zwü-sched 'üs be-'staht"),
            ("'Ir-gend-'wänn ver-'stahsch du 'mi", "'Ir-gend-'wänn bin 'i de-'bii"),
        ],
        "titles": ["Bliib bi mir", "Nebel am See", "Da und jetzt", "Heiweh", "Zwüsched Liecht und Schatte"],
    },
    "Englisch": {
        "themes": ["Freedom", "Summer", "Home", "Tonight", "Paper Hearts"],
        "verse": [
            ("The 'mor-ning 'fog is 'ly-ing 'still", "A-'cross the 'roofs and 'o-ver the 'hill"),
            ("Your 'voice is 'ech-o-ing 'in my 'head", "The 'things we 'did, the 'words we 'said"),
            ("I 'walk a-'long the 'emp-ty 'street", "And 'hear the 'rhy-thm 'of my 'feet"),
            ("The 'ci-ty 'lights be-'gin to 'fade", "But 'I re-'mem-ber 'what we 'made"),
            ("Be-'tween the 'light and 'sha-dow's 'line", "I 'still can 'feel your 'hand in 'mine"),
        ],
        "pre": [
            ("And 'ev-ery 'night", "I 'hold on 'tight"),
            ("Can you 'feel it 'rise", "'Burn-ing 'in our 'eyes"),
        ],
        "hooks": ["{T}, 'stay with 'me", "'On-ly {T} 'takes me 'home", "{T}, 'here and 'now"],
        "chorus": [
            ("We're 'fly-ing 'high a-'bove the 'sea", "Un-'til the 'mor-ning 'sets us 'free"),
            ("I'll 'nev-er 'let you 'go", "This 'feel-ing 'tells me 'so"),
            ("'Hear my 'heart, it 'beats for 'you", "'Ev-ery-'thing I 'say is 'true"),
        ],
        "bridge": [
            ("And 'when the 'world keeps 'turn-ing 'round", "We'll 'find our 'way to 'hal-lowed 'ground"),
            ("'Some-day 'you will 'un-der-'stand", "'Some-day 'I will 'take your 'hand"),
        ],
        "titles": ["Here and Now", "Stay With Me", "City Lights", "Between the Lines", "Morning Fog"],
    },
}

UNSTRESSED_WORDS = {"der", "die", "das", "den", "dem", "des", "ein", "eine", "und", "the", "a", "an",
                    "and", "of", "to", "in", "de", "d'", "es", "e", "mit", "im", "am", "zu"}
VOWELS = "aeiouäöüyAEIOUÄÖÜY"


def syllabify_word(word: str) -> list[str]:
    """Naive Silbentrennung (für frei eingegebene Themen-Stichwörter)."""
    groups = [(m.start(), m.end()) for m in re.finditer(f"[{VOWELS}]+", word)]
    if len(groups) <= 1:
        return [word]
    cuts = []
    for (s1, e1), (s2, _e2) in zip(groups, groups[1:]):
        cluster = e1, s2
        n = cluster[1] - cluster[0]
        if n <= 1:
            cuts.append(cluster[0])
        else:
            cuts.append(cluster[0] + 1 if n == 2 else cluster[0] + n - 2)
    parts, last = [], 0
    for c in cuts:
        parts.append(word[last:c])
        last = c
    parts.append(word[last:])
    return [p for p in parts if p]


def theme_to_marked(theme: str) -> str:
    words = []
    for w in theme.split():
        syl = syllabify_word(w)
        if w.lower() in UNSTRESSED_WORDS:
            words.append("-".join(syl))
        else:
            words.append("'" + "-".join(syl))
    return " ".join(words) if words else "'Lie-be"


def parse_marked_line(line: str) -> list[dict]:
    """"'Zwi-schen 'Licht" -> [{text:'Zwi-', stressed:True}, {text:'schen', ...}, ...]"""
    syls = []
    for word in line.split():
        if word in ("–", "-", "—"):
            continue
        parts = word.split("-")
        parts = [p for p in parts if p != ""]
        for i, p in enumerate(parts):
            stressed = p.startswith("'") and len(p) > 1
            text = p[1:] if stressed else p
            if i < len(parts) - 1:
                text += "-"
            syls.append(dict(text=text, stressed=stressed))
    if syls and not any(s["stressed"] for s in syls):
        syls[0]["stressed"] = True
    return syls


def plain_line(line: str) -> str:
    return line.replace("'", "").replace("-", "").replace(" – ", " – ").strip()


def plain_line_keep_apostrophes(line: str) -> str:
    # Mundart-Apostrophe (d'Stadt) erhalten: nur Betonungszeichen am Silbenanfang entfernen
    out = re.sub(r"(^|[\s\-])'", r"\1", line)
    out = re.sub(r"(?<=\w)-(?=\w)", "", out)
    return out


def offline_lyrics(song: dict, rng: random.Random) -> dict[str, list[str]]:
    bank = LYRIC_BANK.get(song["language"], LYRIC_BANK["Hochdeutsch"])
    theme = song["theme"].strip() or rng.choice(bank["themes"])
    t_marked = theme_to_marked(theme)
    out: dict[str, list[str]] = {}
    verse_pairs = rng.sample(bank["verse"], k=len(bank["verse"]))
    hook = rng.choice(bank["hooks"]).replace("{T}", t_marked)
    for sec in song["sections"]:
        name = sec["name"]
        n_lines = max(1, sec["bars"] // 2)
        if name == "Intro":
            out[name] = []
            continue
        lines: list[str] = []
        if name == "Verse":
            for pair in verse_pairs:
                lines.extend(pair)
        elif name == "Pre-Chorus":
            lines.extend(rng.choice(bank["pre"]))
        elif name == "Chorus":
            pair = rng.choice(bank["chorus"])
            lines = [hook, pair[0], hook, pair[1]]
        elif name == "Bridge":
            for pair in rng.sample(bank["bridge"], k=len(bank["bridge"])):
                lines.extend(pair)
        elif name == "Outro":
            lines = [hook] * n_lines                  # Ausklang mit der Refrain-Hook
        while len(lines) < n_lines:
            lines.extend(lines[: n_lines - len(lines)])
        if name == "Verse":
            rest = lines[n_lines:] or lines
            while len(rest) < n_lines:
                rest = rest + rest
            out["Verse 2"] = rest[:n_lines]           # zweite Strophe (gleiche Melodie, neuer Text)
        out[name] = lines[:n_lines]
    return out


# ----------------------------------------------------------------------------
# Prosodie-Ausrichtung: betonte Silben auf schwere Zählzeiten
# ----------------------------------------------------------------------------

def strong_slot_levels(ts: str, line_q: float) -> list[list[float]]:
    bq = bar_quarters(ts)
    bars = int(round(line_q / bq))
    if ts in METER_GROUPS:                                   # 5/4 (3+2), 7/8 (2+2+3)
        groups = METER_GROUPS[ts]
        lv1 = [b * bq for b in range(bars)]
        lv2 = [b * bq + o for b in range(bars) for o in (groups[0][0], groups[-1][0])]
        lv3 = [b * bq + o for b in range(bars) for o, _l in groups] if ts == "7/8" else \
              [b * bq + x for b in range(bars) for x in range(int(bq))]
    elif ts == "4/4":
        lv1 = [b * 4.0 for b in range(bars)]
        lv2 = [b * 4.0 + x for b in range(bars) for x in (0, 2)]
        lv3 = [b * 4.0 + x for b in range(bars) for x in (0, 1, 2, 3)]
    elif ts == "3/4":
        lv1 = [b * 3.0 for b in range(bars)]
        lv2 = [b * 3.0 + x for b in range(bars) for x in (0, 2)]
        lv3 = [b * 3.0 + x for b in range(bars) for x in (0, 1, 2)]
    else:  # 6/8
        lv1 = [b * 3.0 for b in range(bars)]
        lv2 = [b * 3.0 + x for b in range(bars) for x in (0, 1.5)]
        lv3 = [b * 3.0 + x for b in range(bars) for x in (0, 1.0, 1.5, 2.5)]
    lv4 = [x * 0.5 for x in range(int(line_q * 2))]
    return [lv1, lv2, lv3, lv4]


def align_syllables(syls: list[dict], ts: str, line_q: float, rhythm: str = "Gerade",
                    rng: random.Random | None = None) -> list[tuple[float, dict]]:
    """Gibt [(Einsatz relativ zum Zeilenbeginn, Silbe)] zurück; Auftakte dürfen negativ sein.

    rhythm: "Gerade" (betonte Silben exakt auf schweren Zählzeiten), "Synkopiert" (Antizipation um
    eine Achtel), "Laid-back" (Einsätze eine Achtel später), "Lang-kurz" (punktierte Figuren).
    """
    rng = rng or random.Random()
    if not syls:
        return []
    first_stress = next(i for i, s in enumerate(syls) if s["stressed"])
    anacrusis = syls[:first_stress]
    feet: list[list[dict]] = []
    for s in syls[first_stress:]:
        if s["stressed"] or not feet:
            feet.append([s])
        else:
            feet[-1].append(s)
    k = len(feet)
    slots = None
    for lv in strong_slot_levels(ts, line_q):
        if len(lv) >= k:
            slots = [lv[int(i * len(lv) / k)] for i in range(k)]
            break
    if slots is None:
        slots = [i * line_q / k for i in range(k)]
    result: list[tuple[float, dict]] = []
    for j, s in enumerate(anacrusis):
        result.append((-(len(anacrusis) - j) * 0.5, s))
    last_t = result[-1][0] if result else -10.0
    for i, foot in enumerate(feet):
        start = slots[i]
        end = slots[i + 1] if i + 1 < k else line_q - 0.5
        n = len(foot)
        if rhythm == "Synkopiert" and i > 0 and rng.random() < 0.6 and start - 0.5 > last_t + 0.25:
            start -= 0.5                                   # Antizipation: Betonung kommt eine Achtel früher
        elif rhythm == "Laid-back" and end - (start + 0.5) >= n * 0.5:
            start += 0.5                                   # hinter dem Beat
        avail = max(0.25, end - start)
        if rhythm == "Lang-kurz" and n >= 2 and avail >= 0.75 + (n - 1) * 0.25:
            times = [start] + [start + 0.75 + (j - 1) * 0.25 for j in range(1, n)]
        else:
            step = 0.5
            if n * 0.5 > avail:
                step = 0.25 if n * 0.25 <= avail else avail / n
            times = [start + j * step for j in range(n)]
        for t, s in zip(times, foot):
            result.append((t, s))
            last_t = t
    return result


def make_variant(rng: random.Random, contour: str = "Zufall", rhythm: str = "Zufall") -> dict:
    """Zufällige, aber reproduzierbare Melodie-Variante (Kontur, Rhythmik, Lage, Sprungfreude)."""
    return dict(contour=contour, rhythm=rhythm, shift=rng.choice([-2, -1, 0, 0, 1, 2, 3]),
                leap_w=rng.uniform(0.4, 0.75), noise=rng.uniform(0.8, 2.0))


def contour_offset(kind: str, frac: float) -> float:
    frac = max(0.0, min(1.0, frac))
    if kind == "Aufsteigend":
        return -2 + 6 * frac
    if kind == "Absteigend":
        return 4 - 6 * frac
    if kind == "Wellen":
        return 3 * math.sin(2 * math.pi * frac)
    return 4 * math.sin(math.pi * frac)                   # Bogen


# ----------------------------------------------------------------------------
# Melodie-Komposition passend zur harmonischen Spannung
# ----------------------------------------------------------------------------
REGISTER = {
    "Verse": (62, 74, 67),
    "Pre-Chorus": (64, 77, 70),
    "Chorus": (67, 81, 74),
    "Bridge": (62, 79, 71),
    "Intro": (64, 76, 69),
    "Outro": (62, 76, 68),
}


def scale_pcs(song: dict) -> list[int]:
    base = MAJOR_SCALE if song["mode"] == "major" else MINOR_SCALE
    return [(song["tonic"] + s) % 12 for s in base]


def scale_step(p: int, direction: int, pcs: list[int]) -> int:
    n = p + direction
    while n % 12 not in pcs:
        n += direction
    return n


def chord_tone_options(ch: dict, song: dict, lo: int, hi: int, rng: random.Random, line_end: bool):
    ivs = QUALITIES.get(ch["quality"], QUALITIES[""])
    root = ch["root"]
    pcs = {(root + iv) % 12: iv for iv in ivs}
    style = song["style"]
    if style in COLOR_TONE_STYLES and not line_end:
        if (root + 2) % 12 not in pcs and (root + 1) % 12 not in pcs and (root + 3) % 12 not in pcs:
            pcs[(root + 2) % 12] = 14     # 9 als Farbton
    if (style == "Blues" and not line_end and rng.random() < 0.5) or \
            (style in ("Gospel", "Neo-Soul") and not line_end and rng.random() < 0.2):
        pcs.setdefault((song["tonic"] + 3) % 12, 15)   # Blue Note b3
        pcs.setdefault((song["tonic"] + 10) % 12, 10)  # Blue Note b7
    prefer = set()
    if ch["func"] == "T":
        prefer = {0, 4, 3, 7}
    elif ch["func"] == "D":
        prefer = {4, 3, 10, 11, 5}
    else:
        prefer = {0, 4, 3, 7, 9}
    if line_end:
        prefer = {0, 4, 3} if ch["func"] == "T" else prefer
    opts = []
    for n in range(lo, hi + 1):
        iv = pcs.get(n % 12)
        if iv is None:
            continue
        opts.append((n, (iv % 12) in prefer or iv in prefer))
    return opts


def compose_melody_for_section(song: dict, sec_idx: int, lines, rng: random.Random,
                               prev_pitch: int | None, variant: dict | None = None) -> tuple[list[dict], int | None]:
    """lines: markierte Textzeilen ("'Zwi-schen 'Licht") oder bereits zerlegte Silbenlisten."""
    sec = song["sections"][sec_idx]
    bq = bar_quarters(song["ts"])
    variant = variant or dict(contour="Bogen", rhythm="Gerade", shift=0, leap_w=0.55, noise=1.2)
    syl_lines = [parse_marked_line(l) if isinstance(l, str) else l for l in lines]
    syl_lines = [l for l in syl_lines if l]
    bars_per_line = max(1, sec["bars"] // max(1, len(syl_lines))) if syl_lines else 2
    line_q = min(2, bars_per_line) * bq if len(syl_lines) * 2 <= sec["bars"] else bars_per_line * bq
    lo, hi, center = REGISTER.get(sec["name"], (62, 77, 69))
    center = max(lo + 2, min(hi - 2, center + variant.get("shift", 0)))
    pcs_scale = scale_pcs(song)
    total = section_length(sec)
    prev_sec = song["sections"][sec_idx - 1] if sec_idx > 0 else None

    def chord_for(t):
        if t < 0 and prev_sec is not None:
            return chord_at(prev_sec, section_length(prev_sec) + t)
        return chord_at(sec, max(0.0, t))

    notes: list[dict] = []
    line_ends: list[float] = []
    line_kinds = []
    for li, syls in enumerate(syl_lines):
        line_start = li * line_q
        if line_start >= total - 1e-6:
            break
        rhythm = variant.get("rhythm", "Gerade")
        if rhythm == "Zufall":
            rhythm = rng.choice(RHYTHMS[1:])
        contour = variant.get("contour", "Bogen")
        if contour == "Zufall":
            contour = rng.choice(CONTOURS[1:])
        line_kinds.append(contour)
        placed = align_syllables(syls, song["ts"], line_q, rhythm, rng)
        if li == 0 and prev_sec is None:
            placed = [(max(0.0, t), s) for t, s in placed]
        for t, s in placed:
            notes.append(dict(start=line_start + t, dur=0.5, midi=0, syl=s["text"],
                              stressed=s["stressed"], line=li))
        line_ends.append(line_start + line_q)
    notes.sort(key=lambda n: n["start"])
    # Überlappungen bei Auftakten beseitigen
    cleaned: list[dict] = []
    for n in notes:
        if cleaned and n["start"] <= cleaned[-1]["start"] + 0.2:
            n["start"] = cleaned[-1]["start"] + 0.25
        cleaned.append(n)
    notes = cleaned
    if not notes:
        return [], prev_pitch

    # Pass 1: betonte Silben auf Akkordtöne
    pitch = prev_pitch if prev_pitch is not None else center - 2
    stressed_idx = [i for i, n in enumerate(notes) if n["stressed"]]
    for k, i in enumerate(stressed_idx):
        n = notes[i]
        is_line_end = (k + 1 == len(stressed_idx)) or notes[stressed_idx[k + 1]]["line"] != n["line"]
        # Phrasenbogen: Anstieg zur Zeilenmitte, Rückkehr zum Zeilenende
        frac = (n["start"] - n["line"] * line_q) / line_q
        kind = line_kinds[n["line"]] if n["line"] < len(line_kinds) else "Bogen"
        local_center = center + int(round(contour_offset(kind, frac)))
        if n["line"] % 2 == 1:
            local_center -= 2                          # Antwortphrase etwas tiefer
        if sec["name"] == "Chorus" and k % 4 == 0:
            local_center += 3                          # Hook: höchste Töne des Songs
        if sec["name"] == "Pre-Chorus":
            local_center = center - 2 + int(6 * k / max(1, len(stressed_idx)))  # ansteigend
        ch = chord_for(n["start"])
        opts = chord_tone_options(ch, song, lo, hi, rng, is_line_end)
        if not opts:
            n["midi"] = pitch
            continue
        best, best_score = None, 1e9
        for p, pref in opts:
            leap = abs(p - pitch)
            score = leap * variant.get("leap_w", 0.55) + abs(p - local_center) * 0.6 + (0 if pref else 2.5)
            if leap > 9:
                score += 6
            if leap == 0:
                score += 1.6
            if song["style"] in ("Ballade", "Fado") and sec["name"] == "Chorus" and k % 4 == 0 and leap in (8, 9, 12):
                score -= 3                              # ausdrucksstarker Sext-/Oktavsprung
            score += rng.random() * variant.get("noise", 1.2)
            if score < best_score:
                best, best_score = p, score
        pitch = best
        n["midi"] = pitch

    # Pass 2: unbetonte Silben stufenweise (Durchgangs-/Wechselnoten)
    def fill(a_pitch, b_pitch, count):
        res = []
        p = a_pitch
        for j in range(count):
            if b_pitch is None:
                direction = -1 if j % 2 == 0 else 1
            elif b_pitch > p:
                direction = 1
            elif b_pitch < p:
                direction = -1
            else:
                direction = 1 if j % 2 == 0 else -1
            remaining = count - j
            if b_pitch is not None and abs(b_pitch - p) <= 1 and remaining > 1:
                direction = 1 if j % 2 == 0 else -1
            p = scale_step(p, direction, pcs_scale)
            p = max(lo - 2, min(hi + 1, p))
            res.append(p)
        return res

    i = 0
    while i < len(notes):
        if notes[i]["stressed"]:
            i += 1
            continue
        j = i
        while j < len(notes) and not notes[j]["stressed"]:
            j += 1
        prev_p = notes[i - 1]["midi"] if i > 0 else (prev_pitch or center)
        next_p = notes[j]["midi"] if j < len(notes) else None
        if i == 0 and next_p is not None:
            # Auftakt: von unten stufenweise anlaufen
            start_p = next_p
            ps = []
            for _ in range(j - i):
                start_p = scale_step(start_p, -1, pcs_scale)
                ps.append(start_p)
            ps.reverse()
        else:
            ps = fill(prev_p, next_p, j - i)
        for k2, p in enumerate(ps):
            notes[i + k2]["midi"] = p
        i = j

    # Dauern: bis zur nächsten Note, Zeilenende mit Atempause
    for idx, n in enumerate(notes):
        line_end = (n["line"] + 1) * line_q
        nxt = notes[idx + 1]["start"] if idx + 1 < len(notes) else min(total, line_end)
        if idx + 1 < len(notes) and notes[idx + 1]["line"] != n["line"]:
            nxt = min(nxt, line_end - 0.25)
            n["dur"] = max(0.25, min(nxt - n["start"], 3.0))
        else:
            n["dur"] = max(0.25, nxt - n["start"])
        n["dur"] = round(n["dur"] * 4) / 4.0 or 0.25

    # Schlusston des Refrains/der Strophe in Richtung Tonika ziehen
    last = notes[-1]
    ch = chord_for(last["start"])
    if ch["func"] == "T":
        cands = [p for p in range(lo, hi + 1) if p % 12 in (song["tonic"], (ch["root"] + 4) % 12, ch["root"])]
        if cands:
            last["midi"] = min(cands, key=lambda p: abs(p - last["midi"]))
    for n in notes:
        n["midi"] = int(max(MEL_LOW, min(MEL_HIGH, n["midi"])))
        n.pop("line", None)
    return notes, notes[-1]["midi"]


def generate_lyrics_melody_offline(song: dict, rng: random.Random, variant: dict | None = None) -> None:
    lyrics = offline_lyrics(song, rng)
    prev_pitch = None
    for si, sec in enumerate(song["sections"]):
        lines = lyrics.get(sec["name"], [])
        sec["lines"] = [plain_line_keep_apostrophes(l) for l in lines]
        sec["syl_lines"] = [parse_marked_line(l) for l in lines]
        sec["lines2"] = [plain_line_keep_apostrophes(l) for l in lyrics.get("Verse 2", [])] if sec["name"] == "Verse" else []
        if not lines:
            sec["melody"] = []
            continue
        sec["melody"], prev_pitch = compose_melody_for_section(song, si, sec["syl_lines"], rng, prev_pitch,
                                                               variant)


def syl_lines_from_melody(sec: dict) -> list[list[dict]]:
    """Rekonstruiert Silbenzeilen aus einer vorhandenen Melodie (Zeilenwechsel bei Pausen/Zeilenlänge)."""
    if sec.get("syl_lines"):
        return sec["syl_lines"]
    lines, cur = [], []
    n_target = max(1, len(sec.get("lines", [])))
    per_line = max(1, len(sec["melody"]) // n_target)
    for n in sec["melody"]:
        cur.append(dict(text=n["syl"], stressed=bool(n.get("stressed"))))
        if len(cur) >= per_line and len(lines) < n_target - 1 and not n["syl"].endswith("-"):
            lines.append(cur)
            cur = []
    if cur:
        lines.append(cur)
    for l in lines:
        if not any(x["stressed"] for x in l):
            l[0]["stressed"] = True
    return lines


def regenerate_melody_offline(song: dict, rng: random.Random, variant: dict) -> None:
    """Nur die Melodie neu: Text, Silben und Betonungen bleiben, Rhythmus und Tonhöhen werden neu gesetzt."""
    prev_pitch = None
    for si, sec in enumerate(song["sections"]):
        syl = syl_lines_from_melody(sec)
        if not syl:
            sec["melody"] = []
            continue
        sec["syl_lines"] = syl
        sec["melody"], prev_pitch = compose_melody_for_section(song, si, syl, rng, prev_pitch, variant)


def offline_title(song: dict, rng: random.Random) -> str:
    bank = LYRIC_BANK.get(song["language"], LYRIC_BANK["Hochdeutsch"])
    if song["theme"].strip():
        return song["theme"].strip().title() if song["language"] == "Englisch" else song["theme"].strip()
    return rng.choice(bank["titles"])


# ============================================================================
# 6. GEMINI-ANBINDUNG (google-genai, strukturierte JSON-Ausgabe)
# ============================================================================

SYSTEM_INSTRUCTION = """Du bist ein erfahrener Songwriter, Musiktheoretiker, Klavier-Arrangeur und Top-Line-Spezialist.
Du antwortest ausschließlich mit JSON gemäß dem vorgegebenen Schema.

HARMONIE (Piano Songwriter Engine):
- Erstelle dramaturgisch abgestimmte Akkordfolgen für Intro, Verse, Pre-Chorus, Chorus und Bridge.
  Keine monotone Wiederholung derselben 4 Akkorde im ganzen Song; harmonische Steigerung zum Refrain.
- Pop: add9, sus2/sus4, maj7, m7, Slash-Chords; Verse ruhig (vi–IV–I–V), Pre-Chorus Spannungsaufbau zu V/Vsus4,
  Chorus kraftvolle Auflösung auf I/IV, Bridge Kontrast (iii, vi, bVII, iv).
- Jazz: Vierklänge mit Tensions (maj9, m9, m11, 7b9, 7#9, 7#11, 7b13, m7b5); ii–V–I, ii7b5–V7alt–im7,
  Tritonus-Substitution (bII7), Zwischendominanten, Turnarounds.
- Blues: Dominantseptakkorde auf I, IV, V; 12-Takt-Schema (Quick Change erlaubt), #IVdim7, Turnaround I–VI–ii–V.
- Ballade: 60–80 BPM, add9, maj7, sus4→3, Umkehrungen mit Terz im Bass, ansteigende Basslinie im Pre-Chorus,
  Borrowed Chords (iv, bVI) im Refrain.
- Bossa Nova: maj7/m7/m6/9/13, II7 (Doppeldominante), Tritonus-Substitution, chromatische Abwärtsbewegungen.
- Fado: Moll-Tonika mit V7 und iv (fado menor), Wechsel in die Variante (Dur) im Refrain (fado maior), neapolitanischer bII.
- Fusion: modale Mischklänge statt Kadenzen, maj7#11 auf bIII/bVI/bVII/bII, 9sus4, m11, 7#9, 7alt, Slash-Chords (D/C), maj7#5.
- Neo-Soul: m9/maj9/m11/13-Klänge, Abgänge IVmaj9–iii9–ii9–Imaj9, Moll-Subdominante iv9, chromatisches Planing (ii9–bii9–I),
  VI7#9, V9sus4, entspannte Laid-back-Feel.
- ECM: modal und schwebend (Dorisch/Lydisch/Äolisch), Orgelpunkte, Slash-Akkorde über liegendem Bass (D/C, Bb/C),
  sus2/sus4/9sus4, maj7#11, m11, offene Quinten; kaum Dominant-Kadenzen.
- Gospel: Plagalwendungen IV–I und iv6, #IVdim7-Durchgänge, I/5, Zwischendominanten (VI7, III7), IV/V, I7/3.
- Samba: Vierklänge mit Zwischendominanten-Ketten (V7/ii), VI7b9-Turnarounds, iv6, II7; synkopierte 2/4-Phrasierung.
- Tango: Moll mit harmonischer Dominante, Neapolitaner bII, verminderte Durchgänge, Wechsel nach Dur/Parallele im Refrain.
- Milonga: schlichte Tonika-Dominant-Pendel im Habanera-Rhythmus (3-3-2).
- Salsa/Son: Largo mit I–V7, Montuno-Vamps I–IV–V7–IV, Mambo-Teil mit ii–V; Moll: andalusische Kadenz i–bVII–bVI–V7.
- Choro: funktional, Zwischendominanten und verminderte Septakkorde, Rondo-Form, Modulation in die Parallele.
- Cumbia: Dreiklangs-Pendel I–V7 / I–IV–V7, Moll i–bVII–bVI–V7.
- Outro: Ausklang mit Intro- oder Refrain-Material, letzter Takt auf der Tonika (gehalten).
- Akkordsymbole international schreiben (C, Cm7, Bbmaj7, F#m7b5, G7b9, Eb/G). Gib zusätzlich die Stufe (z. B. Imaj7, V7/ii, I/3) an.
- Dauer jedes Akkords in Vierteln ("beats"); ein 4/4-Takt = 4, 3/4 = 3, 6/8 = 3, 5/4 = 5 (Gruppierung 3+2),
  7/8 = 3.5 Viertel (Gruppierung 2+2+3 Achtel). Akkordwechsel bei ungeraden Takten auf Gruppengrenzen legen.
  Ganze Takte füllen. Intro 4 Takte, Verse 8, Pre-Chorus 4, Chorus 8, Bridge 4–8, Outro 4 (Blues: Verse/Chorus 12 Takte).
- "form": Ablauf der Teile als Liste (z. B. Intro, Verse, Pre-Chorus, Chorus, Verse, Pre-Chorus, Chorus, Bridge, Chorus, Outro),
  orientiert an gängigen Formen (Verse-Chorus, AABA, Rondo, Blues-Chorusse, Montuno …). Wiederholte Teile haben dieselben Akkorde.

TEXT & MELODIE (Lyric & Melody Writer):
- Tonika (I/vi) = Auflösung, Kernaussagen/Songtitel; Melodie auf 1, 3, 5. Subdominante (IV/ii) = Bewegung, Erzählung.
  Dominante (V/V7) = Spannung, offene Frage; Leitton (7) oder Septime. Tensions/Borrowed Chords = emotionale Schlüsselmomente.
- Prosodie: betonte Silben (Wortstämme, Inhaltswörter) auf schwere Zählzeiten (1 und 3 im 4/4, 1 im 3/4, 1 und 4 im 6/8, 1 und 4 im 5/4, 1 und 5 (Achtel) im 7/8)
  und auf Akkordwechsel; Artikel/Präpositionen als Auftakt.
- Verse: mehr Silben, enge Intervalle, mittlere Lage. Pre-Chorus: kürzere Phrasen, ansteigend.
  Chorus: weniger Silben, längere Noten, Hook-Wiederholung, höchste Töne (Terz bis Quinte über der Strophe). Bridge: Perspektivwechsel.
- Stil: Pop = bildhafte Alltagssprache, Off-Beat-Phrasierung; Jazz/Bossa = poetisch, Melodietöne auf 9/11/13, laid-back;
  Blues = erdige Sprache, Call & Response, Blue Notes b3/b5/b7; Ballade/Fado = intime Ich-Perspektive, Legato, Sext-/Oktavsprünge an Höhepunkten.
- Intro ist instrumental (keine Textzeilen). Jede Textzeile umfasst 2 Takte.
- Jede Melodienote: "syllable" (Silbe mit Bindestrich, wenn das Wort weitergeht, z. B. "Zwi-"), "stressed" (betont),
  "pitch" (z. B. "E5", "Bb4"; Bereich C4–A5), "start" (Einsatz in Vierteln ab Beginn des Songteils, 0 = erste Zählzeit),
  "duration" (in Vierteln). Ein Ton pro Silbe, chronologisch, keine Überlappungen.
"""


def song_schema(with_chords: bool) -> dict:
    note = {
        "type": "object",
        "properties": {
            "syllable": {"type": "string"},
            "stressed": {"type": "boolean"},
            "pitch": {"type": "string"},
            "start": {"type": "number"},
            "duration": {"type": "number"},
        },
        "required": ["syllable", "stressed", "pitch", "start", "duration"],
    }
    line = {
        "type": "object",
        "properties": {"text": {"type": "string"}, "notes": {"type": "array", "items": note}},
        "required": ["text", "notes"],
    }
    sec_props = {
        "name": {"type": "string", "enum": SECTION_NAMES},
        "lines": {"type": "array", "items": line},
    }
    sec_req = ["name", "lines"]
    if with_chords:
        sec_props["chords"] = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string"},
                    "degree": {"type": "string"},
                    "beats": {"type": "number"},
                },
                "required": ["symbol", "degree", "beats"],
            },
        }
        sec_req = ["name", "chords", "lines"]
    return {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "concept": {"type": "string"},
            "form": {"type": "array", "items": {"type": "string", "enum": SECTION_NAMES}},
            "sections": {
                "type": "array",
                "items": {"type": "object", "properties": sec_props, "required": sec_req},
            },
        },
        "required": ["title", "concept", "sections"],
    }


class GeminiError(Exception):
    pass


def gemini_generate(api_key: str, model: str, prompt: str, schema: dict) -> dict:
    if genai is None:
        raise GeminiError("Paket 'google-genai' ist nicht installiert.")
    if not api_key:
        raise GeminiError("Kein API-Key hinterlegt.")
    try:
        client = genai.Client(api_key=api_key,
                              http_options=genai_types.HttpOptions(timeout=180_000))
        config = genai_types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            response_mime_type="application/json",
            response_json_schema=schema,
            temperature=0.9,
        )
        resp = client.models.generate_content(model=model, contents=prompt, config=config)
        text = resp.text or ""
    except Exception as exc:  # Netzwerk, Quota, ungültiger Key …
        raise GeminiError(str(exc)) from exc
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise GeminiError(f"Antwort ist kein gültiges JSON: {exc}") from exc


def build_song_prompt(song: dict) -> str:
    theme = song["theme"].strip() or "frei wählbar, emotional und bildhaft"
    title = song["title"].strip() or "(bitte einen passenden Titel erfinden)"
    return (
        f"Komponiere einen kompletten Song.\n"
        f"Stil: {song['style']}\nTonart: {key_international(song['tonic'], song['mode'])} "
        f"({key_german(song['tonic'], song['mode'])})\nTaktart: {song['ts']}\nTempo: {song['bpm']} BPM\n"
        f"Sprache des Songtexts: {song['language']}\nThema/Stichwort: {theme}\nTitel: {title}\n"
        f"Übergangsakkorde: {song.get('transitions_label', 'Wenig')} – setze entsprechend viele halbtaktige "
        f"Übergangsakkorde (z. B. 2 Schläge im 4/4) vor Akkordwechsel: Zwischendominanten, Tritonus-Substitute, "
        f"verminderte Durchgangsakkorde, chromatisches Planing oder Durchgangs-Bässe, passend zum Stil.\n"
        f"Liefere alle sechs Songteile ({', '.join(SECTION_NAMES)}) jeweils einmal und zusätzlich den Ablauf 'form'."
    )


def build_melody_prompt(song: dict, variant: dict) -> str:
    parts = []
    for sec in song["sections"]:
        chords = ", ".join(f"{c['symbol']} (Start {c['start']:g}, Dauer {c['dur']:g})" for c in sec["chords"])
        syl = syl_lines_from_melody(sec)
        text = " / ".join(" ".join(("'" if x["stressed"] else "") + x["text"] for x in l) for l in syl)
        parts.append(f"- {sec['name']} ({sec['bars']} Takte, {section_length(sec):g} Viertel)\n  Akkorde: {chords}"
                     + (f"\n  Silben (' = betont): {text}" if text else "\n  (instrumental, keine Zeilen)"))
    return (
        "Komponiere NUR eine NEUE Gesangsmelodie zu diesem bestehenden Text und diesen Akkorden. "
        "Text, Silben und Betonungen NICHT verändern (dieselben Silben in derselben Reihenfolge, je Zeile ein 'lines'-Eintrag), "
        "Akkorde NICHT verändern. Wähle eine deutlich andere Melodie als üblich.\n"
        f"Gewünschte Kontur: {variant.get('contour', 'Zufall')}; Rhythmik: {variant.get('rhythm', 'Zufall')} "
        f"(Synkopiert = Antizipationen, Laid-back = hinter dem Beat, Lang-kurz = punktierte Figuren).\n"
        f"Stil: {song['style']}\nTonart: {key_international(song['tonic'], song['mode'])}\nTaktart: {song['ts']}\n"
        f"Tempo: {song['bpm']} BPM\nSongteile (Zeiten in Vierteln ab Teilbeginn):\n" + "\n".join(parts)
    )


def build_lyrics_prompt(song: dict) -> str:
    theme = song["theme"].strip() or "frei wählbar, emotional und bildhaft"
    parts = []
    for sec in song["sections"]:
        chords = ", ".join(f"{c['symbol']} ({c['degree']}, Start {c['start']:g}, Dauer {c['dur']:g})"
                           for c in sec["chords"])
        parts.append(f"- {sec['name']} ({sec['bars']} Takte, {section_length(sec):g} Viertel): {chords}")
    return (
        f"Schreibe Songtext und Gesangsmelodie zu dieser bestehenden Akkordfolge "
        f"(Akkorde NICHT verändern).\nStil: {song['style']}\nTonart: {key_international(song['tonic'], song['mode'])}\n"
        f"Taktart: {song['ts']}\nTempo: {song['bpm']} BPM\nSprache: {song['language']}\nThema: {theme}\n"
        f"Titel: {song['title'] or '(erfinden)'}\nSongteile (Zeiten in Vierteln ab Teilbeginn):\n" + "\n".join(parts)
    )


def apply_gemini_harmony(song: dict, data: dict) -> list[str]:
    """Übernimmt Akkorde aus der Gemini-Antwort. Gibt Liste der Teile zurück, die offline ersetzt wurden."""
    key = (song["tonic"], song["mode"])
    bq = bar_quarters(song["ts"])
    by_name = {}
    for s in data.get("sections", []):
        if isinstance(s, dict) and s.get("name") in SECTION_NAMES and s["name"] not in by_name:
            by_name[s["name"]] = s
    rng = random.Random()
    replaced = []
    sections = []
    for name in SECTION_NAMES:
        src = by_name.get(name)
        chords = []
        t = 0.0
        if src:
            for c in src.get("chords", []):
                parsed = parse_chord_symbol(c.get("symbol", ""))
                try:
                    beats = float(c.get("beats", bq))
                except (TypeError, ValueError):
                    beats = bq
                if parsed is None or beats <= 0:
                    continue
                beats = max(0.5, min(beats, 4 * bq))
                root, quality, bass = parsed
                iv = (root - song["tonic"]) % 12
                degree = str(c.get("degree") or roman_from_chord(root, quality, song["tonic"]))
                func = harmonic_function(iv, quality, "/" in degree and not degree.split("/")[-1].isdigit())
                chords.append(make_chord(root, quality, bass, degree, func, t, beats, key))
                t += beats
        if len(chords) < 2:
            replaced.append(name)
            tokens = build_section_tokens(song["style"], song["mode"], name, rng)
            chords, t = tokens_to_chords(song, tokens)
        # Letzten Takt auffüllen
        rem = (-t) % bq
        if rem > 1e-6:
            chords[-1]["dur"] += rem
            t += rem
        sections.append(dict(name=name, chords=chords, bars=int(round(t / bq)), melody=[], lines=[]))
    song["sections"] = sections
    apply_voice_leading(song)
    return replaced


def apply_gemini_lyrics(song: dict, data: dict, rng: random.Random, keep_text: bool = False,
                        variant: dict | None = None) -> list[str]:
    """Übernimmt Text + Melodie. Ungültige Teile werden offline ersetzt.
    keep_text=True: nur neue Melodie – der bestehende Text bleibt, Ersatz erfolgt über regenerierte Melodie."""
    by_name = {}
    for s in data.get("sections", []):
        if isinstance(s, dict) and s.get("name") in SECTION_NAMES and s["name"] not in by_name:
            by_name[s["name"]] = s
    replaced = []
    offline = None
    prev_pitch = None
    for si, sec in enumerate(song["sections"]):
        total = section_length(sec)
        src = by_name.get(sec["name"])
        notes, lines, syl_lines = [], [], []
        if src:
            for line in src.get("lines", []):
                if not isinstance(line, dict):
                    continue
                if line.get("text"):
                    lines.append(str(line["text"]))
                sl = [dict(text=str(n.get("syllable", "")), stressed=bool(n.get("stressed", False)))
                      for n in line.get("notes", []) if isinstance(n, dict) and n.get("syllable")]
                if sl:
                    if not any(x["stressed"] for x in sl):
                        sl[0]["stressed"] = True
                    syl_lines.append(sl)
                for n in line.get("notes", []):
                    try:
                        midi = parse_pitch(n.get("pitch"))
                        start = float(n.get("start"))
                        dur = float(n.get("duration"))
                    except (TypeError, ValueError):
                        continue
                    if midi is None or dur <= 0 or start < -2 or start >= total:
                        continue
                    while midi < MEL_LOW:
                        midi += 12
                    while midi > MEL_HIGH:
                        midi -= 12
                    notes.append(dict(start=start, dur=min(dur, total - start) if start >= 0 else dur,
                                      midi=midi, syl=str(n.get("syllable", "")),
                                      stressed=bool(n.get("stressed", False))))
            notes.sort(key=lambda x: x["start"])
            cleaned = []
            for n in notes:
                if cleaned and n["start"] < cleaned[-1]["start"] + 0.1:
                    continue
                if cleaned and cleaned[-1]["start"] + cleaned[-1]["dur"] > n["start"]:
                    cleaned[-1]["dur"] = max(0.25, n["start"] - cleaned[-1]["start"])
                cleaned.append(n)
            notes = cleaned
        if sec["name"] != "Intro" and len(notes) < 4:
            if keep_text:
                old_syl = syl_lines_from_melody(sec)
                if old_syl:
                    replaced.append(sec["name"])
                    notes, prev_pitch = compose_melody_for_section(song, si, old_syl, rng, prev_pitch, variant)
                    syl_lines = old_syl
                lines = sec.get("lines", [])
            else:
                replaced.append(sec["name"])
                if offline is None:
                    offline = offline_lyrics(song, rng)
                mlines = offline.get(sec["name"], [])
                lines = [plain_line_keep_apostrophes(l) for l in mlines]
                syl_lines = [parse_marked_line(l) for l in mlines]
                notes, prev_pitch = compose_melody_for_section(song, si, syl_lines, rng, prev_pitch, variant)
        elif notes:
            prev_pitch = notes[-1]["midi"]
            if keep_text and sec.get("lines"):
                lines = sec["lines"]
        sec["melody"], sec["lines"], sec["syl_lines"] = notes, lines, syl_lines
    return replaced


# ============================================================================
# 6b. BEGLEITMUSTER (Arpeggios) – stilpassend oder zufällig
# ============================================================================
# Ereignis = (Einsatz in Vierteln ab Akkordbeginn, Token, Dauer in Vierteln oder None = bis Akkordende/Pedal)
# Tokens: B = Basston, L = ganze linke Hand, Lu = obere LH-Note, F = Quinte über Bass, S = Sexte über Bass,
#         R = ganze rechte Hand, T = Oberstimme, T8 = Oberstimme +8va, r0..r3 = RH-Stimmen von unten


def _arp(seq, step, hold, length, bass=True):
    ev = [(0.0, "B", None)] if bass else []
    for i, tok in enumerate(seq):
        t = round(i * step, 4)
        if t >= length - 1e-6:
            break
        ev.append((t, tok, hold))
    return ev


ARP_PATTERNS = {
    "Pop Achtel": {
        "4": _arp(["r0", "r1", "r2", "T", "r2", "r1", "r0", "r1"], 0.5, 1.0, 4),
        "3": _arp(["r0", "r1", "T", "r2", "r1", "r0"], 0.5, 1.0, 3)},
    "Pop Offbeat-Puls": {
        "4": [(0, "B", None), (0, "R", 0.4), (0.5, "R", 0.3), (1.5, "R", 0.4), (2.5, "R", 0.4), (3.5, "R", 0.4)],
        "3": [(0, "B", None), (0, "R", 0.4), (1.5, "R", 0.4), (2.5, "R", 0.4)]},
    "Alberti": {
        "4": _arp(["r0", "T", "r1", "T"] * 2, 0.5, 0.5, 4),
        "3": _arp(["r0", "T", "r1", "T", "r1", "T"], 0.5, 0.5, 3)},
    "Auf & ab (16tel)": {
        "4": _arp(["r0", "r1", "r2", "T", "r2", "r1", "r0", "r1"] * 2, 0.25, 0.5, 4),
        "3": _arp(["r0", "r1", "r2", "T", "r2", "r1"] * 2, 0.25, 0.5, 3)},
    "Ballade gebrochen": {
        "4": [(0, "B", None), (0.5, "Lu", None), (1, "r0", None), (1.5, "r1", None), (2, "T", None),
              (2.5, "r1", None), (3, "r0", None), (3.5, "Lu", None)],
        "3": [(0, "B", None), (0.5, "Lu", None), (1, "r0", None), (1.5, "r1", None), (2, "T", None), (2.5, "r1", None)]},
    "Triolen-Welle": {
        "4": _arp(["r0", "r1", "r2", "T", "r2", "r1"] * 2, 1 / 3, 1.0, 4),
        "3": _arp(["r0", "r1", "T"] * 3, 1 / 3, 1.0, 3)},
    "Jazz Charleston": {
        "4": [(0, "L", 1.2), (0, "R", 1.2), (1.5, "Lu", 0.4), (1.5, "R", 0.4)],
        "3": [(0, "L", 1.0), (0, "R", 1.0), (2, "R", 0.5)]},
    "Jazz Comping (Swing)": {
        "4": [(0, "B", 0.9), (1, "F", 0.9), (2, "B", 0.9), (3, "Lu", 0.9), (0.667, "R", 0.3), (2.667, "R", 0.5)],
        "3": [(0, "B", 0.9), (1, "F", 0.9), (2, "Lu", 0.9), (0.667, "R", 0.3), (1.667, "R", 0.4)]},
    "Bossa Nova": {
        "4": [(0, "B", 1.4), (1.5, "F", 0.5), (2, "B", 1.4), (3.5, "F", 0.5), (0, "R", 0.4), (1.5, "R", 0.4),
              (3, "R", 0.4)],
        "3": [(0, "B", 1.4), (1.5, "F", 0.5), (0, "R", 0.4), (1.5, "R", 0.4)]},
    "Blues Shuffle": {
        "4": [(b, "B", 0.6) for b in (0, 1, 2, 3)] + [(0, "F", 0.6), (1, "S", 0.6), (2, "F", 0.6), (3, "S", 0.6),
                                                       (0.667, "R", 0.3), (2.667, "R", 0.3)],
        "3": [(b, "B", 0.6) for b in (0, 1, 2)] + [(0, "F", 0.6), (1, "S", 0.6), (2, "F", 0.6), (0.667, "R", 0.3)]},
    "Fado (Bass-Akkord)": {
        "4": [(0, "B", 0.9), (1, "R", 0.5), (2, "F", 0.9), (3, "R", 0.5)],
        "3": [(0, "B", 0.9), (1, "R", 0.5), (2, "R", 0.5)]},
    "Walzer": {
        "4": [(0, "B", 0.9), (1, "R", 0.5), (2, "Lu", 0.9), (3, "R", 0.5)],
        "3": [(0, "B", 0.9), (1, "R", 0.6), (2, "R", 0.6)]},
    "Neo-Soul Strum": {
        "4": [(0, "B", None), (0, "r0", None), (0.06, "r1", None), (0.12, "r2", None), (0.18, "T", None),
              (2.5, "T", 0.5), (2.75, "r2", 0.4), (3.5, "R", 0.4)],
        "3": [(0, "B", None), (0, "r0", None), (0.06, "r1", None), (0.12, "r2", None), (0.18, "T", None),
              (2.5, "R", 0.4)]},
    "Fusion 16tel-Stabs": {
        "4": [(0, "B", 0.5), (0, "R", 0.25), (0.75, "R", 0.25), (1.5, "T", 0.4), (1.75, "B", 0.25),
              (2.5, "R", 0.25), (3, "B", 0.4), (3.25, "R", 0.5)],
        "3": [(0, "B", 0.5), (0, "R", 0.25), (0.75, "R", 0.25), (1.75, "B", 0.25), (2.25, "R", 0.5)]},
    "ECM Pedal-Glocken": {
        "4": [(0, "B", None), (0, "Lu", None), (0.5, "r0", None), (1, "T", None), (2, "r1", None),
              (2.5, "r2", None), (3, "T8", None)],
        "3": [(0, "B", None), (0, "Lu", None), (0.5, "r0", None), (1, "T", None), (2, "T8", None)]},
    "Gospel Stride": {
        "4": [(0, "B", 0.9), (0, "Lu", 0.9), (1, "R", 0.5), (2, "F", 0.9), (2.5, "r0", 0.3), (3, "R", 0.5),
              (3.5, "T", 0.4)],
        "3": [(0, "B", 0.9), (0, "Lu", 0.9), (1, "R", 0.5), (2, "R", 0.5)]},
    # --- Südamerika ---
    "Samba (Partido Alto)": {
        "4": [(0, "B", 0.4), (1.75, "F", 0.25), (2, "B", 0.9), (3.5, "F", 0.4),
              (0, "R", 0.25), (0.75, "R", 0.25), (1.5, "R", 0.4), (2.5, "R", 0.25), (3.25, "R", 0.5)],
        "3": [(0, "B", 0.4), (1.5, "F", 0.4), (0, "R", 0.25), (0.75, "R", 0.25), (2, "R", 0.4)]},
    "Tango Marcato": {
        "4": [(b, "L", 0.35) for b in (0, 1, 2, 3)] + [(b, "R", 0.35) for b in (0, 1, 2, 3)] + [(3.75, "B", 0.2)],
        "3": [(b, "L", 0.35) for b in (0, 1, 2)] + [(b, "R", 0.35) for b in (0, 1, 2)]},
    "Milonga (3-3-2)": {
        "4": [(0, "B", 1.2), (1.5, "F", 1.2), (3, "B", 0.9), (0, "R", 0.4), (1.5, "R", 0.4), (3, "R", 0.4)],
        "3": [(0, "B", 1.2), (1.5, "F", 1.2), (0, "R", 0.4), (1.5, "R", 0.4)]},
    "Son-Montuno (Tumbao)": {
        "4": [(1.5, "B", 1.4), (3, "F", 0.9), (0.5, "T", 0.3), (1, "R", 0.3), (1.5, "r0", 0.3), (2, "T", 0.3),
              (2.5, "R", 0.3), (3.5, "R", 0.3)],
        "3": [(1.5, "B", 1.4), (0.5, "T", 0.3), (1, "R", 0.3), (2, "T", 0.3), (2.5, "R", 0.3)]},
    "Choro (Baixaria)": {
        "4": [(0, "B", 0.5), (1, "R", 0.4), (1.5, "R", 0.25), (2, "F", 0.5), (2.5, "Lu", 0.25), (3, "R", 0.4),
              (3.5, "r0", 0.25), (3.75, "r1", 0.25)],
        "3": [(0, "B", 0.5), (1, "R", 0.4), (2, "F", 0.5), (2.5, "R", 0.4)]},
    "Cumbia": {
        "4": [(0, "B", 0.9), (2, "F", 0.9), (0.5, "R", 0.3), (1.5, "R", 0.3), (2.5, "R", 0.3), (3.5, "R", 0.3)],
        "3": [(0, "B", 0.9), (0.5, "R", 0.3), (1.5, "R", 0.3), (2.5, "R", 0.3)]},
    # --- Ungerade Taktarten ---
    "Vamp 3+2 (5/4)": {
        "5": [(0, "B", 2.9), (0, "Lu", 2.9), (0.5, "R", 0.4), (1.5, "R", 0.4), (3, "F", 1.9), (3.5, "R", 0.4),
              (4, "R", 0.4)],
        "4": [(0, "L", 1.2), (0, "R", 1.2), (1.5, "R", 0.4), (3, "R", 0.4)],
        "3": [(0, "L", 1.0), (0, "R", 1.0), (1.5, "R", 0.4)]},
    "Puls 2+2+3 (7/8)": {
        "7": [(0, "B", 0.9), (0, "R", 0.4), (1, "F", 0.9), (1, "R", 0.4), (2, "B", 1.4), (2, "R", 0.4),
              (2.5, "T", 0.4), (3, "r1", 0.4)],
        "4": [(0, "B", 0.9), (0, "R", 0.4), (1, "R", 0.4), (2, "B", 0.9), (2, "R", 0.4), (3, "R", 0.4)],
        "3": [(0, "B", 0.9), (0, "R", 0.4), (1, "R", 0.4), (2, "R", 0.4)]},
}
PATTERN_NAMES = list(ARP_PATTERNS.keys())
# Begleit-Charakter: "arp" = fließend gebrochen, "comp" = rhythmische Akkordschläge (für 5/4 und 7/8 relevant)
ARP_KIND = {name: "arp" for name in ARP_PATTERNS}
ARP_KIND.update({n: "comp" for n in (
    "Pop Offbeat-Puls", "Jazz Charleston", "Jazz Comping (Swing)", "Bossa Nova", "Blues Shuffle",
    "Fado (Bass-Akkord)", "Walzer", "Fusion 16tel-Stabs", "Gospel Stride", "Samba (Partido Alto)", "Tango Marcato",
    "Milonga (3-3-2)", "Son-Montuno (Tumbao)", "Choro (Baixaria)", "Cumbia", "Vamp 3+2 (5/4)", "Puls 2+2+3 (7/8)")})
TS_PATTERN_KEY = {"4/4": "4", "3/4": "3", "6/8": "3", "5/4": "5", "7/8": "7"}


def odd_meter_events(name: str, ts: str) -> list[tuple]:
    """Erzeugt ein Muster für 5/4 bzw. 7/8 entlang der Taktgruppen (3+2 bzw. 2+2+3)."""
    groups = METER_GROUPS[ts]
    kind = ARP_KIND.get(name, "arp")
    seq = ["r0", "r1", "r2", "T", "r2", "r1"]
    ev = []
    k_total = 0
    for gi, (o, length) in enumerate(groups):
        low = "B" if gi == 0 else ("F" if gi % 2 else "Lu")
        if kind == "arp":
            ev.append((o, low, None))
            steps = int(round(length / 0.5))
            for k in range(steps):
                ev.append((o + k * 0.5, seq[k_total % len(seq)], 1.0))
                k_total += 1
        else:
            ev.append((o, low, min(length, 0.9)))
            ev.append((o + 0.5, "R", 0.4))
            if length >= 2:
                ev.append((o + 1.5, "R", 0.4))
    return ev
STYLE_PATTERNS = {
    "Pop": ["Pop Achtel", "Pop Offbeat-Puls", "Alberti", "Auf & ab (16tel)"],
    "Jazz": ["Jazz Comping (Swing)", "Jazz Charleston", "Triolen-Welle"],
    "Blues": ["Blues Shuffle", "Jazz Charleston"],
    "Ballade": ["Ballade gebrochen", "Triolen-Welle", "Pop Achtel"],
    "Bossa Nova": ["Bossa Nova"],
    "Fado": ["Fado (Bass-Akkord)", "Triolen-Welle"],
    "Fusion": ["Fusion 16tel-Stabs", "Auf & ab (16tel)"],
    "Neo-Soul": ["Neo-Soul Strum", "Pop Offbeat-Puls"],
    "ECM": ["ECM Pedal-Glocken", "Triolen-Welle", "Ballade gebrochen"],
    "Gospel": ["Gospel Stride", "Pop Achtel"],
    "Samba": ["Samba (Partido Alto)", "Bossa Nova"],
    "Tango": ["Tango Marcato", "Milonga (3-3-2)"],
    "Milonga": ["Milonga (3-3-2)", "Tango Marcato"],
    "Salsa/Son": ["Son-Montuno (Tumbao)"],
    "Choro": ["Choro (Baixaria)", "Auf & ab (16tel)"],
    "Cumbia": ["Cumbia"],
}
PATTERN_CHOICES = ["Stilpassend", "Zufällig"] + PATTERN_NAMES


def assign_patterns(song: dict, choice: str, rng: random.Random) -> None:
    """Weist jedem Songteil ein Begleitmuster zu (stilpassend, zufällig oder fest)."""
    pats = {}
    for sec in song["sections"]:
        if choice in ARP_PATTERNS:
            pats[sec["name"]] = choice
        elif choice == "Zufällig":
            pats[sec["name"]] = rng.choice(PATTERN_NAMES)
        else:
            cands = list(STYLE_PATTERNS.get(song["style"], ["Pop Achtel"]))
            if song["ts"] == "3/4":
                cands.append("Walzer")
            if song["ts"] == "6/8":
                cands.append("Triolen-Welle")
            if song["ts"] == "5/4":
                cands += ["Vamp 3+2 (5/4)", "Vamp 3+2 (5/4)"]
            if song["ts"] == "7/8":
                cands += ["Puls 2+2+3 (7/8)", "Puls 2+2+3 (7/8)"]
            if sec["name"] == "Intro":
                pats[sec["name"]] = cands[0]
            else:
                pats[sec["name"]] = rng.choice(cands)
    song["patterns"] = pats


def _resolve_token(tok: str, ch: dict) -> list[int]:
    lh, rh = ch["lh"], sorted(ch["rh"])
    b = lh[0]
    if tok == "B":
        return [b]
    if tok == "L":
        return list(lh)
    if tok == "Lu":
        return [lh[-1] if len(lh) > 1 else b + 12]
    if tok == "F":
        ivs = QUALITIES.get(ch["quality"], [0, 4, 7])
        fifth = 6 if 6 in ivs and 7 not in ivs else 8 if 8 in ivs and 7 not in ivs else 7
        return [b + (fifth if ch["bass"] == ch["root"] else 7)]
    if tok == "S":
        return [b + 9]
    if tok == "R":
        return list(rh)
    if tok == "T":
        return [rh[-1]]
    if tok == "T8":
        return [rh[-1] + 12 if rh[-1] + 12 <= 88 else rh[-1]]
    if tok.startswith("r"):
        i = int(tok[1:])
        return [rh[min(i, len(rh) - 1)]]
    return []


def piano_events(song: dict, sec: dict, ch: dict, mode: str):
    """[(Einsatz, Dauer, MIDI, Velocity)] in Vierteln relativ zum Akkordbeginn."""
    chorus = sec["name"] == "Chorus"
    v_l, v_r = (95, 82) if chorus else (85, 72)
    dur = ch["dur"]
    out = []
    if mode != "Arpeggio":
        blk = [(0.0, dur * 0.95, n, v_l, "L") for n in ch["lh"]] + [(0.0, dur * 0.95, n, v_r, "R") for n in ch["rh"]]
        blk = limit_texture(blk, quarter_seconds(song["bpm"], song["ts"]))
        return [(t, d, n, v) for t, d, n, v, _h in blk]
    name = song.get("patterns", {}).get(sec["name"]) or STYLE_PATTERNS.get(song["style"], ["Pop Achtel"])[0]
    pat = ARP_PATTERNS.get(name, ARP_PATTERNS["Pop Achtel"])
    bq = bar_quarters(song["ts"])
    key = TS_PATTERN_KEY.get(song["ts"], "4")
    if key in pat:
        events, cycle = pat[key], bq
    elif song["ts"] in METER_GROUPS:
        events, cycle = odd_meter_events(name, song["ts"]), bq
    elif key == "3" and "3" not in pat:
        events, cycle = [e for e in pat["4"] if e[0] < 3], 3.0
    else:
        events, cycle = pat["4"], 4.0
    start = 0.0
    while start < dur - 1e-6:
        for off, tok, d in events:
            t = start + off
            if t >= dur - 1e-6:
                continue
            end = dur if d is None else min(dur, t + d)
            for n in _resolve_token(tok, ch):
                lh_tok = tok in ("B", "L", "Lu", "F", "S")
                vel = v_l if lh_tok else v_r - (8 if (d is not None and d <= 0.3) else 0)
                out.append((t, max(0.1, end - t), n, vel, "L" if lh_tok else "R"))
        start += cycle
    out = ensure_lh_two_keys(out)
    out = limit_texture(out, quarter_seconds(song["bpm"], song["ts"]))
    return [(t, d, n, v) for t, d, n, v, _h in out]


# ============================================================================
# 6b. PIANIST-ENGINE – stilgerechte Begleitung für linke und rechte Hand
#     Rhythmus (Viertel bis Sechzehntel), Dynamik, Agogik (Swing, Laid-back, gebrochene Akkorde,
#     Ritardando) und Akkordvariationen (Optionstöne, Quartvoicings, Oktavierungen, Vorschläge).
#     Zwei Varianten: "Nur Begleitung" (für Gesang) und "Mit Melodie" (Solo-Klavier, die rechte Hand
#     spielt die Melodie mit Harmonietönen darunter).
# ============================================================================
PIANIST_VARIANTS = ["Nur Begleitung", "Mit Melodie"]

# swing: Position der Off-Beat-Achtel (0.5 = gerade, 0.66 = Triolen-Swing); swing16: dasselbe für 16tel
# laid: rechte Hand hinter dem Beat (Sekunden); roll: Akkord gebrochen (Sekunden je Ton);
# push: Wahrscheinlichkeit für vorgezogenen Akkord (Antizipation); pedal: Haltepedal
PIANIST_FEEL = {
    "Pop":        dict(swing=0.5, swing16=0.5, laid=0.0, roll=0.006, push=0.35, pedal=False, human=0.007,
                       label="Pop-Groove, Achtel/16tel mit Antizipationen"),
    "Jazz":       dict(swing=0.64, swing16=0.5, laid=0.012, roll=0.004, push=0.30, pedal=False, human=0.009,
                       label="Walking Bass + Rootless Comping (Swing)"),
    "Blues":      dict(swing=0.66, swing16=0.5, laid=0.008, roll=0.004, push=0.15, pedal=False, human=0.009,
                       label="Boogie-Bass + Shuffle-Stabs"),
    "Ballade":    dict(swing=0.5, swing16=0.5, laid=0.0, roll=0.022, push=0.10, pedal=True, human=0.010,
                       label="Gebrochene Dezimen + gesungene Oberstimme"),
    "Bossa Nova": dict(swing=0.5, swing16=0.5, laid=0.006, roll=0.004, push=0.30, pedal=False, human=0.006,
                       label="Bossa-Bass + synkopiertes Comping"),
    "Fado":       dict(swing=0.5, swing16=0.5, laid=0.0, roll=0.016, push=0.05, pedal=False, human=0.010,
                       label="Wechselbass + Gitarren-Arpeggien"),
    "Fusion":     dict(swing=0.5, swing16=0.5, laid=0.0, roll=0.0, push=0.45, pedal=False, human=0.005,
                       label="16tel-Stabs, Quartvoicings, Oktavbass"),
    "Neo-Soul":   dict(swing=0.5, swing16=0.57, laid=0.028, roll=0.012, push=0.40, pedal=False, human=0.010,
                       label="Laid-back 16tel, Slides, Farbakkorde"),
    "ECM":        dict(swing=0.5, swing16=0.5, laid=0.0, roll=0.030, push=0.0, pedal=True, human=0.014,
                       label="Orgelpunkt-Quinten + Glocken im Diskant"),
    "Gospel":     dict(swing=0.5, swing16=0.56, laid=0.006, roll=0.006, push=0.35, pedal=False, human=0.008,
                       label="Oktavbass, Backbeat-Akkorde, Amen-Wechsel, Läufe"),
    "Samba":      dict(swing=0.5, swing16=0.53, laid=0.0, roll=0.0, push=0.50, pedal=False, human=0.006,
                       label="Surdo-Bass + Partido-Alto-Comping"),
    "Tango":      dict(swing=0.5, swing16=0.5, laid=0.0, roll=0.0, push=0.10, pedal=False, human=0.006,
                       label="Marcato, Síncopa und Arrastre"),
    "Milonga":    dict(swing=0.5, swing16=0.5, laid=0.0, roll=0.0, push=0.10, pedal=False, human=0.006,
                       label="3-3-2 in beiden Händen"),
    "Salsa/Son":  dict(swing=0.5, swing16=0.5, laid=0.0, roll=0.0, push=0.60, pedal=False, human=0.005,
                       label="Tumbao-Bass + Montuno in Oktaven"),
    "Choro":      dict(swing=0.5, swing16=0.52, laid=0.0, roll=0.0, push=0.25, pedal=False, human=0.006,
                       label="Baixaria-Bassläufe + Maxixe-Comping"),
    "Cumbia":     dict(swing=0.5, swing16=0.5, laid=0.0, roll=0.0, push=0.10, pedal=False, human=0.006,
                       label="Bass auf 1 und 3, Offbeat-Akkorde"),
}
# Artikulation: Anteil der notierten Dauer, der tatsächlich gehalten wird (weniger Legato)
PIANIST_ARTIC = {"Ballade": 0.9, "ECM": 0.9, "Fado": 0.8, "Jazz": 0.8, "Bossa Nova": 0.75, "Neo-Soul": 0.8,
                 "Gospel": 0.75, "Blues": 0.7, "Pop": 0.75, "Choro": 0.65, "Samba": 0.6, "Fusion": 0.55,
                 "Tango": 0.55, "Milonga": 0.6, "Salsa/Son": 0.6, "Cumbia": 0.55}
MAX_STRUCK = 6        # nie mehr als 6 gleichzeitig angeschlagene Tasten
MAX_SOUNDING = 8      # höchstens 8 gleichzeitig klingende Töne (inkl. gehaltener)
SECTION_DYN = {"Intro": 60, "Verse": 64, "Pre-Chorus": 68, "Chorus": 80, "Bridge": 70, "Outro": 64}


def meter_beats(ts: str) -> list[tuple[float, float, int]]:
    """[(Beginn, Länge, Gewicht)] der Schlaggruppen eines Takts (Gewicht 3 = Takt-Eins)."""
    return {
        "4/4": [(0, 1, 3), (1, 1, 1), (2, 1, 2), (3, 1, 1)],
        "3/4": [(0, 1, 3), (1, 1, 1), (2, 1, 1)],
        "6/8": [(0, 1.5, 3), (1.5, 1.5, 2)],
        "5/4": [(0, 1, 3), (1, 1, 1), (2, 1, 1), (3, 1, 2), (4, 1, 1)],
        "7/8": [(0, 1, 3), (1, 1, 2), (2, 1.5, 2)],
    }.get(ts, [(0, 1, 3), (1, 1, 1), (2, 1, 2), (3, 1, 1)])


def _chord_kind(ch: dict) -> str:
    ivs = set(i % 12 for i in QUALITIES.get(ch["quality"], [0, 4, 7]))
    if 3 in ivs and 6 in ivs:
        return "dim"
    if 4 in ivs and 10 in ivs:
        return "dom"
    if 4 in ivs and 11 in ivs:
        return "maj7"
    if 3 in ivs:
        return "min"
    if 5 in ivs and 4 not in ivs:
        return "sus"
    return "maj"


def _chord_pcs(ch: dict) -> set[int]:
    return {(ch["root"] + i) % 12 for i in QUALITIES.get(ch["quality"], [0, 4, 7])}


def _nearest(pc: int, target: int, lo: int = 0, hi: int = 127) -> int:
    n = target - ((target - pc) % 12)
    if target - n > 6:
        n += 12
    while n < lo:
        n += 12
    while n > hi:
        n -= 12
    return n


EXTENSIONS = {  # Optionstöne je Akkordart und Stilfamilie (Intervalle über dem Grundton)
    "maj": [2, 9], "maj7": [2, 6], "min": [2, 5], "dom": [2, 9], "sus": [2, 9], "dim": [5, 2],
}
COLOR_STYLES = {"Jazz", "Bossa Nova", "Neo-Soul", "ECM", "Fusion", "Gospel", "Samba", "Choro"}


def color_voicing(ch: dict, style: str, rng: random.Random) -> list[int]:
    """Akkordvariation der rechten Hand: Grundton durch Optionston ersetzen (rootless) oder Farbton ergänzen."""
    rh = sorted(ch["rh"])
    kind = _chord_kind(ch)
    exts = EXTENSIONS.get(kind, [2])
    if style in ("ECM", "Fusion") and kind == "maj7":
        exts = [2, 6]
    if style in ("Jazz", "Choro") and kind == "dom" and rng.random() < 0.35:
        exts = [1, 8] if ch["quality"] in ("7b9", "7alt", "7b13") else [2, 9]
    ext = (ch["root"] + rng.choice(exts)) % 12
    if ext in {n % 12 for n in rh}:
        return rh
    center = sum(rh) / len(rh)
    new = _nearest(ext, int(center), 55, 82)
    roots = [n for n in rh if n % 12 == ch["root"] % 12]
    if roots and len(rh) >= 3 and style in COLOR_STYLES:
        rh = [n for n in rh if n != roots[0]]
    if new not in rh and all(abs(new - n) != 1 for n in rh[-1:]):
        rh.append(new)
    return sorted(set(rh))[-5:]


def quartal_voicing(ch: dict) -> list[int]:
    """Quartvoicing unter der Oberstimme (Fusion/ECM): Töne im Quartabstand, an Akkord-/Optionstöne angepasst."""
    pcs = _chord_pcs(ch) | {(ch["root"] + 2) % 12, (ch["root"] + 9) % 12}
    top = max(ch["rh"])
    out = [top]
    cur = top
    for _ in range(2):
        cand = cur - 5
        best = min(range(cand - 1, cand + 2), key=lambda n: (n % 12 not in pcs, abs(n - cand)))
        out.append(best)
        cur = best
    return sorted(out)


def shell_voicing(ch: dict) -> list[int]:
    """Terz + Septime (bzw. Sexte/Quinte) der linken Hand in der Mittellage."""
    ivs = QUALITIES.get(ch["quality"], [0, 4, 7])
    third = next((i for i in ivs if i in (3, 4, 5)), 4)
    sev = next((i for i in ivs if i in (10, 11, 9)), 7)
    low = ch["lh"][-1] if len(ch["lh"]) > 1 else ch["lh"][0] + 12
    a = _nearest((ch["root"] + third) % 12, low + 6, 48, 62)
    b = _nearest((ch["root"] + sev) % 12, a + 5, a + 1, 66)
    return sorted({a, b})


def _bass(ch):
    return ch["lh"][0]


def _fifth(ch):
    ivs = QUALITIES.get(ch["quality"], [0, 4, 7])
    f = 6 if 6 in ivs and 7 not in ivs else 8 if 8 in ivs and 7 not in ivs else 7
    b = _bass(ch)
    if ch.get("bass", ch["root"]) != ch["root"]:
        return _nearest((ch["root"] + 7) % 12, b + 5, b + 1, b + 12)
    return b + f


def _third(ch):
    ivs = QUALITIES.get(ch["quality"], [0, 4, 7])
    t = next((i for i in ivs if i in (3, 4)), 4)
    return _nearest((ch["root"] + t) % 12, _bass(ch) + 15, _bass(ch) + 12, _bass(ch) + 17)


def resolve_ptoken(tok: str, ch: dict, nxt: dict, style: str, rng: random.Random) -> list[int]:
    """Spielanweisung -> MIDI-Töne. LH: B, B8, Bo (Oktave), F, F8, 3, 6, 7b, Sh, Ap, W1..W3, Run;
    RH: R, Rc (Farbe), Rq (Quarten), Rl (ohne Oberstimme), Rt (obere zwei), T, T8, Ro (Oberstimme oktaviert),
    R4 (Amen/IV über I), Hi (Glocken eine Oktave höher), rX (einzelner Ton)."""
    b = _bass(ch)
    rh = sorted(ch["rh"])
    if tok == "B":
        return [b]
    if tok == "B8":
        return [b + 12]
    if tok == "Bo":
        return [b, b + 12] if b + 12 <= 59 else [b - 12, b] if b - 12 >= 28 else [b]
    if tok == "F":
        return [_fifth(ch)]
    if tok == "F8":
        return [_fifth(ch) - 12 if _fifth(ch) - 12 >= 28 else _fifth(ch)]
    if tok == "3":
        return [_third(ch)]
    if tok == "6":
        return [b + 9]
    if tok == "7b":
        return [b + 10]
    if tok == "Sh":
        return shell_voicing(ch)
    if tok == "BF":
        return [b, _fifth(ch)]
    if tok == "Ap":   # chromatische Annäherung an den nächsten Basston
        tgt = _bass(nxt)
        cand = tgt - 1 if rng.random() < 0.6 else tgt + 1
        while cand < 31:
            cand += 12
        while cand > 55:
            cand -= 12
        return [cand]
    if tok.startswith("W"):   # Walking: Akkord- bzw. Skalentöne
        pcs = sorted(_chord_pcs(ch), key=lambda p: (p - ch["root"]) % 12)
        k = int(tok[1:])
        pc = pcs[min(k, len(pcs) - 1)] if k < 3 else (ch["root"] + 2) % 12
        return [_nearest(pc, b + 4 + 2 * k, 31, 57)]
    if tok == "R":
        return rh
    if tok == "Rc":
        return color_voicing(ch, style, rng)
    if tok == "Rq":
        return quartal_voicing(ch)
    if tok == "Rl":
        return rh[:-1] if len(rh) > 2 else rh
    if tok == "Rt":
        return rh[-2:]
    if tok == "T":
        return [rh[-1]]
    if tok == "T8":
        return [rh[-1] + 12] if rh[-1] + 12 <= 91 else [rh[-1]]
    if tok == "Ro":
        top = rh[-1]
        return sorted(set(rh + ([top - 12] if top - 12 >= 52 and top - 12 not in rh else [])))
    if tok == "R4":
        if _chord_kind(ch) in ("maj", "maj7", "dom", "sus"):
            return sorted(n + 5 if (n - ch["root"]) % 12 in (4, 7, 11, 10) else n for n in rh)
        return rh
    if tok == "Hi":
        v = color_voicing(ch, "ECM", rng)
        return [n + 12 for n in v[-2:] if n + 12 <= 96]
    if tok.startswith("r"):
        i = int(tok[1:])
        return [rh[min(i, len(rh) - 1)]]
    return []


# --------------------------------------------------------------------------
# Rhythmus-Bausteine je Stil. Jede Funktion liefert für einen Takt eine Liste
# (Zeit im Takt, Dauer, Token, Hand "L"/"R", Akzent -1…+1). 4/4 hat eigene Figuren,
# andere Taktarten laufen über die Schlaggruppen (meter_beats).
# --------------------------------------------------------------------------

def _generic_comp(c, lh_strong="B", lh_weak="F", rh_tok="R", rh_off=True, acc_beat=None):
    ev = []
    for i, (s, ln, w) in enumerate(c["beats"]):
        if w >= 2 or i == 0:
            ev.append((s, min(ln, 1.0) * 0.95, lh_strong if w == 3 else lh_weak, "L", 0.5 if w == 3 else 0.2))
            if rh_off:
                ev.append((s + 0.5, 0.45, rh_tok, "R", -0.2))
                if ln >= 1.5:
                    ev.append((s + 1.0, 0.45, rh_tok, "R", -0.3))
        else:
            ev.append((s, ln * 0.6, rh_tok, "R", 0.2 if acc_beat else -0.1))
            if c["dense"] and ln >= 1:
                ev.append((s + 0.5, 0.3, rh_tok, "R", -0.4))
    return ev


def _generic_arp(c, rh_seq=("r0", "r1", "r2", "T"), sixteenth=False):
    ev = []
    lh_seq = ["B", "F", "B8", "3"]
    k = 0
    for i, (s, ln, w) in enumerate(c["beats"]):
        steps = int(round(ln / 0.5))
        for j in range(steps):
            t = s + j * 0.5
            ev.append((t, 0.5, lh_seq[k % len(lh_seq)], "L", 0.3 if (j == 0 and w >= 2) else -0.2))
            k += 1
    if sixteenth or c["dense"]:
        seq = list(rh_seq) + list(rh_seq[-2:0:-1])
        n = int(round(c["bq"] / 0.25))
        for j in range(n):
            if j % 2 == 1 or c["rng"].random() < 0.5:
                ev.append((j * 0.25, 0.25, seq[j % len(seq)], "R", -0.3))
    else:
        ev.append((0, c["bq"] * 0.5, "Rc", "R", 0.3))
        mid = c["beats"][len(c["beats"]) // 2][0] if len(c["beats"]) > 1 else c["bq"] / 2
        ev.append((mid, c["bq"] - mid, "T", "R", 0.0))
    return ev


def g_pop(c):
    if c["bq"] != 4:
        return _generic_comp(c, rh_tok="Rc" if c["dense"] else "R")
    r = c["rng"]
    lh = [(0, 1.4, "B", "L", 0.6), (1.5, 0.45, "B", "L", -0.3), (2, 1.0, "B8" if r.random() < 0.5 else "F", "L", 0.3),
          (3, 0.9, "F", "L", 0.0)]
    if c["dense"]:
        lh = [(0, 0.45, "Bo", "L", 0.6), (0.5, 0.45, "B", "L", -0.2), (1, 0.45, "B8", "L", 0.0),
              (1.5, 0.45, "B", "L", -0.2), (2, 0.45, "Bo", "L", 0.3), (2.5, 0.45, "B", "L", -0.2),
              (3, 0.45, "B8", "L", 0.0), (3.5, 0.45, "F", "L", -0.2)]
    fig = r.choice(["eighths", "syncop", "sixteen"] if c["dense"] else ["eighths", "syncop", "quarters"])
    if fig == "eighths":
        rh = [(t * 0.5, 0.42, "R" if t % 2 == 0 else "Rl", "R", 0.4 if t % 4 == 0 else (-0.4 if t % 2 else 0.0))
              for t in range(8)]
    elif fig == "syncop":
        rh = [(0, 0.7, "R", "R", 0.5), (0.75, 0.7, "Rl", "R", -0.1), (1.5, 0.9, "R", "R", 0.2),
              (2.5, 0.45, "Rt", "R", -0.2), (3, 0.45, "R", "R", 0.1), (3.5, 0.45, "Rl", "R", -0.3)]
    elif fig == "sixteen":
        rh = [(t * 0.25, 0.22, ("R" if t % 4 == 0 else "Rt" if t % 2 == 0 else "T"), "R",
               0.4 if t % 4 == 0 else (-0.6 if t % 2 else -0.2)) for t in range(16)]
    else:
        rh = [(float(t), 0.9, "Rc" if t % 2 == 0 else "R", "R", 0.3 if t == 0 else 0.0) for t in range(4)]
    return lh + rh


def g_ballade(c):
    ev = _generic_arp(c)
    r = c["rng"]
    if c["bq"] == 4:
        ev = [e for e in ev if e[3] == "L"]
        ev += [(0, 2.0, "Rc", "R", 0.3), (2, 1.0, "R", "R", -0.1)]
        if r.random() < 0.6:
            ev += [(3, 0.5, "T", "R", -0.2), (3.5, 0.5, "r1", "R", -0.3)]
        if c["dense"]:
            ev += [(1, 0.5, "T8", "R", -0.4), (2.5, 0.5, "T", "R", -0.4)]
    return ev


def g_jazz(c):
    r = c["rng"]
    ev = []
    nb = len(c["beats"])
    # Walking Bass in Vierteln (beim 6/8 punktierte Viertel), letzter Schlag nähert sich dem nächsten Grundton
    for i, (s, ln, w) in enumerate(c["beats"]):
        steps = max(1, int(round(ln)))
        for j in range(steps):
            t = s + j
            if i == 0 and j == 0:
                tok = "B"
            elif i == nb - 1 and j == steps - 1:
                tok = "Ap"
            else:
                tok = r.choice(["W1", "W2", "W3", "F"])
            ev.append((t, 0.92, tok, "L", 0.2 if t == 0 else (0.1 if t % 2 else -0.05)))
    figs = [[(0, 0.6, 0.3), (1.5, 0.4, 0.1)],            # Charleston
            [(1.5, 0.4, 0.2), (3.5, 0.6, 0.1)],          # Antizipationen
            [(1, 0.3, 0.0), (3, 0.3, 0.0)],              # 2 und 4
            [(0.5, 0.3, -0.1), (2, 0.8, 0.2)],
            [(2.5, 1.2, 0.2)]]
    if c["bq"] != 4:
        figs = [[(s + 0.5, 0.4, 0.0)] for (s, ln, w) in c["beats"] if w < 3][:2] or [[(0, 0.6, 0.2)]]
        figs = [sum(figs, [])]
    for t, d, a in r.choice(figs):
        if t < c["bq"]:
            ev.append((t, d, "Rc", "R", a))
    if c["last"]:
        ev += [(c["bq"] - 1 + k / 3, 1 / 3, f"r{min(k, 2)}", "R", -0.3) for k in range(3)]
    return ev


def g_blues(c):
    ev = []
    seq = ["B", "F", "6", "F"] if c["bar"] % 2 == 0 else ["B", "F", "7b", "6"]
    for i, (s, ln, w) in enumerate(c["beats"]):
        steps = max(1, int(round(ln)))
        for j in range(steps):
            t = s + j
            k = int(t) % 4
            ev.append((t, 0.45, "B", "L", 0.3 if t == 0 else 0.0))
            ev.append((t + 0.5, 0.45, seq[k], "L", -0.2))
    r = c["rng"]
    if c["bq"] == 4:
        hits = r.choice([[1.5, 3.5], [1, 3], [0.5, 2.5, 3.5]])
    else:
        hits = [s + 0.5 for (s, ln, w) in c["beats"] if w < 3]
    for t in hits:
        ev.append((t, 0.35, "Rl", "R", 0.2))
        ev.append((t - 0.08, 0.08, "GR", "R", -0.5))   # Blue-Note-Vorschlag
    if c["last"]:
        ev += [(c["bq"] - 1 + k / 3, 1 / 3, "T" if k % 2 == 0 else "r1", "R", -0.2) for k in range(3)]
    return ev


def g_bossa(c):
    if c["bq"] != 4:
        return _generic_comp(c, lh_weak="F8", rh_tok="Rc")
    ev = [(0, 1.4, "B", "L", 0.3), (1.5, 0.45, "F8", "L", -0.2), (2, 1.4, "F8", "L", 0.1), (3.5, 0.45, "B", "L", -0.2)]
    if c["bar"] % 2 == 0:
        hits = [(0, 0.45, 0.2), (1.5, 0.45, 0.0), (3, 0.45, 0.1)]
    else:
        hits = [(1, 0.45, 0.1), (2.5, 0.45, 0.0)]
        if c["push"]:
            hits.append((3.5, 0.45, 0.2))
    ev += [(t, d, "Rc", "R", a) for t, d, a in hits]
    return ev


def g_fado(c):
    ev = []
    for i, (s, ln, w) in enumerate(c["beats"]):
        ev.append((s, min(ln, 1) * 0.9, "B" if i % 2 == 0 else "F8", "L", 0.3 if i == 0 else 0.0))
        k = int(round(ln / 0.5))
        for j in range(1, k):
            ev.append((s + j * 0.5, 0.45, "R" if j == 1 else "Rt", "R", -0.2))
        if c["dense"] and ln >= 1:
            ev.append((s + 0.75, 0.2, "T", "R", -0.5))
    if c["last"]:
        ev += [(c["bq"] - 0.5 + k / 6, 1 / 6, ("T", "r1", "T")[k], "R", -0.3) for k in range(3)]
    return ev


def g_fusion(c):
    r = c["rng"]
    if c["bq"] == 4:
        stabs = r.choice([[0, 0.75, 1.5, 2.5, 3.25], [0, 0.5, 1.25, 2, 2.75, 3.5], [0, 1.0, 1.75, 2.5, 3.0, 3.75]])
    else:
        stabs = [s for s, ln, w in c["beats"]] + [s + 0.75 for s, ln, w in c["beats"] if w >= 2]
    ev = []
    for t in sorted(stabs):
        if t >= c["bq"]:
            continue
        ev.append((t, 0.22, "Rq" if r.random() < 0.7 else "Rc", "R", 0.4 if t == 0 else 0.1))
        if t in (0, 1.5, 2.5) or t == stabs[0]:
            ev.append((t, 0.35, "Bo", "L", 0.4))
    # Ghost-Noten in der linken Hand
    for k in range(int(c["bq"] / 0.25)):
        t = k * 0.25
        if t not in stabs and k % 2 == 1 and r.random() < 0.35:
            ev.append((t, 0.12, "B", "L", -0.8))
    return ev


def g_neosoul(c):
    r = c["rng"]
    if c["bq"] == 4:
        lh = [(0, 1.2, "B", "L", 0.3), (1.75, 0.25, "B", "L", -0.5), (2.5, 0.9, "B8" if r.random() < 0.5 else "F", "L", 0.0)]
        rh = r.choice([
            [(0, 1.5, "Rc", 0.2), (1.75, 0.5, "Rt", -0.3), (2.5, 0.75, "Rc", 0.0), (3.5, 0.45, "Rl", -0.2)],
            [(0, 0.75, "Rc", 0.2), (0.75, 0.5, "Rt", -0.4), (2, 1.25, "Rc", 0.1), (3.25, 0.5, "T", -0.4)],
            [(0.5, 1.0, "Rc", 0.1), (2.25, 0.5, "Rl", -0.3), (3, 0.9, "Rc", 0.0)]])
    else:
        lh = [(s, ln * 0.9, "B" if w == 3 else "F", "L", 0.2) for s, ln, w in c["beats"] if w >= 2]
        rh = [(s + 0.25, ln * 0.7, "Rc", 0.0) for s, ln, w in c["beats"]]
    ev = lh + [(t, d, tok, "R", a) for t, d, tok, a in rh]
    for t, d, tok, h, a in list(ev):
        if h == "R" and tok == "Rc" and r.random() < 0.4:
            ev.append((t - 0.12, 0.12, "GR", "R", -0.6))   # Slide von unten
    return ev


def g_ecm(c):
    ev = []
    if c["bar"] % 2 == 0 or c["chord_change"]:
        ev.append((0, c["bq"] * 2, "BF", "L", 0.2))
    r = c["rng"]
    k = int(round(c["bq"] / 0.5))
    seq = ["Hi", "r1", "T", "r2", "Hi", "r0", "T", "r1"]
    for j in range(k):
        if j % 2 == 0 or r.random() < (0.5 if c["dense"] else 0.25):
            ev.append((j * 0.5, 1.5, seq[(j + c["bar"]) % len(seq)], "R", -0.1 if j else 0.2))
    return ev


def g_gospel(c):
    r = c["rng"]
    if c["bq"] != 4:
        return _generic_comp(c, lh_strong="Bo", lh_weak="F", rh_tok="Ro")
    ev = [(0, 0.9, "Bo", "L", 0.6), (1.75, 0.25, "B", "L", -0.4), (2, 0.9, "Bo", "L", 0.4), (3.5, 0.45, "B8", "L", -0.2)]
    ev += [(1, 0.5, "Ro", "R", 0.6), (3, 0.5, "Ro", "R", 0.6), (0, 0.45, "Rc", "R", 0.1)]
    if r.random() < 0.5:
        ev += [(2.5, 0.25, "R4", "R", -0.1), (2.75, 0.25, "R", "R", -0.2)]   # Amen-Wechsel IV/I
    if c["dense"]:
        ev += [(1.5, 0.25, "Rt", "R", -0.4), (3.5, 0.25, "Rt", "R", -0.4)]
    ev.append((0.92, 0.08, "GR", "R", -0.6))
    if c["last"]:
        ev += [(3 + k * 0.25, 0.25, ("T8", "T", "r2", "r1")[k], "R", -0.2) for k in range(4)]
    return ev


def g_samba(c):
    if c["bq"] != 4:
        return _generic_comp(c, rh_tok="Rc", acc_beat=True)
    ev = [(0, 0.4, "B", "L", -0.1), (0.75, 0.2, "B", "L", -0.5), (1, 0.6, "F8", "L", 0.6),
          (2, 0.4, "B", "L", -0.1), (2.75, 0.2, "B", "L", -0.5), (3, 0.6, "F8", "L", 0.6)]
    figs = [[0, 0.75, 1.5, 2.25, 3.0], [0.5, 1.25, 2.0, 2.75, 3.5], [0, 0.75, 1.75, 2.5, 3.25]]
    fig = figs[c["bar"] % 2] if c["rng"].random() < 0.7 else figs[2]
    ev += [(t, 0.22, "Rc" if k % 2 == 0 else "Rl", "R", 0.3 if t in (0.75, 2.25, 2.75) else -0.1)
           for k, t in enumerate(fig)]
    return ev


def g_tango(c):
    r = c["rng"]
    if c["bq"] != 4:
        return _generic_comp(c, lh_strong="Bo", rh_tok="R", acc_beat=True)
    fig = r.choice(["marcato", "sincopa", "332"] if c["dense"] else ["marcato", "marcato", "sincopa"])
    ev = []
    if fig == "marcato":
        for t in range(4):
            ev += [(float(t), 0.3, "Bo" if t in (0, 2) else "B", "L", 0.6 if t in (0, 2) else -0.1),
                   (float(t), 0.3, "R", "R", 0.5 if t in (0, 2) else -0.1)]
    elif fig == "sincopa":
        ev += [(0, 0.45, "Bo", "L", 0.6), (0, 0.45, "R", "R", 0.5), (0.75, 0.6, "B", "L", 0.3),
               (0.75, 0.6, "R", "R", 0.3), (2, 0.3, "Bo", "L", 0.3), (2, 0.3, "R", "R", 0.2),
               (3, 0.3, "B", "L", 0.0), (3, 0.3, "Rl", "R", 0.0)]
    else:
        ev += [(t, 0.6, "Bo", "L", 0.5) for t in (0, 1.5, 3)] + [(t, 0.6, "R", "R", 0.4) for t in (0, 1.5, 3)]
    if c["last"] or r.random() < 0.2:   # Arrastre: chromatischer Lauf in die nächste Eins
        nb = _bass(c["next"])
        ev += [(3.5 + k * 0.125, 0.12, f"ARR{4 - k}", "L", -0.2 + 0.15 * k) for k in range(4)]
    return ev


def g_milonga(c):
    if c["bq"] != 4:
        return _generic_comp(c, rh_tok="R")
    ev = [(0, 0.6, "B", "L", 0.6), (1.5, 0.6, "F8", "L", 0.4), (3, 0.45, "B8", "L", 0.3), (3.5, 0.45, "F8", "L", -0.1)]
    ev += [(0.5, 0.4, "R", "R", -0.2), (1.5, 0.4, "R", "R", 0.3), (2.5, 0.4, "Rl", "R", -0.2), (3, 0.4, "R", "R", 0.3)]
    return ev


def g_salsa(c):
    if c["bq"] != 4:
        return _generic_comp(c, rh_tok="Ro", lh_weak="F")
    # Tumbao: "2 und" (vorgezogener Basston des nächsten Akkords) und 4
    ev = [(1.5, 1.4, "NB", "L", 0.4), (3, 0.9, "F", "L", 0.2)]
    if c["bar"] == 0:
        ev.append((0, 1.4, "B", "L", 0.3))
    pat = [(0, "MO"), (0.5, "MI"), (1, "MO"), (1.5, "MI"), (2.5, "MO"), (3, "MI"), (3.5, "MO")]
    if c["bar"] % 2:
        pat = [(0.5, "MI"), (1, "MO"), (2, "MI"), (2.5, "MO"), (3, "MI"), (3.5, "MO")]
    ev += [(t, 0.42, tok, "R", 0.3 if tok == "MO" else -0.2) for t, tok in pat]
    return ev


def g_choro(c):
    r = c["rng"]
    if c["bq"] != 4:
        return _generic_comp(c, rh_tok="Rc")
    ev = [(0, 0.45, "B", "L", 0.4), (1, 0.45, "F8", "L", 0.1), (2, 0.45, "B", "L", 0.3)]
    # Baixaria: Sechzehntel-Lauf im Bass zum nächsten Akkord
    if c["last"] or r.random() < 0.5:
        ev += [(3 + k * 0.25, 0.24, f"BX{k}", "L", -0.2 + 0.1 * k) for k in range(4)]
    else:
        ev.append((3, 0.9, "F8", "L", 0.0))
    ev += [(t, 0.22, "Rc", "R", a) for t, a in ((0.25, -0.3), (0.75, 0.2), (1.5, 0.0), (2.25, -0.3), (2.75, 0.2),
                                                 (3.5, 0.0))]
    return ev


def g_cumbia(c):
    if c["bq"] != 4:
        return _generic_comp(c, rh_tok="R")
    ev = [(0, 0.9, "B", "L", 0.4), (1, 0.4, "F8", "L", -0.2), (2, 0.9, "F8", "L", 0.3), (3, 0.4, "B", "L", -0.2)]
    ev += [(t + 0.5, 0.3, "R" if t % 2 == 0 else "Rl", "R", 0.3) for t in range(4)]
    if c["dense"]:
        ev += [(t + 0.75, 0.15, "Rt", "R", -0.5) for t in (1, 3)]
    return ev


STYLE_GROOVE = {
    "Pop": g_pop, "Jazz": g_jazz, "Blues": g_blues, "Ballade": g_ballade, "Bossa Nova": g_bossa, "Fado": g_fado,
    "Fusion": g_fusion, "Neo-Soul": g_neosoul, "ECM": g_ecm, "Gospel": g_gospel, "Samba": g_samba,
    "Tango": g_tango, "Milonga": g_milonga, "Salsa/Son": g_salsa, "Choro": g_choro, "Cumbia": g_cumbia,
}


# --------------------------------------------------------------------------
# Linke Hand: Bassfiguren und Ostinati je Stil. Jede Figur liefert für einen Takt
# (Zeit, Dauer, Token, "L", Akzent). Pro Songteil wird eine Figur gewählt und als
# Ostinato beibehalten; im letzten Takt führt ein Lauf/Walk-up zum nächsten Akkord.
# Die linke Hand spielt dabei immer mindestens zwei Tasten (Oktaven, Quinten, Dezimen,
# Shells oder eine gehaltene Basis unter beweglichen Tönen).
# --------------------------------------------------------------------------

def _grid(c, step):
    n = int(round(c["bq"] / step))
    return [k * step for k in range(n)]


def _is_beat(c, t):
    return any(abs(t - s) < 1e-6 for s, ln, w in c["beats"])


def _beat_weight(c, t):
    for s, ln, w in c["beats"]:
        if abs(t - s) < 1e-6:
            return w
    return 0


def _walkup(c):
    """Annäherung in Oktaven an den nächsten Basston auf den letzten zwei Achteln."""
    bq = c["bq"]
    return [(bq - 1.0, 0.45, "WU2", "L", -0.1), (bq - 0.5, 0.45, "WU1", "L", 0.1)]


def lh_drive8(c):
    """Pop/Rock: Achtel-Oktaven mit Quinte – treibendes Ostinato."""
    seq = ["Bo", "B8", "F5", "B8"]
    ev = [(t, 0.45, seq[i % 4] if not _is_beat(c, t) or i % 2 else ("Bo" if _beat_weight(c, t) >= 2 else "B5"),
           "L", 0.5 if _beat_weight(c, t) == 3 else (0.1 if _is_beat(c, t) else -0.4))
          for i, t in enumerate(_grid(c, 0.5))]
    return ev


def lh_tresillo(c):
    """3+3+2 (Tresillo/Síncopa): punktierte Viertel in Quinten/Oktaven."""
    if c["bq"] == 4:
        pts = [(0, 1.4, "B5", 0.5), (1.5, 1.4, "F8o", 0.3), (3, 0.9, "Bo", 0.2)]
    elif c["bq"] == 3:
        pts = [(0, 1.4, "B5", 0.5), (1.5, 1.4, "F8o", 0.2)]
    else:
        pts = [(s, ln * 0.95, "B5" if i % 2 == 0 else "F8o", 0.4 if w == 3 else 0.1)
               for i, (s, ln, w) in enumerate(c["beats"]) if w >= 2 or i == 0]
    ev = [(t, d, tok, "L", a) for t, d, tok, a in pts]
    if c["bq"] == 4 and c["dense"]:
        ev.append((2.5, 0.45, "B8", "L", -0.3))
    return ev


def lh_spread(c):
    """Gehaltene Quinte als Fundament, darüber bewegte Achtel (Oktave, Dezime, Quinte)."""
    ev = [(0, c["bq"] * 0.98, "B5", "L", 0.4)]
    seq = ["B8", "10", "F8", "B8"]
    for i, t in enumerate(_grid(c, 0.5)):
        if t == 0:
            continue
        ev.append((t, 0.5, seq[i % 4], "L", -0.3 if i % 2 else 0.0))
    return ev


def lh_arp10(c):
    """Ballade/ECM: gebrochene Dezime B–F–B8–10, Grundton liegt (Pedal) durch."""
    seq = ["F", "B8", "10", "B8"]
    ev = [(0, c["bq"], "B", "L", 0.4)]
    for i, t in enumerate(_grid(c, 0.5)):
        ev.append((t, 0.5 if t else 0.5, "F" if t == 0 else seq[i % 4], "L", 0.1 if _is_beat(c, t) else -0.3))
    return ev


def lh_walk10(c):
    """Jazz: Walking Bass in Vierteln, dazu Leittöne (Terz/Septime) als liegende Dezimen."""
    ev = []
    beats = [k * 1.0 for k in range(int(c["bq"]))] if c["bq"] != 3.5 else [0, 1, 2, 3]
    nb = len(beats)
    r = c["rng"]
    for i, t in enumerate(beats):
        if i == 0:
            tok = "B"
        elif i == nb - 1:
            tok = "Ap"
        else:
            tok = r.choice(["W1", "W2", "W3", "F"])
        ev.append((t, 0.92, tok, "L", 0.2 if i == 0 else 0.0))
        if i % 2 == 0:
            ev.append((t, min(2.0, c["bq"] - t) * 0.95, "G3" if i == 0 else "G7", "L", -0.2))
    return ev


def lh_boogie(c):
    """Blues/Boogie: Quint-Sext-Septim-Wechsel als Zweiklänge in Shuffle-Achteln."""
    seq = ["B5", "B5", "B6", "B6", "B5", "B5", "B7", "B6"]
    return [(t, 0.45, seq[i % 8], "L", 0.3 if _beat_weight(c, t) >= 2 else (-0.3 if i % 2 else 0.0))
            for i, t in enumerate(_grid(c, 0.5))]


def lh_stride(c):
    """Stride/Oom-pah: Basston in Oktaven auf schweren, Shell-Akkord auf leichten Zählzeiten."""
    ev = []
    for i, (s, ln, w) in enumerate(c["beats"]):
        if w >= 2 or i == 0:
            ev.append((s, min(ln, 1) * 0.8, "Bo" if i % 4 == 0 else "F8o", "L", 0.4 if w == 3 else 0.2))
            if ln > 1:
                ev.append((s + ln / 2, ln / 2 * 0.8, "Sh", "L", -0.1))
        else:
            ev.append((s, min(ln, 1) * 0.6, "Sh", "L", -0.1))
    return ev


def lh_bossa(c):
    """Bossa: Grundton/Quinte mit Antizipation, als Quinten und Oktaven."""
    if c["bq"] != 4:
        return lh_tresillo(c)
    return [(0, 1.4, "B5", "L", 0.3), (1.5, 0.45, "F8o", "L", -0.2), (2, 1.4, "F8o", "L", 0.1),
            (3.5, 0.45, "Bo", "L", -0.2)]


def lh_fusion16(c):
    """Fusion: 16tel-Ostinato in Oktaven mit Pausen (Funk-Bass-Linie)."""
    pat = [1, 0, 1, 1, 0, 0, 1, 0, 1, 0, 1, 1, 0, 1, 0, 0]
    toks = ["Bo", "", "B8", "F8o", "", "", "Bo", "", "7o", "", "Bo", "B8", "", "F8o", "", ""]
    ev = []
    for i, t in enumerate(_grid(c, 0.25)):
        k = i % 16
        if pat[k]:
            ev.append((t, 0.22, toks[k], "L", 0.5 if k in (0, 6, 10) else -0.3))
    return ev


def lh_pedal5(c):
    """ECM: liegende leere Quinte, darüber ein langsames Quinten-Ostinato."""
    ev = [(0, c["bq"] * 0.98, "BF", "L", 0.2)]
    seq = ["F8o", "B8", "9o", "B8"]
    for i, (s, ln, w) in enumerate(c["beats"]):
        if i:
            ev.append((s, ln * 1.5, seq[i % 4], "L", -0.2))
    return ev


def lh_gospel_oct(c):
    """Gospel: Oktaven mit Walk-ups zwischen den Grundtönen."""
    if c["bq"] != 4:
        return lh_stride(c)
    ev = [(0, 0.9, "Bo", "L", 0.6), (1.75, 0.25, "Bo", "L", -0.4), (2, 0.9, "Bo", "L", 0.4),
          (3, 0.45, "F8o", "L", 0.0), (3.5, 0.45, "6o", "L", -0.2)]
    return ev


def lh_surdo(c):
    """Samba: Surdo-Figur in Oktaven, Betonung auf 2 und 4 (bzw. der zweiten Hälfte)."""
    if c["bq"] != 4:
        return lh_tresillo(c)
    return [(0, 0.4, "Bo", "L", -0.1), (0.75, 0.2, "B8", "L", -0.5), (1, 0.6, "F8o", "L", 0.6),
            (2, 0.4, "Bo", "L", -0.1), (2.75, 0.2, "B8", "L", -0.5), (3, 0.6, "F8o", "L", 0.6)]


def lh_marcato(c):
    """Tango: Marcato in Oktaven auf jedem Schlag, 1 und 3 betont."""
    return [(s, min(ln, 1) * 0.35, "Bo", "L", 0.6 if w >= 2 else -0.1) for s, ln, w in c["beats"]]


def lh_tumbao(c):
    """Son/Salsa: Tumbao in Oktaven – „2 und“ (nächster Akkord vorgezogen) und 4."""
    if c["bq"] != 4:
        return lh_tresillo(c)
    ev = [(1.5, 1.4, "NBo", "L", 0.4), (3, 0.9, "F8o", "L", 0.2)]
    if c["bar"] == 0:
        ev.append((0, 1.4, "Bo", "L", 0.3))
    return ev


def lh_baixaria(c):
    """Choro: Bass in Dezimen und Oktaven, mit 16tel-Baixaria-Läufen."""
    if c["bq"] != 4:
        return lh_stride(c)
    ev = [(0, 0.45, "B10", "L", 0.4), (1, 0.45, "F8o", "L", 0.1), (2, 0.45, "B10", "L", 0.3)]
    if c["last"] or c["rng"].random() < 0.5:
        ev += [(3 + k * 0.25, 0.24, f"BX{k}", "L", -0.2 + 0.1 * k) for k in range(4)]
    else:
        ev.append((3, 0.9, "F8o", "L", 0.0))
    return ev


def lh_cumbia(c):
    """Cumbia: Grundton und Quinte auf 1 und 3, Zwischenschläge in Oktaven."""
    if c["bq"] != 4:
        return lh_tresillo(c)
    return [(0, 0.9, "B5", "L", 0.4), (1, 0.4, "F8o", "L", -0.2), (2, 0.9, "F8o", "L", 0.3),
            (3, 0.4, "Bo", "L", -0.2), (3.5, 0.4, "B8", "L", -0.4)]


def lh_neosoul(c):
    """Neo-Soul: tiefe Dezime mit Ghost-Oktave und synkopiertem Nachschlag."""
    if c["bq"] != 4:
        return lh_tresillo(c)
    return [(0, 1.2, "B10", "L", 0.3), (1.75, 0.25, "Bo", "L", -0.5), (2.5, 0.9, "F8o", "L", 0.0),
            (3.75, 0.25, "B8", "L", -0.5)]


LH_FIGURES = {
    "drive8": lh_drive8, "tresillo": lh_tresillo, "spread": lh_spread, "arp10": lh_arp10,
    "walk10": lh_walk10, "boogie": lh_boogie, "stride": lh_stride, "bossa": lh_bossa, "fusion16": lh_fusion16,
    "pedal5": lh_pedal5, "gospel": lh_gospel_oct, "surdo": lh_surdo, "marcato": lh_marcato, "tumbao": lh_tumbao,
    "baixaria": lh_baixaria, "cumbia": lh_cumbia, "neosoul": lh_neosoul,
}
LH_FIGURE_NAMES = {
    "drive8": "Achtel-Oktaven", "tresillo": "Tresillo 3+3+2", "spread": "Quinte + bewegte Achtel",
    "arp10": "gebrochene Dezimen", "walk10": "Walking Bass + Leittöne", "boogie": "Boogie-Zweiklänge",
    "stride": "Stride/Oom-pah", "bossa": "Bossa-Bass", "fusion16": "16tel-Funk-Ostinato",
    "pedal5": "Quint-Orgelpunkt", "gospel": "Gospel-Oktaven", "surdo": "Surdo", "marcato": "Marcato-Oktaven",
    "tumbao": "Tumbao in Oktaven", "baixaria": "Baixaria", "cumbia": "Cumbia-Bass", "neosoul": "Dezimen-Groove",
}
STYLE_LH = {
    "Pop": ["drive8", "tresillo", "spread"], "Jazz": ["walk10", "stride"], "Blues": ["boogie", "walk10"],
    "Ballade": ["arp10", "spread"], "Bossa Nova": ["bossa", "tresillo"], "Fado": ["stride", "arp10"],
    "Fusion": ["fusion16", "tresillo"], "Neo-Soul": ["neosoul", "spread"], "ECM": ["pedal5", "arp10"],
    "Gospel": ["gospel", "stride"], "Samba": ["surdo", "tresillo"], "Tango": ["marcato", "tresillo"],
    "Milonga": ["tresillo", "marcato"], "Salsa/Son": ["tumbao", "tresillo"], "Choro": ["baixaria", "stride"],
    "Cumbia": ["cumbia", "tresillo"],
}
FILL_STYLES_WALKUP = {"Pop", "Gospel", "Ballade", "Neo-Soul", "Fado", "Cumbia", "Bossa Nova", "Samba", "Milonga"}


def lh_figure_for(song: dict, sec_name: str, occurrence: int) -> str:
    opts = STYLE_LH.get(song["style"], ["drive8"])
    r = random.Random(f"{song.get('pianist_seed', 0)}|lh|{sec_name}")
    first = r.randrange(len(opts))
    if sec_name in ("Intro", "Outro"):
        first = 0
    return opts[(first + (1 if occurrence >= 2 and len(opts) > 1 else 0)) % len(opts)]


def lh_bar_events(song: dict, c: dict, figure: str) -> list[tuple]:
    ev = LH_FIGURES[figure](c)
    if c["last"] and song["style"] in FILL_STYLES_WALKUP and c["bq"] >= 3 and c["next_differs"]:
        cut = c["bq"] - 1.0
        ev = [e for e in ev if e[0] < cut - 1e-6] + _walkup(c)
    return ev


def _lh_extra_token(tok: str, ch: dict, nxt: dict) -> list[int] | None:
    """Zweiklang-Token der linken Hand (None = unbekannt)."""
    b = _bass(ch)
    f = _fifth(ch)
    if tok == "B5":
        return [b, f]
    slash = ch.get("bass", ch["root"]) != ch["root"]
    kind = _chord_kind(ch)
    if tok == "B6":
        return [b, b + 12] if slash or kind == "dim" else [b, b + 9]
    if tok == "B7":
        if slash or kind == "dim":
            return [b, f]
        return [b, b + (11 if kind == "maj7" else 10)]
    if tok == "B10":
        return [b, _third(ch)]
    if tok == "10":
        return [_third(ch)]
    if tok == "F8o":
        lo = f - 12 if f - 12 >= 33 else f
        return [lo, lo + 12]
    if tok == "7o":
        x = b + 10 - 12 if b - 2 >= 28 else b + 10
        return [x, x + 12]
    if tok == "6o":
        x = b + 9 - 12 if b - 3 >= 28 else b + 9
        return [x, x + 12]
    if tok == "9o":
        return [b + 14]
    if tok == "NBo":
        n = _bass(nxt)
        return [n, n + 12]
    if tok in ("G3", "G7"):
        ivs = QUALITIES.get(ch["quality"], [0, 4, 7])
        want = (3, 4) if tok == "G3" else (10, 11, 9)
        iv = next((i for i in ivs if i % 12 in want), 7)
        return [_nearest((ch["root"] + iv) % 12, b + 15, b + 10, 60)]
    if tok.startswith("WU"):
        k = int(tok[2:])
        tgt = _bass(nxt)
        x = tgt - k
        while x < 28:
            x += 12
        return [x, x + 12] if x + 12 <= 60 else [x - 12, x] if x - 12 >= 28 else [x]
    return None


def ensure_lh_two_keys(events: list, hand_index: int = 4, pitch_index: int = 2) -> list:
    """Sorgt dafür, dass bei jedem Anschlag der linken Hand mindestens zwei Tasten klingen
    (gehaltene Töne zählen mit). Fehlt ein zweiter Ton, kommt die Oktave (bzw. die Unteroktave) dazu."""
    lh = [e for e in events if e[hand_index] == "L"]
    add = []
    for e in lh:
        t, d, n = e[0], e[1], e[pitch_index]
        sounding = {x[pitch_index] for x in lh if x[0] <= t + 0.02 and x[0] + x[1] > t + 0.02}
        sounding |= {x[pitch_index] for x in lh if abs(x[0] - t) < 0.02}
        if len(sounding) >= 2:
            continue
        other = n + 12 if n + 12 <= 60 else n - 12
        if other < 24:
            other = n + 7
        new = list(e)
        new[pitch_index] = other
        new[3] = max(18, e[3] - 8)
        add.append(tuple(new))
    return events + add


def _resolve_special(tok: str, ch: dict, nxt: dict, style: str, rng: random.Random) -> list[int]:
    extra = _lh_extra_token(tok, ch, nxt)
    if extra is not None:
        return extra
    if tok == "NB":       # Basston des nächsten Akkords (Tumbao-Antizipation)
        return [_bass(nxt)]
    if tok.startswith("ARR"):   # Arrastre: chromatisch auf den nächsten Basston zu
        k = int(tok[3:])
        return [max(28, _bass(nxt) - k)]
    if tok.startswith("BX"):    # Baixaria: Skalenlauf abwärts/aufwärts zum nächsten Basston
        k = int(tok[2:])
        tgt = _bass(nxt)
        steps = [5, 4, 2, 1] if rng.random() < 0.5 else [-5, -3, -2, -1]
        return [max(28, min(57, tgt + steps[k]))]
    if tok in ("MO", "MI"):     # Montuno: Oberstimme in Oktaven / Mittelstimmen
        rh = sorted(ch["rh"])
        if tok == "MO":
            top = rh[-1]
            return [top - 12, top] if top - 12 >= 52 else [top]
        return rh[1:-1] or rh[:1]
    return resolve_ptoken(tok, ch, nxt, style, rng)


def _pos_strength(t: float, beats) -> float:
    for s, ln, w in beats:
        if abs(t - s) < 1e-6:
            return {3: 10, 2: 6, 1: 3}.get(w, 3)
    frac = t * 2
    if abs(frac - round(frac)) < 1e-6:
        return -3
    return -7


def pianist_occurrence(song: dict, sec_name: str, pos: int | None) -> int:
    if pos is None:
        return 0
    form = form_of(song)
    return sum(1 for n in form[:pos] if n == sec_name)


def limit_texture(events: list, qs: float, max_struck: int = MAX_STRUCK, max_sounding: int = MAX_SOUNDING) -> list:
    """Entschlackt den Klaviersatz: [(Einsatz, Dauer, MIDI, Velocity, Hand)] -> gleiches Format.
    - Höchstens max_struck Tasten pro Anschlag (Töne innerhalb ~0,12 s gelten als gleichzeitig, auch gebrochen).
    - Bassbereich: unter E3 nur Oktave/Quinte über dem tiefsten Ton, unter A2 keine Sexten/Septimen,
      keine Sekunden unterhalb von C4 (Low-Interval-Limits, damit der Bass nicht mulmig wird).
    - Höchstens max_sounding klingende Töne: ältere gehaltene Töne werden rechtzeitig losgelassen.
    Die Melodie (Hand "M") und der tiefste Basston bleiben immer erhalten."""
    if not events:
        return events
    win = 0.12 / max(qs, 1e-3)
    evs = sorted([list(e) for e in events], key=lambda e: (e[0], e[2]))
    clusters, cur = [], [evs[0]]
    for e in evs[1:]:
        if e[0] - cur[0][0] <= win:
            cur.append(e)
        else:
            clusters.append(cur)
            cur = [e]
    clusters.append(cur)
    kept: list[list] = []
    for cl in clusters:
        # gleiche Taste nur einmal
        by_pitch = {}
        for e in cl:
            old = by_pitch.get(e[2])
            if old is None or (e[4] == "M" and old[4] != "M") or (old[4] != "M" and e[3] > old[3]):
                by_pitch[e[2]] = e
        cl = sorted(by_pitch.values(), key=lambda e: e[2])
        lowest = cl[0][2]
        out = [cl[0]]
        for e in cl[1:]:
            n = e[2]
            if e[4] != "M":
                iv = n - lowest
                if n < 52 and iv < 7:
                    continue
                if n < 45 and iv % 12 not in (0, 7):
                    continue
                if n < 60 and out and 0 < n - out[-1][2] <= 2 and out[-1][4] != "M":
                    continue
            out.append(e)
        cl = out
        t_cl = cl[0][0]
        recent = sum(1 for k in kept if t_cl - k[0] < 0.12 / max(qs, 1e-3) and k[2] not in {e[2] for e in cl})
        limit = max(2, max_struck - recent)
        while len(cl) > limit:
            top_keep = max((e for e in cl if e[4] == "M"), default=None, key=lambda e: e[2])
            top = top_keep or max((e for e in cl if e[4] == "R"), default=cl[-1], key=lambda e: e[2])
            cands = [e for e in cl if e[4] != "M" and e is not cl[0] and e is not top]
            if not cands:
                break
            pcs = {}
            for e in cl:
                pcs.setdefault(e[2] % 12, []).append(e)
            dup = [e for e in cands if len(pcs[e[2] % 12]) > 1]
            if dup:
                victim = sorted(dup, key=lambda e: (e[4] == "L", -abs(e[2] - 60)))[0]
            else:
                rh_inner = [e for e in cands if e[4] == "R"]
                pool = rh_inner or cands
                mid = sorted(pool, key=lambda e: e[2])[len(pool) // 2]
                victim = mid
            cl.remove(victim)
        # gehaltene Töne begrenzen
        t = cl[0][0]
        sounding = [k for k in kept if k[0] < t and k[0] + k[1] > t + 0.01]
        excess = len(sounding) + len(cl) - max_sounding
        if excess > 0:
            low_bass = min((k[2] for k in sounding), default=None)
            for k in sorted(sounding, key=lambda k: (k[4] == "M", k[2] == low_bass, k[0])):
                if excess <= 0 or k[4] == "M":
                    break
                k[1] = max(0.05, t - k[0] - 0.02)
                excess -= 1
        kept.extend(cl)
    # Abschluss-Durchlauf als Garantie: Anschläge im 70-ms-Fenster und klingende Töne zählen
    kept.sort(key=lambda e: (e[0], e[4] != "M", e[2]))
    final, active = [], []
    w70 = 0.07 / max(qs, 1e-3)
    for e in kept:
        t = e[0]
        recent = [k for k in final if t - k[0] <= w70 and k[2] != e[2]]
        if len(recent) >= max_struck:
            if e[4] != "M":
                continue
            drop = next((k for k in sorted(recent, key=lambda k: -k[2]) if k[4] == "R"), None) or \
                next((k for k in recent if k[4] != "M"), None)
            if drop is None:
                continue
            final.remove(drop)
            if drop in active:
                active.remove(drop)
        active = [k for k in active if k[0] + k[1] > t + 0.02]
        while len(active) + 1 > max_sounding:
            k = min((k for k in active if k[4] != "M"), default=None, key=lambda k: k[0])
            if k is None:
                break
            k[1] = max(0.04, t - k[0] - 0.01)
            active.remove(k)
        final.append(e)
        active.append(e)
    return [tuple(e) for e in sorted(final, key=lambda e: (e[0], e[2]))]


def pianist_section_events(song: dict, si: int, occurrence: int = 0, final: bool = False,
                           with_melody: bool = False, pedal_sim: bool = True) -> list[tuple]:
    """Interpretation eines Songteils durch den "Pianisten".
    Liefert [(Einsatz, Dauer, MIDI, Velocity, Hand)] in Vierteln relativ zum Beginn des Teils;
    Hand: "L", "R" oder "M" (Melodie in der rechten Hand). Deterministisch je Song, Teil und Wiederholung."""
    sec = song["sections"][si]
    style = song["style"]
    feel = PIANIST_FEEL.get(style, PIANIST_FEEL["Pop"])
    groove = STYLE_GROOVE.get(style, g_pop)
    ts = song["ts"]
    bq = bar_quarters(ts)
    beats = meter_beats(ts)
    qs = quarter_seconds(song["bpm"], ts)
    rng = random.Random(f"{song.get('pianist_seed', 0)}|{sec['name']}|{occurrence}|{int(with_melody)}")
    chords = sec["chords"]
    nbars = sec["bars"]
    base = SECTION_DYN.get(sec["name"], 66) + min(8, 3 * occurrence)
    dense = sec["name"] in ("Chorus",) or (sec["name"] == "Bridge" and rng.random() < 0.4) or occurrence >= 2
    swing_ok = ts in ("4/4", "3/4", "5/4")

    def chord_index_at(t):
        for i, ch in enumerate(chords):
            if ch["start"] - 1e-6 <= t < ch["start"] + ch["dur"] - 1e-6:
                return i
        return len(chords) - 1 if t >= 0 else 0

    def next_chord(i):
        return chords[i + 1] if i + 1 < len(chords) else chords[0]

    raw = []   # (t_abs, dur, notes, vel, hand, chord_idx)
    pushes = set()
    lh_fig = lh_figure_for(song, sec["name"], occurrence)
    for b in range(nbars):
        b0 = b * bq
        ci0 = chord_index_at(b0)
        ci_next_bar = chord_index_at(b0 + bq) if b + 1 < nbars else None
        push = (ci_next_bar is not None and ci_next_bar != chord_index_at(b0 + bq - 0.01)
                and rng.random() < feel["push"] * (1.3 if dense else 1.0))
        if push:
            pushes.add(b + 1)
        ctx = dict(bar=b, bq=bq, beats=beats, rng=rng, dense=dense, last=(b == nbars - 1), push=push,
                   chord_change=(b == 0 or chord_index_at(b0 - 0.01) != ci0), next=next_chord(ci0))
        ctx["next_differs"] = _bass(next_chord(chord_index_at(b0 + bq - 0.01))) != _bass(chords[chord_index_at(b0 + bq - 0.01)])
        evs = [e for e in groove(ctx) if e[3] != "L"] + lh_bar_events(song, ctx, lh_fig)
        # Phrasenbogen über 4 Takte und Steigerung im Pre-Chorus, Abnahme im Outro
        arc = (0, 2, 4, -2)[b % 4]
        if sec["name"] == "Pre-Chorus":
            arc += int(10 * b / max(1, nbars - 1))
        if sec["name"] == "Outro" and final:
            arc -= int(14 * b / max(1, nbars - 1))
        for t, d, tok, hand, acc in evs:
            if t >= bq - 1e-6 or t < -0.5:
                continue
            ta = b0 + t
            if hand == "R" and b in pushes and t < 0.25 and b > 0:
                continue   # wurde vorgezogen
            ci = chord_index_at(ta)
            ch = chords[ci]
            nxt = next_chord(ci)
            if push and hand == "R" and t >= bq - 0.5 - 1e-6:
                ch = chords[ci_next_bar]
                nxt = next_chord(ci_next_bar)
                d = max(d, bq - t + 0.5)
                ci = ci_next_bar
            if tok == "GR":    # Vorschlag einen Halbton unter dem Ton nach dem Slide
                tgt = sorted(ch["rh"])[-2] if len(ch["rh"]) > 2 else ch["rh"][-1]
                notes = [tgt - 1]
            else:
                notes = _resolve_special(tok, ch, nxt, style, rng)
            if not notes:
                continue
            vel = base + arc + _pos_strength(t, beats) + acc * 10 + rng.gauss(0, 3)
            if hand == "L":
                vel -= 4
            raw.append([ta, d, notes, vel, hand, ci])

    # Akkordwechsel ohne Anschlag absichern und Töne am Akkordwechsel abschneiden
    for ci, ch in enumerate(chords):
        st = ch["start"]
        for hand, tok in (("L", "B"), ("R", "R")):
            if not any(abs(e[0] - st) < 0.13 and e[4] == hand for e in raw) and \
                    not any(e[4] == hand and e[5] == ci and e[0] < st for e in raw):
                nxt = next_chord(ci)
                raw.append([st, min(ch["dur"], 1.0), resolve_ptoken(tok, ch, nxt, style, rng),
                            base + 2 - (4 if hand == "L" else 0), hand, ci])
    for e in raw:
        ch = chords[e[5]]
        end = ch["start"] + ch["dur"]
        artic = PIANIST_ARTIC.get(style, 0.75)
        if feel["pedal"] and pedal_sim and e[4] in ("L", "R"):
            # Pedal sparsam: Klang etwas verlängern, vor dem Akkordwechsel aber Pedal heben
            e[1] = max(e[1] * artic, min(end - e[0] - 0.12, e[1] * 1.5))
        else:
            e[1] = max(0.06, e[1] * artic)
        if e[0] + e[1] > end - 0.04 and e[0] < end - 0.1:
            e[1] = max(0.08, end - e[0] - 0.06)

    # Variante „Mit Melodie“: rechte Hand übernimmt die Melodie, Begleitung weicht aus
    if with_melody and sec["melody"]:
        mel = sorted(sec["melody"], key=lambda n: n["start"])

        def sounding(t):
            return any(n["start"] - 0.05 <= t < n["start"] + n["dur"] for n in mel)

        kept = []
        for e in raw:
            if e[4] == "R":
                if sounding(e[0]):
                    continue
                prev_m = [n["midi"] for n in mel if n["start"] <= e[0]]
                cap = (prev_m[-1] if prev_m else mel[0]["midi"]) - 2
                e[2] = [n for n in e[2] if n <= cap]
                e[3] -= 8
                if not e[2]:
                    continue
            kept.append(e)
        raw = kept
        # Wenn die linke Hand nur Basstöne spielt, ergänzt sie Mittelstimmen auf schweren Zählzeiten
        lh_has_chords = any(e[4] == "L" and len(e[2]) > 1 and max(e[2]) >= 48 for e in raw)
        for n in mel:
            ci = chord_index_at(max(0.0, n["start"]))
            ch = chords[ci]
            vel = base + 14 + (6 if n.get("stressed") else 0) + rng.gauss(0, 2)
            raw.append([n["start"], n["dur"] * 0.92, [n["midi"]], vel, "M", ci])
            if n.get("stressed") or n["dur"] >= 1.0 or abs(n["start"] - ch["start"]) < 1e-6:
                pcs = _chord_pcs(ch) - {n["midi"] % 12}
                cands = [p for p in range(n["midi"] - 12, n["midi"] - 2) if p % 12 in pcs and p >= 53]
                under = sorted(cands, key=lambda p: -p)[:2]
                if under:
                    raw.append([n["start"], max(0.25, n["dur"]), under, vel - 20, "R", ci])
        if not lh_has_chords and style not in ("Ballade", "ECM", "Fado"):
            for bb in range(nbars):
                for s_, ln, w in beats:
                    if w < 2:
                        continue
                    t = bb * bq + s_ + (0.0 if style in ("Ballade", "ECM", "Fado") else 0.5)
                    ci = chord_index_at(t)
                    raw.append([t, 0.9 if ln > 1 or style in ("Ballade", "ECM") else 0.45,
                                shell_voicing(chords[ci]), base - 10, "L", ci])

    # Agogik: Swing, Laid-back, gebrochene Akkorde, menschliches Timing; Ritardando am Songende
    def swing(t):
        if not swing_ok:
            return t
        beat = math.floor(t + 1e-9)
        frac = t - beat
        if abs(frac - 0.5) < 1e-6 and feel["swing"] != 0.5:
            return beat + feel["swing"]
        if feel["swing16"] != 0.5 and (abs(frac - 0.25) < 1e-6 or abs(frac - 0.75) < 1e-6):
            return t + (feel["swing16"] - 0.5) * 0.5
        return t

    total = sec["bars"] * bq
    rit_from = total - 2 * bq

    def warp(t):
        if not final or t <= rit_from:
            return t
        x = (t - rit_from) / (2 * bq)
        return t + 0.9 * bq * x * x

    out = []
    for t, d, notes, vel, hand, ci in raw:
        ts_ = swing(t)
        if hand in ("R",):
            ts_ += feel["laid"] / qs
        ts_ += rng.gauss(0, feel["human"]) / qs
        notes = sorted(set(int(n) for n in notes if 21 <= n <= 108))
        roll = feel["roll"] / qs if len(notes) > 2 and hand != "M" else 0.0
        for k, n in enumerate(notes):
            t0 = ts_ + k * roll
            t1 = t0 + d
            v = int(max(18, min(124, vel - (k * 1.5 if hand == "R" and k < len(notes) - 1 else 0))))
            out.append((warp(t0), max(0.06, warp(t1) - warp(t0)), n, v, hand))
    if final and chords:
        last = chords[-1]
        end = warp(total)
        out.append((warp(last["start"] + last["dur"] - 0.01), 1.5, _bass(last) - 12 if _bass(last) - 12 >= 28 else _bass(last),
                    base - 6, "L"))
        out = [(t, d if t + d < end - 0.5 else d + 1.2, n, v, h) for t, d, n, v, h in out]
    out = ensure_lh_two_keys(out)
    out = limit_texture(out, qs)
    out = limit_texture(ensure_lh_two_keys(out), qs)   # zweite Taste nach dem Entschlacken ggf. als Oktave
    out.sort(key=lambda e: (e[0], e[2], e[4] == "M"))
    mel_on = [(t, n) for t, d, n, v, h in out if h == "M"]
    if mel_on:
        out = [e for e in out if e[4] == "M" or not any(n == e[2] and abs(t - e[0]) < 0.06 for t, n in mel_on)]
    # gleiche Taste erneut angeschlagen: vorherigen Ton rechtzeitig loslassen (sauberes MIDI)
    nxt_on: dict[int, float] = {}
    fixed = []
    for t, d, n, v, h in reversed(out):
        nt = nxt_on.get(n)
        if nt is not None and t + d > nt - 0.02:
            if nt - t < 0.04:
                continue      # doppelter Anschlag im selben Moment
            d = max(0.03, nt - t - 0.02)
        nxt_on[n] = t
        fixed.append((t, d, n, v, h))
    fixed.reverse()
    return fixed


def pianist_label(song: dict, sec_name: str | None = None) -> str:
    lab = PIANIST_FEEL.get(song["style"], PIANIST_FEEL["Pop"])["label"]
    if sec_name:
        lab += " · LH: " + LH_FIGURE_NAMES[lh_figure_for(song, sec_name, 0)]
    return lab


def melody_warp_time(song: dict, sec: dict, t: float, final: bool) -> float:
    """Gleiches Ritardando für Melodie-Markierungen wie in pianist_section_events."""
    if not final:
        return t
    bq = bar_quarters(song["ts"])
    total = sec["bars"] * bq
    rit_from = total - 2 * bq
    if t <= rit_from:
        return t
    x = (t - rit_from) / (2 * bq)
    return t + 0.9 * bq * x * x


# ============================================================================
# 7. MIDI-EXPORT (mido, Standard MIDI File Typ 1, 480 TPQ)
# ============================================================================
TPQ = 480


def kebab(text: str) -> str:
    text = text.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    text = text.replace("Ä", "Ae").replace("Ö", "Oe").replace("Ü", "Ue").replace("#", "sharp")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text or "song"


def export_filename(song: dict, ext: str) -> str:
    return kebab(f"{song['title'] or 'song'} {song['style']} {key_international(song['tonic'], song['mode'])}") + ext


# ----------------------------------------------------------------------------
# Song-Ablauf (Form): gängige Formen aus der Musikliteratur
# ----------------------------------------------------------------------------
I_, V_, P_, C_, B_, O_ = "Intro", "Verse", "Pre-Chorus", "Chorus", "Bridge", "Outro"
FORM_PRESETS = {
    "Verse–Chorus mit Bridge (Pop)": [I_, V_, P_, C_, V_, P_, C_, B_, C_, C_, O_],
    "Verse–Chorus kompakt": [I_, V_, C_, V_, C_, C_, O_],
    "Ballade (Doppel-Strophe)": [I_, V_, V_, P_, C_, V_, P_, C_, B_, C_, O_],
    "AABA (32-Takt-Standard)": [I_, V_, V_, B_, V_, O_],
    "AABA mit Refrain (Tin Pan Alley)": [I_, V_, V_, B_, V_, C_, C_, O_],
    "12-Takt-Blues-Chorusse": [I_, V_, V_, C_, C_, V_, O_],
    "ABA (dreiteilig, Tango/ECM)": [I_, V_, V_, C_, C_, V_, O_],
    "Rondo A–B–A–C–A (Choro)": [I_, V_, V_, C_, V_, B_, V_, O_],
    "Strophenlied (Fado/Milonga)": [I_, V_, C_, V_, C_, V_, C_, O_],
    "Gospel mit Vamp": [I_, V_, C_, V_, C_, B_, C_, C_, C_, O_],
    "Son/Salsa (Largo → Montuno → Mambo)": [I_, V_, V_, C_, C_, B_, C_, C_, O_],
    "Samba-Enredo": [I_, V_, P_, C_, V_, P_, C_, C_, O_],
}
STYLE_FORM = {
    "Pop": "Verse–Chorus mit Bridge (Pop)", "Jazz": "AABA (32-Takt-Standard)", "Blues": "12-Takt-Blues-Chorusse",
    "Ballade": "Ballade (Doppel-Strophe)", "Bossa Nova": "AABA (32-Takt-Standard)",
    "Fado": "Strophenlied (Fado/Milonga)", "Fusion": "ABA (dreiteilig, Tango/ECM)",
    "Neo-Soul": "Verse–Chorus mit Bridge (Pop)", "ECM": "ABA (dreiteilig, Tango/ECM)", "Gospel": "Gospel mit Vamp",
    "Samba": "Samba-Enredo", "Tango": "ABA (dreiteilig, Tango/ECM)", "Milonga": "Strophenlied (Fado/Milonga)",
    "Salsa/Son": "Son/Salsa (Largo → Montuno → Mambo)", "Choro": "Rondo A–B–A–C–A (Choro)",
    "Cumbia": "Verse–Chorus kompakt",
}


def suggest_form(style: str) -> list[str]:
    return list(FORM_PRESETS[STYLE_FORM.get(style, "Verse–Chorus mit Bridge (Pop)")])


def section_index(song: dict, name: str) -> int | None:
    for i, sec in enumerate(song["sections"]):
        if sec["name"] == name:
            return i
    return None


def form_of(song: dict) -> list[str]:
    form = [n for n in song.get("form") or [] if section_index(song, n) is not None]
    return form or [sec["name"] for sec in song["sections"]]


def clean_gemini_form(song: dict, raw) -> list[str] | None:
    """Prüft den von Gemini vorgeschlagenen Ablauf. Fehlt der Chorus oder der Pre-Chorus, obwohl der
    Stil-Vorschlag sie vorsieht, wird ergänzt bzw. der Stil-Vorschlag verwendet (None)."""
    form = [n for n in (raw or []) if n in SECTION_NAMES]
    if not 3 <= len(form) <= 24 or "Verse" not in form:
        return None
    suggested = suggest_form(song["style"])
    if "Chorus" in suggested and "Chorus" not in form:
        return None
    if "Pre-Chorus" in suggested and "Pre-Chorus" not in form:
        fixed = []
        for k, n in enumerate(form):
            if n == "Chorus" and k > 0 and form[k - 1] == "Verse":
                fixed.append("Pre-Chorus")
            fixed.append(n)
        form = fixed
    return form


def form_labels(form: list[str]) -> list[str]:
    """["Verse", "Chorus", "Verse"] -> ["Verse 1", "Chorus", "Verse 2"] (Nummer nur bei Wiederholung)."""
    total = {n: form.count(n) for n in form}
    seen: dict[str, int] = {}
    out = []
    for n in form:
        seen[n] = seen.get(n, 0) + 1
        out.append(f"{n} {seen[n]}" if total[n] > 1 else n)
    return out


def song_timeline(song: dict, section_indices=None):
    """Liefert [(Abschnitts-Offset in Vierteln, Abschnittsindex)] – standardmäßig entlang des Song-Ablaufs."""
    if section_indices is None:
        idx = [section_index(song, n) for n in form_of(song)]
    else:
        idx = list(section_indices)
    out, t = [], 0.0
    for i in idx:
        out.append((t, i))
        t += section_length(song["sections"][i])
    return out, t


def export_midi(song: dict, path: str, mode: str = "Blockakkord", with_melody: bool = True) -> None:
    """mode = "Blockakkord", "Arpeggio" (Begleitmuster der Songteile) oder "Pianist" (stilgerechte
    Begleitung, linke und rechte Hand als eigene Spuren). with_melody=False: nur Begleitung."""
    if mido is None:
        raise RuntimeError("Paket 'mido' ist nicht installiert.")
    num, den = (int(x) for x in song["ts"].split("/"))
    mid = mido.MidiFile(type=1, ticks_per_beat=TPQ)
    tempo_us = int(round(quarter_seconds(song["bpm"], song["ts"]) * 1_000_000))

    meta = mido.MidiTrack()
    meta.append(mido.MetaMessage("track_name", name=song["title"] or "Song", time=0))
    meta.append(mido.MetaMessage("set_tempo", tempo=tempo_us, time=0))
    meta.append(mido.MetaMessage("time_signature", numerator=num, denominator=den,
                                 clocks_per_click=36 if den == 8 else 24, notated_32nd_notes_per_beat=8, time=0))
    try:
        meta.append(mido.MetaMessage("key_signature", key=key_for_mido(song["tonic"], song["mode"]), time=0))
    except (ValueError, KeyError):
        pass
    timeline, total = song_timeline(song)
    markers = []
    labels = form_labels([song["sections"][si]["name"] for _o, si in timeline])
    for (off, si), label in zip(timeline, labels):
        markers.append((int(round(off * TPQ)), label))
    last = 0
    for tick, name in markers:
        meta.append(mido.MetaMessage("marker", text=name, time=tick - last))
        last = tick
    meta.append(mido.MetaMessage("end_of_track", time=max(0, int(round(total * TPQ)) - last)))
    mid.tracks.append(meta)

    def to_track(name, program, channel, events):
        tr = mido.MidiTrack()
        tr.append(mido.MetaMessage("track_name", name=name, time=0))
        tr.append(mido.Message("program_change", program=program, channel=channel, time=0))
        # Sortierung: Zeit, dann Note-Off vor Note-On, Lyrics vor Note-On
        order = {"note_off": 0, "cc_off": 1, "cc_on": 2, "lyrics": 3, "note_on": 4}
        events.sort(key=lambda e: (e[0], order[e[1]]))
        cur = 0
        for tick, kind, a, b in events:
            delta = max(0, tick - cur)
            if kind == "lyrics":
                tr.append(mido.MetaMessage("lyrics", text=a, time=delta))
            elif kind == "note_on":
                tr.append(mido.Message("note_on", note=a, velocity=b, channel=channel, time=delta))
            elif kind in ("cc_on", "cc_off"):
                tr.append(mido.Message("control_change", control=a, value=b, channel=channel, time=delta))
            else:
                tr.append(mido.Message("note_off", note=a, velocity=0, channel=channel, time=delta))
            cur = max(cur, tick)
        tr.append(mido.MetaMessage("end_of_track", time=0))
        return tr

    if mode == "Pianist":
        rh_ev, lh_ev, pedal = [], [], []
        use_pedal = PIANIST_FEEL.get(song["style"], {}).get("pedal", False)
        for pos, (off, si) in enumerate(timeline):
            sec = song["sections"][si]
            occ = pianist_occurrence(song, sec["name"], pos)
            final = pos == len(timeline) - 1
            for st, du, n, vel, hand in pianist_section_events(song, si, occ, final, with_melody,
                                                               pedal_sim=False):
                t0 = max(0, int(round((off + st) * TPQ)))
                t1 = t0 + max(20, int(round(du * TPQ)) - 8)
                target = lh_ev if hand == "L" else rh_ev
                target += [(t0, "note_on", int(n), int(vel)), (t1, "note_off", int(n), 0)]
            if with_melody:
                for n in sec["melody"]:
                    t0 = max(0, int(round((off + melody_warp_time(song, sec, n["start"], final)) * TPQ)))
                    rh_ev.append((t0, "lyrics", n["syl"].replace("-", "") + ("" if n["syl"].endswith("-") else " "), 0))
            if use_pedal:
                for ch in sec["chords"]:
                    a = int(round((off + ch["start"]) * TPQ)) + 24
                    pedal += [(max(0, a - 40), "cc_off", 64, 0), (a, "cc_on", 64, 127)]
        if use_pedal:
            pedal.append((int(round(total * TPQ)) + 4 * TPQ, "cc_off", 64, 0))
            lh_ev += pedal
        mid.tracks.append(to_track("Klavier rechte Hand" + (" + Melodie" if with_melody else ""), 0, 0, rh_ev))
        mid.tracks.append(to_track("Klavier linke Hand", 0, 1, lh_ev))
        mid.save(path)
        return

    piano, voice = [], []
    for off, si in timeline:
        sec = song["sections"][si]
        for ch in sec["chords"]:
            base = off + ch["start"]
            for st, du, n, vel in piano_events(song, sec, ch, mode):
                t0 = int(round((base + st) * TPQ))
                t1 = t0 + max(30, int(round(du * TPQ)) - (40 if mode != "Arpeggio" else 10))
                piano += [(t0, "note_on", int(n), int(vel)), (t1, "note_off", int(n), 0)]
        for n in sec["melody"]:
            t0 = int(round((off + n["start"]) * TPQ))
            if t0 < 0:
                t0 = 0
            t1 = t0 + max(60, int(round(n["dur"] * TPQ)) - 20)
            voice.append((t0, "lyrics", n["syl"].replace("-", "") + ("" if n["syl"].endswith("-") else " "), 0))
            voice += [(t0, "note_on", n["midi"], 90 if n.get("stressed") else 78), (t1, "note_off", n["midi"], 0)]
    mid.tracks.append(to_track("Klavier (Voicings)", 0, 0, piano))
    if with_melody:
        mid.tracks.append(to_track("Gesangsmelodie", 53, 1, voice))
    mid.save(path)


# ============================================================================
# 8. A4-LEADSHEET (HTML mit Print-Stylesheet)
# ============================================================================

def leadsheet_kb_range(song: dict) -> tuple[int, int]:
    """Gemeinsamer Tastaturausschnitt für alle Mini-Tastaturen eines Songs (ganze Oktaven C … B),
    damit Bass, Voicing und Melodie immer vollständig sichtbar sind und alle Grafiken gleich aussehen."""
    notes = []
    for sec in song["sections"]:
        for ch in sec["chords"]:
            notes += list(ch["lh"]) + list(ch["rh"])
        notes += [n["midi"] for n in sec["melody"]]
    if not notes:
        return KB_LOW, KB_HIGH
    lo = min(min(notes), KB_LOW) // 12 * 12
    hi = max(max(notes), KB_HIGH) // 12 * 12 + 11
    return lo, hi


def mini_keyboard_svg(lh, rh, mel, flats=None, rng: tuple[int, int] = (KB_LOW, KB_HIGH)) -> str:
    """Skalierbares SVG einer Klaviatur (Breite = 100 % des verfügbaren Platzes) mit markierten Tasten:
    blau = linke Hand, gold = rechte Hand, grüner Punkt = Melodie. Kleine Punkte markieren jedes c zur Orientierung."""
    lo, hi = rng
    white_w, white_h, black_w, black_h = 10, 42, 6.4, 26
    whites = [n for n in range(lo, hi + 1) if n % 12 in (0, 2, 4, 5, 7, 9, 11)]
    width = len(whites) * white_w
    lh_set, rh_set, mel_set = set(lh), set(rh), set(mel)

    def color(n, default):
        if n in rh_set:
            return "#f5a524"
        if n in lh_set:
            return "#3b82f6"
        return default

    parts = [f'<svg class="kb" viewBox="0 0 {width} {white_h}" preserveAspectRatio="none">']
    pos = {}
    for i, n in enumerate(whites):
        pos[n] = i
        parts.append(f'<rect x="{i * white_w}" y="0" width="{white_w}" height="{white_h}" '
                     f'fill="{color(n, "#fff")}" stroke="#555" stroke-width="0.8"/>')
        if n % 12 == 0:
            parts.append(f'<circle cx="{i * white_w + white_w / 2}" cy="{white_h - 4}" r="1.6" fill="#999"/>')
        if n in mel_set:   # Melodie als grüner Punkt – die Farben von LH/RH bleiben sichtbar
            parts.append(f'<circle cx="{i * white_w + white_w / 2}" cy="{white_h - 10}" r="3.6" '
                         f'fill="#10b981" stroke="#065f46" stroke-width="0.8"/>')
    for n in range(lo, hi + 1):
        if n % 12 in (1, 3, 6, 8, 10) and n - 1 in pos:
            x = (pos[n - 1] + 1) * white_w - black_w / 2
            parts.append(f'<rect x="{x:.2f}" y="0" width="{black_w}" height="{black_h}" '
                         f'fill="{color(n, "#222")}" stroke="#222" stroke-width="0.6"/>')
            if n in mel_set:
                parts.append(f'<circle cx="{x + black_w / 2:.2f}" cy="{black_h - 5}" r="2.8" '
                             f'fill="#10b981" stroke="#d1fae5" stroke-width="0.8"/>')
    parts.append("</svg>")
    return "".join(parts)


def build_leadsheet_html(song: dict, auto_print: bool = True, mode: str = "Blockakkord",
                         orientation: str = "A4 hoch") -> str:
    """A4-Leadsheet entlang des Song-Ablaufs: Ablaufplan oben, jeder Teil nur einmal notiert,
    Wiederholungszeichen, Hinweise „danach …“, optional Mini-Tastaturen (per Knopf ein-/ausblendbar)."""
    flats = (song["tonic"], song["mode"])
    bq = bar_quarters(song["ts"])
    esc = html.escape
    form = form_of(song)
    labels = form_labels(form)
    # Teile in Reihenfolge des ersten Auftretens, mit Buchstaben A, B, C …
    order: list[str] = []
    for n in form:
        if n not in order:
            order.append(n)
    letters = {n: chr(65 + i) for i, n in enumerate(order)}
    # Teile, die nicht im Ablauf stehen, werden trotzdem vollständig notiert (am Ende, als „optional“)
    extra = [s["name"] for s in song["sections"] if s["name"] not in order and s["chords"]]
    for n in extra:
        letters[n] = chr(65 + len(letters))
    kb_rng = leadsheet_kb_range(song)
    landscape = orientation == "A4 quer"

    # Ablaufplan (aufeinanderfolgende Wiederholungen zusammengefasst)
    road, i = [], 0
    while i < len(form):
        j = i
        while j + 1 < len(form) and form[j + 1] == form[i]:
            j += 1
        reps = j - i + 1
        if reps == 1:
            lab = labels[i]
        elif labels[i] != form[i]:
            lab = f"{form[i]} {labels[i].split()[-1]}–{labels[j].split()[-1]}"
        else:
            lab = form[i]
        road.append(f'<span class="rd"><b class="lt">{letters[form[i]]}</b>{esc(lab)}'
                    + (f' <span class="x">{reps}×</span>' if reps > 1 else "") + "</span>")
        i = j + 1
    roadmap = '<span class="arr">→</span>'.join(road)

    sections_html = []
    for name in order + extra:
        si = section_index(song, name)
        sec = song["sections"][si]
        positions = [k for k, n in enumerate(form) if n == name]
        consecutive = any(k + 1 < len(form) and form[k + 1] == name for k in positions)
        # Hinweise: welcher Teil folgt jeweils
        nexts = []
        for k in positions:
            if k > 0 and form[k - 1] == name:
                continue
            m = k
            while m + 1 < len(form) and form[m + 1] == name:
                m += 1
            after = labels[m + 1] if m + 1 < len(form) else "Ende"
            reps = m - k + 1
            nexts.append(f"{esc(labels[k])}{f' ({reps}×)' if reps > 1 else ''} → {esc(after)}")
        if not positions:
            nexts.append("Nicht im aktuellen Ablauf – optional, im Song-Builder einfügbar")
        bars_html = []
        last_bar = sec["bars"] - 1
        for b in range(sec["bars"]):
            b0, b1 = b * bq, (b + 1) * bq
            chords = [c for c in sec["chords"] if b0 - 1e-6 <= c["start"] < b1 - 1e-6]
            if not chords:
                prev = chord_at(sec, b0)
                chords_disp = '<span class="cont">%</span>'
                kb_ch = prev
            else:
                chords_disp = " ".join(
                    f'<span class="sym{" pass" if c.get("passing") else ""}">{esc(c["symbol"])}</span>'
                    for c in chords)
                kb_ch = chords[0]
            degrees = " · ".join(esc(c["degree"]) for c in chords) if chords else ""
            voicing = ""
            if chords:
                c = chords[0]
                voicing = (f'LH {" ".join(note_name(n, flats) for n in c["lh"])} · '
                           f'RH {"-".join(note_name(n, flats) for n in c["rh"])}')
            mel = [n for n in sec["melody"] if (b0 - 1e-6 <= n["start"] < b1 - 1e-6) or (b == 0 and n["start"] < 0)]
            notes_html = "".join(
                f'<span class="n"><span class="p">{esc(note_name(n["midi"], flats))}</span>'
                f'<span class="s{" st" if n.get("stressed") else ""}">{esc(n["syl"])}</span></span>'
                for n in mel)
            # Mini-Tastaturen: eine pro Akkord im Takt, bei mehreren Akkorden untereinander (mit Akkordname)
            kb_list = chords if chords else ([kb_ch] if kb_ch else [])
            kbs = []
            for c in kb_list:
                c0 = max(b0, c["start"])
                c1 = min(b1, c["start"] + c["dur"])
                mel_c = [n["midi"] for n in mel
                         if c0 - 1e-6 <= max(n["start"], b0) < c1 - 1e-6]
                cap = (f'<div class="kbl">{esc(c["symbol"])}</div>' if len(kb_list) > 1 else "")
                kbs.append(f'<div class="kbc">{cap}'
                           + mini_keyboard_svg(c["lh"], c["rh"], mel_c, flats, kb_rng) + "</div>")
            kb = f'<div class="kbrow">{"".join(kbs)}</div>' if kbs else ""
            cls = ["bar"]
            marks = ""
            if consecutive and b == 0:
                cls.append("rs")
            if consecutive and b == last_bar:
                cls.append("re")
                maxrep = max(sum(1 for _ in g) for k, g in itertools.groupby(form) if k == name)
                marks += f'<span class="repx">{maxrep}×</span>'
            if name == "Outro" and b == last_bar and form and form[-1] == "Outro":
                marks += '<span class="fine">𝄐 Fine</span>'
            bars_html.append(
                f'<div class="{" ".join(cls)}"><div class="chords">{chords_disp}{marks}</div>'
                f'<div class="deg">{degrees}</div><div class="voi">{esc(voicing)}</div>'
                f'<div class="mel">{notes_html}</div>{kb}</div>')
        lyr_blocks = ""
        if sec["lines"]:
            v1 = "".join(f"<div>{esc(l)}</div>" for l in sec["lines"])
            if sec.get("lines2") and len(positions) > 1:
                v2 = "".join(f"<div>{esc(l)}</div>" for l in sec["lines2"])
                lyr_blocks = (f'<div class="lyr2"><div><b>1.</b>{v1}</div><div><b>2.</b>{v2}</div></div>')
            else:
                lyr_blocks = f'<div class="lyr">{v1}</div>'
        accomp = "Blockakkorde"
        if mode == "Arpeggio":
            accomp = song.get("patterns", {}).get(sec["name"], "Arpeggio")
        elif mode == "Pianist":
            accomp = "Pianist: " + pianist_label(song, sec["name"])
        times = (f"{len(positions)}× im Song" if len(positions) > 1 else
                 "1× im Song" if positions else "nicht im Ablauf")
        sections_html.append(
            f'<section class="part{"" if positions else " opt"}"><h2><b class="lt">{letters[name]}</b>{esc(name.upper())} '
            f'<small>{sec["bars"]} Takte · {times} · {esc(accomp)}</small></h2>'
            f'<div class="next">{" &nbsp;|&nbsp; ".join(nexts)}</div>'
            f'<div class="grid">{"".join(bars_html)}</div>{lyr_blocks}</section>')
    unused_html = ""
    total_bars = sum(song["sections"][section_index(song, n)]["bars"] for n in form)
    dur_s = total_bars * bq * quarter_seconds(song["bpm"], song["ts"])
    print_js = ("<script>window.addEventListener('load',function(){setTimeout(function(){window.print();},500);});</script>"
                if auto_print else "")
    title = esc(song["title"] or "Unbenannter Song")
    return f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><title>{title} – Leadsheet</title>
<style>
@page {{ size: A4 {'landscape' if landscape else 'portrait'}; margin: 10mm; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: #2b2d31; font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif; color: #111; }}
.toolbar {{ position: sticky; top: 0; background: #1e1f22; padding: 10px; text-align: center; z-index: 5; }}
.toolbar button {{ background: #f5a524; border: 0; color: #111; font-weight: 600; padding: 7px 14px; margin: 0 4px;
  border-radius: 6px; cursor: pointer; font-size: 13px; }}
.toolbar button.alt {{ background: #3a3d45; color: #eee; }}
.sheet {{ width: 210mm; min-height: 297mm; margin: 16px auto; background: #fff; padding: 12mm 11mm;
  box-shadow: 0 6px 30px rgba(0,0,0,.45); }}
header {{ display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 2.5px solid #111;
  padding-bottom: 5px; margin-bottom: 7px; }}
h1 {{ font-family: Georgia, "Times New Roman", serif; font-size: 28px; margin: 0; letter-spacing: .5px; }}
.sub {{ font-size: 11px; color: #555; margin-top: 2px; }}
.badge {{ text-align: right; font-size: 12px; line-height: 1.5; }}
.badge b {{ display: inline-block; border: 1.5px solid #111; border-radius: 4px; padding: 0 6px; margin-left: 4px; }}
.road {{ border: 1.5px solid #111; border-radius: 6px; padding: 5px 7px; margin-bottom: 8px; font-size: 12px;
  line-height: 2; break-inside: avoid; }}
.road .t {{ font-weight: 700; margin-right: 6px; }}
.rd {{ display: inline-block; border: 1px solid #999; border-radius: 4px; padding: 0 6px; background: #fafafa; line-height: 1.5; }}
.rd .x {{ font-weight: 700; color: #b45309; }}
.arr {{ margin: 0 4px; color: #777; }}
.lt {{ display: inline-block; background: #111; color: #fff; border-radius: 3px; padding: 0 4px; margin-right: 4px;
  font-size: 11px; }}
.concept {{ font-size: 10.5px; color: #444; margin: -3px 0 6px; }}
body.land .sheet {{ width: 297mm; min-height: 210mm; }}
body.land .grid {{ grid-template-columns: repeat(4, 1fr); }}
body.land .bar {{ min-height: 14mm; }}
.part.opt h2 {{ color: #666; }}
.part.opt .next {{ color: #777; }}
.part {{ break-inside: avoid; page-break-inside: avoid; margin-bottom: 8px; }}
.part h2 {{ font-size: 13px; margin: 4px 0 1px; letter-spacing: 1px; }}
.part h2 small {{ font-weight: 400; color: #666; letter-spacing: 0; }}
.next {{ font-size: 9.5px; color: #b45309; margin-bottom: 2px; }}
.grid {{ display: grid; grid-template-columns: repeat(4, 1fr); border-left: 2px solid #111; }}
.bar {{ position: relative; border-right: 1.5px solid #111; border-bottom: 1px solid #ddd; padding: 2px 5px 3px;
  min-height: 15mm; display: flex; flex-direction: column; gap: 0; }}
.grid .bar:nth-child(4n) {{ border-right-width: 2px; }}
.bar.rs {{ border-left: 4px double #111; padding-left: 11px; }}
.bar.rs::before {{ content: ":"; position: absolute; left: 2px; top: 40%; font-weight: 900; font-size: 16px; }}
.bar.re {{ border-right: 4px double #111 !important; padding-right: 11px; }}
.bar.re::after {{ content: ":"; position: absolute; right: 2px; top: 40%; font-weight: 900; font-size: 16px; }}
.repx {{ float: right; font-size: 11px; color: #b45309; font-family: "Segoe UI", Arial, sans-serif; margin-right: 8px; }}
.fine {{ float: right; font-size: 12px; font-family: "Segoe UI", Arial, sans-serif; }}
.chords {{ font-family: Georgia, serif; font-weight: 700; font-size: 17px; white-space: nowrap; }}
.chords .sym + .sym {{ margin-left: 8px; }}
.cont {{ color: #888; }}
.chords .sym.pass {{ font-size: 13px; font-style: italic; color: #8a5a00; }}
.chords .sym.pass::before {{ content: "→ "; font-size: 10px; }}
.deg {{ font-size: 9px; color: #8a5a00; font-style: italic; }}
.voi {{ font-size: 7.5px; color: #555; font-family: Consolas, monospace; }}
.mel {{ display: flex; flex-wrap: wrap; gap: 0 3px; margin-top: 1px; }}
.n {{ display: inline-flex; flex-direction: column; align-items: center; }}
.n .p {{ font-size: 7.5px; color: #0a7d55; font-family: Consolas, monospace; }}
.n .s {{ font-size: 11px; }}
.n .s.st {{ font-weight: 700; }}
.kbrow {{ display: flex; flex-direction: column; gap: 2px; margin-top: auto; padding-top: 2px; }}
.kbc {{ min-width: 0; }}
.kbl {{ font-family: Georgia, serif; font-size: 8.5px; font-weight: 700; color: #444; line-height: 1.1; }}
.kb {{ display: block; width: 100%; height: 7mm; }}
body.land .kb {{ height: 8.5mm; }}
body.nokb .kbrow {{ display: none; }}
body.nopitch .n .p {{ display: none; }}
body.novoi .voi, body.novoi .deg {{ display: none; }}
body.big .chords {{ font-size: 21px; }}
body.big .n .s {{ font-size: 13px; }}
.lyr {{ font-size: 10.5px; font-style: italic; color: #333; columns: 2; margin: 3px 0 0 4px; }}
.lyr2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; font-size: 10.5px; font-style: italic; color: #333;
  margin: 3px 0 0 4px; }}
.lyr2 b {{ font-style: normal; margin-right: 4px; }}
.unused {{ font-size: 10px; color: #777; }}
footer {{ border-top: 1.5px solid #111; margin-top: 8px; padding-top: 5px; font-size: 9.5px; color: #444; }}
.legend span {{ display: inline-block; width: 10px; height: 10px; border-radius: 2px; vertical-align: middle; margin: 0 3px 0 10px; }}
@media print {{
  body {{ background: #fff !important; }}
  .toolbar {{ display: none !important; }}
  .sheet {{ margin: 0; box-shadow: none !important; width: auto; min-height: 0; padding: 0; }}
  * {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
}}
</style><style id="pg"></style></head><body class="{'land' if landscape else ''}">
<div class="toolbar"><button onclick="window.print()">Als PDF drucken</button>
<button class="alt" id="bo" onclick="setOrient(!document.body.classList.contains('land'))">{'A4 hoch' if landscape else 'A4 quer'}</button>
<button class="alt" onclick="document.body.classList.toggle('nokb')">Mini-Tastaturen ein/aus</button>
<button class="alt" onclick="document.body.classList.toggle('nopitch')">Melodie-Tonnamen ein/aus</button>
<button class="alt" onclick="document.body.classList.toggle('novoi')">Stufen &amp; Voicings ein/aus</button>
<button class="alt" onclick="document.body.classList.toggle('big')">Große Schrift</button>
<button class="alt" onclick="window.close()">Schließen</button></div>
<div class="sheet">
<header><div><h1>{title}</h1>
<div class="sub">{esc(song['style'])} · komponiert am {date.today().strftime('%d.%m.%Y')} · {esc(APP_NAME)} ({esc(song.get('source', 'Offline'))})</div></div>
<div class="badge">Key: <b>{esc(key_international(song['tonic'], song['mode']))}</b><br>
♩ = <b>{song['bpm']} BPM</b> &nbsp; Takt: <b>{esc(song['ts'])}</b></div></header>
<div class="road"><span class="t">Ablauf ({total_bars} Takte · ca. {int(dur_s // 60)}:{int(dur_s % 60):02d} min):</span>{roadmap}</div>
{('<div class="concept"><b>Konzept:</b> ' + esc(song.get('concept', '')) + '</div>') if song.get('concept') else ''}
{''.join(sections_html)}
{unused_html}
<footer><div class="legend">Jeder Teil ist nur einmal notiert – Reihenfolge siehe Ablauf oben · 𝄆 𝄇 = Wiederholung
· <span style="background:#3b82f6"></span>LH <span style="background:#f5a524"></span>RH
<span style="background:#10b981;border-radius:50%"></span>Melodie (Punkt) · Betonte Silben fett · <i style="color:#8a5a00">→ kursiv</i> = Übergangsakkord
· C4 = eingestrichenes c</div></footer>
</div>
<script>function setOrient(land){{document.body.classList.toggle('land',land);
document.getElementById('pg').textContent='@page {{ size: A4 '+(land?'landscape':'portrait')+'; margin: 10mm; }}';
document.getElementById('bo').textContent=land?'A4 hoch':'A4 quer';}}</script>{print_js}</body></html>"""


def export_leadsheet(song: dict, path: str, auto_print: bool = True, mode: str = "Blockakkord",
                     orientation: str = "A4 hoch") -> str:
    Path(path).write_text(build_leadsheet_html(song, auto_print, mode, orientation), encoding="utf-8")
    return path


# ============================================================================
# 8b. MP3-EXPORT – MIDI-Datei mit synthetischem Konzertflügel rendern (numpy) und
#     mit LAME (Paket "lameenc", in der .exe enthalten) als MP3 speichern.
# ============================================================================
MP3_SR = 44100


class PianoRenderer:
    """Additive Klavier-Synthese: leicht inharmonische Teiltöne, zwei Saiten pro Ton (Schwebung),
    zweistufiges Ausklingen, Hammergeräusch, anschlagsabhängige Klangfarbe, Dämpfer und Pedal,
    Stereo-Panorama nach Tonhöhe und ein kleiner Raumhall."""

    def __init__(self, sr: int = MP3_SR):
        self.sr = sr
        self.cache: dict[int, tuple] = {}

    def note_layers(self, m: int):
        """Drei Klangschichten (Grund-, Mittel-, Obertöne) eines Tons; der Anschlag mischt sie."""
        if m in self.cache:
            return self.cache[m]
        sr = self.sr
        f0 = 440.0 * 2 ** ((m - 69) / 12)
        t2 = float(np.interp(m, [21, 48, 72, 108], [9.0, 5.5, 2.6, 0.7]))   # langes Ausklingen (s)
        length = min(t2 * 1.6, 7.0)
        n = int(sr * length)
        t = np.arange(n, dtype=np.float64) / sr
        B = 0.00004 * 2 ** ((m - 60) / 15)                                    # Inharmonizität
        detune = 2 ** (np.interp(m, [21, 108], [0.6, 1.4]) / 1200)            # Saiten-Verstimmung (Cent)
        layers = [np.zeros(n, dtype=np.float32) for _ in range(3)]
        kmax = int(min(28, max(4, 7000 / f0)))
        rng = np.random.default_rng(m)
        for k in range(1, kmax + 1):
            fk = k * f0 * math.sqrt(1 + B * k * k)
            if fk > 9500:
                break
            amp = 1.0 / (k ** 1.05)
            if k == 1 and m < 40:
                amp *= 0.6           # tiefe Töne: Grundton schwächer, Obertöne tragen
            tau1 = 0.35 * t2 / (1 + 0.25 * (k - 1))
            tau2 = t2 / (1 + 0.12 * (k - 1) * min(4.0, f0 / 220))
            env = 0.65 * np.exp(-t / tau1) + 0.35 * np.exp(-t / tau2)
            ph = rng.uniform(0, 2 * math.pi)
            wave = (np.sin(2 * math.pi * fk * t + ph) + 0.8 * np.sin(2 * math.pi * fk * detune * t + ph * 1.3))
            layer = 0 if k <= 2 else (1 if k <= 6 else 2)
            layers[layer] += (amp * env * wave).astype(np.float32)
        # Hammer: kurzes, gefiltertes Rauschen
        nh = int(0.012 * sr)
        noise = rng.standard_normal(nh).astype(np.float32)
        noise = np.convolve(noise, np.ones(4, dtype=np.float32) / 4, mode="same")
        layers[2][:nh] += noise * np.exp(-np.arange(nh) / (0.003 * sr)).astype(np.float32) * 0.25
        attack = np.minimum(1.0, np.arange(n) / (0.002 * sr)).astype(np.float32)
        layers = [l * attack for l in layers]
        norm = 1.0 / max(1e-6, float(np.max(np.abs(layers[0] + layers[1] + layers[2]))))
        layers = tuple(l * norm for l in layers)
        self.cache[m] = layers
        return layers

    def note_wave(self, m: int, vel: int, dur_s: float) -> np.ndarray:
        low, mid, high = self.note_layers(m)
        v = max(1, min(127, vel)) / 127
        gain = (v ** 1.6) * 0.9 + 0.02
        wave = low * 1.0 + mid * (0.45 + 0.6 * v) + high * (0.15 + 0.95 * v * v)
        n_on = int(dur_s * self.sr)
        if m >= 89:                       # oberste Lage ohne Dämpfer
            rel = 0.6
        else:
            rel = float(np.interp(m, [21, 60, 88], [0.18, 0.12, 0.08]))
        n_rel = int(rel * 4 * self.sr)
        total = min(len(wave), n_on + n_rel)
        out = wave[:total].copy()
        if total > n_on:
            k = np.arange(total - n_on, dtype=np.float32) / self.sr
            out[n_on:] *= np.exp(-k / rel)
        return out * gain

    @staticmethod
    def _midi_notes(path: str):
        """Liest Noten (Start s, Dauer s, Tonhöhe, Velocity) aus einer MIDI-Datei, inkl. Haltepedal (CC64)."""
        mf = mido.MidiFile(path)
        notes = []
        t = 0.0
        active: dict[tuple, tuple] = {}
        pedal = {}
        sustained: dict[int, list] = {}
        for msg in mf:                     # iteriert in Sekunden über alle Spuren
            t += msg.time
            if msg.type == "control_change" and msg.control == 64:
                ch = msg.channel
                if msg.value >= 64:
                    pedal[ch] = True
                else:
                    pedal[ch] = False
                    for st, n, v in sustained.pop(ch, []):
                        notes.append((st, t - st, n, v))
            elif msg.type == "note_on" and msg.velocity > 0:
                key = (msg.channel, msg.note)
                if key in active:
                    st, v = active.pop(key)
                    notes.append((st, t - st, msg.note, v))
                active[key] = (t, msg.velocity)
            elif msg.type in ("note_off", "note_on"):
                key = (msg.channel, msg.note)
                if key in active:
                    st, v = active.pop(key)
                    if pedal.get(msg.channel):
                        sustained.setdefault(msg.channel, []).append((st, msg.note, v))
                    else:
                        notes.append((st, t - st, msg.note, v))
        for (ch, n), (st, v) in active.items():
            notes.append((st, t - st, n, v))
        for ch, lst in sustained.items():
            for st, n, v in lst:
                notes.append((st, t - st, n, v))
        return notes, t

    def _reverb(self, x: np.ndarray) -> np.ndarray:
        """Kleiner Raum: Faltung mit einer synthetischen Impulsantwort (FFT, blockweise)."""
        sr = self.sr
        ir_len = int(1.4 * sr)
        rng = np.random.default_rng(7)
        tt = np.arange(ir_len) / sr
        irs = []
        for c in range(2):
            ir = rng.standard_normal(ir_len) * np.exp(-tt / 0.32)
            ir[: int(0.012 * sr)] = 0           # Vorverzögerung
            ir = np.convolve(ir, np.ones(6) / 6, mode="same")   # etwas dunkler
            irs.append((ir / np.sqrt(np.sum(ir ** 2))).astype(np.float64))
        block = 1 << 17
        nfft = 1 << int(math.ceil(math.log2(block + ir_len)))
        out = np.zeros((x.shape[0] + ir_len, 2))
        for c in range(2):
            H = np.fft.rfft(irs[c], nfft)
            for s0 in range(0, x.shape[0], block):
                seg = x[s0:s0 + block, c]
                y = np.fft.irfft(np.fft.rfft(seg, nfft) * H, nfft)[: len(seg) + ir_len]
                out[s0:s0 + len(y), c] += y
        return out

    def render_midi(self, path: str, progress=None) -> np.ndarray:
        notes, end = self._midi_notes(path)
        sr = self.sr
        total = int((end + 3.0) * sr)
        mix = np.zeros((total, 2), dtype=np.float32)
        uniq = sorted({n for _s, _d, n, _v in notes})
        for i, n in enumerate(uniq):
            self.note_layers(n)
            if progress:
                progress(0.6 * (i + 1) / max(1, len(uniq)))
        for i, (st, du, n, v) in enumerate(notes):
            w = self.note_wave(n, v, max(0.03, du))
            s0 = int(st * sr)
            s1 = min(total, s0 + len(w))
            pan = max(-0.45, min(0.45, (n - 64) / 64 * 0.5))
            mix[s0:s1, 0] += w[: s1 - s0] * (0.5 - pan * 0.5) * 1.4
            mix[s0:s1, 1] += w[: s1 - s0] * (0.5 + pan * 0.5) * 1.4
            if progress and i % 200 == 0:
                progress(0.6 + 0.3 * i / max(1, len(notes)))
        wet = self._reverb(mix.astype(np.float64))[:total]
        out = mix * 0.82 + wet.astype(np.float32) * 0.22
        peak = float(np.max(np.abs(out))) or 1.0
        out = out / peak * 0.95
        out = np.tanh(out * 1.1) / np.tanh(1.1)             # sanfte Begrenzung
        if progress:
            progress(1.0)
        nz = np.nonzero(np.max(np.abs(out), axis=1) > 1e-4)[0]
        if len(nz):
            out = out[: min(len(out), nz[-1] + int(0.5 * sr))]
        return out


def write_audio(samples: np.ndarray, path: str, sr: int = MP3_SR, bitrate: int = 192) -> str:
    """Speichert als MP3 (lameenc). Fehlt lameenc, wird eine WAV-Datei geschrieben; Rückgabe: tatsächlicher Pfad."""
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    if lameenc is not None:
        enc = lameenc.Encoder()
        enc.set_bit_rate(bitrate)
        enc.set_in_sample_rate(sr)
        enc.set_channels(2)
        enc.set_quality(2)
        data = enc.encode(pcm.tobytes()) + enc.flush()
        Path(path).write_bytes(bytes(data))
        return path
    import wave
    wav_path = str(Path(path).with_suffix(".wav"))
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return wav_path


def export_mp3_from_midi(midi_path: str, mp3_path: str, progress=None) -> str:
    if np is None or mido is None:
        raise RuntimeError("Für den MP3-Export werden numpy und mido benötigt.")
    audio = PianoRenderer().render_midi(midi_path, progress)
    return write_audio(audio, mp3_path)


# ============================================================================
# 8c. TEXT-VORLAGE (Lyrics + Style) – z. B. für KI-Musikwerkzeuge wie Suno oder Udio
# ============================================================================
STYLE_PROMPTS = {
    "Pop": "modern pop, piano-driven, catchy chorus hook",
    "Jazz": "swing jazz, jazz piano trio feel, walking bass, rich extended chords",
    "Blues": "piano blues, shuffle groove, boogie-woogie left hand, blue notes",
    "Ballade": "emotional piano ballad, intimate, warm grand piano, soaring chorus",
    "Bossa Nova": "bossa nova, soft and breezy, syncopated piano comping, gentle vocals",
    "Fado": "fado-inspired, melancholic, saudade, sparse piano with guitar-like arpeggios",
    "Fusion": "jazz fusion, tight syncopated 16th grooves, quartal voicings, energetic",
    "Neo-Soul": "neo-soul, laid-back groove, lush Rhodes-style piano chords, smooth vocals",
    "ECM": "ECM-style chamber jazz, spacious, atmospheric, open fifths, contemplative",
    "Gospel": "gospel, uplifting, church piano, call-and-response, powerful choir-like chorus",
    "Samba": "samba, Brazilian, lively partido alto rhythm, bright and joyful",
    "Tango": "Argentine tango, dramatic, marcato rhythm, passionate",
    "Milonga": "milonga, Argentine, 3-3-2 rhythm, nostalgic and dancing",
    "Salsa/Son": "Cuban son / salsa, piano montuno, tumbao bass, clave groove, festive",
    "Choro": "Brazilian choro, virtuosic, lively, flowing bass runs",
    "Cumbia": "cumbia, Colombian, swaying offbeat groove, festive",
}
LANG_PROMPT = {"Hochdeutsch": "German vocals", "Schweizerdeutsch (Mundart)": "Swiss German dialect vocals",
               "Englisch": "English vocals"}
TS_PROMPT = {"4/4": "", "3/4": "3/4 waltz time", "6/8": "6/8 time", "5/4": "5/4 odd meter", "7/8": "7/8 odd meter"}


def style_prompt_line(song: dict) -> str:
    """Kompakte englische Style-Zeile für das Style-Feld von Suno/Udio."""
    style_bits = [STYLE_PROMPTS.get(song["style"], song["style"]),
                  f"{song['bpm']} BPM", f"key of {key_international(song['tonic'], song['mode'])}",
                  TS_PROMPT.get(song["ts"], ""), LANG_PROMPT.get(song.get("language", ""), "vocals")]
    if song.get("theme"):
        style_bits.append(f"theme: {song['theme']}")
    return ", ".join(b for b in style_bits if b)


def tagged_lyrics_lines(song: dict, instrumental: str = "") -> list[str]:
    """Songtext entlang des Ablaufs mit [Abschnitts-Tags]; Teile ohne Text bekommen `instrumental` (oder nur den Tag)."""
    form = form_of(song)
    lines: list[str] = []
    verse_seen = 0
    for name, label in zip(form, form_labels(form)):
        sec = song["sections"][section_index(song, name)]
        tag = label.replace("Chorus 1", "Chorus").replace("Chorus 2", "Chorus").replace("Chorus 3", "Chorus")
        tag = re.sub(r"^(Chorus|Pre-Chorus|Bridge|Intro|Outro) \d+$", r"\1", tag)
        lines.append(f"[{tag}]")
        text = list(sec.get("lines") or [])
        if name == "Verse":
            verse_seen += 1
            if verse_seen % 2 == 0 and sec.get("lines2"):
                text = list(sec["lines2"])
        if not text and instrumental:
            lines.append(instrumental)
        lines += text
        lines.append("")
    return lines


def build_lyrics_template(song: dict, mode: str = "Pianist", with_melody: bool = True) -> str:
    """Textvorlage mit Style-Zeile (englisch, kompakt) und Songtext mit Abschnitts-Tags entlang des Ablaufs."""
    form = form_of(song)
    labels = form_labels(form)
    style_line = style_prompt_line(song)
    lines = []
    title = song.get("title") or "Unbenannter Song"
    lines += [f"TITEL: {title}", "",
              "STYLE (Style-/Genre-Feld, z. B. für Suno oder Udio):", style_line, ""]
    lines += ["STIL-DETAILS (deutsch, zur Orientierung):",
              f"- Stil: {song['style']} · Tonart: {key_german(song['tonic'], song['mode'])} · "
              f"Takt: {song['ts']} · Tempo: {song['bpm']} BPM",
              f"- Sprache: {song.get('language', '')}",
              f"- Klavier: {pianist_label(song) if mode == 'Pianist' else mode}"]
    if song.get("concept"):
        lines.append(f"- Konzept: {song['concept']}")
    lines += ["- Ablauf: " + " – ".join(labels), "", "LYRICS (Text-Feld, mit Abschnitts-Tags):", ""]
    lines += tagged_lyrics_lines(song, "(Piano)")
    lines += ["AKKORDE (Referenz):"]
    for name in dict.fromkeys(form):
        sec = song["sections"][section_index(song, name)]
        lines.append(f"{name}: " + " | ".join(c["symbol"] for c in sec["chords"]))
    lines += ["", f"Erstellt mit {APP_NAME} {APP_VERSION} am {date.today().strftime('%d.%m.%Y')}"]
    return "\n".join(lines) + "\n"


def export_lyrics_template(song: dict, path: str, mode: str = "Pianist") -> str:
    Path(path).write_text(build_lyrics_template(song, mode), encoding="utf-8")
    return path



# ============================================================================
# 8d. ÜBERGABE AN SUNO (Songtext + Style direkt in die Felder der Create-Seite)
# ----------------------------------------------------------------------------
# Suno hat keine offizielle Schnittstelle zum Vorbefüllen. Darum: Die App öffnet
# suno.com/create mit den Songdaten im Anker (#pss=…, verlässt das Gerät nicht
# Richtung Suno-Server) und legt sie zusätzlich als „PSS-SUNO:…“ in die
# Zwischenablage. Ein einmal eingerichtetes Lesezeichen („Bookmarklet“) liest die
# Daten dort aus und füllt Lyrics, Style und Titel in Sunos Custom-Modus aus.
# ============================================================================
SUNO_CREATE_URL = "https://suno.com/create"
SUNO_CLIP_PREFIX = "PSS-SUNO:"
SUNO_STYLE_MAX = 1000
SUNO_LYRICS_MAX = 5000
SUNO_TITLE_MAX = 80

SUNO_BOOKMARKLET_JS = r"""(function(){
var K='pss=',P='PSS-SUNO:',M='Keine Songdaten gefunden. In Piano Songwriter Studio zuerst „An Suno übergeben“ → „Suno öffnen“ wählen.';
function dec(s){s=s.replace(/-/g,'+').replace(/_/g,'/');while(s.length%4)s+='=';var b=atob(s),u=new Uint8Array(b.length);for(var i=0;i<b.length;i++)u[i]=b.charCodeAt(i);return JSON.parse(new TextDecoder().decode(u));}
function vis(e){var r=e.getBoundingClientRect();return r.width>0&&r.height>0;}
function lab(e){return [e.placeholder,e.getAttribute('aria-label'),e.getAttribute('data-placeholder'),e.getAttribute('name'),e.id].join(' ').toLowerCase();}
function all(q){return [].slice.call(document.querySelectorAll(q)).filter(vis);}
function put(e,v){e.focus();if(e.isContentEditable){document.execCommand('selectAll',false,null);document.execCommand('insertText',false,v);}else{var d=Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e),'value');d.set.call(e,v);e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));}}
function fields(){var t=all('textarea,[contenteditable="true"]'),L=null,S=null,T=null;
t.forEach(function(e){var l=lab(e);if(/exclude|negative|ausschlie/.test(l))return;if(!L&&/lyric|songtext/.test(l))L=e;else if(!S&&/style|genre|stil/.test(l))S=e;});
var r=t.filter(function(e){return e!==L&&e!==S&&!/exclude|negative|ausschlie/.test(lab(e));});
if(!L&&r.length)L=r.shift();if(!S&&r.length)S=r.shift();
all('input').forEach(function(e){if(!T&&/title|titel/.test(lab(e)))T=e;});return {L:L,S:S,T:T};}
function custom(){all('button,[role=tab],[role=radio]').forEach(function(b){if(/^\s*(custom|advanced|benutzerdefiniert|erweitert)\s*$/i.test(b.textContent||''))b.click();});}
function run(d){var n=0;(function go(){var f=fields();if((!f.L||!f.S)&&n<25){if(n===0)custom();n++;return setTimeout(go,300);}
var ok=[],miss=[];if(f.L){put(f.L,d.l||'');ok.push('Songtext');}else miss.push('Songtext');if(f.S){put(f.S,d.s||'');ok.push('Style');}else miss.push('Style');if(f.T&&d.t){put(f.T,d.t);ok.push('Titel');}
if(miss.length)alert('Eingefügt: '+(ok.join(', ')||'nichts')+'\nNicht gefunden: '+miss.join(', ')+'\nIn Suno auf „Custom“/„Advanced“ wechseln und das Lesezeichen nochmals antippen.');})();}
function go(b64){if(!/(^|\.)suno\.com$/.test(location.hostname)||location.pathname.indexOf('/create')!==0){location.href='https://suno.com/create#'+K+b64;return;}run(dec(b64));}
var h=location.hash,i=h.indexOf(K);if(i>=0){try{return go(decodeURIComponent(h.slice(i+K.length)));}catch(e){}}
if(navigator.clipboard&&navigator.clipboard.readText){navigator.clipboard.readText().then(function(t){t=(t||'').trim();if(t.indexOf(P)===0)go(t.slice(P.length));else alert(M);},function(){alert(M);});}else alert(M);
})();"""


def suno_bookmarklet() -> str:
    """Einzeiliger javascript:-Link, der in Suno Songtext, Style und Titel einfügt."""
    from urllib.parse import quote
    js = "".join(line.strip() for line in SUNO_BOOKMARKLET_JS.splitlines())
    return "javascript:" + quote(js, safe="(){}[];,.=+-*/!?:'&|<>^~$@_")


def suno_lyrics(song: dict) -> str:
    """Songtext für Sunos Lyrics-Feld: nur Abschnitts-Tags und Text (Instrumentalteile nur als Tag)."""
    return "\n".join(tagged_lyrics_lines(song)).strip() + "\n"


def suno_payload(song: dict) -> dict:
    """Die drei Felder für Suno – Style, Songtext, Titel (auf Sunos Längen begrenzt)."""
    return {"s": style_prompt_line(song)[:SUNO_STYLE_MAX],
            "l": suno_lyrics(song)[:SUNO_LYRICS_MAX],
            "t": (song.get("title") or "")[:SUNO_TITLE_MAX]}


def suno_encode(payload: dict) -> str:
    import base64
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def suno_open_url(payload: dict) -> str:
    return f"{SUNO_CREATE_URL}#pss={suno_encode(payload)}"


def suno_clipboard_text(payload: dict) -> str:
    return SUNO_CLIP_PREFIX + suno_encode(payload)


# ============================================================================
# 9. AUDIO-ENGINE (pygame + numpy, synthetisches E-Piano)
# ============================================================================

class AudioEngine:
    SR = 44100

    def __init__(self):
        self.ok = False
        self.error = ""
        self.cache: dict[tuple[str, int], object] = {}
        self.lock = threading.Lock()
        if pygame is None or np is None:
            self.error = "pygame-ce/numpy nicht installiert – Wiedergabe deaktiviert."
            return
        try:
            pygame.mixer.pre_init(self.SR, -16, 2, 512)
            pygame.mixer.init()
            pygame.mixer.set_num_channels(96)
            self.ok = True
        except Exception as exc:  # kein Audiogerät
            self.error = f"Audio nicht verfügbar: {exc}"

    @staticmethod
    def render(midi: int, voice: str, sr: int = 44100):
        f = 440.0 * 2 ** ((midi - 69) / 12.0)
        if voice == "lead":
            dur = 3.0
            t = np.arange(int(sr * dur)) / sr
            vib = 1 + 0.004 * np.sin(2 * np.pi * 5.2 * t) * np.clip((t - 0.25) * 3, 0, 1)
            phase = 2 * np.pi * f * np.cumsum(vib) / sr
            wave = np.sin(phase) + 0.22 * np.sin(2 * phase) + 0.12 * np.sin(3 * phase) + 0.05 * np.sin(5 * phase)
            env = np.minimum(1.0, t / 0.035) * (0.75 + 0.25 * np.exp(-t * 3.0)) * np.exp(-t * 0.35)
            gain = 0.20
        else:
            dur = 3.2
            t = np.arange(int(sr * dur)) / sr
            index = 1.5 * np.exp(-t * 7.0) + 0.22                           # Rhodes-"Bark", weich abklingend
            carrier = np.sin(2 * np.pi * f * t + index * np.sin(2 * np.pi * f * t))
            tine = 0.18 * np.sin(2 * np.pi * f * 7.0 * t) * np.exp(-t * 40) if f * 7 < sr / 2.2 else 0.0
            tri = 0.12 * (2 / np.pi) * np.arcsin(np.sin(2 * np.pi * f * t))
            wave = carrier + tine + tri
            decay = 0.9 + f / 900.0
            env = np.minimum(1.0, t / 0.006) * np.exp(-t * decay)
            gain = 0.16
        wave = wave * env
        # sanfter Tiefpass (3-Tap-Glättung nimmt den digitalen Glanz aus den Obertönen)
        wave = np.convolve(wave, np.array([0.25, 0.5, 0.25]), mode="same")
        fade = int(sr * 0.06)
        wave[-fade:] *= np.linspace(1, 0, fade)
        mono = (wave * gain * 32767).astype(np.int16)
        pan = (midi - 66) / 60.0
        left = (mono * (1 - max(0, pan))).astype(np.int16)
        right = (mono * (1 + min(0, pan))).astype(np.int16)
        return np.ascontiguousarray(np.column_stack([left, right]))

    def sound(self, midi: int, voice: str = "ep"):
        key = (voice, midi)
        with self.lock:
            snd = self.cache.get(key)
            if snd is None:
                arr = self.render(midi, voice, self.SR)
                snd = pygame.sndarray.make_sound(arr)
                self.cache[key] = snd
        return snd

    def prewarm(self, notes):
        if not self.ok:
            return
        for voice, n in notes:
            try:
                self.sound(n, voice)
            except Exception:
                pass

    def play(self, midi: int, voice: str = "ep", velocity: int = 90):
        if not self.ok:
            return None
        try:
            ch = self.sound(midi, voice).play()
            if ch is not None:
                ch.set_volume(max(0.05, min(1.0, velocity / 110.0)))
            return ch
        except Exception:
            return None

    @staticmethod
    def release(channel, ms: int = 140):
        if channel is not None:
            try:
                channel.fadeout(ms)
            except Exception:
                pass

    def stop_all(self):
        if self.ok:
            try:
                pygame.mixer.fadeout(120)
            except Exception:
                pass


class Sequencer:
    """Spielt Akkorde und Melodie zeitgenau in einem Hintergrund-Thread ab."""

    def __init__(self, audio: AudioEngine, ui_queue: queue.Queue):
        self.audio = audio
        self.ui_queue = ui_queue
        self.thread = None
        self.stop_flag = threading.Event()

    @property
    def running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def stop(self):
        self.stop_flag.set()
        if self.thread is not None:
            self.thread.join(timeout=1.0)
        self.thread = None
        self.audio.stop_all()

    def build_events(self, song: dict, section_indices, mode: str, with_melody: bool = True):
        qs = quarter_seconds(song["bpm"], song["ts"])
        timeline, total = song_timeline(song, section_indices)
        ev = []  # (zeit_s, prio, art, daten)
        nid = 0
        lead_in = 0.0
        for off, si in timeline:
            for n in song["sections"][si]["melody"]:
                if off + n["start"] < lead_in:
                    lead_in = off + n["start"]
        shift = -lead_in
        for pos, (off, si) in enumerate(timeline):
            sec = song["sections"][si]
            ev.append(((shift + off) * qs, 0, "ui_form", pos if section_indices is None else -1))
            if mode == "Pianist":
                final = pos == len(timeline) - 1 and section_indices is None
                occ = pianist_occurrence(song, sec["name"], pos if section_indices is None else None)
                for ci, ch in enumerate(sec["chords"]):
                    ev.append(((shift + off + melody_warp_time(song, sec, ch["start"], final)) * qs, 1, "ui_chord",
                               (si, ci)))
                for st, du, n, vel, hand in pianist_section_events(song, si, occ, final, with_melody):
                    nid += 1
                    t0 = (shift + off + st) * qs
                    ev.append((t0, 2, "on", (nid, n, "ep", vel)))
                    ev.append((t0 + du * qs, 0, "off", nid))
                if with_melody:
                    for mi, n in enumerate(sec["melody"]):
                        t0 = (shift + off + melody_warp_time(song, sec, n["start"], final)) * qs
                        t1 = (shift + off + melody_warp_time(song, sec, n["start"] + n["dur"], final)) * qs - 0.02
                        ev.append((t0, 1, "ui_mel", (si, mi)))
                        ev.append((t1, 0, "ui_mel_off", (si, mi)))
                if final:
                    total = max(total, off + melody_warp_time(song, sec, section_length(sec), True) + 1.5)
                continue
            for ci, ch in enumerate(sec["chords"]):
                t0 = (shift + off + ch["start"]) * qs
                t1 = (shift + off + ch["start"] + ch["dur"]) * qs - 0.03
                ev.append((t0, 1, "ui_chord", (si, ci)))
                for st, du, n, vel in piano_events(song, sec, ch, mode):
                    nid += 1
                    ev.append((t0 + st * qs, 2, "on", (nid, n, "ep", vel)))
                    ev.append((min(t1, t0 + (st + du) * qs - 0.02) if mode != "Arpeggio" else t0 + (st + du) * qs,
                               0, "off", nid))
            for mi, n in enumerate(sec["melody"] if with_melody else []):
                nid += 1
                t0 = (shift + off + n["start"]) * qs
                t1 = (shift + off + n["start"] + n["dur"]) * qs - 0.02
                ev.append((t0, 3, "on", (nid, n["midi"], "lead", 92 if n.get("stressed") else 80)))
                ev.append((t0, 1, "ui_mel", (si, mi)))
                ev.append((t1, 0, "off", nid))
                ev.append((t1, 0, "ui_mel_off", (si, mi)))
        ev.append(((shift + total) * qs + 0.3, 9, "end", None))
        ev.sort(key=lambda e: (e[0], e[1]))
        return ev

    def start(self, song: dict, section_indices, mode: str, with_melody: bool = True):
        self.stop()
        events = self.build_events(song, section_indices, mode, with_melody)
        notes = {("ep", d[1]) for _, _, k, d in events if k == "on" and d[2] == "ep"}
        notes |= {("lead", d[1]) for _, _, k, d in events if k == "on" and d[2] == "lead"}
        self.audio.prewarm(sorted(notes))
        self.stop_flag = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(events, self.stop_flag), daemon=True)
        self.thread.start()

    def _run(self, events, stop_flag):
        active = {}
        t_start = time.perf_counter() + 0.08
        for t, _p, kind, data in events:
            while True:
                if stop_flag.is_set():
                    for ch in active.values():
                        AudioEngine.release(ch, 100)
                    self.ui_queue.put(("seq_end", None))
                    return
                now = time.perf_counter() - t_start
                wait = t - now
                if wait <= 0:
                    break
                time.sleep(min(wait, 0.01))
            if kind == "on":
                nid, midi, voice, vel = data
                active[nid] = self.audio.play(midi, voice, vel)
            elif kind == "off":
                AudioEngine.release(active.pop(data, None))
            elif kind == "end":
                break
            else:
                self.ui_queue.put((kind, data))
        for ch in active.values():
            AudioEngine.release(ch)
        self.ui_queue.put(("seq_end", None))


# ============================================================================
# 10. KONFIGURATION
# ============================================================================

def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def config_path() -> Path:
    p = app_dir() / "config.json"
    try:
        if p.exists():
            return p
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p.parent / ".write_test", "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(p.parent / ".write_test")
        return p
    except OSError:
        alt = Path(os.environ.get("APPDATA", Path.home())) / "PianoSongwriterStudio"
        alt.mkdir(parents=True, exist_ok=True)
        return alt / "config.json"


DEFAULT_CONFIG = {"api_key": "", "model": "gemini-2.5-flash", "use_ai": True, "style": "Pop",
                  "key": "C-Dur", "ts": "4/4", "bpm": 96, "language": "Hochdeutsch", "play_mode": "Blockakkord"}


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(config_path(), "r", encoding="utf-8") as fh:
            cfg.update(json.load(fh))
    except (OSError, json.JSONDecodeError):
        pass
    return cfg


def save_config(cfg: dict) -> None:
    try:
        with open(config_path(), "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=2, ensure_ascii=False)
    except OSError:
        pass


# ============================================================================
# 11. GRAFISCHE OBERFLÄCHE (customtkinter, dunkles Studio-Design)
# ============================================================================

COL_BG = "#15161a"
COL_PANEL = "#1d1f24"
COL_CARD = "#262931"
COL_CARD_HOVER = "#30343e"
COL_ACTIVE = "#f5a524"
COL_TEXT = "#e7e9ee"
COL_MUTED = "#8b90a0"
COL_LH = "#3b82f6"
COL_RH = "#f5a524"
COL_MEL = "#10b981"
FUNC_COLORS = {"T": "#2f6f4f", "S": "#3b4d7a", "D": "#7a3b3b"}
PART_COLORS = {"Intro": "#4b5563", "Verse": "#2563eb", "Pre-Chorus": "#7c3aed", "Chorus": "#c2410c",
               "Bridge": "#047857", "Outro": "#52525b"}
FORM_SUGGEST = "Vorschlag für Stil"


class PianoKeyboard(tk.Canvas if tk else object):
    """Klaviatur mit farbiger Markierung (Blau = LH, Gold = RH, Grün = Melodie). Der sichtbare Ausschnitt
    passt sich dem Song an (set_range), sodass alle gespielten Tasten zu sehen sind (bis zu den vollen 88 Tasten)."""

    def __init__(self, master, on_key=None, flats_getter=None, **kw):
        super().__init__(master, height=150, bg=COL_BG, highlightthickness=0, **kw)
        self.on_key = on_key
        self.flats_getter = flats_getter or (lambda: False)
        self.lh, self.rh, self.mel = set(), set(), set()
        self.out_of_range = []
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Button-1>", self._click)
        self.keys = []  # (x0, y0, x1, y1, midi, is_black)
        self.lo, self.hi = 36, 83

    def set_range(self, lo: int, hi: int):
        lo = max(21, min(lo, 36) // 12 * 12)
        hi = min(108, max(hi, 83) // 12 * 12 + 11)
        if (lo, hi) != (self.lo, self.hi):
            self.lo, self.hi = lo, hi
            self.redraw()

    def set_notes(self, lh=(), rh=(), mel=()):
        self.lh, self.rh, self.mel = set(lh), set(rh), set(mel)
        allnotes = list(lh) + list(rh) + list(mel)
        if allnotes and (min(allnotes) < self.lo or max(allnotes) > self.hi):
            self.set_range(min(min(allnotes), self.lo), max(max(allnotes), self.hi))
        self.out_of_range = [n for n in allnotes if n < self.lo or n > self.hi]
        self.redraw()

    def set_melody(self, mel=()):
        self.mel = set(mel)
        self.redraw()

    def redraw(self):
        self.delete("all")
        w = max(300, self.winfo_width())
        h = max(100, self.winfo_height())
        whites = [n for n in range(self.lo, self.hi + 1) if n % 12 in (0, 2, 4, 5, 7, 9, 11)]
        pad = 8
        ww = (w - 2 * pad) / len(whites)
        top = 18
        wh = h - top - 6
        bw, bh = ww * 0.62, wh * 0.62
        flats = self.flats_getter()
        self.keys = []
        xpos = {}
        for i, n in enumerate(whites):
            x0 = pad + i * ww
            xpos[n] = x0
            fill = "#f4f4f2"
            if n in self.mel:
                fill = COL_MEL
            elif n in self.rh:
                fill = COL_RH
            elif n in self.lh:
                fill = COL_LH
            self.create_rectangle(x0, top, x0 + ww - 1, top + wh, fill=fill, outline="#444", width=1)
            if n % 12 == 0:
                self.create_text(x0 + ww / 2, top + wh - 10, text=f"C{n // 12 - 1}", fill="#666",
                                 font=("Segoe UI", 8))
            if fill != "#f4f4f2":
                self.create_text(x0 + ww / 2, top + wh - 26, text=note_name(n, flats), fill="#111",
                                 font=("Segoe UI", 8, "bold"))
            self.keys.append((x0, top, x0 + ww - 1, top + wh, n, False))
        for n in range(self.lo, self.hi + 1):
            if n % 12 in (1, 3, 6, 8, 10) and n - 1 in xpos:
                x0 = xpos[n - 1] + ww - bw / 2
                fill = "#1b1b1f"
                if n in self.mel:
                    fill = COL_MEL
                elif n in self.rh:
                    fill = COL_RH
                elif n in self.lh:
                    fill = COL_LH
                self.create_rectangle(x0, top, x0 + bw, top + bh, fill=fill, outline="#000")
                if fill != "#1b1b1f":
                    self.create_text(x0 + bw / 2, top + bh - 10, text=note_name(n, flats), fill="#111",
                                     font=("Segoe UI", 7, "bold"))
                self.keys.append((x0, top, x0 + bw, top + bh, n, True))
        # Legende & Hinweise auf Töne außerhalb der Anzeige
        self.create_text(pad, 8, anchor="w", fill=COL_LH, text="■ Linke Hand", font=("Segoe UI", 9))
        self.create_text(pad + 95, 8, anchor="w", fill=COL_RH, text="■ Rechte Hand", font=("Segoe UI", 9))
        self.create_text(pad + 195, 8, anchor="w", fill=COL_MEL, text="■ Melodie", font=("Segoe UI", 9))
        self.create_text(pad + 290, 8, anchor="w", fill=COL_MUTED, font=("Segoe UI", 9),
                         text="Akkordkarten:  grün = Tonika · blau = Subdominante · rot = Dominante")
        low = [n for n in self.out_of_range if n < self.lo]
        if low:
            self.create_text(w - pad, 8, anchor="e", fill=COL_LH, font=("Segoe UI", 9),
                             text="8vb: " + " ".join(note_name(n, flats) for n in sorted(set(low))))

    def _click(self, event):
        # Schwarze Tasten liegen oben -> zuerst prüfen
        for x0, y0, x1, y1, n, black in sorted(self.keys, key=lambda k: not k[5]):
            if x0 <= event.x <= x1 and y0 <= event.y <= y1:
                if self.on_key:
                    self.on_key(n)
                return


class StudioApp(ctk.CTk if ctk else object):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")
        self.title(f"{APP_NAME} {APP_VERSION}")
        self.geometry("1360x900")
        self.minsize(1100, 720)
        self.configure(fg_color=COL_BG)

        self.cfg = load_config()
        self.ui_queue: queue.Queue = queue.Queue()
        self.audio = AudioEngine()
        self.sequencer = Sequencer(self.audio, self.ui_queue)
        self.song: dict | None = None
        self.chord_buttons: dict[tuple[int, int], object] = {}
        self.bar_frames: dict[tuple[int, int], object] = {}
        self.mel_labels: dict[tuple[int, int], object] = {}
        self.active_chord: tuple[int, int] | None = None
        self.active_mel = None
        self.click_channels = []
        self.pattern_labels = {}
        self.custom_form = None          # vom Nutzer gebauter Ablauf (None = Vorschlag je Stil)
        self.form_sel = None
        self.busy = False

        self._build_ui()
        self.after(25, self._poll_queue)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        if self.audio.error:
            self.set_status(self.audio.error)
        # Erster Song offline, damit sofort etwas da ist
        self.after(200, lambda: self.generate_song(force_offline=True))

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # ---------------- Linke Seitenleiste: Einstellungen
        side = ctk.CTkScrollableFrame(self, width=290, fg_color=COL_PANEL, corner_radius=0)
        side.grid(row=0, column=0, rowspan=2, sticky="nsew")
        ctk.CTkLabel(side, text="🎹  Piano Songwriter Studio", font=ctk.CTkFont(size=17, weight="bold"),
                     text_color=COL_TEXT).pack(anchor="w", padx=12, pady=(14, 2))
        ctk.CTkLabel(side, text="Harmonie · Text & Melodie · Export", text_color=COL_MUTED,
                     font=ctk.CTkFont(size=12)).pack(anchor="w", padx=12, pady=(0, 10))

        def head(text):
            ctk.CTkLabel(side, text=text, font=ctk.CTkFont(size=13, weight="bold"),
                         text_color=COL_ACTIVE).pack(anchor="w", padx=12, pady=(12, 4))

        def row(label, widget_factory):
            f = ctk.CTkFrame(side, fg_color="transparent")
            f.pack(fill="x", padx=12, pady=3)
            ctk.CTkLabel(f, text=label, width=86, anchor="w", text_color=COL_TEXT).pack(side="left")
            w = widget_factory(f)
            w.pack(side="left", fill="x", expand=True)
            return w

        head("Song")
        self.var_title = tk.StringVar(value="")
        row("Titel", lambda f: ctk.CTkEntry(f, textvariable=self.var_title, placeholder_text="(automatisch)"))
        self.var_style = tk.StringVar(value=self.cfg.get("style", "Pop"))
        row("Stil", lambda f: ctk.CTkOptionMenu(f, values=STYLES, variable=self.var_style,
                                                command=self._on_style_change))
        self.var_key = tk.StringVar(value=self.cfg.get("key", "C-Dur"))
        row("Tonart", lambda f: ctk.CTkOptionMenu(f, values=KEY_LABELS, variable=self.var_key,
                                                  dynamic_resizing=False))
        self.var_ts = tk.StringVar(value=self.cfg.get("ts", "4/4"))
        row("Taktart", lambda f: ctk.CTkSegmentedButton(f, values=TIME_SIGNATURES, variable=self.var_ts))
        self.var_trans = tk.StringVar(value=self.cfg.get("transitions", "Wenig"))
        row("Übergänge", lambda f: ctk.CTkSegmentedButton(f, values=list(TRANSITION_LEVELS.keys()),
                                                           variable=self.var_trans))
        self.var_bpm = tk.IntVar(value=int(self.cfg.get("bpm", 96)))
        bpm_frame = ctk.CTkFrame(side, fg_color="transparent")
        bpm_frame.pack(fill="x", padx=12, pady=3)
        ctk.CTkLabel(bpm_frame, text="Tempo", width=86, anchor="w", text_color=COL_TEXT).pack(side="left")
        self.lbl_bpm = ctk.CTkLabel(bpm_frame, text=f"{self.var_bpm.get()} BPM", width=70, text_color=COL_ACTIVE)
        self.lbl_bpm.pack(side="right")
        ctk.CTkSlider(bpm_frame, from_=50, to=200, number_of_steps=150, variable=self.var_bpm,
                      command=lambda v: self.lbl_bpm.configure(text=f"{int(float(v))} BPM")).pack(
            side="left", fill="x", expand=True)

        head("Text & Melodie")
        self.var_lang = tk.StringVar(value=self.cfg.get("language", "Hochdeutsch"))
        row("Sprache", lambda f: ctk.CTkOptionMenu(f, values=LANGUAGES, variable=self.var_lang,
                                                   dynamic_resizing=False))
        self.var_theme = tk.StringVar(value="")
        row("Thema", lambda f: ctk.CTkEntry(f, textvariable=self.var_theme, placeholder_text="z. B. Sehnsucht"))
        self.var_contour = tk.StringVar(value=self.cfg.get("contour", "Zufall"))
        row("Kontur", lambda f: ctk.CTkOptionMenu(f, values=CONTOURS, variable=self.var_contour,
                                                  dynamic_resizing=False))
        self.var_rhythm = tk.StringVar(value=self.cfg.get("rhythm", "Zufall"))
        row("Rhythmik", lambda f: ctk.CTkOptionMenu(f, values=RHYTHMS, variable=self.var_rhythm,
                                                    dynamic_resizing=False))

        head("Wiedergabe")
        self.var_play_mode = tk.StringVar(value=self.cfg.get("play_mode", "Blockakkord"))
        row("Anschlag", lambda f: ctk.CTkOptionMenu(f, values=PLAY_MODES, variable=self.var_play_mode,
                                                    dynamic_resizing=False,
                                                    command=lambda v: self._refresh_pattern_labels()))
        self.var_variant = tk.StringVar(value=self.cfg.get("variant", "Mit Melodie"))
        row("Variante", lambda f: ctk.CTkSegmentedButton(f, values=PIANIST_VARIANTS, variable=self.var_variant))
        self.var_pattern = tk.StringVar(value=self.cfg.get("pattern", "Stilpassend"))
        pat_row = ctk.CTkFrame(side, fg_color="transparent")
        pat_row.pack(fill="x", padx=12, pady=3)
        ctk.CTkLabel(pat_row, text="Muster", width=86, anchor="w", text_color=COL_TEXT).pack(side="left")
        ctk.CTkOptionMenu(pat_row, values=PATTERN_CHOICES, variable=self.var_pattern, dynamic_resizing=False,
                          command=lambda v: self.reroll_patterns()).pack(side="left", fill="x", expand=True)
        ctk.CTkButton(pat_row, text="🎲", width=30, fg_color=COL_CARD, hover_color=COL_CARD_HOVER,
                      command=self.reroll_patterns).pack(side="left", padx=(4, 0))
        self.var_play_melody = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(side, text="Melodie beim Akkord-Klick mitspielen", variable=self.var_play_melody,
                        text_color=COL_TEXT).pack(anchor="w", padx=12, pady=4)

        head("KI (Google Gemini)")
        self.var_use_ai = tk.BooleanVar(value=bool(self.cfg.get("use_ai", True)))
        ctk.CTkSwitch(side, text="KI verwenden (sonst Offline-Generator)", variable=self.var_use_ai,
                      text_color=COL_TEXT).pack(anchor="w", padx=12, pady=4)
        self.var_api = tk.StringVar(value=self.cfg.get("api_key", ""))
        api_row = ctk.CTkFrame(side, fg_color="transparent")
        api_row.pack(fill="x", padx=12, pady=3)
        ctk.CTkLabel(api_row, text="API-Key", width=86, anchor="w", text_color=COL_TEXT).pack(side="left")
        self.ent_api = ctk.CTkEntry(api_row, textvariable=self.var_api, show="•", placeholder_text="AIza…")
        self.ent_api.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(api_row, text="👁", width=30, fg_color=COL_CARD, hover_color=COL_CARD_HOVER,
                      command=self._toggle_key).pack(side="left", padx=(4, 0))
        self.var_model = tk.StringVar(value=self.cfg.get("model", "gemini-2.5-flash"))
        row("Modell", lambda f: ctk.CTkComboBox(f, values=DEFAULT_MODELS, variable=self.var_model))
        ctk.CTkButton(side, text="Einstellungen speichern", fg_color=COL_CARD, hover_color=COL_CARD_HOVER,
                      command=self._save_settings).pack(fill="x", padx=12, pady=(8, 2))
        self.lbl_mode = ctk.CTkLabel(side, text="", text_color=COL_MUTED, wraplength=260, justify="left",
                                     font=ctk.CTkFont(size=11))
        self.lbl_mode.pack(anchor="w", padx=12, pady=(2, 8))
        self._update_mode_label()
        self.var_api.trace_add("write", lambda *a: self._update_mode_label())
        self.var_use_ai.trace_add("write", lambda *a: self._update_mode_label())

        head("Export")
        ctk.CTkButton(side, text="💾  Als MIDI speichern (.mid)", fg_color="#2c5c8a", hover_color="#346ea6",
                      command=self.save_midi).pack(fill="x", padx=12, pady=3)
        ctk.CTkButton(side, text="🎧  Als MP3 mit Klavierklang (.mid + .mp3)", fg_color="#2c5c8a",
                      hover_color="#346ea6", command=self.save_mp3).pack(fill="x", padx=12, pady=3)
        ctk.CTkButton(side, text="📝  Songtext + Style als TXT-Vorlage", fg_color="#2c5c8a",
                      hover_color="#346ea6", command=self.save_lyrics_txt).pack(fill="x", padx=12, pady=3)
        ctk.CTkButton(side, text="🎵  Songtext + Style an Suno übergeben", fg_color="#7c3aed",
                      hover_color="#8b5cf6", command=self.open_suno_dialog).pack(fill="x", padx=12, pady=3)
        self.var_ls_orient = tk.StringVar(value=self.cfg.get("leadsheet_format", "A4 hoch"))
        row("Leadsheet", lambda f: ctk.CTkSegmentedButton(f, values=LEADSHEET_FORMATS, variable=self.var_ls_orient))
        ctk.CTkButton(side, text="🖨  Druckbares A4-Leadsheet (HTML/PDF)", fg_color="#2c5c8a",
                      hover_color="#346ea6", command=self.open_leadsheet).pack(fill="x", padx=12, pady=(3, 16))

        # ---------------- Hauptbereich
        main = ctk.CTkFrame(self, fg_color=COL_BG, corner_radius=0)
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(1, weight=1)

        toolbar_outer = ctk.CTkFrame(main, fg_color=COL_PANEL, corner_radius=10)
        toolbar_outer.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 6))
        toolbar = ctk.CTkFrame(toolbar_outer, fg_color="transparent")
        toolbar.pack(fill="x")
        self.btn_gen = ctk.CTkButton(toolbar, text="🎲  Song generieren", width=170, fg_color=COL_ACTIVE,
                                     text_color="#111", hover_color="#ffbf4d",
                                     font=ctk.CTkFont(size=14, weight="bold"), command=self.generate_song)
        self.btn_gen.pack(side="left", padx=(10, 6), pady=10)
        self.btn_lyr = ctk.CTkButton(toolbar, text="✍  Text & Melodie neu", width=160, fg_color=COL_CARD,
                                     hover_color=COL_CARD_HOVER, command=self.generate_lyrics)
        self.btn_lyr.pack(side="left", padx=6)
        self.btn_mel = ctk.CTkButton(toolbar, text="🎵  Nur Melodie neu", width=150, fg_color=COL_CARD,
                                     hover_color=COL_CARD_HOVER, command=self.regenerate_melody)
        self.btn_mel.pack(side="left", padx=6)
        ctk.CTkButton(toolbar, text="◀", width=28, fg_color=COL_CARD, hover_color=COL_CARD_HOVER,
                      command=lambda: self.step_melody(-1)).pack(side="left", padx=(6, 0))
        self.lbl_hist = ctk.CTkLabel(toolbar, text="Melodie –", width=84, text_color=COL_MUTED)
        self.lbl_hist.pack(side="left")
        ctk.CTkButton(toolbar, text="▶", width=28, fg_color=COL_CARD, hover_color=COL_CARD_HOVER,
                      command=lambda: self.step_melody(1)).pack(side="left", padx=(0, 6))
        self.btn_play = ctk.CTkButton(toolbar, text="▶  Song abspielen", width=150, fg_color="#1f7a57",
                                      hover_color="#249166", command=self.play_song)
        self.btn_play.pack(side="left", padx=6)
        ctk.CTkButton(toolbar, text="■  Stop", width=90, fg_color="#7a2f2f", hover_color="#953a3a",
                      command=self.stop_playback).pack(side="left", padx=6)
        self.lbl_info = ctk.CTkLabel(toolbar_outer, text="", text_color=COL_MUTED, font=ctk.CTkFont(size=12),
                                     anchor="w")
        self.lbl_info.pack(fill="x", padx=14, pady=(0, 6))

        self.timeline = ctk.CTkScrollableFrame(main, fg_color=COL_BG, corner_radius=0)
        self.timeline.grid(row=1, column=0, sticky="nsew", padx=6)
        self.timeline.grid_columnconfigure(0, weight=1)

        # ---------------- Song-Builder: Ablauf frei anordnen
        builder = ctk.CTkFrame(main, fg_color=COL_PANEL, corner_radius=10)
        builder.grid(row=2, column=0, sticky="ew", padx=10, pady=(6, 0))
        brow = ctk.CTkFrame(builder, fg_color="transparent")
        brow.pack(fill="x", padx=8, pady=(6, 2))
        ctk.CTkLabel(brow, text="🧱 Song-Builder", font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=COL_ACTIVE).pack(side="left", padx=(2, 8))
        self.var_form_preset = tk.StringVar(value=FORM_SUGGEST)
        ctk.CTkOptionMenu(brow, values=[FORM_SUGGEST] + list(FORM_PRESETS.keys()), variable=self.var_form_preset,
                          width=250, dynamic_resizing=False, command=lambda v: self.apply_form_preset()
                          ).pack(side="left")
        for name in SECTION_NAMES:
            ctk.CTkButton(brow, text="+ " + SECTION_SHORT[name], width=58, height=26,
                          fg_color=PART_COLORS[name], hover_color=COL_CARD_HOVER,
                          command=lambda n=name: self.form_add(n)).pack(side="left", padx=2)
        for txt, cmd, tip in (("◀", lambda: self.form_move(-1), ""), ("▶", lambda: self.form_move(1), ""),
                              ("⧉", self.form_dup, ""), ("✕", self.form_del, "")):
            ctk.CTkButton(brow, text=txt, width=28, height=26, fg_color=COL_CARD, hover_color=COL_CARD_HOVER,
                          command=cmd).pack(side="left", padx=1)
        self.lbl_form = ctk.CTkLabel(builder, text="", text_color=COL_MUTED, font=ctk.CTkFont(size=11), anchor="w",
                                     height=16)
        self.lbl_form.pack(fill="x", padx=12)
        self.form_strip = ctk.CTkScrollableFrame(builder, orientation="horizontal", height=36, fg_color=COL_BG,
                                                 corner_radius=6)
        self.form_strip.pack(fill="x", padx=8, pady=(2, 8))
        self.form_chips = []

        bottom = ctk.CTkFrame(main, fg_color=COL_PANEL, corner_radius=10)
        bottom.grid(row=3, column=0, sticky="ew", padx=10, pady=(6, 4))
        bottom.grid_columnconfigure(0, weight=1)
        self.lbl_chord = ctk.CTkLabel(bottom, text="Akkord anklicken, um ihn zu hören und auf der Klaviatur zu sehen.",
                                      anchor="w", text_color=COL_TEXT, font=ctk.CTkFont(family="Consolas", size=13))
        self.lbl_chord.grid(row=0, column=0, sticky="ew", padx=12, pady=(8, 0))
        self.keyboard = PianoKeyboard(bottom, on_key=self._on_key_click, flats_getter=self._flats)
        self.keyboard.grid(row=1, column=0, sticky="ew", padx=6, pady=(4, 8))

        self.lbl_status = ctk.CTkLabel(self, text="Bereit.", anchor="w", text_color=COL_MUTED,
                                       font=ctk.CTkFont(size=11), fg_color=COL_PANEL, corner_radius=0)
        self.lbl_status.grid(row=1, column=1, sticky="ew")

    # --------------------------------------------------------------- Helfer
    def _flats(self):
        if not self.song:
            return False
        return (self.song["tonic"], self.song["mode"])

    def set_status(self, text: str):
        self.lbl_status.configure(text="  " + text)

    def _toggle_key(self):
        self.ent_api.configure(show="" if self.ent_api.cget("show") else "•")

    def _update_mode_label(self):
        if self.var_use_ai.get() and self.var_api.get().strip():
            self.lbl_mode.configure(text="Modus: KI (Gemini). Bei fehlender Verbindung automatisch Offline-Generator.",
                                    text_color=COL_MEL)
        else:
            self.lbl_mode.configure(text="Modus: Offline-Generator (Stufenlehre, Kadenzen, Voice Leading).",
                                    text_color=COL_MUTED)

    def _on_style_change(self, style):
        self.var_bpm.set(STYLE_DEFAULT_BPM.get(style, 96))
        self.lbl_bpm.configure(text=f"{self.var_bpm.get()} BPM")

    def _collect_cfg(self):
        self.cfg.update(api_key=self.var_api.get().strip(), model=self.var_model.get().strip() or "gemini-2.5-flash",
                        use_ai=bool(self.var_use_ai.get()), style=self.var_style.get(), key=self.var_key.get(),
                        ts=self.var_ts.get(), bpm=int(self.var_bpm.get()), language=self.var_lang.get(),
                        play_mode=self.var_play_mode.get(), transitions=self.var_trans.get(),
                        pattern=self.var_pattern.get(), contour=self.var_contour.get(), rhythm=self.var_rhythm.get(),
                        leadsheet_format=self.var_ls_orient.get(),
                        variant=self.var_variant.get())

    def _save_settings(self):
        self._collect_cfg()
        save_config(self.cfg)
        self.set_status(f"Einstellungen gespeichert: {config_path()}")

    def _on_close(self):
        self._collect_cfg()
        save_config(self.cfg)
        self.sequencer.stop()
        try:
            if pygame is not None and self.audio.ok:
                pygame.mixer.quit()
        except Exception:
            pass
        self.destroy()

    def _poll_queue(self):
        try:
            while True:
                kind, data = self.ui_queue.get_nowait()
                if kind == "ui_chord":
                    self.show_chord(*data, play=False)
                elif kind == "ui_mel":
                    self._highlight_mel(data, True)
                elif kind == "ui_mel_off":
                    self._highlight_mel(data, False)
                elif kind == "ui_form":
                    self._highlight_form(data)
                elif kind == "seq_end":
                    self.btn_play.configure(text="▶  Song abspielen")
                    self._highlight_mel(None, False)
                    self._highlight_form(-1)
                elif kind == "call":
                    data()
        except queue.Empty:
            pass
        self.after(15, self._poll_queue)

    # --------------------------------------------------------- Generierung
    def _song_params(self):
        key_label = self.var_key.get()
        if key_label == KEY_RANDOM:
            _, tonic, mode = random.choice(KEYS)
        else:
            _, tonic, mode = next(k for k in KEYS if k[0] == key_label)
        return new_song(self.var_style.get(), tonic, mode, self.var_ts.get(), int(self.var_bpm.get()),
                        self.var_lang.get(), self.var_theme.get(), self.var_title.get().strip())

    def _set_busy(self, busy: bool, text: str = ""):
        # Während Hintergrund-Threads laufen, keine automatische Speicherbereinigung: sonst könnte der
        # Thread verwaiste Tk-Schriftobjekte freigeben, was Tk nur im Hauptthread erlaubt (Hänger).
        if busy and not self.busy:
            gc.collect()
            gc.disable()
        elif not busy:
            gc.enable()
        self.busy = busy
        state = "disabled" if busy else "normal"
        self.btn_gen.configure(state=state)
        self.btn_lyr.configure(state=state)
        if text:
            self.set_status(text)

    def _use_ai(self) -> bool:
        return bool(self.var_use_ai.get() and self.var_api.get().strip() and genai is not None)

    def generate_song(self, force_offline: bool = False):
        if self.busy:
            return
        self.stop_playback()
        song = self._song_params()
        song["transitions_label"] = self.var_trans.get()
        density = TRANSITION_LEVELS.get(self.var_trans.get(), 0.2)
        pattern_choice = self.var_pattern.get()
        custom_form = list(self.custom_form) if self.custom_form else None
        variant = make_variant(random.Random(), self.var_contour.get(), self.var_rhythm.get())
        use_ai = self._use_ai() and not force_offline
        api_key, model = self.var_api.get().strip(), self.var_model.get().strip() or "gemini-2.5-flash"
        self._set_busy(True, f"Generiere {song['style']}-Song in {key_german(song['tonic'], song['mode'])} "
                             f"({'Gemini ' + model if use_ai else 'Offline-Generator'}) …")

        def work():
            rng = random.Random()
            note = ""
            if use_ai:
                try:
                    data = gemini_generate(api_key, model, build_song_prompt(song), song_schema(True))
                    rep_h = apply_gemini_harmony(song, data)
                    rep_l = apply_gemini_lyrics(song, data, rng, variant=variant)
                    song["source"] = f"Gemini {model}"
                    song["title"] = song["title"] or str(data.get("title", "")).strip() or offline_title(song, rng)
                    song["concept"] = str(data.get("concept", "")).strip()
                    gform = clean_gemini_form(song, data.get("form"))
                    if gform:
                        song["form"] = gform
                    if rep_h or rep_l:
                        note = " Offline ergänzt: " + ", ".join(sorted(set(rep_h + rep_l))) + "."
                except GeminiError as exc:
                    note = f" Gemini nicht verfügbar ({str(exc)[:120]}) – Offline-Generator verwendet."
                    song["source"] = "Offline"
                    song["sections"] = []
                    song.pop("form", None)
            if not song["sections"]:
                generate_harmony_offline(song, rng, density)
                generate_lyrics_melody_offline(song, rng, variant)
                song["title"] = song["title"] or offline_title(song, rng)
                song["source"] = "Offline"
            assign_patterns(song, pattern_choice, rng)
            if custom_form:
                song["form"] = list(custom_form)
            elif not song.get("form"):
                song["form"] = suggest_form(song["style"])
            song["mel_history"], song["mel_index"] = [], -1
            song["pianist_seed"] = random.randrange(1_000_000)
            self.ui_queue.put(("call", lambda: self._song_ready(song, note, push_history=True)))

        threading.Thread(target=work, daemon=True).start()

    def generate_lyrics(self):
        if self.busy or not self.song:
            return
        self.stop_playback()
        song = self.song
        song["language"] = self.var_lang.get()
        song["theme"] = self.var_theme.get()
        if self.var_title.get().strip():
            song["title"] = self.var_title.get().strip()
        use_ai = self._use_ai()
        api_key, model = self.var_api.get().strip(), self.var_model.get().strip() or "gemini-2.5-flash"
        self._set_busy(True, "Schreibe neuen Text und neue Melodie …")
        variant = make_variant(random.Random(), self.var_contour.get(), self.var_rhythm.get())

        def work():
            rng = random.Random()
            note = ""
            done = False
            if use_ai:
                try:
                    data = gemini_generate(api_key, model, build_lyrics_prompt(song), song_schema(False))
                    rep = apply_gemini_lyrics(song, data, rng, variant=variant)
                    if rep:
                        note = " Offline ergänzt: " + ", ".join(rep) + "."
                    done = True
                except GeminiError as exc:
                    note = f" Gemini nicht verfügbar ({str(exc)[:120]}) – Offline-Generator verwendet."
            if not done:
                generate_lyrics_melody_offline(song, rng, variant)
            self.ui_queue.put(("call", lambda: self._song_ready(song, note, push_history=True)))

        threading.Thread(target=work, daemon=True).start()

    def regenerate_melody(self):
        """Nur die Melodie neu: gleicher Text, gleiche Akkorde, neue Kontur/Rhythmik/Tonhöhen."""
        if self.busy or not self.song:
            return
        self.stop_playback()
        song = self.song
        variant = make_variant(random.Random(), self.var_contour.get(), self.var_rhythm.get())
        use_ai = self._use_ai()
        api_key, model = self.var_api.get().strip(), self.var_model.get().strip() or "gemini-2.5-flash"
        self._set_busy(True, "Erzeuge neue Melodie …" + (" (Gemini)" if use_ai else ""))

        def work():
            rng = random.Random()
            note = ""
            done = False
            if use_ai:
                try:
                    data = gemini_generate(api_key, model, build_melody_prompt(song, variant), song_schema(False))
                    rep = apply_gemini_lyrics(song, data, rng, keep_text=True, variant=variant)
                    if rep:
                        note = " Offline ergänzt: " + ", ".join(rep) + "."
                    done = True
                except GeminiError as exc:
                    note = f" Gemini nicht verfügbar ({str(exc)[:120]}) – Offline-Generator verwendet."
            if not done:
                regenerate_melody_offline(song, rng, variant)
            desc = f" Kontur: {variant['contour']}, Rhythmik: {variant['rhythm']}."
            self.ui_queue.put(("call", lambda: self._song_ready(song, note + desc, push_history=True,
                                                                 what="Neue Melodie")))

        threading.Thread(target=work, daemon=True).start()

    def _snapshot_melody(self):
        return [dict(melody=[dict(n) for n in sec["melody"]], lines=list(sec.get("lines", [])),
                     syl_lines=[list(l) for l in sec.get("syl_lines", [])]) for sec in self.song["sections"]]

    def _update_hist_label(self):
        if not self.song or not self.song.get("mel_history"):
            self.lbl_hist.configure(text="Melodie –")
            return
        self.lbl_hist.configure(text=f"Melodie {self.song['mel_index'] + 1}/{len(self.song['mel_history'])}")

    def step_melody(self, direction: int):
        """Zwischen den bisher erzeugten Melodie-Versionen blättern."""
        if self.busy or not self.song or not self.song.get("mel_history"):
            return
        idx = self.song["mel_index"] + direction
        if not 0 <= idx < len(self.song["mel_history"]):
            return
        self.stop_playback()
        self.song["mel_index"] = idx
        for sec, snap in zip(self.song["sections"], self.song["mel_history"][idx]):
            sec["melody"] = [dict(n) for n in snap["melody"]]
            sec["lines"] = list(snap["lines"])
            sec["syl_lines"] = [list(l) for l in snap["syl_lines"]]
        self.render_timeline()
        self._update_hist_label()
        self.show_chord(0, 0, play=False)
        self.set_status(f"Melodie-Version {idx + 1} von {len(self.song['mel_history'])} geladen.")

    # ------------------------------------------------------------ Song-Builder
    def render_form(self):
        for w in self.form_chips:
            w.destroy()
        self.form_chips = []
        if not self.song:
            return
        form = self.song.setdefault("form", suggest_form(self.song["style"]))
        labels = form_labels(form)
        for k, (name, lab) in enumerate(zip(form, labels)):
            sel = k == self.form_sel
            chip = ctk.CTkButton(self.form_strip, text=f"{k + 1}  {lab}", width=60, height=28,
                                 fg_color=PART_COLORS.get(name, COL_CARD), hover_color=COL_CARD_HOVER,
                                 border_width=2 if sel else 0, border_color="#ffffff",
                                 font=ctk.CTkFont(size=12, weight="bold" if sel else "normal"),
                                 command=lambda i=k: self.form_select(i))
            chip.pack(side="left", padx=2, pady=2)
            self.form_chips.append(chip)
        bq = bar_quarters(self.song["ts"])
        bars = sum(self.song["sections"][section_index(self.song, n)]["bars"] for n in form)
        secs = bars * bq * quarter_seconds(self.song["bpm"], self.song["ts"])
        src = "eigener Ablauf" if self.custom_form else "Vorschlag: " + STYLE_FORM.get(self.song["style"], "")
        self.lbl_form.configure(text=f"{len(form)} Teile · {bars} Takte · {int(secs // 60)}:{int(secs % 60):02d} min · {src}")

    def _highlight_form(self, pos: int):
        for k, chip in enumerate(self.form_chips):
            try:
                if k == pos:
                    chip.configure(fg_color=COL_ACTIVE, text_color="#111")
                else:
                    chip.configure(fg_color=PART_COLORS.get(self.song["form"][k], COL_CARD), text_color=COL_TEXT)
            except Exception:
                pass

    def form_select(self, k: int):
        if not self.song:
            return
        self.form_sel = None if self.form_sel == k else k
        self.render_form()
        if self.form_sel is not None:
            si = section_index(self.song, self.song["form"][k])
            if si is not None:
                self.show_chord(si, 0, play=False)

    def _form_changed(self, msg: str):
        self.stop_playback()
        self.custom_form = list(self.song["form"])
        self.render_form()
        self.render_timeline()
        bars = sum(self.song["sections"][section_index(self.song, n)]["bars"] for n in self.song["form"])
        self.lbl_info.configure(
            text=f"{self.song['title']}  ·  {self.song['style']}  ·  {key_german(self.song['tonic'], self.song['mode'])}  ·  "
                 f"{self.song['ts']}  ·  {self.song['bpm']} BPM  ·  {bars} Takte")
        self.set_status(msg)

    def form_add(self, name: str):
        if not self.song:
            return
        form = self.song["form"]
        pos = (self.form_sel + 1) if self.form_sel is not None else len(form)
        form.insert(pos, name)
        self.form_sel = pos
        self._form_changed(f"{name} an Position {pos + 1} eingefügt – gleiche Akkorde wie die anderen {name}-Teile.")

    def form_move(self, d: int):
        if not self.song or self.form_sel is None:
            self.set_status("Zuerst einen Teil im Ablauf anklicken.")
            return
        form = self.song["form"]
        k, j = self.form_sel, self.form_sel + d
        if not 0 <= j < len(form):
            return
        form[k], form[j] = form[j], form[k]
        self.form_sel = j
        self._form_changed(f"{form[j]} verschoben auf Position {j + 1}.")

    def form_dup(self):
        if not self.song or self.form_sel is None:
            self.set_status("Zuerst einen Teil im Ablauf anklicken.")
            return
        form = self.song["form"]
        form.insert(self.form_sel + 1, form[self.form_sel])
        self.form_sel += 1
        self._form_changed(f"{form[self.form_sel]} verdoppelt.")

    def form_del(self):
        if not self.song or self.form_sel is None:
            self.set_status("Zuerst einen Teil im Ablauf anklicken.")
            return
        form = self.song["form"]
        if len(form) <= 1:
            return
        name = form.pop(self.form_sel)
        self.form_sel = min(self.form_sel, len(form) - 1) if form else None
        self._form_changed(f"{name} aus dem Ablauf entfernt.")

    def apply_form_preset(self):
        if not self.song:
            return
        choice = self.var_form_preset.get()
        self.stop_playback()
        if choice == FORM_SUGGEST:
            self.song["form"] = suggest_form(self.song["style"])
            self.custom_form = None
            msg = f"Vorschlag für {self.song['style']}: {STYLE_FORM.get(self.song['style'])}."
        else:
            self.song["form"] = list(FORM_PRESETS[choice])
            self.custom_form = list(self.song["form"])
            msg = f"Form übernommen: {choice}."
        self.form_sel = None
        self.render_form()
        self.render_timeline()
        self.set_status(msg)

    def reroll_patterns(self):
        if not self.song:
            return
        assign_patterns(self.song, self.var_pattern.get(), random.Random())
        self.song["pianist_seed"] = random.randrange(1_000_000)
        self._refresh_pattern_labels()
        if self.var_play_mode.get() == "Pianist":
            self.set_status("Pianist: neue Interpretation (andere Figuren, Variationen und Füllungen).")
            return
        if self.var_play_mode.get() != "Arpeggio":
            self.var_play_mode.set("Arpeggio")
            self._refresh_pattern_labels()
        pats = ", ".join(f"{k}: {v}" for k, v in self.song["patterns"].items())
        self.set_status(f"Begleitmuster – {pats}")

    def _pianist_events(self, si: int):
        key = (id(self.song), si, self.song.get("pianist_seed"), self._with_melody(), id(self.song["sections"][si]))
        cache = getattr(self, "_pe_cache", None)
        if cache is None or cache[0] != key:
            ev = pianist_section_events(self.song, si, 0, False, self._with_melody())
            self._pe_cache = (key, ev)
        return self._pe_cache[1]

    def _update_kb_range(self):
        """Tastaturausschnitt so wählen, dass alle Töne des Songs (im aktuellen Anschlag) sichtbar sind."""
        if not self.song:
            return
        notes = []
        for si, sec in enumerate(self.song["sections"]):
            for ch in sec["chords"]:
                notes += list(ch["lh"]) + list(ch["rh"])
            notes += [n["midi"] for n in sec["melody"]]
            if self.var_play_mode.get() == "Pianist":
                for wm in (False, True):
                    notes += [e[2] for e in pianist_section_events(self.song, si, 0, False, wm)]
        if notes:
            self.keyboard.set_range(min(notes), max(notes))

    def _refresh_pattern_labels(self):
        if not self.song:
            return
        self._update_kb_range()
        for si, lbl in getattr(self, "pattern_labels", {}).items():
            name = self.song.get("patterns", {}).get(self.song["sections"][si]["name"], "")
            arp = self.var_play_mode.get() == "Arpeggio"
            if self.var_play_mode.get() == "Pianist":
                try:
                    lbl.configure(text=f"🎹 Pianist · LH: "
                                       f"{LH_FIGURE_NAMES[lh_figure_for(self.song, self.song['sections'][si]['name'], 0)]}",
                                  text_color=COL_ACTIVE)
                except Exception:
                    pass
                continue
            try:
                lbl.configure(text=f"🎹 {name}" if arp else f"🎹 Block  ({name})",
                              text_color=COL_ACTIVE if arp else COL_MUTED)
            except Exception:
                pass

    def _song_ready(self, song: dict, note: str, push_history: bool = False, what: str = ""):
        self.song = song
        self._set_busy(False)
        if push_history:
            hist = song.setdefault("mel_history", [])
            hist.append(self._snapshot_melody())
            del hist[:-30]                          # max. 30 Versionen merken
            song["mel_index"] = len(hist) - 1
        self._update_hist_label()
        self.render_timeline()
        bars = sum(song["sections"][section_index(song, n)]["bars"] for n in form_of(song))
        self.render_form()
        self.lbl_info.configure(
            text=f"{song['title']}  ·  {song['style']}  ·  {key_german(song['tonic'], song['mode'])}  ·  "
                 f"{song['ts']}  ·  {song['bpm']} BPM  ·  {bars} Takte")
        n_pass = sum(1 for sec in song["sections"] for c in sec["chords"] if c.get("passing"))
        head = f"{what} für „{song['title']}“" if what else f"Song „{song['title']}“ erstellt ({song['source']})"
        extra = f" {n_pass} Übergangsakkorde." if n_pass and not what else ""
        self.set_status(f"{head}.{extra}{note}")
        self.show_chord(0, 0, play=False)
        # Klänge im Hintergrund vorbereiten
        notes = set()
        for sec in song["sections"]:
            for ch in sec["chords"]:
                notes |= {("ep", n) for n in ch["lh"] + ch["rh"]}
            notes |= {("lead", n["midi"]) for n in sec["melody"]}
        threading.Thread(target=self.audio.prewarm, args=(sorted(notes),), daemon=True).start()

    # ----------------------------------------------------------- Timeline
    def render_timeline(self):
        for w in self.timeline.winfo_children():
            w.destroy()
        self.chord_buttons.clear()
        self.bar_frames.clear()
        self.mel_labels.clear()
        self.pattern_labels = {}
        self.active_chord = None
        song = self.song
        if not song:
            return
        flats = self._flats()
        bq = bar_quarters(song["ts"])
        for si, sec in enumerate(song["sections"]):
            frame = ctk.CTkFrame(self.timeline, fg_color=COL_PANEL, corner_radius=10)
            frame.grid(row=si, column=0, sticky="ew", padx=4, pady=5)
            for c in range(4):
                frame.grid_columnconfigure(c, weight=1, uniform="bars")
            header = ctk.CTkFrame(frame, fg_color="transparent")
            header.grid(row=0, column=0, columnspan=4, sticky="ew", padx=8, pady=(6, 2))
            ctk.CTkLabel(header, text=sec["name"].upper(), font=ctk.CTkFont(size=14, weight="bold"),
                         text_color=COL_ACTIVE).pack(side="left")
            occ = form_of(song).count(sec["name"]) if song.get("form") else 1
            occ_txt = f"  {sec['bars']} Takte · " + (f"{occ}× im Ablauf" if occ else "nicht im Ablauf")
            ctk.CTkLabel(header, text=occ_txt, text_color=COL_MUTED if occ else "#a05050").pack(side="left")
            plbl = ctk.CTkLabel(header, text="", text_color=COL_MUTED, font=ctk.CTkFont(size=11))
            plbl.pack(side="right", padx=8)
            self.pattern_labels[si] = plbl
            ctk.CTkButton(header, text="▶ Teil", width=60, height=24, fg_color=COL_CARD,
                          hover_color=COL_CARD_HOVER, command=lambda i=si: self.play_section(i)).pack(side="right")
            if sec["lines"]:
                ctk.CTkLabel(header, text="  „" + " / ".join(sec["lines"][:2]) + (" …" if len(sec["lines"]) > 2 else "") + "“",
                             text_color=COL_MUTED, font=ctk.CTkFont(size=11, slant="italic")).pack(side="left", padx=8)
            for b in range(sec["bars"]):
                b0, b1 = b * bq, (b + 1) * bq
                bar = ctk.CTkFrame(frame, fg_color=COL_BG, corner_radius=6, border_width=1, border_color="#2c2f37")
                bar.grid(row=1 + b // 4, column=b % 4, sticky="nsew", padx=3, pady=3)
                self.bar_frames[(si, b)] = bar
                top = ctk.CTkFrame(bar, fg_color="transparent")
                top.pack(fill="x", padx=4, pady=(4, 2))
                ctk.CTkLabel(top, text=str(b + 1), width=18, text_color="#5d6270",
                             font=ctk.CTkFont(size=10)).pack(side="left", anchor="n")
                chords_in_bar = [(ci, c) for ci, c in enumerate(sec["chords"]) if b0 - 1e-6 <= c["start"] < b1 - 1e-6]
                if not chords_in_bar:
                    ctk.CTkLabel(top, text="%", text_color=COL_MUTED, font=ctk.CTkFont(size=18)).pack(side="left", padx=8)
                for ci, c in chords_in_bar:
                    btn = ctk.CTkButton(
                        top, text=f"{'→ ' if c.get('passing') else ''}{c['symbol']}\n{c['degree']}", height=46,
                        fg_color=FUNC_COLORS.get(c["func"], COL_CARD), hover_color=COL_CARD_HOVER,
                        font=ctk.CTkFont(size=12 if c.get("passing") else 14, weight="bold",
                                         slant="italic" if c.get("passing") else "roman"),
                        text_color=COL_TEXT, corner_radius=6,
                        border_width=2 if c.get("passing") else 0, border_color="#c9a227",
                        command=lambda i=si, j=ci: self.show_chord(i, j, play=True))
                    btn.pack(side="left", fill="x", expand=True, padx=2)
                    self.chord_buttons[(si, ci)] = btn
                mel = [(mi, n) for mi, n in enumerate(sec["melody"])
                       if (b0 - 1e-6 <= n["start"] < b1 - 1e-6) or (b == 0 and n["start"] < 0)]
                if mel:
                    mrow = ctk.CTkFrame(bar, fg_color="transparent")
                    mrow.pack(fill="x", padx=4, pady=(0, 4))
                    for mi, n in mel:
                        cell = ctk.CTkLabel(
                            mrow, text=f"{note_name(n['midi'], flats)}\n{n['syl']}", padx=2,
                            text_color=COL_MEL if n.get("stressed") else "#9fd8c2",
                            font=ctk.CTkFont(size=11, weight="bold" if n.get("stressed") else "normal"),
                            corner_radius=4)
                        cell.pack(side="left", padx=1)
                        cell.bind("<Button-1>", lambda e, i=si, m=mi: self._play_mel_note(i, m))
                        self.mel_labels[(si, mi)] = cell
        self._refresh_pattern_labels()

    def _highlight_mel(self, key, on: bool):
        if self.active_mel is not None and self.active_mel in self.mel_labels:
            try:
                self.mel_labels[self.active_mel].configure(fg_color="transparent")
            except Exception:
                pass
        if key is None or not self.song:
            self.active_mel = None
            if key is None:
                self.keyboard.set_melody(())
            return
        if on:
            self.active_mel = key
            lbl = self.mel_labels.get(key)
            if lbl is not None:
                lbl.configure(fg_color="#134e3a")
            si, mi = key
            self.keyboard.set_melody([self.song["sections"][si]["melody"][mi]["midi"]])
        else:
            self.active_mel = None
            self.keyboard.set_melody(())

    def show_chord(self, si: int, ci: int, play: bool = True):
        if not self.song:
            return
        sec = self.song["sections"][si]
        if ci >= len(sec["chords"]):
            return
        ch = sec["chords"][ci]
        if self.active_chord and self.active_chord in self.chord_buttons:
            a_si, a_ci = self.active_chord
            old = self.song["sections"][a_si]["chords"][a_ci]
            try:
                self.chord_buttons[self.active_chord].configure(
                    fg_color=FUNC_COLORS.get(old["func"], COL_CARD), text_color=COL_TEXT)
            except Exception:
                pass
        btn = self.chord_buttons.get((si, ci))
        if btn is not None:
            btn.configure(fg_color=COL_ACTIVE, text_color="#111")
            self._scroll_into_view(btn)
        self.active_chord = (si, ci)
        mel_notes = [n for n in sec["melody"] if ch["start"] - 1e-6 <= n["start"] < ch["start"] + ch["dur"] - 1e-6]
        mel = [mel_notes[0]["midi"]] if mel_notes else []
        if not play and self.sequencer.running:
            mel = []
        if self.var_play_mode.get() == "Pianist":
            # tatsächlich gespielte Tasten des Pianisten während dieses Akkords
            lh_n, rh_n = set(), set()
            for st, du, n, vel, hand in self._pianist_events(si):
                if ch["start"] - 0.05 <= st < ch["start"] + ch["dur"] - 0.05:
                    (lh_n if hand == "L" else rh_n).add(n)
            self.keyboard.set_notes(sorted(lh_n) or ch["lh"], sorted(rh_n) or ch["rh"], mel)
        else:
            self.keyboard.set_notes(ch["lh"], ch["rh"], mel)
        flats = self._flats()
        func_name = {"T": "Tonika", "S": "Subdominante", "D": "Dominante"}.get(ch["func"], "")
        mtxt = ""
        if mel_notes:
            mtxt = "  |  Melodie: " + " ".join(f"{note_name(n['midi'], flats)}({n['syl']})" for n in mel_notes[:6])
        self.lbl_chord.configure(
            text=f"{sec['name']} · {ch['symbol']}  ({ch['degree']}, {func_name})  |  "
                 f"LH: {' '.join(note_name(n, flats) for n in ch['lh'])}  |  "
                 f"RH: {' '.join(note_name(n, flats) for n in ch['rh'])}{mtxt}")
        if play:
            self._play_chord_click(ch, mel_notes if self.var_play_melody.get() else [], sec)

    def _scroll_into_view(self, widget):
        try:
            canvas = self.timeline._parent_canvas
            canvas.update_idletasks()
            y = widget.winfo_rooty() - canvas.winfo_rooty()
            h = canvas.winfo_height()
            if y < 0 or y > h - 60:
                total = self.timeline.winfo_height() or 1
                pos = (widget.winfo_rooty() - self.timeline.winfo_rooty()) / total
                canvas.yview_moveto(max(0.0, pos - 0.1))
        except Exception:
            pass

    def _play_chord_click(self, ch: dict, mel_notes, sec: dict | None = None):
        if not self.audio.ok:
            return
        for c in self.click_channels:
            AudioEngine.release(c, 200)
        self.click_channels = []
        self.click_gen = getattr(self, "click_gen", 0) + 1
        gen = self.click_gen
        qs = quarter_seconds(self.song["bpm"], self.song["ts"])

        if self.var_play_mode.get() == "Pianist" and sec is not None:
            # Interpretation des Pianisten über die Dauer des Akkords (Melodie gemäß Checkbox)
            si = self.song["sections"].index(sec)
            with_mel = bool(mel_notes)
            for st, du, n, vel, hand in pianist_section_events(self.song, si, 0, False, with_mel):
                if not (ch["start"] - 0.05 <= st < ch["start"] + ch["dur"] - 0.02):
                    continue
                def hit(n=n, vel=vel, du=du):
                    if gen != self.click_gen:
                        return
                    c = self.audio.play(n, "ep", vel)
                    self.click_channels.append(c)
                    self.after(int(du * qs * 1000) + 30, lambda: AudioEngine.release(c, 160))
                self.after(int(max(0.0, st - ch["start"]) * qs * 1000), hit)
            for n in mel_notes[:8]:
                def mark(nn=n):
                    if gen == self.click_gen:
                        self.keyboard.set_melody([nn["midi"]])
                self.after(int(max(0.0, n["start"] - ch["start"]) * qs * 1000), mark)
            return
        if self.var_play_mode.get() == "Arpeggio" and sec is not None:
            # Begleitmuster des Songteils über die Dauer des Akkords
            for st, du, n, vel in piano_events(self.song, sec, ch, "Arpeggio"):
                def hit(n=n, vel=vel, du=du):
                    if gen != self.click_gen:
                        return
                    c = self.audio.play(n, "ep", vel)
                    self.click_channels.append(c)
                    self.after(int(du * qs * 1000) + 60, lambda: AudioEngine.release(c, 160))
                self.after(int(st * qs * 1000), hit)
        else:
            for n in ch["lh"]:
                self.click_channels.append(self.audio.play(n, "ep", 85))
            for n in ch["rh"]:
                self.click_channels.append(self.audio.play(n, "ep", 74))
        for n in mel_notes[:8]:
            delay = int(max(0.0, (n["start"] - ch["start"])) * qs * 1000) + 30
            dur = int(n["dur"] * qs * 1000)

            def go(nn=n, d=dur):
                if gen != self.click_gen:
                    return
                c = self.audio.play(nn["midi"], "lead", 88)
                self.click_channels.append(c)
                self.keyboard.set_melody([nn["midi"]])
                self.after(max(80, d), lambda: AudioEngine.release(c, 120))

            self.after(delay, go)

    def _play_mel_note(self, si, mi):
        if not self.song:
            return
        n = self.song["sections"][si]["melody"][mi]
        c = self.audio.play(n["midi"], "lead", 90)
        self.keyboard.set_melody([n["midi"]])
        qs = quarter_seconds(self.song["bpm"], self.song["ts"])
        self.after(int(max(0.25, n["dur"]) * qs * 1000), lambda: AudioEngine.release(c, 120))

    def _on_key_click(self, midi: int):
        c = self.audio.play(midi, "ep", 85)
        self.after(900, lambda: AudioEngine.release(c, 250))
        self.set_status(f"Taste {note_name(midi, self._flats())} (MIDI {midi})")

    # ------------------------------------------------------------ Playback
    def _with_melody(self) -> bool:
        return self.var_variant.get() == "Mit Melodie"

    def play_song(self):
        if not self.song:
            return
        if self.sequencer.running:
            self.stop_playback()
            return
        if not self.audio.ok:
            self.set_status(self.audio.error or "Audio nicht verfügbar.")
        self.sequencer.start(self.song, None, self.var_play_mode.get(), self._with_melody())
        self.btn_play.configure(text="❚❚  Läuft …")
        self.set_status("Wiedergabe des gesamten Songs entlang des Song-Ablaufs.")

    def play_section(self, si: int):
        if not self.song:
            return
        self.sequencer.start(self.song, [si], self.var_play_mode.get(), self._with_melody())
        self.btn_play.configure(text="❚❚  Läuft …")
        self.set_status(f"Wiedergabe: {self.song['sections'][si]['name']}")

    def stop_playback(self):
        if self.sequencer.running:
            self.sequencer.stop()
        self.click_gen = getattr(self, "click_gen", 0) + 1
        for c in self.click_channels:
            AudioEngine.release(c, 100)
        self.click_channels = []
        self.btn_play.configure(text="▶  Song abspielen")

    # -------------------------------------------------------------- Export
    def save_midi(self):
        if not self.song:
            return
        path = filedialog.asksaveasfilename(
            title="Als MIDI speichern", defaultextension=".mid", initialfile=export_filename(self.song, ".mid"),
            filetypes=[("Standard-MIDI-Datei", "*.mid"), ("Alle Dateien", "*.*")])
        if not path:
            return
        try:
            mode = self.var_play_mode.get()
            if mode == "Pianist":
                # immer beide Varianten: nur Begleitung und mit Melodie
                stem = str(Path(path).with_suffix(""))
                p1, p2 = stem + "-begleitung.mid", stem + "-mit-melodie.mid"
                export_midi(self.song, p1, mode, with_melody=False)
                export_midi(self.song, p2, mode, with_melody=True)
                self.set_status(f"MIDI gespeichert (Pianist, 2 Varianten): {Path(p1).name} und {Path(p2).name} "
                                f"in {Path(p1).parent}")
                return
            export_midi(self.song, path, mode, with_melody=self._with_melody())
            self.set_status(f"MIDI gespeichert ({'mit Arpeggio-Mustern' if mode == 'Arpeggio' else 'Blockakkorde'}"
                            f"{'' if self._with_melody() else ', nur Begleitung'}): {path}")
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"MIDI-Export fehlgeschlagen:\n{exc}")

    def save_mp3(self):
        """Schreibt die MIDI-Datei(en) und rendert daraus MP3s mit Klavierklang (im Hintergrund)."""
        if not self.song or self.busy:
            return
        path = filedialog.asksaveasfilename(
            title="Als MP3 speichern", defaultextension=".mp3", initialfile=export_filename(self.song, ".mp3"),
            filetypes=[("MP3-Audio", "*.mp3"), ("Alle Dateien", "*.*")])
        if not path:
            return
        mode = self.var_play_mode.get()
        stem = str(Path(path).with_suffix(""))
        if mode == "Pianist":
            jobs = [(stem + "-begleitung", False), (stem + "-mit-melodie", True)]
        else:
            jobs = [(stem, self._with_melody())]
        song = self.song
        self._set_busy(True, "Rendere MP3 mit Klavierklang … (kann je nach Songlänge 10–60 Sekunden dauern)")

        def work():
            done, err = [], None
            try:
                for i, (base, wm) in enumerate(jobs):
                    midi_path = base + ".mid"
                    export_midi(song, midi_path, mode, with_melody=wm)

                    def prog(x, i=i):
                        self.ui_queue.put(("call", lambda: self.set_status(
                            f"Rendere MP3 {i + 1}/{len(jobs)} … {int(x * 100)} %")))
                    done.append(export_mp3_from_midi(midi_path, base + ".mp3", prog))
            except Exception as exc:  # noqa: BLE001
                err = exc

            def finish():
                self._set_busy(False)
                if err is not None:
                    messagebox.showerror(APP_NAME, f"MP3-Export fehlgeschlagen:\n{err}")
                    return
                names = ", ".join(Path(p).name for p in done)
                hint = "" if lameenc is not None else " (Paket lameenc fehlt – als WAV gespeichert)"
                self.set_status(f"Audio gespeichert{hint}: {names} in {Path(done[0]).parent}")
            self.ui_queue.put(("call", finish))

        threading.Thread(target=work, daemon=True).start()

    def save_lyrics_txt(self):
        if not self.song:
            return
        path = filedialog.asksaveasfilename(
            title="Songtext + Style als TXT speichern", defaultextension=".txt",
            initialfile=export_filename(self.song, ".txt"),
            filetypes=[("Textdatei", "*.txt"), ("Alle Dateien", "*.*")])
        if not path:
            return
        try:
            export_lyrics_template(self.song, path, self.var_play_mode.get())
            self.set_status(f"Textvorlage gespeichert: {path}")
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"TXT-Export fehlgeschlagen:\n{exc}")

    # ---------------- Übergabe an Suno
    def _to_clipboard(self, text: str):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.update()

    def open_suno_dialog(self):
        """Fenster mit Style, Songtext und Titel für Suno: kopieren oder per Lesezeichen automatisch einfügen."""
        if not self.song:
            return
        data = suno_payload(self.song)
        win = ctk.CTkToplevel(self)
        win.title("An Suno übergeben")
        win.geometry("640x780")
        win.transient(self)
        win.after(200, win.lift)
        win.grid_columnconfigure(0, weight=1)
        small = ctk.CTkFont(size=12)
        bold = ctk.CTkFont(size=13, weight="bold")
        msg = tk.StringVar(value="")

        def label(r, text):
            ctk.CTkLabel(win, text=text, font=bold, anchor="w").grid(row=r, column=0, sticky="w", padx=14, pady=(10, 2))

        def copy(get, what):
            self._to_clipboard(get())
            msg.set(f"{what} kopiert – in Suno ins Feld „{what}“ einfügen (Strg+V).")

        label(0, "Titel")
        ent_title = ctk.CTkEntry(win)
        ent_title.insert(0, data["t"])
        ent_title.grid(row=1, column=0, sticky="ew", padx=14)

        label(2, "Style (Suno: „Style of Music“)")
        txt_style = ctk.CTkTextbox(win, height=80, wrap="word")
        txt_style.insert("1.0", data["s"])
        txt_style.grid(row=3, column=0, sticky="ew", padx=14)
        get_style = lambda: txt_style.get("1.0", "end").strip()
        ctk.CTkButton(win, text="📋 Style kopieren", width=170, fg_color=COL_CARD, hover_color=COL_CARD_HOVER,
                      command=lambda: copy(get_style, "Style")).grid(row=4, column=0, sticky="e", padx=14, pady=4)

        label(5, "Songtext (Suno: „Lyrics“)")
        txt_lyr = ctk.CTkTextbox(win, wrap="word")
        txt_lyr.insert("1.0", data["l"])
        txt_lyr.grid(row=6, column=0, sticky="nsew", padx=14)
        win.grid_rowconfigure(6, weight=1)
        get_lyr = lambda: txt_lyr.get("1.0", "end").strip() + "\n"
        ctk.CTkButton(win, text="📋 Songtext kopieren", width=170, fg_color=COL_CARD, hover_color=COL_CARD_HOVER,
                      command=lambda: copy(get_lyr, "Lyrics")).grid(row=7, column=0, sticky="e", padx=14, pady=4)

        def open_suno():
            payload = {"s": get_style()[:SUNO_STYLE_MAX], "l": get_lyr()[:SUNO_LYRICS_MAX],
                       "t": ent_title.get().strip()[:SUNO_TITLE_MAX]}
            self._to_clipboard(suno_clipboard_text(payload))
            webbrowser.open(suno_open_url(payload))
            msg.set("Suno ist geöffnet. Dort das Lesezeichen „Suno füllen“ anklicken – Songtext, Style und Titel "
                    "werden eingefügt. (Ohne Lesezeichen: Felder oben einzeln kopieren.)")
            self.set_status("Song an Suno übergeben.")

        ctk.CTkButton(win, text="🚀  Suno öffnen und automatisch einfügen", height=40, fg_color="#7c3aed",
                      hover_color="#8b5cf6", font=bold, command=open_suno).grid(row=8, column=0, sticky="ew",
                                                                               padx=14, pady=(8, 4))
        ctk.CTkLabel(win, textvariable=msg, text_color=COL_ACTIVE, wraplength=600, justify="left",
                     font=small).grid(row=9, column=0, sticky="w", padx=14)

        def copy_bm():
            self._to_clipboard(suno_bookmarklet())
            msg.set("Lesezeichen-Code kopiert. Jetzt im Browser ein Lesezeichen anlegen, Name „Suno füllen“, "
                    "und als Adresse (URL) den Code einfügen.")

        info = ("Einmalig einrichten: Suno bietet keine Schnittstelle zum Vorbefüllen. Darum fügt ein kleines "
                "Browser-Lesezeichen die Texte ein. Code kopieren, im Browser ein neues Lesezeichen (Strg+D, dann "
                "„Bearbeiten“/„Mehr“) mit Name „Suno füllen“ anlegen und als URL den Code einfügen. "
                "Danach: „Suno öffnen …“ hier klicken, bei Suno eingeloggt sein und das Lesezeichen anklicken.")
        ctk.CTkLabel(win, text=info, text_color=COL_MUTED, wraplength=600, justify="left",
                     font=small).grid(row=10, column=0, sticky="w", padx=14, pady=(10, 4))
        ctk.CTkButton(win, text="🔖 Lesezeichen-Code kopieren", fg_color=COL_CARD, hover_color=COL_CARD_HOVER,
                      command=copy_bm).grid(row=11, column=0, sticky="w", padx=14, pady=(0, 14))

    def open_leadsheet(self):
        if not self.song:
            return
        folder = app_dir() / "Leadsheets"
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            folder = Path(os.environ.get("APPDATA", Path.home())) / "PianoSongwriterStudio" / "Leadsheets"
            folder.mkdir(parents=True, exist_ok=True)
        path = folder / export_filename(self.song, ".html")
        try:
            export_leadsheet(self.song, str(path), auto_print=True, mode=self.var_play_mode.get(),
                             orientation=self.var_ls_orient.get())
            webbrowser.open(path.resolve().as_uri())
            self.set_status(f"Leadsheet geöffnet (Druckvorschau): {path}")
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"Leadsheet-Export fehlgeschlagen:\n{exc}")


# ============================================================================
# 12. START
# ============================================================================

def main():
    if ctk is None or tk is None:
        print("Fehler: tkinter/customtkinter fehlt. Bitte 'pip install -r requirements.txt' ausführen.")
        sys.exit(1)
    if sys.platform == "win32":
        try:  # gestochen scharfe Darstellung auf HiDPI-Bildschirmen
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    app = StudioApp()
    app.mainloop()


if __name__ == "__main__":
    main()
