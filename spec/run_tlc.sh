#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -f tla2tools.jar ]; then
  echo "Downloading tla2tools.jar ..."
  curl -L -o tla2tools.jar https://github.com/tlaplus/tlaplus/releases/latest/download/tla2tools.jar
fi
java -XX:+UseParallelGC -cp tla2tools.jar tlc2.TLC -deadlock -workers 4 -config CRDT.cfg CRDT.tla
