#!/bin/sh
set -eu
cd "$(dirname "$0")/docs"
python3 -m http.server "${PORT:-8080}" --bind 127.0.0.1
