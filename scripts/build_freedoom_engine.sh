#!/usr/bin/env bash
# Rebuild Freedoom's engine (app/widgets/freedoom/engine.wasm) from source and
# check it matches the committed one: how a reviewer verifies the one file in
# the store the widget scanner can't read. Needs Docker; pulls emsdk (~2 GB).
#
#   scripts/build_freedoom_engine.sh          # build into a temp dir and compare
#   scripts/build_freedoom_engine.sh --write  # replace the committed engine.wasm
set -euo pipefail
cd "$(dirname "$0")/.."
# shellcheck source=/dev/null
source <(python3 -c 'from app.widgets.freedoom_catalog import shell_pins; print(shell_pins())')
work=$(mktemp -d)
trap 'rm -rf "${work:?}"' EXIT
curl -sSfL -o "$work/src.tar.gz" "$ENGINE_SOURCE_URL"
echo "$ENGINE_SOURCE_SHA256  $work/src.tar.gz" | sha256sum -c --quiet
mkdir "$work/src" "$work/out"
tar -xzf "$work/src.tar.gz" -C "$work/src" --strip-components=2 "doomgeneric-$ENGINE_COMMIT/doomgeneric"
cp app/widgets/freedoom/engine/platform.c app/widgets/freedoom/engine/build.sh "$work/out/"
docker run --rm --network none -u "$(id -u):$(id -g)" -v "$work/src:/src:ro" -v "$work/out:/out" "$EMSDK_IMAGE" bash /out/build.sh
built=$(sha256sum "$work/out/engine.wasm" | cut -d' ' -f1)
echo "built     $built"
echo "committed $ENGINE_WASM_SHA256"
if [[ "${1:-}" == "--write" ]]; then
  cp "$work/out/engine.wasm" app/widgets/freedoom/engine.wasm
  echo "wrote app/widgets/freedoom/engine.wasm; update ENGINE_WASM_SHA256 in app/widgets/freedoom_catalog.py"
elif [[ "$built" != "$ENGINE_WASM_SHA256" ]]; then
  echo "MISMATCH: the committed engine.wasm is not what this source builds" >&2
  exit 1
else
  echo "match: the committed engine.wasm is built from the pinned source"
fi
