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
  cat ~/.locwarp/logs/backend-startup.log
  tail -30 check-output/app.log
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
[ -f "$APP/Contents/Resources/mac-location.node" ] || fail "mac-location.node is missing"
codesign --verify --strict "$APP/Contents/Resources/mac-location.node" || fail "mac-location.node signature"
plutil -extract NSLocationUsageDescription raw "$APP/Contents/Info.plist" >/dev/null || fail "no location usage text"
echo "ok   installed, signature is intact ($(lipo -archs "$APP/Contents/MacOS/LocWarp"))"

# The oldest macOS every bundled binary accepts. otool fails on the files
# that are not binaries, which is expected.
find "$APP" -type f \( -perm -u+x -o -name '*.so' -o -name '*.dylib' \) -print0 |
  { xargs -0 -n 50 otool -l 2>/dev/null || true; } |
  awk '/^\//{f=$1} $1=="minos"{print $2, f} /LC_VERSION_MIN_MACOSX/{v=1} v&&$1=="version"{print $2, f; v=0}' |
  sort -t. -k1,1nr -k2,2nr > check-output/min-macos.txt
echo "     needs macOS $(head -1 check-output/min-macos.txt | cut -d' ' -f1) or later; Info.plist says $(plutil -extract LSMinimumSystemVersion raw "$APP/Contents/Info.plist")"
head -3 check-output/min-macos.txt

open -a "$APP" --stdout "$PWD/check-output/app.log" --stderr "$PWD/check-output/app.log"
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

LAN=$(ipconfig getifaddr "$(route -n get default | awk '/interface:/{print $2}')")
code() { curl -s -m 10 -o /dev/null -w '%{http_code}' "$1"; }
[ "$(code "http://$LAN:8777/phone")" = 200 ] || fail "phone page over the LAN"
[ "$(code "http://$LAN:8777/api/device/list")" = 403 ] || fail "desktop API is open to the LAN"
echo "ok   over the LAN only the phone page answers"

# The app's own window must not be among the strangers lan_guard.py refuses.
grep -q "WebSocket client connected" ~/.locwarp/logs/backend.log || fail "the window has no WebSocket"
window_got() { grep -aE "127\.0\.0\.1:[0-9]+ - \"[A-Z]+ /api/.*\" $1" check-output/app.log; }
window_got 200 >/dev/null || fail "the window's requests are not in the log"
window_got 403 && fail "the window was refused"
[ "$(curl -s -m 10 -o /dev/null -w '%{http_code}' -H 'Origin: null' "$URL/api/bookmarks")" = 403 ] || fail "a website gets in"
echo "ok   the window is let in, a website is not"

# 定位電腦 as the phone asks for it: backend -> app -> Location Services.
# Nobody answers the permission prompt here, so running out of time (then the
# IP address is used) or a refusal both show that the whole chain works.
PIN=$(curl -sf "$URL/api/phone/info" | sed 's/.*"pin":"\([0-9]*\)".*/\1/')
TOKEN=$(curl -sf -H 'Content-Type: application/json' -d "{\"pin\":\"$PIN\"}" "$URL/api/phone/auth" | sed 's/.*"token":"\([0-9a-f]*\)".*/\1/')
(sleep 6; screencapture -x check-output/locate.png; pgrep -fl CoreLocationAgent > check-output/prompt.txt) &
LOCATED=$(curl -s -m 60 -w ' HTTP %{http_code}' -H "X-LocWarp-Token: $TOKEN" "$URL/api/phone/locate_pc" | sed -E 's/("(lat|lng)":-?[0-9]+)\.[0-9]+/\1/g')
NATIVE=$(grep "locate-pc: macos location gave" ~/.locwarp/logs/backend.log | tail -1 | sed 's/.*gave \([A-Z]*\).*/\1/' || true)
echo "     locate: $LOCATED | Location Services: ${NATIVE:-answered}"
echo "     prompt process: $(cat check-output/prompt.txt 2>/dev/null)"
/usr/bin/log show --last 1m --style compact --predicate 'process == "locationd"' 2>/dev/null | grep -i locwarp | cut -c1-300 | tail -8 || true
grep "locate-pc" check-output/app.log || true
case "$NATIVE" in ""|TIMEOUT|DENIED) ;; *) fail "the location module did not work" ;; esac
echo "ok   Locate PC reaches macOS Location Services"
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
