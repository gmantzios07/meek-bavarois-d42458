#!/bin/bash
set -e

HERE="$(cd "$(dirname "$0")" && pwd)"
PYTHON="$(command -v python3 || true)"

if [ -z "$PYTHON" ]; then
  osascript -e 'display alert "Python 3 is required" message "Open Terminal and install Apple command-line tools with: xcode-select --install" as critical'
  exit 1
fi

DEFAULT_REPO="$HOME/Documents/ERPL Website"
if [ -f "$DEFAULT_REPO/upcoming-events.html" ] && [ -f "$DEFAULT_REPO/index.html" ]; then
  REPO="$DEFAULT_REPO"
else
  REPO="$(osascript -e 'POSIX path of (choose folder with prompt "Choose the ERPL GitHub repository folder — the folder containing index.html and upcoming-events.html")')"
  REPO="${REPO%/}"
fi

"$PYTHON" "$HERE/update_upcoming_events_with_maya.py" "$REPO"

osascript -e 'display dialog "The Indigenous Maya political ontology event has been added locally. Open GitHub Desktop and review the two changed files before committing and pushing." buttons {"OK"} default button "OK" with title "ERPL Upcoming Events"'
