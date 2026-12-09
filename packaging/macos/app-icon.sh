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

# Newest first; the next older Xcode 26 is tried when one fails. On the Apple Silicon
# runner (macOS 15) Xcode 26.3's actool crashed in the agent that renders the icon,
# where the Intel runner's ran.
candidates=()
if [ -n "${XCODE_FOR_ICON:-}" ]; then
  candidates=("$XCODE_FOR_ICON")
else
  for candidate in /Applications/Xcode_2[6-9]*.app; do
    # The image's shorter names (Xcode_26.1.app) are links to the same Xcode.
    [ -d "$candidate" ] && [ ! -L "$candidate" ] && candidates=("$candidate" ${candidates[@]+"${candidates[@]}"})
  done
fi
if [ "${#candidates[@]}" -eq 0 ]; then
  echo "no Xcode 26 or later found: it is needed to compile $icon" >&2
  exit 1
fi

mkdir -p "$out"
for xcode in "${candidates[@]}"; do
  echo "== $xcode"
  rm -f "$out/Assets.car" "$out/$name.icns" "$out/partial-info.plist"
  if DEVELOPER_DIR="$xcode/Contents/Developer" xcrun actool "$icon" \
       --compile "$out" \
       --app-icon "$name" \
       --include-all-app-icons \
       --enable-on-demand-resources NO \
       --development-region en \
       --target-device mac \
       --platform macosx \
       --minimum-deployment-target "$minimum" \
       --output-partial-info-plist "$out/partial-info.plist" \
       --output-format human-readable-text --notices --warnings --errors \
       2> >(grep -v '^dyld\[' >&2) \
     && [ -s "$out/Assets.car" ] && [ -s "$out/$name.icns" ]; then
    cat "$out/partial-info.plist"
    ls -l "$out"
    exit 0
  fi
  echo "actool from $xcode did not make the icon; trying the next" >&2
done
echo "no Xcode could compile $icon" >&2
exit 1
