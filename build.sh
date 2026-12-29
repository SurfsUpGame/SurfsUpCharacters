#!/usr/bin/env bash
# Tests the add-on, then builds the add-on zip and the template into dist/. Set BLENDER to use another Blender.
set -euo pipefail
cd "$(dirname "$0")"
blender=${BLENDER:-blender}

rm -rf dist && mkdir dist
"$blender" -b --factory-startup --python-exit-code 1 -P tests.py
"$blender" -b --factory-startup --python-exit-code 1 -P build_template.py
"$blender" --command extension build --source-dir . --output-filepath dist/surfsup_characters.zip
"$blender" --command extension validate dist/surfsup_characters.zip
