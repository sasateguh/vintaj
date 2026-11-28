#!/bin/bash
# Gerbang vintaj: ujian penuh (tangkap = stdlib atas pelayan palsu; sejarah = duckdb). Dipanggil Depot CI + sebelum komit.
set -euo pipefail
cd "$(dirname "$0")/.."
uv run --frozen --extra mcp python -m unittest discover -s tests -v
