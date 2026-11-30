# Outputs

This page describes the files the workflow keeps under `qc/` in its results folder, beside the two VCFs, the PSAM and the id map.

## Tool reports

APT, SNPolisher and the liftover plugin write reports on the arrays and the probe sets as they run, mostly into working folders that the workflow deletes.
The workflow keeps the small ones in a `qc/` folder beside the VCFs (the folder of `outs.vcf_hg38`), so in a DVC stage whose output is that folder, `qc/` is part of the output.
Each file keeps the name and the format its tool gives it, so the tool's own documentation describes it.
Each holds its tool's own bytes (after gunzip for a `.gz`), except where the table says otherwise: a header line that records when a tool ran is left out, so that a rerun on the same CELs writes the same files.
The two metric tables are gzipped.
The probe set lists stay plain text (a `probeset_id` header, then one id per line), as the tools read them.

| File | Written by | What it holds |
|---|---|---|
| `qc/apt/AxiomGT1.report.txt` | `apt-genotype-axiom` | One row per array: call rate, heterozygous rate, cluster and allele statistics, the X and Y signal behind `computed_gender`, and the plate barcode and well. The `.psam`'s `SEX` column is read from `computed_gender`. Less APT's time line (below) |
| `qc/apt/unknown_position.vcf` | `apt-format-result` | The header of the VCF it writes, less its `##fileDate=` line, and its records for probe sets that have no position in the annotation (`CHROM` 2147483648, `POS` 0 and the flag `UNKNOWNPOSITION`, which APT 2.10.0 spells `UKNOWNPOSITION`). The workflow drops these records from both VCFs. The file is not a valid VCF |
| `qc/snpolisher/metrics.txt.gz` | `ps-metrics` | One row per probe set: call rate (`CR`), cluster separation (`FLD`, `HomFLD`, `HetSO`, `HomRO`), genotype counts and Hardy-Weinberg statistics. Less APT's time line (below) |
| `qc/snpolisher/Ps.performance.txt.gz` | `ps-classification` | The same metrics with each probe set's class (`ConversionType`), whether it is the best probe set of its SNP (`BestProbeset`) and whether it is recommended (`BestandRecommended`). Less APT's time line (below) |
| `qc/snpolisher/<class>.ps` | `ps-classification` | For each class, the probe sets of that class that are their SNP's best probe set: `PolyHighResolution`, `NoMinorHom`, `MonoHighResolution`, `Hemizygous`, `OffTargetVariant` (`OTV` in `ConversionType`), `CallRateBelowThreshold` and `Other` |
| `qc/snpolisher/Recommended.ps` | `ps-classification` | The probe sets of the recommended classes (`PolyHighResolution`, `NoMinorHom`, `MonoHighResolution` and `Hemizygous`), which `otv-caller` reads |
| `qc/snpolisher/OTV.keep.ps` | `otv-caller` | The probe sets `apt-format-result` writes to the VCF, one record each |
| `qc/snpolisher/OTV.remove.ps` | `otv-caller` | The recommended probe sets it removes |
| `qc/liftover/reject.vcf.gz` | `bcftools +liftover` | The records of the hg19 VCF that cannot be lifted to hg38, as the plugin's `--reject` option writes them: at their hg19 positions, with `chr` names. The plugin in the pinned image gives no reason |

The APT report and the two metric tables begin with APT's `#%` header lines.
The workflow leaves out the one that holds the time the tool ran, `#%affymetrix-algorithm-param-apt-time-str`, as it leaves the time stamps out of the VCFs: it is the only line in which two runs on the same CELs differ.
