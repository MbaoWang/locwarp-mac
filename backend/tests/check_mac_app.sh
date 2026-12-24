#!/bin/bash
# Install LocWarp from a DMG the way a user would, and check that it runs.
#   backend/tests/check_mac_app.sh LocWarp-x.y.z-mac-arm64.dmg
# Replaces /Applications/LocWarp.app; meant for CI. Writes check-output/.
set -euo pipefail
DMG=$1
APP=/Applications/LocWarp.app
URL=http://127.0.0.1:8777
mkdir -p check-output
fail() {
  set +e
  echo "FAIL $*"
  ps -axo pid,ppid,etime,command | grep -i "[l]ocwarp" | cut -c1-200
  tail -50 ~/.locwarp/logs/backend.log
  for exe in "$APP/Contents/Resources/backend/locwarp-backend" dist-py/locwarp-backend/locwarp-backend; do
    echo "--- $exe, run directly:"
    ls -la "$(dirname "$exe")" | head
    "$exe" > check-output/direct.txt 2>&1 & local pid=$!
    sleep 20
    kill $pid 2>/dev/null && echo "(was still running)"
    wait $pid 2>/dev/null; echo "exit code $?"
    tail -40 check-output/direct.txt
  done
  for r in ~/Library/Logs/DiagnosticReports/*ocwarp-backend*; do [ -f "$r" ] && head -c 3000 "$r"; done
  exit 1
}
up() { curl -sf -m 5 -o /dev/null "$URL/"; }
wait_up() { for _ in $(seq 60); do up && return; sleep 1; done; fail "backend did not start"; }
wait_down() { for _ in $(seq 40); do pgrep -f "$APP/Contents" >/dev/null || return 0; sleep 0.25; done; pgrep -fl "$APP/Contents"; fail "still running after quit"; }

MNT=$(mktemp -d)
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$MNT" "$DMG"
rm -rf "$APP"
ditto "$MNT/LocWarp.app" "$APP"
hdiutil detach -quiet "$MNT"

codesign --verify --deep --strict "$APP" || fail "signature"
echo "ok   installed, signature is intact ($(lipo -archs "$APP/Contents/MacOS/LocWarp"))"

# The oldest macOS every bundled binary accepts. otool fails on the files
# that are not binaries, which is expected.
find "$APP" -type f \( -perm -u+x -o -name '*.so' -o -name '*.dylib' \) -print0 |
  { xargs -0 -n 50 otool -l 2>/dev/null || true; } |
  awk '/^\//{f=$1} $1=="minos"{print $2, f} /LC_VERSION_MIN_MACOSX/{v=1} v&&$1=="version"{print $2, f; v=0}' |
  sort -t. -k1,1nr -k2,2nr > check-output/min-macos.txt
echo "     needs macOS $(head -1 check-output/min-macos.txt | cut -d' ' -f1) or later; Info.plist says $(plutil -extract LSMinimumSystemVersion raw "$APP/Contents/Info.plist")"
head -3 check-output/min-macos.txt

open -a "$APP"
wait_up
echo "ok   app opened, backend answers"
ps -axo user,comm | grep "$APP" | grep -q '^root' && fail "something runs as root"
echo "ok   nothing runs as root"
DEVICES=$(curl -sf -m 15 "$URL/api/device/list") || fail "device list"
echo "ok   device list: $DEVICES"
curl -sf -m 30 "$URL/api/device/wifi/diagnose" > check-output/diagnose.json || fail "diagnose"
curl -sf -m 10 "$URL/api/phone/info" | sed 's/"pin":"[0-9]*"/"pin":"-"/' > check-output/phone-info.json || fail "phone info"
echo "ok   WiFi diagnosis and phone control answer"
cat check-output/diagnose.json check-output/phone-info.json; echo
sleep 8
screencapture -x check-output/screen.png || echo "     no screenshot"

osascript -e 'tell application "LocWarp" to quit' || pkill -x LocWarp
wait_down
echo "ok   quitting leaves nothing behind"

open -a "$APP"
wait_up
pkill -9 -x LocWarp
wait_down
echo "ok   a crash leaves nothing behind"
cp ~/.locwarp/logs/backend.log check-output/
grep -E "ERROR|Traceback" ~/.locwarp/logs/backend.log && fail "errors in the log" || echo "ok   no errors in the log"
