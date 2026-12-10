# Known limitations

Known characteristics of the current workflow. Release `v1.0.0` reproduces the
published results exactly; its own limitations (notably, no chrY or chrMT calls)
are documented in that release's copy of this file.

## Only the UK Biobank array is supported

`array_type` must be `UKB`. The Axiom Precision Medicine Diversity Array
(`PMDA`) is not supported: it has no `ps2snp_map.ps` (the equivalent is
`ps2multisnp_map.ps`) and uses a different annotation build, and
[`apt.smk`](../workflow/rules/apt.smk) does not yet handle either — see the
`TODO` there.

## Contig naming differs between the two VCFs

The `hg19` VCF uses bare contig names (`1`–`22`, `X`, `Y`, `MT`); the `hg38` VCF uses
chr-prefixed names (`chr1`–`chr22`, `chrX`, `chrY`, `chrM`). This follows from
the integer chromosome mapping applied before liftover. Consumers that assume a
single naming convention across both files should account for the difference.

Mitochondrial records are the one case where the two VCFs share positions. The
array's `MT` positions are rCRS positions (NC_012920.1), and rCRS is the chrM of
GRCh38, so the `hg38` VCF carries them across unlifted, with the same alleles.
The `hg19` VCF's `MT` positions are therefore rCRS positions too, not positions
on the hg19 chrM of the UCSC assembly (NC_001807), which is two bases longer.
Its header gives `MT` the rCRS length, 16,569 bases.
