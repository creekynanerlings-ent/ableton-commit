#!/bin/sh
# Builds "DAW Commit <version>.pkg": the plug-in (with its engines inside)
# into /Library/Audio/Plug-Ins/VST3, where Live finds VST3 plug-ins. One .pkg
# for every Mac: the plug-in is Universal and carries an engine for each chip.
#
#   installer/macos/build_pkg.sh [path to DAW Commit.vst3]   -> dist/
#
# Unsigned for now: a downloaded copy needs right-click > Open. Signing and
# notarizing need an Apple Developer ID (pass SIGN_IDENTITY to sign).
set -eu

root="$(cd "$(dirname "$0")/../.." && pwd)"
bundle="${1:-$root/build/plugin/VST3/Release/DAW Commit.vst3}"
version="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$root/src/dawcommit/__init__.py" | head -1)"
[ -d "$bundle" ] || { echo "no plug-in at $bundle: build it first" >&2; exit 1; }
for arch in arm64 x86_64; do
    [ -x "$bundle/Contents/Resources/engine/$arch/dcm" ] || {
        echo "the plug-in has no $arch engine inside: run scripts/build_engine.py --arch $arch and build the plug-in again" >&2; exit 1; }
done
archs="$(lipo -archs "$bundle/Contents/MacOS/DAW Commit")"
case " $archs " in
    *" arm64 "*) ;; *) echo "the plug-in isn't built for Apple Silicon (it has: $archs)" >&2; exit 1 ;;
esac
case " $archs " in
    *" x86_64 "*) ;; *) echo "the plug-in isn't built for Intel (it has: $archs)" >&2; exit 1 ;;
esac

work="$root/build/pkg"
rm -rf "$work"
mkdir -p "$work/root" "$root/dist"
cp -R "$bundle" "$work/root/"

# Installed where it belongs, never moved onto another copy the system knows.
pkgbuild --analyze --root "$work/root" "$work/components.plist" >/dev/null
/usr/libexec/PlistBuddy -c "Add :0:BundleIsRelocatable bool false" "$work/components.plist"

pkgbuild --root "$work/root" --component-plist "$work/components.plist" \
    --install-location "/Library/Audio/Plug-Ins/VST3" \
    --identifier com.creekynanerlings.dawcommit.vst3 --version "$version" "$work/DAWCommit.pkg"

# A distribution: productbuild works out from the Universal plug-in that the
# installer runs natively on both chips (hostArchitectures, so Installer never
# asks for Rosetta); we add the title and macOS 11 or later.
productbuild --synthesize --package "$work/DAWCommit.pkg" "$work/distribution.xml"
sed -i '' 's|<installer-gui-script minSpecVersion="[0-9]*">|&\
    <title>DAW Commit '"$version"'</title>\
    <allowed-os-versions><os-version min="11.0"/></allowed-os-versions>|' "$work/distribution.xml"
grep 'hostArchitectures=' "$work/distribution.xml" | grep arm64 | grep -q x86_64 || {
    echo "the installer isn't marked for both Apple Silicon and Intel" >&2; exit 1; }
grep -q '<os-version min="11.0"/>' "$work/distribution.xml" || {
    echo "couldn't write the installer's distribution file" >&2; exit 1; }

out="$root/dist/DAW Commit $version.pkg"
if [ -n "${SIGN_IDENTITY:-}" ]; then
    productbuild --distribution "$work/distribution.xml" --package-path "$work" --sign "$SIGN_IDENTITY" "$out"
else
    productbuild --distribution "$work/distribution.xml" --package-path "$work" "$out"
fi
echo "$out"
