#!/usr/bin/env bash
# Build Bud.app for Apple silicon. The page comes from the server, so nothing else goes in.
# Usage: desktop/build.sh [folder]   (default: desktop/dist)
set -euo pipefail
cd "$(dirname "$0")"
out="${1:-dist}"
[[ "$(uname -sm)" == 'Darwin arm64' ]] || { echo "Build on an Apple silicon Mac." >&2; exit 1; }
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
app="$stage/Bud.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources" "$out"
cp Info.plist "$app/Contents/"
# The app runs the computer program from this checkout (Computer.swift).
plutil -insert BudRepository -string "$(cd .. && pwd -P)" "$app/Contents/Info.plist"
# A provisioned installation can refer to a local SSH profile. Never put
# credentials, the SSH configuration or a pairing code in the app bundle.
if [[ -n "${BUD_MAC_PROFILE:-}" ]]; then
  test -f "$BUD_MAC_PROFILE"
  plutil -insert BudLocalProfile -string "$BUD_MAC_PROFILE" "$app/Contents/Info.plist"
fi
swiftc -O -swift-version 5 -target arm64-apple-macos14 -parse-as-library -module-cache-path "$stage/modules" Bud.swift Computer.swift App.swift -o "$app/Contents/MacOS/Bud"
node icon.cjs "$stage/Bud.iconset"
iconutil -c icns "$stage/Bud.iconset" -o "$app/Contents/Resources/Bud.icns"
codesign --force --sign - --timestamp=none "$app"
codesign --verify --strict --deep "$app"
rm -rf "$out/Bud.app"
ditto "$app" "$out/Bud.app"
echo "$out/Bud.app"
