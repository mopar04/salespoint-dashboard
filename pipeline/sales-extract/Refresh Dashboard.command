#!/bin/bash
#
# Launch Sales Extract — double-click launcher (macOS)
# ===================================================
# Put this on your Desktop. Double-click it to start the tool.
#
# On first run it creates a private virtual environment and installs
# Streamlit; that takes a minute. Every run after that is fast.
#
# This file can live anywhere — it finds the tool by looking in the
# usual places, and remembers the answer once you tell it.

set -u

TOOL_NAME="sales-extract"
CONFIG_DIR="$HOME/.sales-extract"
CONFIG_FILE="$CONFIG_DIR/tool-path"
PORT=8501

echo ""
echo "============================================"
echo "   Refresh Dashboard — Data Intake Studio"
echo "============================================"
echo ""

# ---------------------------------------------------------------------------
# 1. Find the tool folder
# ---------------------------------------------------------------------------
# Order: next to this file -> remembered location -> known OneDrive paths.

find_tool() {
  local here
  here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

  # Sitting in the tool folder itself?
  if [ -f "$here/app.py" ] && [ -f "$here/sales_extract.py" ]; then
    echo "$here"; return 0
  fi
  # A copy of the tool beside this launcher?
  if [ -f "$here/$TOOL_NAME/app.py" ]; then
    echo "$here/$TOOL_NAME"; return 0
  fi
  # Remembered from a previous run?
  if [ -f "$CONFIG_FILE" ]; then
    local saved
    saved="$(cat "$CONFIG_FILE")"
    if [ -f "$saved/app.py" ]; then echo "$saved"; return 0; fi
  fi
  # The usual OneDrive locations.
  local base
  for base in \
    "$HOME/Library/CloudStorage"/OneDrive-SpecializedBicycleComponents/"Cowork"/"Data Intake Studio"/tools \
    "$HOME/Library/CloudStorage"/OneDrive-*/"Cowork"/"Data Intake Studio"/tools \
    "$HOME/OneDrive"*/"Cowork"/"Data Intake Studio"/tools
  do
    if [ -f "$base/$TOOL_NAME/app.py" ]; then echo "$base/$TOOL_NAME"; return 0; fi
  done
  return 1
}

TOOL_DIR="$(find_tool || true)"

if [ -z "${TOOL_DIR:-}" ]; then
  echo "I couldn't find the $TOOL_NAME folder automatically."
  echo ""
  echo "Drag the '$TOOL_NAME' folder into this window and press Return"
  echo "(it lives in: Cowork / Data Intake Studio / tools /)"
  echo ""
  read -r -p "Folder: " DROPPED
  # Un-escape a drag-and-dropped path and strip quotes.
  DROPPED="${DROPPED%\"}"; DROPPED="${DROPPED#\"}"
  DROPPED="${DROPPED%\'}"; DROPPED="${DROPPED#\'}"
  DROPPED="$(printf '%s' "$DROPPED" | sed 's/\\\(.\)/\1/g')"
  DROPPED="$(printf '%s' "$DROPPED" | sed 's/[[:space:]]*$//')"
  if [ -f "$DROPPED/app.py" ]; then
    TOOL_DIR="$DROPPED"
  elif [ -f "$DROPPED/$TOOL_NAME/app.py" ]; then
    TOOL_DIR="$DROPPED/$TOOL_NAME"
  else
    echo ""
    echo "That folder doesn't contain app.py — nothing to launch."
    echo "Press any key to close."
    read -r -n 1
    exit 1
  fi
fi

mkdir -p "$CONFIG_DIR"
printf '%s' "$TOOL_DIR" > "$CONFIG_FILE"
cd "$TOOL_DIR" || { echo "Couldn't open $TOOL_DIR"; read -r -n 1; exit 1; }
echo "Tool folder: $TOOL_DIR"

# ---------------------------------------------------------------------------
# 2. Find Python 3
# ---------------------------------------------------------------------------
PY=""
for cand in python3 /usr/bin/python3 /usr/local/bin/python3 /opt/homebrew/bin/python3; do
  if command -v "$cand" >/dev/null 2>&1; then PY="$cand"; break; fi
done
if [ -z "$PY" ]; then
  echo ""
  echo "Python 3 isn't installed."
  echo "Install it from https://www.python.org/downloads/ then run this again."
  echo "Press any key to close."
  read -r -n 1
  exit 1
fi

# ---------------------------------------------------------------------------
# 3. Virtual environment + dependencies
# ---------------------------------------------------------------------------
if [ ! -d ".venv" ]; then
  echo ""
  echo "First run — setting up. This takes a minute…"
  "$PY" -m venv .venv || { echo "Couldn't create the environment."; read -r -n 1; exit 1; }
fi

# shellcheck disable=SC1091
source .venv/bin/activate

# Check EVERY dependency, not just Streamlit. An environment created before
# a dependency was added would otherwise pass this test and then fail deep in
# a run — which is exactly how the bridge step died with a missing openpyxl.
if ! python -c "import streamlit, pandas, openpyxl, xlsxwriter" >/dev/null 2>&1; then
  echo "Installing / updating dependencies…"
  python -m pip install --quiet --upgrade pip
  python -m pip install --quiet -r requirements.txt || {
    echo "Install failed. Are you online?"; read -r -n 1; exit 1; }
  # Verify rather than assume the install actually satisfied everything.
  if ! python -c "import streamlit, pandas, openpyxl, xlsxwriter" >/dev/null 2>&1; then
    echo ""
    echo "Some dependencies are still missing after install:"
    python -c "
import importlib
for m in ('streamlit','pandas','openpyxl','xlsxwriter'):
    try:
        importlib.import_module(m)
    except ImportError:
        print('   missing:', m)
"
    echo "Press any key to close."
    read -r -n 1
    exit 1
  fi
fi

# ---------------------------------------------------------------------------
# 4. Pick a free port
# ---------------------------------------------------------------------------
# A stale instance on the default port would otherwise silently take over.
while lsof -i :"$PORT" >/dev/null 2>&1; do
  echo "Port $PORT is busy — trying $((PORT + 1))…"
  PORT=$((PORT + 1))
  if [ "$PORT" -gt 8520 ]; then
    echo "No free port found between 8501 and 8520."
    read -r -n 1
    exit 1
  fi
done

# ---------------------------------------------------------------------------
# 5. Launch
# ---------------------------------------------------------------------------
echo ""
echo "--------------------------------------------"
echo " Starting on http://localhost:$PORT"
echo ""
echo " Your browser should open automatically."
echo " Leave this window open while you work."
echo ""
echo " To stop: press Ctrl+C here, or just close"
echo " this window when you're done."
echo "--------------------------------------------"
echo ""

# maxUploadSize raised because these exports run 60 MB+.
exec streamlit run pipeline_app.py \
  --server.port "$PORT" \
  --server.maxUploadSize 1000 \
  --browser.gatherUsageStats false
