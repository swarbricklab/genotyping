#!/usr/bin/env bash
# Exercise Snakemake's real temp cleanup using stand-ins for the proprietary tools.
set -euo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
cd "$scratch"
cp -r "$repo/config" .
bash "$repo/.tests/ci/setup_placeholders.sh"
mkdir bin
cp "$repo/.tests/ci/mock_export_tools.py" bin/
for tool in apt-geno-qc-axiom apt-genotype-axiom ps-metrics ps-classification apt-format-result; do
    ln -s mock_export_tools.py "bin/$tool"
done
out=.tests/integration/results
PATH="$PWD/bin:$PATH" snakemake --cores 1 \
    "$out/make_vcf/combined.b37.vcf" "$out/qc/snpolisher/Recommended.ps" \
    --prioritize "$out/qc/snpolisher/Recommended.ps" \
    --snakefile "$repo/workflow/Snakefile" --configfile config/test.yaml
# The export holds the classification's recommended list, and the temporary
# folders it read are gone.
cmp "$out/make_vcf/combined.b37.vcf" "$out/qc/snpolisher/Recommended.ps"
test ! -e "$out/ps_classification"
test ! -e "$out/apt"
echo "export with temporary cleanup: ok"
