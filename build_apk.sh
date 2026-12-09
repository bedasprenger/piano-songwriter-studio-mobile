#!/usr/bin/env bash
# Piano Songwriter Studio - Android-APK bauen (macOS/Linux)
# Voraussetzungen: Node.js >= 24, JDK 21 (z. B. aus Android Studio), Android SDK (ANDROID_HOME)
set -euo pipefail
cd "$(dirname "$0")"
: "${ANDROID_HOME:=${ANDROID_SDK_ROOT:-$HOME/Library/Android/sdk}}"
[ -d "$ANDROID_HOME" ] || ANDROID_HOME="$HOME/Android/Sdk"
[ -d "$ANDROID_HOME" ] || { echo "Android SDK nicht gefunden (ANDROID_HOME setzen)."; exit 1; }
if [ -z "${JAVA_HOME:-}" ] && [ -d "/Applications/Android Studio.app/Contents/jbr/Contents/Home" ]; then
  export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"
fi
echo "sdk.dir=$ANDROID_HOME" > android/local.properties
npm install --no-fund --no-audit
npm run prepare-www
npx cap sync android
if [ ! -f keystore/keystore.properties ]; then
  mkdir -p keystore
  PASS=$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 32)
  keytool -genkeypair -keystore keystore/songwriter-release.jks -storetype PKCS12 -alias songwriter \
    -keyalg RSA -keysize 3072 -validity 10000 -storepass "$PASS" -keypass "$PASS" \
    -dname "CN=Piano Songwriter Studio, O=Privat, C=CH"
  printf 'storeFile=songwriter-release.jks\nstorePassword=%s\nkeyAlias=songwriter\nkeyPassword=%s\n' "$PASS" "$PASS" > keystore/keystore.properties
  echo "Neuer Schluessel in keystore/ - bitte sichern."
fi
(cd android && ./gradlew assembleRelease)
cp android/app/build/outputs/apk/release/app-release.apk PianoSongwriterStudio-1.4.0.apk
echo "Fertig: $(pwd)/PianoSongwriterStudio-1.4.0.apk"
