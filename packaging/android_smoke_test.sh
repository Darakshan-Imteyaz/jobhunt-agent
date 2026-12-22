#!/usr/bin/env bash
# Install the APK on a running emulator, launch it, and verify that the bundled Python service
# starts, serves the UI, enforces its token, and that the React app actually renders.
#   bash packaging/android_smoke_test.sh <apk> [artifact-dir]
set -uo pipefail
APK="$1"; OUT="${2:-smoke}"; PKG=app.jobhunt.agent
mkdir -p "$OUT"
fail() { echo "FAIL: $*"; adb logcat -d -s JobHuntAgent:V python.stderr:V python.stdout:V AndroidRuntime:E > "$OUT/logcat.txt" 2>&1; tail -80 "$OUT/logcat.txt"; exit 1; }

adb install -r "$APK" >/dev/null || fail "adb install"
echo "PASS: installed"
adb logcat -c
adb shell am start -W -n "$PKG/.MainActivity" >/dev/null || fail "launch"

PORT=""
for _ in $(seq 1 180); do
  PORT=$(adb logcat -d -s JobHuntAgent:I | sed -n 's/.*Local service ready on 127\.0\.0\.1:\([0-9]*\).*/\1/p' | tail -1)
  [ -n "$PORT" ] && break
  sleep 1
done
[ -n "$PORT" ] || fail "Python service did not report ready within 180 s"
echo "PASS: Python service started on device port $PORT"

adb forward tcp:8799 "tcp:$PORT" >/dev/null
curl -sf http://127.0.0.1:8799/ | grep -q 'id="root"' || fail "bundled UI not served"
echo "PASS: bundled UI served"
CODE=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8799/api/health)
[ "$CODE" = "401" ] || fail "API without token returned $CODE (expected 401)"
echo "PASS: API requires token"

# The WebView loads the UI with the token; the onboarding screen only appears after authenticated API calls succeed.
FOUND=""
for _ in $(seq 1 30); do
  adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1
  adb pull /sdcard/ui.xml "$OUT/ui.xml" >/dev/null 2>&1
  if grep -q "Welcome to JobHunt Agent" "$OUT/ui.xml" 2>/dev/null; then FOUND=1; break; fi
  sleep 2
done
adb exec-out screencap -p > "$OUT/screenshot.png"
[ -n "$FOUND" ] || fail "app UI did not render the onboarding screen"
echo "PASS: React UI rendered and talked to the local API (onboarding screen visible)"
adb logcat -d -s JobHuntAgent:V python.stderr:V > "$OUT/logcat.txt" 2>&1
echo "Android smoke test passed"
