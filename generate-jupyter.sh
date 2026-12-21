#!/usr/bin/env bash
set -euo pipefail

pages=${1:?expected a module directory}/pages
output=${2:?expected a collector output directory}
mkdir -p "$output"
find "$pages" -type f -name '*.adoc' -print0 | while IFS= read -r -d '' page; do
    grep -q '^:page-jupyter:' "$page" || continue
    relative=${page#"$pages/"}
    notebook="$output/${relative%.adoc}.ipynb"
    mkdir -p "$(dirname "$notebook")"
    asciidoctor -r asciidoctor-jupyter -b jupyter "$page" -o "$notebook"
done
