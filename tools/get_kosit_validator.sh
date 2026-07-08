#!/usr/bin/env bash
# Downloads the official KoSIT validator (CI conformance oracle). Not a runtime dependency.
set -euo pipefail
JAR="tools/validator-1.6.2-standalone.jar"
[ -f "$JAR" ] && { echo "already present: $JAR"; exit 0; }
curl -fL -o "$JAR" \
  https://github.com/itplr-kosit/validator/releases/download/v1.6.2/validator-1.6.2-standalone.jar
echo "downloaded: $JAR"
