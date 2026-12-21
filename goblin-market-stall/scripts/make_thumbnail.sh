#!/bin/sh
# Rebuild the gallery card from the hero still.
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cwebp -quiet -q 90 -m 6 "$ROOT/renders/hero.png" -o "$ROOT/thumbnail.webp"
