#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

clear
echo "ERPL — Upcoming Events Gallery Update"
echo
echo "This installer creates a central events gallery and three linked event pages."
echo "It also makes a timestamped safety backup before changing any files."
echo

if [ -f "$PWD/upcoming-events.html" ] && [ -f "$PWD/index.html" ]; then
  WEBSITE_DIR="$PWD"
elif [ -f "$SCRIPT_DIR/../upcoming-events.html" ] && [ -f "$SCRIPT_DIR/../index.html" ]; then
  WEBSITE_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
else
  WEBSITE_DIR="$(osascript -e 'POSIX path of (choose folder with prompt "Choose the ERPL website repository folder")' 2>/dev/null || true)"
fi

if [ -z "$WEBSITE_DIR" ]; then
  echo "No website folder was selected. Nothing was changed."
  echo
  read -r -p "Press Return to close..." _
  exit 1
fi

cd "$WEBSITE_DIR"
/usr/bin/python3 "$SCRIPT_DIR/update_upcoming_events_gallery.py"

echo
read -r -p "Press Return to close..." _
