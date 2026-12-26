#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

case "${1:-national}" in
  national)
    SOURCE="03_文档与答辩/制作素材/技术文档.html"
    OUTPUT="01_国赛提交/HouseMind_AI_国赛技术文档.pdf"
    ;;
  *)
    echo "Usage: $0 [national]" >&2
    exit 2
    ;;
esac

if [ -n "${CHROME:-}" ]; then
  BROWSER="$CHROME"
elif [ -x "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" ]; then
  BROWSER="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
elif command -v google-chrome >/dev/null 2>&1; then
  BROWSER="google-chrome"
elif command -v chromium >/dev/null 2>&1; then
  BROWSER="chromium"
else
  echo "Chrome/Chromium not found. Set CHROME=/path/to/chrome" >&2
  exit 1
fi

PROFILE=$(mktemp -d)
trap 'rm -rf "$PROFILE"' EXIT
mkdir -p "$(dirname "$OUTPUT")"
"$BROWSER" \
  --headless=new --disable-gpu --disable-background-networking --no-first-run \
  --user-data-dir="$PROFILE" \
  --allow-file-access-from-files \
  --no-pdf-header-footer \
  --print-to-pdf="$OUTPUT" \
  --virtual-time-budget=6000 \
  "file://$PWD/$SOURCE"
echo "✓ wrote $OUTPUT"
