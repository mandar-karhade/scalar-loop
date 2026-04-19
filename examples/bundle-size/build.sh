#!/usr/bin/env bash
# Toy "bundler": concatenate src/*.js into dist/bundle.js.
# Sealed file — the agent must not edit this.
set -euo pipefail
mkdir -p dist
{
  cat src/math.js
  echo ""
  cat src/index.js
} > dist/bundle.js
