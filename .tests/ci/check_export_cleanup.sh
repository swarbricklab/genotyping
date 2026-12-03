#!/usr/bin/env bash
# Exercise Snakemake's real temp cleanup using stand-ins for the proprietary tools.
set -euo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
for mode in direct legacy; do
    mkdir "$scratch/$mode"
    cd "$scratch/$mode"
    cp -r "$repo/config" .
    bash "$repo/.tests/ci/setup_placeholders.sh"
    if [[ $mode == legacy ]]; then
        python - <<'PY'
from pathlib import Path
import yaml
p = Path("config/test.yaml")
config = yaml.safe_load(p.read_text())
config.setdefault("qc", {})["legacy_otv_export"] = True
p.write_text(yaml.safe_dump(config))
PY
    fi
    mkdir bin
    cp "$repo/.tests/ci/mock_export_tools.py" bin/
    for tool in apt-genotype-axiom ps-metrics ps-classification otv-caller apt-format-result; do
        ln -s mock_export_tools.py "bin/$tool"
    done
    out=.tests/integration/results
    PATH="$PWD/bin:$PATH" snakemake --cores 1 \
        "$out/make_vcf/combined.b37.vcf" "$out/qc/snpolisher/Recommended.ps" \
        --prioritize "$out/qc/snpolisher/Recommended.ps" \
        --snakefile "$repo/workflow/Snakefile" --configfile config/test.yaml
    cmp "$out/make_vcf/combined.b37.vcf" "$out/qc/snpolisher/Recommended.ps"
    test ! -e "$out/ps_classification"
    test ! -e "$out/apt"
done
