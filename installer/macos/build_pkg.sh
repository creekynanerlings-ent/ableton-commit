#!/bin/sh
# Builds "Ableton Commit <version>.pkg": the plug-in (with its engine inside)
# into /Library/Audio/Plug-Ins/VST3, where Live finds VST3 plug-ins.
#
#   installer/macos/build_pkg.sh [path to Ableton Commit.vst3]   -> dist/
#
# Unsigned for now: a downloaded copy needs right-click > Open. Signing and
# notarizing need an Apple Developer ID (pass SIGN_IDENTITY to sign).
set -eu

root="$(cd "$(dirname "$0")/../.." && pwd)"
bundle="${1:-$root/build/plugin/VST3/Release/Ableton Commit.vst3}"
version="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$root/src/abletoncommit/__init__.py" | head -1)"
[ -d "$bundle" ] || { echo "no plug-in at $bundle: build it first" >&2; exit 1; }
[ -x "$bundle/Contents/Resources/engine/acm" ] || { echo "the plug-in has no engine inside: run scripts/build_engine.py and build again" >&2; exit 1; }

work="$root/build/pkg"
rm -rf "$work"
mkdir -p "$work/root" "$root/dist"
cp -R "$bundle" "$work/root/"

# Installed where it belongs, never moved onto another copy the system knows.
pkgbuild --analyze --root "$work/root" "$work/components.plist" >/dev/null
/usr/libexec/PlistBuddy -c "Add :0:BundleIsRelocatable bool false" "$work/components.plist"

pkgbuild --root "$work/root" --component-plist "$work/components.plist" \
    --install-location "/Library/Audio/Plug-Ins/VST3" \
    --identifier com.abletoncommit.vst3 --version "$version" "$work/AbletonCommit.pkg"

out="$root/dist/Ableton Commit $version.pkg"
if [ -n "${SIGN_IDENTITY:-}" ]; then
    productbuild --package "$work/AbletonCommit.pkg" --sign "$SIGN_IDENTITY" "$out"
else
    productbuild --package "$work/AbletonCommit.pkg" "$out"
fi
echo "$out"
