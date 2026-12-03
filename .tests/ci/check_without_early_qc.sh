#!/usr/bin/env bash
# A config without the two early QC argument files, as written before those
# steps existed, still builds the full DAG: dish QC, Step 1 and the plates
# table are left out, and the arrays table and the run record are planned.
# Run from the repository root after setup_placeholders.sh.
set -euo pipefail
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
python - "$scratch/config.yaml" <<'PY'
import sys
import yaml
config = yaml.safe_load(open("config/test.yaml"))
for key in ("dqc_arg_file", "step1_arg_file"):
    del config["refs"]["apt"][key]
yaml.safe_dump(config, open(sys.argv[1], "w"))
PY
plan=$(snakemake -n --forceall --snakefile workflow/Snakefile --configfile "$scratch/config.yaml")
for rule in collect_arrays write_run_record; do
    grep -Eq "^rule $rule:" <<<"$plan" || { echo "$rule is not planned" >&2; exit 1; }
done
for rule in dish_qc step1_call_rate; do
    if grep -Eq "^rule $rule:" <<<"$plan"; then
        echo "$rule is planned without its argument file" >&2
        exit 1
    fi
done
if grep -q "plates.genotyping.tsv" <<<"$plan"; then
    echo "the plates table is planned without the early QC reports" >&2
    exit 1
fi
echo "dry run without the early QC argument files: ok"
