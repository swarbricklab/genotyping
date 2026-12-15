# Changelog

This project follows [Semantic Versioning](https://semver.org/). For a workflow,
a **major** version changes the config interface, the required tool versions,
or the default calls; results are only comparable within a major version.

## [2.0.0] — unreleased

Adopts the full Axiom Best-Practices sample-QC front-end (#26), so this workflow
can serve as the shared CEL→genotypes foundation for genotyping, imputation and
CNA profiling. **To reproduce the published (manuscript) results, use `v1.0.0`.**

### Breaking

- **Config:** four new required `refs.apt` keys — `special_snps`,
  `dqc_arg_file`, `step1_arg_file`, `step2_arg_file`. A v1 config fails schema
  validation at startup until they are added (see `config/template.yaml`).
  `./prep.sh --what resources` fetches the extra array files (18 in total).
- **APT 2.12.0 or later is required.** Dish QC uses `apt-geno-qc-axiom`, which
  APT 2.10.x lacks.
- **Default calls change.** Samples failing Dish QC (< 0.82) or QC call rate
  (< 97%) are now dropped before genotyping, and final calling uses the Step2
  SNP-specific-priors arg file instead of `AxiomCN_GT1`. On the 20 GSE224950
  test lines this calls ~55k more probesets in common with the depositors'
  VCFs than single-pass calling, at 99.46–99.80% concordance with their calls.
- **Default calls, by the probe sets exported.** The VCFs hold the probe sets
  of `Recommended.ps` as `ps-classification` lists them, with the calling
  step's genotypes, as before. `otv-caller` no longer calls them again, and
  none of them is removed after the classification.
- **Default calls, by the probe sets recovered.** The OTV recall
  (`qc.otv_recall`, default true) calls the `OffTargetVariant` class again with
  `otv-caller`, classifies the recalled calls, and adds the probe sets that
  classification recommends to both VCFs with their recalled calls, flagged
  `OTV_RECALLED`. `qc.otv_recall: false` gives the VCFs without them.
- **Default calls, by the probe sets with no reference allele.** Neither VCF
  holds the probe sets whose two alleles both differ from the reference base
  (REF `N` before). Their records are in `qc/apt/no_reference_allele.vcf`.
- **Default calls, on chrX, chrY and chrMT.** Each array's calls are written
  at the number of copies it carries, by the sex APT calls: one allele on chrX
  and chrY outside the pseudoautosomal regions for an array called male, and on
  chrMT for every array. chrY calls of an array not called male, and chrX
  calls outside the pseudoautosomal regions of an array of unknown sex, are
  missing. The `hg38` VCF's `##reference` line names GRCh38.
- **Sample sheet:** the id column is `sample_id`, with one row and one id per
  array. A sheet with a `donor` column stops at load; rename the column and give
  each CEL file its own id.

### Added

- INFO flag `MULTIALLELIC` on the records of both VCFs at positions where the
  array tests more than one alternate allele.
- Sample-QC front-end (`workflow/rules/qc.smk`): Dish QC → call-rate QC →
  plate QC (advisory by default), with thresholds in an optional `qc:` block.
  Per-sample summaries are written to `<results>/qc/`. A plate passes on the
  mean call rate of its passing samples, and `plate_qc.csv` also marks
  high-quality plates.
- A switch per QC gate (`qc.exclude_failing_dqc`, `qc.exclude_failing_call_rate`,
  beside `qc.exclude_failing_plates`). Each sample gate drops a failing sample
  by default; set to false, the sample stays in the run and the `passed`
  column of that step's summary flags it.
- chrY and chrMT genotype calls (previously none were emitted). The `hg19` VCF
  gains an `MT` contig. chrMT records keep the array's rCRS positions in both
  VCFs: the `hg38` VCF carries them across as `chrM` without lifting them.
- `ps_metrics` runs with `--special-snps --do-pHW --use-ssp`, as in Best
  Practices.
- Test set expanded from 4 to all 20 GSE224950 lines.
- Kept reports under `<results>/qc/`: the caller's per-array report,
  SNPolisher's metrics and class lists, and the records the liftover rejects.
- The calling step's calls, confidences, signal summaries and cluster models
  under `qc/apt/`, and the optional key `qc.keep_summaries_and_models` (default
  true).
- `qc/run.json`: the run's inputs, tool versions, settings and fingerprints of
  its outputs.
- Three tables under `qc/`, each checked against a column dictionary: one row
  per array, per probe set and per delivered allele.
- The vendor's allele statements in the allele table, and the optional key
  `refs.apt.discrepancies`.
- The OTV recall's lists, metrics, classes, calls and confidences under
  `qc/otv_recall/`, its signal summaries and cluster models with
  `qc.keep_summaries_and_models`, and a table of each call it gives otherwise
  than the calling step (`qc/array_calls.genotyping.tsv.gz`). The probe set
  table marks each candidate and recovered probe set, with its class after the
  recall.
- `FORMAT/GQ` on every genotype of both VCFs, the Phred scale of the
  caller's confidence. `GT` and the records do not change. A reader that takes
  a sample column whole as the genotype now finds `0/1:31` where it found
  `0/1`.
- Each array's chrX calls outside the pseudoautosomal regions as APT made
  them (`qc/apt/x_nonpar_calls.raw.tsv`), and in the arrays table their count,
  heterozygous count and share, which checks a female call by APT. The arrays
  table counts the haploid chrX calls delivered, in place of the heterozygous
  share of the diploid ones.
- The Dish QC and Step 1 call-rate reports kept under `qc/dish/` and
  `qc/step1/`. Each array's Dish QC value and Step 1 call rate, with the
  outcome of each sample gate, as columns of the arrays table, which keeps a row
  for an array a gate removed. A plates table by the plate barcode of each CEL
  file (`qc/plates.genotyping.tsv`). The run record names the three QC
  summaries by their digests.
- An HTML QC report (`workflow/rules/report.smk`) in the folder of the optional
  key `outs.report`, default `report/` beside the VCFs: an overview with the QC
  funnel, a per-array QC table with the plate table, variant counts per
  chromosome, and a pairwise discordance matrix from `bcftools gtcheck`. The
  `bcftools` statistics and the discordance read the autosomes alone. The
  report is not part of the golden, since it records when it was rendered.

### Fixed

- Sample and array ids are read as text, so an id with a leading zero keeps it
  in every output. A sample sheet that could mislabel a genotype column (a CEL
  file listed twice, an id with whitespace, two ids that become one PLINK id)
  stops before any rule runs.
- The liftover no longer writes `genomes/hg19.fa.fai` beside the outputs.

## [1.0.0] — 2026-09-23

First public release; the version used for the published results. Calls with
APT 2.10.0 and the `AxiomCN_GT1` arg file, without a sample-QC front-end.

[2.0.0]: https://github.com/swarbricklab/genotyping/compare/v1.0.0...v2.0.0
[1.0.0]: https://github.com/swarbricklab/genotyping/releases/tag/v1.0.0
