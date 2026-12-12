# Piano Songwriter Studio – Web-App, Android-APK und iPad

Dieselbe App wie die Windows-Version, aber für **Browser, Android (APK) und iPad**.
Der Musik-Kern ist **derselbe Python-Code** (`piano_songwriter_studio.py`, Version 1.5.0). Er läuft unverändert im Browser über [Pyodide](https://pyodide.org) (Python als WebAssembly).
Akkorde, Voice Leading, Text und Melodie, Pianist-Modus, MIDI, Leadsheet und TXT-Vorlage verhalten sich deshalb genau wie auf dem PC.
Neu gebaut sind nur die Oberfläche (Touch-tauglich) und die Klangausgabe (Web Audio).

## Direkt nutzen
- **iPad / Browser:** <https://bedasprenger.github.io/piano-songwriter-studio-mobile/>. In Safari öffnen, dann **Teilen → Zum Home-Bildschirm**.
- **Android-APK:** <https://github.com/bedasprenger/piano-songwriter-studio-mobile/releases/latest>. GitHub baut sie bei jeder Änderung automatisch neu.

## Was geht

| Funktion | Web / iPad | Android-APK |
|---|---|---|
| Song generieren, alle 16 Stile, 5 Taktarten, Übergänge | ✔ | ✔ |
| Text & Melodie neu, Nur Melodie neu, Melodie-Verlauf ◀ ▶ | ✔ | ✔ |
| Song-Builder (Ablauf, Vorlagen, + Teil, ◀ ▶ ⧉ ✕) | ✔ | ✔ |
| Anschlag Blockakkord / Arpeggio / Pianist, Variante, Muster 🎲 | ✔ | ✔ |
| Wiedergabe mit mitlaufender Markierung, Akkord antippen, Klaviatur | ✔ | ✔ |
| MIDI-Export (im Pianist-Modus 2 Dateien) | Download | Ordner „Dokumente/PianoSongwriterStudio“ + Teilen |
| MP3 mit Klavierklang (192 kbit/s, Stereo) | ✔ | ✔ |
| TXT-Vorlage (Suno/Udio) | ✔ | ✔ |
| Songtext + Style an Suno übergeben (Kopieren oder Lesezeichen „Suno füllen“) | ✔ | ✔ |
| A4-Leadsheet (hoch/quer) mit Druck bzw. „Als PDF speichern“ | ✔ | ✔ (Android-Druckdialog) |
| Gemini-KI (eigener API-Key) mit Offline-Fallback | ✔ | ✔ |
| Läuft offline (ohne KI) | nach dem ersten Laden | immer |

Die Einstellungen und der API-Key werden nur auf dem Gerät gespeichert. In der Android-App liegen sie zusätzlich im System-Speicher der App. Mit **💾 API-Key speichern** wird der Key sofort gesichert, und darunter steht zur Kontrolle „✓ Key auf diesem Gerät gespeichert“.

### Songtext und Style an Suno übergeben

Suno bietet keine offizielle Schnittstelle, mit der eine andere App die Felder „Lyrics“ und „Style of Music“ vorbefüllen kann. **🎵 Songtext + Style an Suno übergeben** öffnet deshalb ein Fenster mit Titel, Style und Songtext (dort noch änderbar) und bietet zwei Wege:

1. **Automatisch:** „🚀 Suno öffnen und automatisch einfügen“ öffnet `suno.com/create` mit den Songdaten im Adress-Anker (`#pss=…`, wird nicht an Suno gesendet) und legt sie zusätzlich in die Zwischenablage. Dort das Lesezeichen **„Suno füllen“** aufrufen: Es wechselt bei Bedarf in den Custom-Modus und füllt Lyrics, Style und Titel. Das Lesezeichen wird einmalig eingerichtet („🔖 Lesezeichen-Code kopieren“, dann ein Lesezeichen mit diesem Code als Adresse anlegen; am PC einfach in die Lesezeichenleiste ziehen).
2. **Von Hand:** „📋 Style kopieren“ und „📋 Songtext kopieren“ und jeweils in Suno einfügen.

Ändert Suno seine Seite, findet das Lesezeichen ein Feld eventuell nicht mehr. Es meldet dann, was fehlt, und der Weg über Kopieren funktioniert weiterhin.

> **iPad:** Safari und die App auf dem Home-Bildschirm haben getrennte Speicher. Den Key deshalb einmal **in der Homescreen-App** eintragen.

## Android: APK bauen

Im Cloud-Arbeitsbereich konnte die APK nicht gebaut werden, weil die Google-Server für das Android SDK dort gesperrt sind. Das Projekt ist aber fertig vorbereitet, und es gibt zwei Wege:

### Weg A: Auf deinem Windows-PC (einmalig ca. 20 Minuten Einrichtung)
1. **Node.js 24 LTS** installieren: <https://nodejs.org>
2. **Android Studio** installieren: <https://developer.android.com/studio>. Danach einmal starten und den Einrichtungs-Assistenten mit „Standard“ durchlaufen lassen. Dabei werden Java und das Android SDK installiert.
3. Den Ordner `piano-songwriter-studio-mobile` **neben** den Ordner `piano-songwriter-studio` legen, also so wie im Projektordner.
4. `build_apk.bat` doppelklicken. Das Skript
   - prüft Node.js, Java und das SDK,
   - installiert die Pakete,
   - übernimmt den neuesten Python-Kern aus `..\piano-songwriter-studio\`,
   - legt beim ersten Mal einen eigenen Signatur-Schlüssel in `keystore\` an,
   - baut die APK.

   Danach liegt **`PianoSongwriterStudio-1.5.0.apk`** im Ordner.

> **Den Ordner `keystore\` sichern!** Ein späteres Update lässt sich nur mit demselben Schlüssel über die installierte App installieren. Sonst musst du die alte App zuerst deinstallieren.

Unter macOS oder Linux macht `./build_apk.sh` dasselbe.

### Weg B: Ohne Installation, über GitHub
Den Inhalt dieses Ordners in ein (privates) GitHub-Repository hochladen. Der Workflow `.github/workflows/android-apk.yml` baut die APK dann automatisch, und du findest sie unter **Actions → letzter Lauf → Artifacts**.
Ohne hinterlegten Schlüssel entsteht eine Debug-APK. Sie lässt sich genauso installieren.

### APK installieren
Die APK aufs Handy oder Tablet bringen, zum Beispiel per USB, Google Drive oder Mail, und dort antippen. Beim ersten Mal fragt Android, ob die Datei-App „unbekannte Apps installieren“ darf. Das einmal erlauben.

## iPad (und iPhone)

Auf dem iPad läuft die App im Safari-Browser. Dafür muss der Ordner **`www/`** einmal auf einem HTTPS-Webserver liegen. Kostenlose Möglichkeiten:
- **GitHub Pages:** Repository anlegen, den Inhalt von `www/` hochladen und unter *Settings → Pages* einschalten.
- **Netlify Drop** (<https://app.netlify.com/drop>): Den Ordner `www/` ins Browserfenster ziehen.

Danach die Adresse in Safari öffnen und über **Teilen → Zum Home-Bildschirm** als App ablegen. Nach dem ersten Start funktioniert sie auch offline.
Hinweise:
- Beim iPhone muss der **Stummschalter aus** sein, sonst bleibt Web Audio stumm. Beim iPad betrifft das nur ältere Modelle mit Seitenschalter.
- Dateien landen über den Download in der Dateien-App („Downloads“), oder über **Teilen / Sichern** direkt in einer App deiner Wahl.
- Der erste Start dauert ein paar Sekunden, weil Python geladen wird (ca. 14 MB, danach aus dem Cache).

Auch auf Android, Mac und PC kann man die Web-Version so im Browser nutzen und installieren.

## Lokal testen (PC)
```bat
npm install
npm run prepare-www
npm run serve
```
Danach <http://localhost:8080> öffnen.

## Wenn sich die Desktop-Version ändert
`npm run prepare-www` (das macht `build_apk.bat` automatisch) kopiert die aktuelle `piano_songwriter_studio.py` aus `..\piano-songwriter-studio\` nach `www/py/`.
Für die Web-Version danach in `www/sw.js` die Zeile `const CACHE = "pss-v…"` hochzählen, damit installierte Web-Apps die neue Fassung laden. Für Android in `android/app/build.gradle` `versionCode`/`versionName` erhöhen.

## Aufbau

| Datei | Zweck |
|---|---|
| `www/index.html`, `app.css`, `app.js` | Oberfläche (Seitenleiste wird auf Tablet/Handy zum ☰-Menü) |
| `www/py/piano_songwriter_studio.py` | Kern der Desktop-App, unverändert |
| `www/py/web_bridge.py` | Brücke Oberfläche ↔ Kern. Gemini über die REST-API statt über das google-genai-SDK |
| `www/engine.worker.js` | Startet Python (Pyodide) im Hintergrund, damit die Oberfläche flüssig bleibt |
| `www/synth.js` | Live-Klang wie in der Desktop-App: E-Piano (FM) und Melodie-Stimme |
| `www/render.worker.js` | MP3-Export: Konzertflügel-Synthese wie `PianoRenderer`, Encoder LAME (lamejs) |
| `www/sw.js`, `manifest.webmanifest`, `icons/` | Installierbare Web-App (PWA) mit Offline-Cache |
| `www/vendor/` | Pyodide 314.0.8, mido 1.3.3, packaging, lamejs (wird von `prepare-www` befüllt) |
| `android/` | Capacitor-9-Projekt (App-ID `ch.songwriter.pianostudio`, minSdk 26 = Android 8) |
| `capacitor.config.json`, `package.json` | Capacitor-Einstellungen und Pakete (Filesystem, Share, Printer) |
| `build_apk.bat` / `build_apk.sh` | APK bauen |
| `.github/workflows/android-apk.yml` | APK-Build in der Cloud |

## Unterschiede zur Windows-Version
- **Speichern:** Statt eines Speichern-Dialogs werden die Dateien heruntergeladen (Browser) bzw. in **Dokumente/PianoSongwriterStudio** abgelegt (Android). Über **Teilen** gehen sie direkt an Drive, Mail, eine DAW-App usw.
- **MP3:** Der Klang ist derselbe Flügel-Algorithmus, nur in JavaScript umgesetzt. Auf einem Handy dauert das Rendern etwa 30–90 Sekunden pro Song.
- **Leadsheet:** öffnet sich in der App. **Drucken / PDF** ruft den Druckdialog des Geräts auf, und dort gibt es „Als PDF speichern“.
- **„Einstellungen speichern“** gibt es nicht mehr: Jede Änderung wird sofort gespeichert.
