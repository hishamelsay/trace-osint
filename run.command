#!/bin/bash
# ===========================================================
#  TRACE OSINT - شغّل الموقع / start the site
#  macOS: double-click this file.
#  ماك: دوس دبل كليك على الملف ده.
# ===========================================================
set -u
cd "$(dirname "$0")" || exit 1

# --- 1) بايثون 3.11+ موجود؟ / is Python there? ---
PY=""
for candidate in python3.12 python3.11 python3; do
  if command -v "$candidate" >/dev/null 2>&1; then
    PY="$candidate"
    break
  fi
done

if [ -z "$PY" ]; then
  echo ""
  echo "[!] Python 3.11 or newer is not installed."
  echo "[!] بايثون 3.11 أو أحدث مش متسطّب."
  echo ""
  echo "    Install it from https://www.python.org/downloads/"
  echo "    نزّله من https://www.python.org/downloads/ وبعدين دوس على الملف ده تاني."
  echo ""
  read -r -p "Press Return to close. / اضغط Enter للقفل. " _
  exit 1
fi

# --- 2) افتح المتصفح أول ما السيرفر يرد / open the browser when it answers ---
(
  for _ in $(seq 1 240); do
    if curl -s -o /dev/null -m 2 http://127.0.0.1:8000/api/health; then
      open "http://127.0.0.1:8000/"
      exit 0
    fi
    sleep 1
  done
) &

# --- 3) شغّل السيرفر (أول تشغيل بينزّل كل حاجة لوحده) / run the server ---
exec "$PY" scripts/run_local.py
