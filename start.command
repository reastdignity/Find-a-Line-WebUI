#!/bin/sh
# Find-a-Line in the browser (macOS): double-click this file (needs uv, see getting-started.md)
cd "$(dirname "$0")" || exit 1
exec uv run findaline.py web
