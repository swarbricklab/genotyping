#!/usr/bin/env bash
# Hash the same LF-terminated rows as bcftools query -l, query of
# CHROM, POS, REF and ALT, and view -H. Decode the VCF once.
set -euo pipefail
vcf=$(realpath "$1")
out=$(cd "$(dirname "$2")" && pwd)/$(basename "$2")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
bcftools view --no-version "$vcf" | awk -F '\t' '
    BEGIN {
        OFS = "\t"
        samples = "sha256sum > samples.sha"
        sites = "sha256sum > sites.sha"
        records = "sha256sum > records.sha"
        printf "" | samples
        printf "" | sites
        printf "" | records
    }
    /^##/ { next }
    /^#CHROM\t/ {
        n_samples = (NF > 9 ? NF - 9 : 0)
        for (i = 10; i <= NF; i++) print $i | samples
        header = 1
        next
    }
    {
        print $1, $2, $4, $5 | sites
        print $0 | records
        n_records++
    }
    END {
        a = close(samples); b = close(sites); c = close(records)
        if (!header || a || b || c) exit 1
        print n_samples + 0, n_records + 0 > "counts"
    }'
{
    bcftools --version-only
    cat counts
    cut -d' ' -f1 samples.sha sites.sha records.sha
} > "$out"
