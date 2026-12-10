#!/bin/bash
# Touch empty placeholder inputs so `snakemake -n` can build the full DAG in CI
# without any real data. Paths mirror config/test.yaml (the CI config).
set -eu
mkdir -p resources/genomes/hg19 resources/liftover resources/axiom resources/genomes/GRCh38
touch resources/genomes/hg19/hg19.fa.gz \
      resources/liftover/hg19ToHg38.over.chain.gz \
      resources/axiom/Axiom_UKB_WCSG.r5.apt-genotype-axiom.AxiomCN_GT1.apt2.xml \
      resources/axiom/Axiom_UKB_WCSG.r5.ps2snp_map.ps \
      resources/axiom/Axiom_UKB_WCSG.na35.annot.db \
      resources/axiom/Axiom_UKB_WCSG.r5.specialSNPs \
      resources/axiom/Axiom_UKB_WCSG.r5.apt-geno-qc.AxiomQC1.xml \
      resources/axiom/Axiom_UKB_WCSG_SNPSpecificPriors_Step1.r5.apt-genotype-axiom.AxiomGT1.apt2.xml \
      resources/axiom/Axiom_UKB_WCSG_SNPSpecificPriors_Step2.r5.apt-genotype-axiom.AxiomGT1.apt2.xml
# GRCh38 is consumed via expand() over a fixed 25-chromosome list; all must exist.
for c in 1 10 11 12 13 14 15 16 17 18 19 2 20 21 22 3 4 5 6 7 8 9 MT X Y; do
  touch "resources/genomes/GRCh38/Homo_sapiens.GRCh38.dna.chromosome.${c}.fa.gz"
done
echo "placeholders touched"

# Inputs whose identities are recorded in run.json. Never replace a real file.
xml=resources/axiom/Axiom_UKB_WCSG_SNPSpecificPriors_Step2.r5.apt-genotype-axiom.AxiomGT1.apt2.xml
if [[ ! -s "$xml" ]]; then
    echo '<Parameters><Parameter name="cdf-file" currentValue="ci.cdf"/></Parameters>' > "$xml"
    touch resources/axiom/ci.cdf
fi
# The run record also reads the library files that the two QC steps' argument
# files select; these placeholders select none.
for xml in resources/axiom/Axiom_UKB_WCSG.r5.apt-geno-qc.AxiomQC1.xml resources/axiom/Axiom_UKB_WCSG_SNPSpecificPriors_Step1.r5.apt-genotype-axiom.AxiomGT1.apt2.xml; do
    if [[ ! -s "$xml" ]]; then
        echo '<Parameters/>' > "$xml"
    fi
done
mkdir -p containers
[[ -e containers/apt-2.12.0.sif ]] || touch containers/apt-2.12.0.sif
python - <<'PLACEHOLDERS'
import csv
from pathlib import Path

with open("config/donors.csv", newline="") as source:
    for row in csv.DictReader(source):
        p = Path(row["cel_files"])
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.touch()
PLACEHOLDERS
