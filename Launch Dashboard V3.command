#!/bin/bash
#
# Launch Network Dashboard V3 (Bikes + Equipment)
# ===============================================
# Double-click to start the development server and open the dashboard.
#
# V3 runs on port 5200 so the frozen V2 bikes build can stay up on 5180 for
# demos at the same time. The port is pinned (strictPort), so a clash fails
# loudly here instead of silently serving an older build on another port —
# which is exactly the confusion this is meant to prevent.

set -u

PORT=5200
FOLDER_NAME="Network Dashboard V1.6 — Version 3 — Bikes + Equipment"

echo ""
echo "================================================"
echo "   Network Dashboard V3 — Bikes + Equipment"
echo "================================================"
echo ""

# ---------------------------------------------------------------------------
# 1. Find the version folder
# ---------------------------------------------------------------------------
# Globbed rather than hardcoded: the OneDrive folder carries the tenant name
# and the project folder contains em-dashes, so an exact literal is brittle.
# Each candidate is verified by checking for app/vite.config.ts.

find_app() {
  local here
  here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

  # Sitting inside the version folder already?
  if [ -f "$here/app/vite.config.ts" ]; then echo "$here/app"; return 0; fi
  if [ -f "$here/vite.config.ts" ]; then echo "$here"; return 0; fi

  local base
  for base in \
    "$HOME/Library/CloudStorage"/OneDrive-*/Documents/"Cowork "*/"Project Prime"/"$FOLDER_NAME" \
    "$HOME/Library/CloudStorage"/OneDrive-*/Documents/*/"Cowork "*/"Project Prime"/"$FOLDER_NAME" \
    "$HOME/OneDrive"*/Documents/"Cowork "*/"Project Prime"/"$FOLDER_NAME" \
    "$HOME/Documents"/"Cowork "*/"Project Prime"/"$FOLDER_NAME"
  do
    if [ -f "$base/app/vite.config.ts" ]; then echo "$base/app"; return 0; fi
  done
  return 1
}

APP_DIR="$(find_app || true)"

if [ -z "${APP_DIR:-}" ]; then
  echo "Couldn't find the V3 project folder automatically."
  echo ""
  echo "Drag the folder into this window and press Return:"
  echo "  $FOLDER_NAME"
  echo ""
  read -r -p "Folder: " DROPPED
  DROPPED="${DROPPED%\"}"; DROPPED="${DROPPED#\"}"
  DROPPED="$(printf '%s' "$DROPPED" | sed 's/\\\(.\)/\1/g' | sed 's/[[:space:]]*$//')"
  if [ -f "$DROPPED/app/vite.config.ts" ]; then
    APP_DIR="$DROPPED/app"
  elif [ -f "$DROPPED/vite.config.ts" ]; then
    APP_DIR="$DROPPED"
  else
    echo ""
    echo "No app/vite.config.ts in that folder — nothing to launch."
    echo "Press any key to close."
    read -r -n 1
    exit 1
  fi
fi

cd "$APP_DIR" || { echo "Couldn't open $APP_DIR"; read -r -n 1; exit 1; }
echo "Project: $APP_DIR"

# ---------------------------------------------------------------------------
# 2. Node + dependencies
# ---------------------------------------------------------------------------
if ! command -v node >/dev/null 2>&1; then
  echo ""
  echo "Node isn't installed, or isn't on the PATH for this window."
  echo "Install Node 22 from https://nodejs.org and run this again."
  echo "Press any key to close."
  read -r -n 1
  exit 1
fi
echo "Node: $(node -v)"

if [ ! -d "node_modules" ]; then
  echo ""
  echo "First run — installing dependencies. This takes a minute…"
  npm ci || { echo "Install failed."; read -r -n 1; exit 1; }
fi

# ---------------------------------------------------------------------------
# 3. Clear a stale server on the port
# ---------------------------------------------------------------------------
# strictPort means Vite will refuse to start rather than drift to another
# port, so a leftover process has to be cleared deliberately.
if lsof -ti :"$PORT" >/dev/null 2>&1; then
  echo ""
  echo "Port $PORT is already in use:"
  lsof -i :"$PORT" | sed -n '1,4p'
  echo ""
  read -r -p "Stop it and start fresh? [y/N] " ANSWER
  if [ "${ANSWER:-N}" = "y" ] || [ "${ANSWER:-N}" = "Y" ]; then
    for PID in $(lsof -ti :"$PORT"); do
      echo "  stopping $PID"
      kill "$PID" 2>/dev/null
    done
    sleep 2
  else
    echo ""
    echo "Leaving it alone. If that is already V3, open:"
    echo "   http://localhost:$PORT"
    echo "Press any key to close."
    read -r -n 1
    exit 0
  fi
fi

# ---------------------------------------------------------------------------
# 4. Start
# ---------------------------------------------------------------------------
echo ""
echo "------------------------------------------------"
echo " Starting V3 on http://localhost:$PORT"
echo ""
echo " The frozen V2 demo build is unaffected — it"
echo " runs separately on port 5180."
echo ""
echo " Leave this window open while you work."
echo " To stop: press Ctrl+C here."
echo "------------------------------------------------"
echo ""

# Give Vite a moment to bind before the browser opens.
( sleep 4; open "http://localhost:$PORT" >/dev/null 2>&1 ) &

exec npm run dev
