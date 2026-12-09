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
| `qc/dish/apt2-genotype.report.txt` | `apt-geno-qc-axiom` | One row per submitted array: its Dish QC value (`axiom_dishqc_DQC`), the plate barcode and well. Less APT's time line (below) |
| `qc/step1/AxiomGT1.report.txt` | `apt-genotype-axiom`, Step 1 | One row per array that passes Dish QC, or per submitted array with `qc.exclude_failing_dqc: false`: the call rate of the Step 1 pass, which the call-rate gate tests, and the plate barcode and well. Less APT's time line (below) |
| `qc/apt/unknown_position.vcf` | `apt-format-result` | The header of the VCF it writes, less its `##fileDate=` line, and its records for probe sets that have no position in the annotation (`CHROM` 2147483648, `POS` 0 and the flag `UNKNOWNPOSITION`, which APT 2.10.0 spells `UKNOWNPOSITION`). The workflow drops these records from both VCFs. The file is not a valid VCF |
| `qc/snpolisher/metrics.txt.gz` | `ps-metrics` | One row per probe set: call rate (`CR`), cluster separation (`FLD`, `HomFLD`, `HetSO`, `HomRO`), genotype counts and Hardy-Weinberg statistics. Less APT's time line (below) |
| `qc/snpolisher/Ps.performance.txt.gz` | `ps-classification` | The same metrics with each probe set's class (`ConversionType`), whether it is the best probe set of its SNP (`BestProbeset`) and whether it is recommended (`BestandRecommended`). Less APT's time line (below) |
| `qc/snpolisher/<class>.ps` | `ps-classification` | For each class, the probe sets of that class that are their SNP's best probe set: `PolyHighResolution`, `NoMinorHom`, `MonoHighResolution`, `Hemizygous`, `OffTargetVariant` (`OTV` in `ConversionType`), `CallRateBelowThreshold` and `Other` |
| `qc/snpolisher/Recommended.ps` | `ps-classification` | The probe sets of the recommended classes (`PolyHighResolution`, `NoMinorHom`, `MonoHighResolution` and `Hemizygous`), which `otv-caller` reads |
| `qc/snpolisher/OTV.keep.ps` | `otv-caller` | The probe sets `apt-format-result` writes to the VCF, one record each |
| `qc/snpolisher/OTV.remove.ps` | `otv-caller` | The recommended probe sets it removes |
| `qc/liftover/reject.vcf.gz` | `bcftools +liftover` | The records of the hg19 VCF that cannot be lifted to hg38, as the plugin's `--reject` option writes them: at their hg19 positions, with `chr` names. The plugin in the pinned image gives no reason |

The three APT reports and the two metric tables begin with APT's `#%` header lines.
The workflow leaves out the one that holds the time the tool ran, `#%affymetrix-algorithm-param-apt-time-str`, as it leaves the time stamps out of the VCFs: it is the only line in which two runs on the same CELs differ.

## Run record

`qc/run.json` identifies the CELs, kit library, references, calling cohort and tool versions used for genotyping. The kit library is the argument file of each APT step (Dish QC, the Step 1 call rate and the Step 2 fit) with the library files it selects, and the special-SNP list that `ps-metrics` reads. Each VCF has separate digests for its sample columns, ordered sites and full records. Each retained call matrix names its row and column axes. The two steps have their own calls and confidences. The calling step supplies the genotypes in the VCF.

The run ID is a digest of the module and units version, inputs, tools and parameters. Compare the recorded workflow commit and product digests as well when combining runs. The commit is read when the record is written, so it names the code that wrote the outputs, and a move of the module's pin that changes no rule and no script plans nothing over a finished run. For a source archive without Git metadata the commit is unavailable. The parameters listed are those the run reads from its config and argument file, among them the sample QC gates (`qc.*`); the options the rules pass to the tools are fixed in the rules, and the commit names them. `inputs.calling_cohort` names the arrays submitted in the sample sheet, before the gates remove any.

The record of a run on the 20-array test set looks as follows, abridged: `"…"` marks what is left out, and digests are cut to 12 characters.

```json
{
  "git_commit": "<commit of the module that ran>",
  "inputs": {
    "apt_arguments": {"file": "Axiom_UKB_WCSG_SNPSpecificPriors_Step2.r5.apt-genotype-axiom.AxiomGT1.apt2.xml", "file_sha256": "22b582af3f3a…"},
    "calling_cohort": {"n_arrays": 20, "ordered_arrays_cels_sha256": "0df45506f5c3…"},
    "hg19_fasta_gz": {"file": "hg19.fa.gz", "file_sha256": "eadcc2369c03…"},
    "…": "…"
  },
  "module": "genotyping",
  "parameters": {
    "keep_summaries_and_models": true,
    "qc": {"call_rate_threshold": 97.0, "dqc_threshold": 0.82, "exclude_failing_call_rate": true, "exclude_failing_dqc": true, "exclude_failing_plates": false, "plate_call_rate_threshold": 98.5, "plate_pass_rate_threshold": 95.0}
  },
  "run_id": "<16 hexadecimal digits>",
  "tables": {
    "apt/AxiomGT1.calls.txt.gz": {"column_axis_sha256": "cf1076a804ee…", "n_columns": 20, "n_rows": 836727, "row_axis_sha256": "3a19a9d0bc0d…", "text_sha256": "181edecb28bc…"},
    "hg38": {"n_records": "…", "n_samples": 20, "panel_records_sha256": "…", "panel_samples_sha256": "…", "site_axis_sha256": "…"},
    "psam": {"file_sha256": "193ad3025a33…"},
    "…": "…"
  },
  "tools": {
    "apt-genotype-axiom": {"file_sha256": "b45075e49298…", "version": "v2.12.0-rc2"},
    "bcftools": {"container": "docker://quay.io/biocontainers/bcftools:1.21--h8b25389_0", "version": "1.21+htslib-1.21"},
    "…": "…"
  },
  "units_version": 1
}
```

## Call evidence

The workflow also keeps the matrices behind each call: the calls, their confidences, the signal summaries and the cluster models.
Two steps write them, and each step's files go in their own folder under `qc/`, under the tool's own names:

- the calling step, `apt-genotype-axiom`, calls every probe set on every array that reaches it (`qc/apt/`);
- the OTV step, `otv-caller` from SNPolisher, calls the probe sets of `Recommended.ps` again from the calling step's results and keeps those it does not remove (`qc/otv_caller/`).

`apt-format-result` writes the VCFs' genotypes from the calling step's results: `otv-caller` does not write its calls back to them (its `--update-blob` is off), and the workflow passes on only its keep list.
So the confidence of a genotype in the VCFs is the calling step's, and the OTV step's matrices are a second view of the same probe sets.
`qc/array_calls.genotyping.tsv.gz` lists every call the OTV step gives otherwise (below).
The calling step runs after the QC gates (see [Sample QC](run.md#sample-qc-axiom-best-practices)), so these matrices, that table and APT's report `qc/apt/AxiomGT1.report.txt` hold only the arrays the gates pass on to it.

In the calls, confidences and signal summaries, each row is a probe set (one row per allele in the summaries), with its id in the first column, and each column is an array, headed by its CEL file name in the order of the header row.
The cluster models and the BIC have one row per probe set and no column per array.
The sample sheet links a CEL file name (the file name of `cel_files`) to the array's id (`sample_id`), which names its column in the VCFs.
Each text matrix begins with the tool's `#%` header lines and is gzipped.
The matrices are large: on 360 arrays the calling step's confidences are 2.4 GB of text and the OTV step's signal summaries 6.0 GB, and gzip takes the first to a tenth of that and the second to a half.

| File | Step | Rows | What a value is |
|---|---|---|---|
| `qc/apt/AxiomGT1.calls.txt.gz` | calling | every probe set of the library | The call, as a code: `0` AA, `1` AB, `2` BB, `-1` no call (the header's `#%call-code-` lines) |
| `qc/apt/AxiomGT1.confidences.txt.gz` | calling | as the calls | The confidence of the call, from 0 to 1: smaller is more confident. The calling step's argument file sets the cutoff (`brlmmp-MS` in the APT header), and the kit's Step 2 argument file sets 0.15. A no call also has a confidence value |
| `qc/apt/AxiomGT1.snp-posteriors.txt.gz` | calling | one per probe set; the X, Y and MT probe sets have a row `<probeset_id>:1` with the model for one copy, and the Y and MT ones only that row | The cluster model of each genotype (`BB`, `AB`, `AA`) and `CV`, each as the numbers of the `#%data-order` line |
| `qc/apt/AxiomGT1.summary.txt.gz` | calling | two per probe set, `<probeset_id>-A` and `<probeset_id>-B` | The signal of each allele, as text |
| `qc/otv_caller/OTV.calls.txt.gz` | OTV | the probe sets of `OTV.keep.ps`, in the calling step's order | The call, as a code: `0` AA, `1` AB, `2` BB, `-1` no call, `-2` the off-target variant cluster |
| `qc/otv_caller/OTV.confidences.txt.gz` | OTV | as its calls | The confidence of its call, smaller more confident, written without trailing zeros (`0` for `0.00000`) |
| `qc/otv_caller/OTV.snp-posteriors.txt.gz` | OTV | as its calls | The cluster models it fitted: `BB`, `AB`, `AA`, `CV` and `OTV` |
| `qc/otv_caller/OTV.summary.txt.gz` | OTV | two per probe set, `<probeset_id>-A` and `<probeset_id>-B` | The signal of each allele, as text |
| `qc/otv_caller/OTV.BIC.txt.gz` | OTV | one per probe set, with no array columns | `Best_prior` and `BIC`, otv-caller's choice of cluster model |

What records when a tool ran is left out of each copy, so a rerun on the same CELs writes the same bytes: APT's time line in each text matrix and the `#%guid=` line of `AxiomGT1.snp-posteriors.txt` (a new id on every run).
The calling step's binary call file for Axiom Analysis Suite (`All_genotypes_by_snps.CHP.bin`, 6.4 GB on 360 arrays), from which `apt-format-result` reads the calls, is not kept: `AxiomGT1.calls.txt.gz` holds the same calls.

The calls and confidences are always kept. The signal summaries and cluster models of both steps, the larger part, can be left out with `qc.keep_summaries_and_models: false` (see the [config template](../config/template.yaml)).

### Calls the OTV step gives otherwise

`qc/array_calls.genotyping.tsv.gz` has one row for each call that the two steps' call matrices give differently, a no call at either step included.
A call the OTV step gives alike, and a probe set it does not keep, has no row.
It says which genotypes of the VCFs the OTV step would have called otherwise, and so where a confidence read from the OTV step's matrix describes another call than the VCFs'.
Where the two steps agree on every call, the table has its header and no row.
It is keyed by `array_id` (the sheet's id) and `probeset_id`, in that order, with the rows in byte order of the key, and `workflow/schemas/qc_columns.tsv` defines its columns:

| Column | Holds |
|---|---|
| `array_id` | The array's id in the sample sheet |
| `probeset_id` | The probe set |
| `apt_call_raw` | The calling step's call, in its codes: the call in the VCFs |
| `otv_call_raw` | The OTV step's call, in its codes |

For example, a row `ARRAY-1	AX-100	1	-2` says that the VCFs give array `ARRAY-1` the heterozygous call of the calling step at `AX-100`, and that the OTV step put the array in the off-target variant cluster there.
The OTV step also gives most of the calls it leaves alike another confidence, since it fits its clusters again. The table does not list those: the confidence of a genotype in the VCFs is read from `qc/apt/AxiomGT1.confidences.txt.gz`, and the OTV step's own from `qc/otv_caller/OTV.confidences.txt.gz`.

## Array and probe QC tables

`workflow/schemas/qc_columns.tsv` defines every column of the tables below. `qc/run.json` is written only when each table matches it: its columns, their types and their allowed values.

Each submitted CEL has one row in `qc/arrays.genotyping.tsv`, including an array that a QC gate removed before the calling step; such an array has no APT report values and no genotype counts. Join its `array_id` to a VCF sample and its `plink_iid` to the PSAM. The table records APT's final-call report separately from the genotype counts computed over the exported hg38 records. The chrX heterozygosity denominator counts fully called diploid genotypes.

The table also holds each array's Dish QC value and Step 1 call rate, read from the two kept QC reports, with the outcome of each sample gate: `dish_qc_pass` is true when `dish_qc` is at least `qc.dqc_threshold`, and `step1_pass` when `step1_call_rate` is at least `qc.call_rate_threshold`. An array the Dish QC gate removed has no Step 1 call rate. The plate barcode and well come from the final-call report, or from the Step 1 or Dish QC report for an array that did not reach the calling step.

`qc/plates.genotyping.tsv` has one row per plate barcode in those reports: the arrays submitted on the plate, those with both values, those passing both gates and their share of the submitted arrays, and the mean Step 1 call rate of the passing arrays. It groups by the barcode each CEL file carries, where `qc/plate_qc.csv` groups by the sample sheet's optional `plate` column and decides whether a plate passes. An array with no plate barcode has no plate row.

Each named unit of the selected array CDF has one row in `qc/probesets.genotyping.tsv.gz`, including units absent from the native calls. The collector log counts the CDF's separately indexed, unnamed QC units. The table records the classification, recommendation, OTV decisions, export to hg19 and outcome of liftover for each probe. The delivered genotypes come from the calling batch. OTV supplies the keep list for export.

Join a probe's outcome first on `probeset_id`. Each lifted ALT has its own row in `qc/probeset_alleles.genotyping.tsv.gz`, keyed by `probeset_id` and the one-based `alt_index`. The hg19 allele list and `hg19_allele_index` trace that ALT back to the source allele, including an original reference allele at index zero. A rejected probe has no allele row. The four tables are recorded in `qc/run.json`, and so are the QC front end's `qc/dqc_summary.csv`, `qc/call_rate_summary.csv` and `qc/plate_qc.csv`, each by its digest.

The allele table also gives the vendor's A/B, REF/ALT and strand statements from the same annotation that the exporter opened. For forward-strand biallelic SNVs at matching autosomal positions, `vendor_hg19_pair_status` compares the ordered vendor REF/ALT with the hg19 export. It records absent statements and unsupported contexts separately. An allele discrepancy needs further evidence before any genotype correction.
