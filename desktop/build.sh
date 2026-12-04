#!/bin/sh
# Build Eszett.app (with --install, also put it in /Applications, replacing the copy there).
#   ./build.sh [--install]          (--install also replaces /Applications/Eszett.app; `./build.sh language` still works)
# The app runs the server from this checkout; rebuild only when desktop/ changes (the web app and
# server update on their own, the app reads them from the folder each launch).
set -e
cd "$(dirname "$0")"
ROOT="$(cd .. && pwd)"

if [ "$1" = "language" ]; then shift; fi
KIND=language
# The bundle id it always had, so macOS keeps the app's microphone permission and the app its settings.
NAME="Eszett"; BUNDLE=local.practice.language

# Where the app finds this folder and Python (a GUI app doesn't get your shell's pyenv). ("practiceDir": the key's
# old name, which main.js and any config.json already use.)
PY="$(cd "$ROOT" && python3 -c 'import sys; print(sys.executable)')"
printf '{\n  "practiceDir": "%s",\n  "python": "%s",\n  "app": "%s"\n}\n' "$ROOT" "$PY" "$KIND" > settings.json
echo "app:             $NAME"
echo "folder:          $ROOT"
echo "python:          $PY"

"$PY" -c 'import PIL' 2>/dev/null || { echo "The app icon needs Pillow: $PY -m pip install pillow" >&2; exit 1; }
command -v iconutil >/dev/null && command -v codesign >/dev/null || { echo "Needs the Xcode Command Line Tools (iconutil, codesign): xcode-select --install" >&2; exit 1; }
[ -d node_modules ] || npm install --no-audit --no-fund
"$PY" make_icon.py build "$KIND"
# The microphone prompt's text (voice mode asks for the microphone).
cat > build/extra.plist <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>NSMicrophoneUsageDescription</key><string>For speaking practice: the app listens to you, and recognises speech on this Mac.</string>
</dict></plist>
PLIST

rm -rf dist
npx @electron/packager . "$NAME" --platform=darwin --arch="$(uname -m | sed 's/x86_64/x64/')" \
  --out=dist --overwrite --icon=build/icon.icns --app-bundle-id="$BUNDLE" \
  --extend-info=build/extra.plist \
  --ignore='^/dist$' --ignore='^/build$' --ignore='^/(build|make_icon\.py|build\.sh)' --ignore='^/node_modules/\.cache'
APP="$(ls -d dist/*/"$NAME.app")"
codesign --force --deep --sign - "$APP"  # ad-hoc: Apple silicon only runs signed code

if [ "$1" = "--install" ]; then
  # Replace the installed copy.
  old="/Applications/$NAME.app"
  if [ -d "$old" ]; then osascript -e "quit app \"$NAME\"" 2>/dev/null || true; rm -rf "$old"; fi
  # (the app's earlier name, the same app: it goes too)
  if [ -d "/Applications/Language Hub.app" ]; then osascript -e 'quit app "Language Hub"' 2>/dev/null || true; rm -rf "/Applications/Language Hub.app"; fi
  cp -R "$APP" /Applications/
  echo "Installed /Applications/$NAME.app"
else
  echo "Built $APP"
fi
