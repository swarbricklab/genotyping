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
