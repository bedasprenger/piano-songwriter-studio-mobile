@echo off
setlocal EnableExtensions EnableDelayedExpansion
rem ===========================================================================
rem  Piano Songwriter Studio - Android-APK bauen (Windows)
rem  Voraussetzungen: Node.js 24 LTS und Android Studio (bringt Java + Android SDK mit)
rem ===========================================================================
cd /d "%~dp0"
title Piano Songwriter Studio - APK bauen

echo.
echo [1/6] Pruefe Node.js ...
where node >nul 2>&1
if errorlevel 1 (
  echo   Node.js fehlt. Bitte "Node.js 24 LTS" von https://nodejs.org installieren und das Skript neu starten.
  goto :fail
)
for /f "tokens=1 delims=." %%v in ('node -p "process.versions.node"') do set NODE_MAJOR=%%v
if !NODE_MAJOR! LSS 24 (
  echo   Node.js !NODE_MAJOR! ist zu alt. Capacitor braucht Node.js 24 oder neuer: https://nodejs.org
  goto :fail
)
echo   OK: Node.js !NODE_MAJOR!

echo [2/6] Pruefe Java und Android SDK ...
if not defined JAVA_HOME (
  if exist "%ProgramFiles%\Android\Android Studio\jbr\bin\java.exe" set "JAVA_HOME=%ProgramFiles%\Android\Android Studio\jbr"
)
if not defined JAVA_HOME (
  echo   Java nicht gefunden. Bitte Android Studio installieren: https://developer.android.com/studio
  goto :fail
)
set "PATH=%JAVA_HOME%\bin;%PATH%"
if not defined ANDROID_HOME if defined ANDROID_SDK_ROOT set "ANDROID_HOME=%ANDROID_SDK_ROOT%"
if not defined ANDROID_HOME if exist "%LOCALAPPDATA%\Android\Sdk" set "ANDROID_HOME=%LOCALAPPDATA%\Android\Sdk"
if not defined ANDROID_HOME (
  echo   Android SDK nicht gefunden. Android Studio einmal starten und den Einrichtungs-Assistenten
  echo   mit der Option Standard durchlaufen lassen. Dabei wird das SDK unter %%LOCALAPPDATA%%\Android\Sdk installiert.
  goto :fail
)
set "SDKDIR=%ANDROID_HOME:\=/%"
> android\local.properties echo sdk.dir=%SDKDIR%
echo   OK: Java   = %JAVA_HOME%
echo   OK: SDK    = %ANDROID_HOME%

echo [3/6] Installiere Pakete (npm install) ...
call npm install --no-fund --no-audit
if errorlevel 1 goto :fail

echo [4/6] Bereite Web-App vor und kopiere sie ins Android-Projekt ...
call npm run prepare-www
if errorlevel 1 goto :fail
call npx cap sync android
if errorlevel 1 goto :fail

echo [5/6] Signatur-Schluessel ...
if not exist keystore\keystore.properties (
  if not exist keystore mkdir keystore
  for /f %%p in ('powershell -NoProfile -Command "[guid]::NewGuid().ToString('N')"') do set KSPASS=%%p
  keytool -genkeypair -v -keystore keystore\songwriter-release.jks -storetype PKCS12 -alias songwriter ^
    -keyalg RSA -keysize 3072 -validity 10000 -storepass !KSPASS! -keypass !KSPASS! ^
    -dname "CN=Piano Songwriter Studio, O=Privat, C=CH"
  if errorlevel 1 goto :fail
  > keystore\keystore.properties (
    echo storeFile=songwriter-release.jks
    echo storePassword=!KSPASS!
    echo keyAlias=songwriter
    echo keyPassword=!KSPASS!
  )
  echo   Neuer Schluessel in "keystore\" angelegt. BITTE SICHERN: Updates der App brauchen denselben Schluessel.
) else (
  echo   Vorhandener Schluessel wird verwendet.
)

echo [6/6] Baue APK (beim ersten Mal 5-15 Minuten, Gradle laedt Bausteine) ...
pushd android
call gradlew.bat assembleRelease
set ERR=%ERRORLEVEL%
popd
if not "%ERR%"=="0" goto :fail
copy /y android\app\build\outputs\apk\release\app-release.apk "PianoSongwriterStudio-1.4.0.apk" >nul
echo.
echo ===========================================================================
echo  Fertig:  %CD%\PianoSongwriterStudio-1.4.0.apk
echo  Aufs Handy kopieren (USB, Google Drive, Mail ...) und dort antippen.
echo  Beim ersten Mal "Installation aus unbekannten Quellen" fuer die
echo  Datei-App erlauben.
echo ===========================================================================
pause
exit /b 0

:fail
echo.
echo  *** Abgebrochen. Siehe Meldung oben. ***
pause
exit /b 1
