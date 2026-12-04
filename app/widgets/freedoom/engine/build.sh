#!/usr/bin/env bash
# Builds engine.wasm from doomgeneric's source (inside the emscripten/emsdk
# container: /src = the unpacked source, /out = this folder). GPL-2.0, like
# the engine. scripts/build_freedoom_engine.sh runs it and checks the result.
set -euo pipefail
cd /src
OBJ=$(sed -n 's/^SRC_DOOM = //p' Makefile.emscripten | tr ' ' '\n' | grep -vE 'emscripten|i_sdl' | sed 's/\.o$/.c/')
# shellcheck disable=SC2086 # OBJ is a list of file names
emcc -I/src -O2 -w $OBJ /out/platform.c -o /tmp/engine.wasm -lm --no-entry \
  -sSTANDALONE_WASM -sWASMFS -sALLOW_MEMORY_GROWTH -sINITIAL_MEMORY=96MB -sSTACK_SIZE=1MB -sERROR_ON_UNDEFINED_SYMBOLS=0
cp /tmp/engine.wasm /out/engine.wasm
