#!/usr/bin/env bash
# Exercise Snakemake's real temp cleanup using stand-ins for the proprietary
# tools, with the OTV recall off and on.
set -euo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
for recall in false true; do
    mkdir "$scratch/$recall"
    cd "$scratch/$recall"
    cp -r "$repo/config" .
    bash "$repo/.tests/ci/setup_placeholders.sh"
    RECALL=$recall python - <<'PY'
import os
from pathlib import Path
import yaml
p = Path("config/test.yaml")
config = yaml.safe_load(p.read_text())
config.setdefault("qc", {})["otv_recall"] = os.environ["RECALL"] == "true"
p.write_text(yaml.safe_dump(config))
PY
    mkdir bin
    cp "$repo/.tests/ci/mock_export_tools.py" bin/
    for tool in apt-geno-qc-axiom apt-genotype-axiom ps-metrics ps-classification otv-caller apt-format-result; do
        ln -s mock_export_tools.py "bin/$tool"
    done
    out=.tests/integration/results
    vcf=$out/make_vcf/combined.b37.vcf
    if [[ $recall == true ]]; then
        vcf=$out/otv_export/combined.b37.vcf
    fi
    # The export is read again with GQ joined in, so the export itself is
    # temporary and removed once that file is written.
    quality=$out/call_quality/combined.b37.vcf
    PATH="$PWD/bin:$PATH" snakemake --cores 1 "$quality" "$out/qc/snpolisher/Recommended.ps" \
        --prioritize "$out/qc/snpolisher/Recommended.ps" \
        --snakefile "$repo/workflow/Snakefile" --configfile config/test.yaml
    # The direct export holds the first classification's recommended list.
    grep -v '^#' "$quality" | grep -v OTV_RECALLED | cut -f3 >ids.txt
    diff ids.txt <(tail -n +2 "$out/qc/snpolisher/Recommended.ps")
    # Each genotype carries the Phred scale of its confidence: 0.0001 is 40.
    grep -q '^##FORMAT=<ID=GQ,' "$quality"
    test "$(grep -v '^#' "$quality" | grep -v OTV_RECALLED | cut -f9,10)" = "$(printf 'GT:GQ\t0/0:40')"
    test ! -e "$vcf"
    test ! -e "$out/ps_classification"
    test ! -e "$out/apt"
    test ! -e "$out/otv_caller"
    if [[ $recall == true ]]; then
        # The recovered record follows the direct export's, flagged, and
        # reads the recall's confidence: 0.001 is 30.
        grep -q '^##INFO=<ID=OTV_RECALLED,' "$quality"
        test "$(grep -v '^#' "$quality" | cut -f3,8,10 | tail -n 1)" = "$(printf 'otv1\tOTV_RECALLED\t0/0:30')"
        test ! -e "$out/otv_classification"
    fi
done
echo "export with temporary cleanup: ok"
