# Outputs

This page describes the files the workflow keeps under `qc/` in its results folder, beside the two VCFs, the PSAM and the id map, the genotype quality the VCFs carry as `FORMAT/GQ`, and the HTML QC report.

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
| `qc/apt/no_reference_allele.vcf` | `apt-format-result` | The records of the probe sets that name no reference allele, with the header and `GQ`, which are in neither VCF (see [Multi-allelic sites](#multi-allelic-sites)). Its columns are named by CEL file |
| `qc/snpolisher/metrics.txt.gz` | `ps-metrics` | One row per probe set: call rate (`CR`), cluster separation (`FLD`, `HomFLD`, `HetSO`, `HomRO`), genotype counts and Hardy-Weinberg statistics. Less APT's time line (below) |
| `qc/snpolisher/Ps.performance.txt.gz` | `ps-classification` | The same metrics with each probe set's class (`ConversionType`), whether it is the best probe set of its SNP (`BestProbeset`) and whether it is recommended (`BestandRecommended`). Less APT's time line (below) |
| `qc/snpolisher/<class>.ps` | `ps-classification` | For each class, the probe sets of that class that are their SNP's best probe set: `PolyHighResolution`, `NoMinorHom`, `MonoHighResolution`, `Hemizygous`, `OffTargetVariant` (`OTV` in `ConversionType`), `CallRateBelowThreshold` and `Other` |
| `qc/snpolisher/Recommended.ps` | `ps-classification` | The probe sets of the recommended classes (`PolyHighResolution`, `NoMinorHom`, `MonoHighResolution` and `Hemizygous`), which `apt-format-result` writes to the VCF, one record each. The two files above in `qc/apt/` hold the ones the workflow then leaves out |
| `qc/otv_recall/OTV.keep.ps`, `OTV.remove.ps` | `otv-caller` | With `qc.otv_recall` (the default): the probe sets of `OffTargetVariant.ps` it calls again and writes calls for, and those it does not |
| `qc/otv_recall/metrics.txt.gz`, `Ps.performance.txt.gz` | `ps-metrics`, `ps-classification` | The metrics and classes of the recalled probe sets, as above. Less APT's time line |
| `qc/otv_recall/Recommended.ps` | `ps-classification` | The recalled probe sets it recommends: the recovered probe sets, which the VCFs carry with the flag `OTV_RECALLED` (see [Off-target variant recall](#off-target-variant-recall)) |
| `qc/apt/x_nonpar_calls.raw.tsv` | `format_vcf` | One row per array in the VCFs: its called chrX genotypes outside the pseudoautosomal regions, and the heterozygous ones among them, counted from the calls as APT made them (see [Sex chromosomes and mitochondrial calls](#sex-chromosomes-and-mitochondrial-calls)) |
| `qc/liftover/reject.vcf.gz` | `bcftools +liftover` | The records of the hg19 VCF that cannot be lifted to hg38, as the plugin's `--reject` option writes them: at their hg19 positions, with `chr` names. The plugin in the pinned image gives no reason |

The three APT reports and the two metric tables begin with APT's `#%` header lines.
The workflow leaves out the one that holds the time the tool ran, `#%affymetrix-algorithm-param-apt-time-str`, as it leaves the time stamps out of the VCFs: it is the only line in which two runs on the same CELs differ.

## Run record

`qc/run.json` identifies the CELs, kit library, references, calling cohort and tool versions used for genotyping. The kit library is the argument file of each APT step (Dish QC, the Step 1 call rate and the Step 2 fit) with the library files it selects, and the special-SNP list that `ps-metrics` reads. Each VCF has separate digests for its sample columns, ordered sites and full records. Each retained call matrix names its row and column axes. The calling step and the OTV recall have their own calls and confidences. The calling step supplies the genotypes in the VCF, but for the recovered probe sets, whose genotypes come from the recall. `parameters.otv_recall` records the switch.

The run ID is a digest of the module and units version, inputs, tools and parameters. Compare the recorded workflow commit and product digests as well when combining runs. The commit is read when the record is written, so it names the code that wrote the outputs, and a move of the module's pin that changes no rule and no script plans nothing over a finished run. For a source archive without Git metadata the commit is unavailable. The parameters listed are those the run reads from its config and argument file, among them the sample QC gates (`qc.*`) and the calling step's confidence cutoff (`brlmmp_MS`); the options the rules pass to the tools are fixed in the rules, and the commit names them. `inputs.calling_cohort` names the arrays submitted in the sample sheet, before the gates remove any.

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
    "brlmmp_MS": ["0.15"],
    "keep_summaries_and_models": true,
    "otv_recall": true,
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
- with `qc.otv_recall: true`, the default, the OTV recall, `otv-caller` from SNPolisher, calls the probe sets of `OffTargetVariant.ps` again from the calling step's results (`qc/otv_recall/`).

`apt-format-result` writes the VCFs' genotypes from the calling step's results, for the probe sets of `qc/snpolisher/Recommended.ps`, so the confidence of such a genotype is read from `qc/apt/AxiomGT1.confidences.txt.gz`.
A record flagged `OTV_RECALLED` takes its calls and confidences from `qc/otv_recall/` instead.
The VCFs carry each call's confidence on the Phred scale as `GQ` (see [Genotype quality](#genotype-quality)), and the matrices hold it as the caller wrote it.
`qc/array_calls.genotyping.tsv.gz` lists every call the recall gives otherwise (below).
The calling step runs after the QC gates (see [Sample QC](run.md#sample-qc-axiom-best-practices)), so these matrices, that table and APT's report `qc/apt/AxiomGT1.report.txt` hold only the arrays the gates pass on to it.

In the calls, confidences and signal summaries, each row is a probe set (one row per allele in the summaries), with its id in the first column, and each column is an array, headed by its CEL file name in the order of the header row.
The cluster models and the BIC have one row per probe set and no column per array.
The sample sheet links a CEL file name (the file name of `cel_files`) to the array's id (`sample_id`), which names its column in the VCFs.
Each text matrix begins with the tool's `#%` header lines and is gzipped.
The calling step's matrices are large: on 360 arrays its confidences are 2.4 GB of text, and gzip takes them to a tenth of that. The OTV recall's hold only the probe sets of `OTV.keep.ps`.

| File | Step | Rows | What a value is |
|---|---|---|---|
| `qc/apt/AxiomGT1.calls.txt.gz` | calling | every probe set of the library | The call, as a code: `0` AA, `1` AB, `2` BB, `-1` no call (the header's `#%call-code-` lines) |
| `qc/apt/AxiomGT1.confidences.txt.gz` | calling | as the calls | The confidence of the call, from 0 to 1: smaller is more confident. The calling step's argument file sets the cutoff (`brlmmp-MS` in the APT header), and the kit's Step 2 argument file sets 0.15. A no call also has a confidence value |
| `qc/apt/AxiomGT1.snp-posteriors.txt.gz` | calling | one per probe set; the X, Y and MT probe sets have a row `<probeset_id>:1` with the model for one copy, and the Y and MT ones only that row | The cluster model of each genotype (`BB`, `AB`, `AA`) and `CV`, each as the numbers of the `#%data-order` line |
| `qc/apt/AxiomGT1.summary.txt.gz` | calling | two per probe set, `<probeset_id>-A` and `<probeset_id>-B` | The signal of each allele, as text |
| `qc/otv_recall/OTV.calls.txt.gz` | OTV | the probe sets of `OTV.keep.ps`, in the calling step's order | The call, as a code: `0` AA, `1` AB, `2` BB, `-1` no call, `-2` the off-target variant cluster. The VCFs give these calls for the recovered probe sets, with `-2` as missing |
| `qc/otv_recall/OTV.confidences.txt.gz` | OTV | as its calls | The confidence of its call, smaller more confident, written without trailing zeros (`0` for `0.00000`) |
| `qc/otv_recall/OTV.snp-posteriors.txt.gz` | OTV | as its calls | The cluster models it fitted: `BB`, `AB`, `AA`, `CV` and `OTV` |
| `qc/otv_recall/OTV.summary.txt.gz` | OTV | two per probe set, `<probeset_id>-A` and `<probeset_id>-B` | The signal of each allele, as text |
| `qc/otv_recall/OTV.BIC.txt.gz` | OTV | one per probe set, with no array columns | `Best_prior` and `BIC`, otv-caller's choice of cluster model |

What records when a tool ran is left out of each copy, so a rerun on the same CELs writes the same bytes: APT's time line in each text matrix and the `#%guid=` line of `AxiomGT1.snp-posteriors.txt` (a new id on every run).
The calling step's binary call file for Axiom Analysis Suite (`All_genotypes_by_snps.CHP.bin`, 6.4 GB on 360 arrays), from which `apt-format-result` reads the calls, is not kept: `AxiomGT1.calls.txt.gz` holds the same calls.

The calls and confidences are always kept. The signal summaries and cluster models of the calling step and the OTV recall, the larger part, can be left out with `qc.keep_summaries_and_models: false` (see the [config template](../config/template.yaml)).

### Calls the OTV recall gives otherwise

`qc/array_calls.genotyping.tsv.gz` has one row for each call that the calling step's and the OTV recall's call matrices give differently, a no call at either step included.
A call the recall gives alike, and a probe set it does not call, has no row.
For a recovered probe set it lists the calls the recall changed in the VCFs; for the others, the calls it would have changed.
Where the two steps agree on every call, the table has its header and no row.
It is keyed by `array_id` (the sheet's id) and `probeset_id`, in that order, with the rows in byte order of the key, and `workflow/schemas/qc_columns.tsv` defines its columns:

| Column | Holds |
|---|---|
| `array_id` | The array's id in the sample sheet |
| `probeset_id` | The probe set |
| `apt_call_raw` | The calling step's call, in its codes: the call in the VCFs unless the probe set was recovered |
| `otv_call_raw` | The OTV recall's call, in its codes: the call in the VCFs for a recovered probe set |

For example, a row `ARRAY-1	AX-100	1	-2` says that the calling step gave array `ARRAY-1` the heterozygous call at `AX-100` and the recall put the array in the off-target variant cluster there; if `AX-100` was recovered, the VCFs give `ARRAY-1` a missing genotype.
The recall also gives most of the calls it leaves alike another confidence, since it fits its clusters again. The table does not list those: they are in `qc/apt/AxiomGT1.confidences.txt.gz` and `qc/otv_recall/OTV.confidences.txt.gz`.

## Off-target variant recall

A probe set falls in the `OffTargetVariant` class when some arrays carry another variant under its probe, so that their signal forms a fifth cluster beside AA, AB and BB, or no signal at all.
The vendor's guide runs `otv-caller` on that class's list, `OffTargetVariant.ps`, to call those probe sets again with the extra cluster, and then runs `ps-metrics` and `ps-classification` again on the new calls ([Axiom Genotyping Solution Data Analysis User Guide](https://assets.thermofisher.com/TFS-Assets/LSG/manuals/axiom_genotyping_solution_analysis_guide.pdf), MAN0018363 rev. F, pages 29 and 41).
With `qc.otv_recall: true`, the default, the workflow does this, and the probe sets the second classification recommends are recovered.
The second `ps-metrics` takes the same options as the first: the recall's signal summaries, APT's report and the special-SNP list.

The VCFs hold the recommended probe sets of the first classification, with the calls of the calling step, as without the recall, and the recovered probe sets with the recalled calls, written by `apt-format-result` from `otv-caller`'s call matrix.
Each recovered record carries the INFO flag `OTV_RECALLED`, in the hg19 and the hg38 VCF.
An array in the off-target cluster (code `-2`) has a missing genotype there, as does a no call: the array carries another variant at the probe, so its genotype at the annotated SNP is not measured.
With `qc.otv_recall: false`, or when no probe set is recovered, the VCFs hold the records and genotypes of an export of the recommended probe sets alone.
When the first classification puts no probe set in the `OffTargetVariant` class, the run stops at `otv_caller` and says to set `qc.otv_recall: false`.

Recovered probe sets are less accurate than the other probe sets, and a panel builder should treat the flag as a filter.
On a cohort of 360 arrays, 1,283 of 1,915 candidates were recovered, and their recalled calls disagreed with whole-genome sequencing of the same donors at about one in five sequenced variants, against about 3 in 1,000 for the other probe sets.
Drop them with `bcftools view -e 'INFO/OTV_RECALLED=1'`.
The VCF header defines the flag only when a probe set is recovered; on a VCF without it, as with `qc.otv_recall: false`, bcftools stops with an error and there is nothing to drop.

In `qc/probesets.genotyping.tsv.gz`, `otv_candidate` marks the probe sets of `OffTargetVariant.ps`, `otv_recovered` those the recall recovered, `classification` gives a probe set's class in the first classification and `classification_after_recall` its class in the second.

## Genotype quality

Each genotype in the hg19 and hg38 VCFs carries `FORMAT/GQ`, the Phred scale of the caller's confidence for that probe set and array.
The confidence is about 1 minus the posterior probability of the genotype cluster the call is assigned to, so a smaller confidence is a surer call ([Axiom Genotyping Solution Data Analysis User Guide](https://documents.thermofisher.com/TFS-Assets/LSG/manuals/MAN0018363-AxiomDataAnalysis-UG-RUO.pdf#page=16), MAN0018363 revision F, page 16).
`GQ` is -10 log10 of the confidence, rounded to the nearest integer and capped at 50, because the caller writes the confidence to five decimals.
A confidence of 0.0001 gives 40, 0.001 gives 30, 0.01 gives 20, and 0.15, the cutoff the kit's Step 2 argument file sets for the calling step, gives 8.

A recovered probe set takes its confidence from the recall's matrix, since its genotypes are the recalled calls. The recall can call a genotype with a confidence above 0.15, so its `GQ` can be under 8.
A missing genotype has a missing `GQ`: a no call, an array in the off-target cluster, and a genotype the ploidy rule sets missing.
The lift to GRCh38 keeps each `GQ` with its genotype, and `GT` is the same as without the tag.
The rule `add_call_quality` joins the confidence to the export by probe set id and CEL file, from the matrices kept under `qc/` (see [Call evidence](#call-evidence)). A record or an array that its matrix does not hold stops the run with a message that names it.

On a cohort of 360 arrays, 274 of which were compared with whole-genome sequencing of the same donors, a floor on `GQ` kept and cost the following, at sites where sequencing calls a variant in the donor. Each rate is pooled, with the equal-weight mean over ancestry groups in brackets.

| `GQ` floor | Blood arrays: calls kept (%) | Blood arrays: calls that disagree with sequencing (%) | Tumour arrays: calls kept (%) | Tumour arrays: calls that disagree with sequencing (%) |
|---|---|---|---|---|
| none | 100 | 0.32 (0.36) | 100 | 1.23 (1.12) |
| 20 | 99.2 | 0.26 (0.28) | 97.8 | 0.83 (0.82) |
| 30 | 97.2 | 0.23 (0.24) | 93.8 | 0.58 (0.62) |
| 40 | 87.2 | 0.21 (0.22) | 81.3 | 0.40 (0.45) |

The calls under a `GQ` of 20 disagreed at 8.0 per cent in blood arrays and 18.5 per cent in tumour arrays.
To set them missing, run `bcftools +setGT <vcf> -- -t q -n . -i 'FMT/GQ<20'`.

`GQ` ranks the calls of a probe set whose clusters are apart. It does not find a probe set that puts every array in one cluster, because such a call is made with full confidence: at a `GQ` of 50, 92 per cent of the blood arrays' disagreements came from `MonoHighResolution` probe sets, which made 1.2 per cent of those calls. The class of each probe set is in `qc/snpolisher/Ps.performance.txt.gz`.

## Multi-allelic sites

At 615 disease positions, in genes such as *BRCA1*, *BRCA2* and *TP53*, the array tests every pair of the four bases, each with its own probe set, so that the signals together can count each base ([UK Biobank array analysis note](https://biobank.ctsu.ox.ac.uk/crystal/ukb/docs/ukbiobankarray_analysis_note.pdf)).
Other positions have probe sets for two alternate alleles.
The genotype caller reads each probe set on its own, as a SNP with two alleles.

**Probe sets that name no reference allele are left out of both VCFs.**
Where the reference is G, the A/T probe set has nothing to match in a G/G array, and the caller writes A/A.
The vendor's note asks users to exclude such calls from routine analysis, and UK Biobank set them to missing in its release ([genotyping QC](https://biobank.ctsu.ox.ac.uk/crystal/ukb/docs/genotyping_qc.pdf)).
Their records are kept in `qc/apt/no_reference_allele.vcf` and their signals in `qc/apt/AxiomGT1.summary.txt.gz`, and `no_reference_allele` marks them in `qc/probesets.genotyping.tsv.gz`.
A few of them are common SNPs whose two alleles the vendor lists for the opposite strand.

**The other records at these positions carry the INFO flag `MULTIALLELIC`.**
Each names the reference and one alternate allele, so an array that carries another alternate allele is not called correctly there.
The flag is set from the vendor's annotation wherever it tests more than one alternate allele, whether or not the other probe sets are in the VCFs.
To leave the sites out, use `bcftools view -e 'INFO/MULTIALLELIC=1'`.

## Sex chromosomes and mitochondrial calls

The VCFs write chrX, chrY and mitochondrial calls at the number of copies an array carries, by the sex APT calls from its intensities (`computed_gender` in `qc/apt/AxiomGT1.report.txt`):

| Records | Array APT calls male | Array APT calls female | Array of unknown sex |
|---|---|---|---|
| chrX outside the pseudoautosomal regions | One allele | Two alleles | Missing |
| chrY outside the pseudoautosomal regions | One allele | Missing | Missing |
| chrX and chrY in the two GRCh37 pseudoautosomal regions | Two alleles, as APT calls them | Two alleles on chrX, missing on chrY | Two alleles on chrX, missing on chrY |
| Mitochondrial | One allele | One allele | One allele |

A homozygous call becomes one allele. A heterozygous call where one allele is expected is missing, as is any call that was missing.
A genotype set to missing has a missing `GQ`, and a genotype made one allele keeps its `GQ`.
The `hg19` VCF names these records `X`, `Y` and `MT`, and the `hg38` VCF `chrX`, `chrY` and `chrM`.
The `hg38` VCF's `##reference` line names GRCh38.
The calls as APT made them stay in `qc/apt/AxiomGT1.calls.txt.gz`.

To check a female call by APT, `format_vcf` counts each array's called chrX genotypes outside the pseudoautosomal regions, and the heterozygous ones among them, before any call is changed and whatever sex APT called.
It writes them to `qc/apt/x_nonpar_calls.raw.tsv`, and `qc/arrays.genotyping.tsv` carries the two counts and their ratio, `share_x_nonpar_het_raw`.
The ratio checks a female call: a male array that APT calls female reads near zero, and a female array well above it.
It cannot check a male call: APT calls these probe sets as one copy for an array it calls male, so the ratio is zero whatever the array's true sex, and `apt_xy_ratio`, the intensity ratio behind APT's call, is the value to read.
`n_x_diploid_called` and `n_x_haploid_called` count the chrX calls the `hg38` VCF delivers.
In `qc/probeset_alleles.genotyping.tsv.gz`, `lift_status` is `rcrs_identity` for a mitochondrial record, which the `hg38` VCF carries across at its own position (see [Known limitations](limitations.md)).

## Array and probe QC tables

`workflow/schemas/qc_columns.tsv` defines every column of the tables below. `qc/run.json` is written only when each table matches it: its columns, their types and their allowed values.

Each submitted CEL has one row in `qc/arrays.genotyping.tsv`, including an array that a QC gate removed before the calling step; such an array has no APT report values and no genotype counts. Join its `array_id` to a VCF sample and its `plink_iid` to the PSAM. The table records APT's final-call report separately from the genotype counts computed over the exported hg38 records.

The table also holds each array's Dish QC value and Step 1 call rate, read from the two kept QC reports, with the outcome of each sample gate: `dish_qc_pass` is true when `dish_qc` is at least `qc.dqc_threshold`, and `step1_pass` when `step1_call_rate` is at least `qc.call_rate_threshold`. An array the Dish QC gate removed has no Step 1 call rate. The plate barcode and well come from the final-call report, or from the Step 1 or Dish QC report for an array that did not reach the calling step.

`qc/plates.genotyping.tsv` has one row per plate barcode in those reports: the arrays submitted on the plate, those with both values, those passing both gates and their share of the submitted arrays, and the mean Step 1 call rate of the passing arrays. It groups by the barcode each CEL file carries, where `qc/plate_qc.csv` groups by the sample sheet's optional `plate` column and decides whether a plate passes. An array with no plate barcode has no plate row.

Each named unit of the selected array CDF has one row in `qc/probesets.genotyping.tsv.gz`, including units absent from the native calls. The collector log counts the CDF's separately indexed, unnamed QC units. The table records the classification, recommendation, OTV recall, whether the probe set names the reference allele, export to hg19 and outcome of liftover for each probe. The delivered genotypes come from the calling batch, but for the recovered probe sets (`otv_recovered`), whose genotypes come from the recall.

Join a probe's outcome first on `probeset_id`. Each lifted ALT has its own row in `qc/probeset_alleles.genotyping.tsv.gz`, keyed by `probeset_id` and the one-based `alt_index`. The hg19 allele list and `hg19_allele_index` trace that ALT back to the source allele, including an original reference allele at index zero. A rejected probe has no allele row. The four tables are recorded in `qc/run.json`, and so are the QC front end's `qc/dqc_summary.csv`, `qc/call_rate_summary.csv` and `qc/plate_qc.csv`, each by its digest.

The allele table also gives the vendor's A/B, REF/ALT and strand statements from the same annotation that the exporter opened. For forward-strand biallelic SNVs at matching autosomal positions, `vendor_hg19_pair_status` compares the ordered vendor REF/ALT with the hg19 export. It records absent statements and unsupported contexts separately. An allele discrepancy needs further evidence before any genotype correction.

## QC report

The workflow renders a static HTML report into the folder `outs.report` (default `report/` beside the VCFs), with its stylesheet and table script under `assets/`, so the folder opens offline. It has five pages: Overview (`index.html`), Sample QC, Variants, Relatedness, and Methods and glossary. The report states the time it was rendered, so two runs never write the same files.

The report reads the three QC summaries, the PSAM, the sample sheet and both VCFs, and two tables that `bcftools` writes into `report_data/` beside the report folder:

| File | Written by | What it holds |
|---|---|---|
| `report_data/bcftools_stats.txt` | `bcftools stats -s -` | Record counts, Ts/Tv and per-array genotype counts of the hg38 VCF's autosomes |
| `report_data/gtcheck.txt` | `bcftools gtcheck` | For each pair of arrays, the discordance score over the autosomal sites where both have a genotype, and the number of those sites |

Both commands read the autosomes alone. A male array's chrX and chrY genotypes outside the pseudoautosomal regions are haploid, as is every array's chrM genotype, and a female array's chrY genotypes are missing. Over every record, these would raise a female array's missing count by the chrY records and its discordance score against another female array by the chrX sites, which `gtcheck` compares only where both arrays are diploid. The per-chromosome table on the Variants page counts every record of each VCF.

The Overview's funnel counts the arrays of the sample sheet, those that pass Dish QC, those that pass both Dish QC and the call rate, and those in the hg38 VCF. With `qc.exclude_failing_dqc` or `qc.exclude_failing_call_rate` false, an array under that threshold is genotyped, so the last count can exceed the one before it, and the Sample QC page marks the array FAIL. A dash on that page marks a gate the array did not reach, or a count for an array that is not in the VCF.
