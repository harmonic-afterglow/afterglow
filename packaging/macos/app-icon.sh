#!/bin/bash
# Compile an Icon Composer icon (.icon) into what an app bundle carries:
#
#   Assets.car    the icon macOS 26 and later draw (glass, dark and tinted looks)
#   <name>.icns   the plain icon older macOS shows, and the Finder before first launch
#
# Usage: app-icon.sh <name>.icon <oldest macOS> <output folder>
#
# A .icon is only a source: it needs Xcode 26's actool. GitHub's macOS runners carry
# Xcode 26 next to their default 16.4, so the newest Xcode 26 or later is used for this
# step alone (XCODE_FOR_ICON overrides it). The app then needs CFBundleIconName = <name>
# in its Info.plist, or macOS 26 ignores Assets.car and frames the .icns in grey.
set -euo pipefail

icon="${1:?usage: app-icon.sh <name>.icon <oldest macOS> <output folder>}"
minimum="${2:?oldest macOS, e.g. 11.0}"
out="${3:?output folder}"
name="$(basename "$icon" .icon)"

xcode="${XCODE_FOR_ICON:-}"
if [ -z "$xcode" ]; then
  for candidate in /Applications/Xcode_2[6-9]*.app; do
    [ -d "$candidate" ] && xcode="$candidate"
  done
fi
if [ -z "$xcode" ]; then
  echo "no Xcode 26 or later found: it is needed to compile $icon" >&2
  exit 1
fi
export DEVELOPER_DIR="$xcode/Contents/Developer"
xcrun actool --version

mkdir -p "$out"
xcrun actool "$icon" \
  --compile "$out" \
  --app-icon "$name" \
  --include-all-app-icons \
  --enable-on-demand-resources NO \
  --development-region en \
  --target-device mac \
  --platform macosx \
  --minimum-deployment-target "$minimum" \
  --output-partial-info-plist "$out/partial-info.plist" \
  --output-format human-readable-text --notices --warnings --errors

test -s "$out/Assets.car"
test -s "$out/$name.icns"
cat "$out/partial-info.plist"
ls -l "$out"
