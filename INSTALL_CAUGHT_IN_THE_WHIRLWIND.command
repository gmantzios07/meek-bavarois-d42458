#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

clear
echo "ERPL — October 6 / Caught in the Whirlwind Update"
echo
echo "This installer adds the Caught in the Whirlwind panel and dedicated event page."
echo "It also includes the complete current gallery and all five event pages."
echo

WEBSITE_DIR="$(osascript -e 'POSIX path of (choose folder with prompt "Choose the main ERPL website repository folder")' 2>/dev/null || true)"

if [ -z "$WEBSITE_DIR" ]; then
  echo "No folder was selected. Nothing was changed."
  echo
  read -r -p "Press Return to close..." _
  exit 1
fi

cd "$WEBSITE_DIR"
if ! /usr/bin/python3 "$SCRIPT_DIR/install_gallery_update.py"; then
  echo
  echo "Nothing was changed. Please keep this window open and take a screenshot of the message above."
  echo
  read -r -p "Press Return to close..." _
  exit 1
fi

echo
read -r -p "Press Return to close..." _
