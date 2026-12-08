# Genotyping

[![DOI](https://zenodo.org/badge/881657744.svg)](https://doi.org/10.5281/zenodo.23006334)
[![CI](https://github.com/swarbricklab/genotyping/actions/workflows/ci.yml/badge.svg)](https://github.com/swarbricklab/genotyping/actions/workflows/ci.yml)

This workflow creates a VCF file based on the SNP microarray data in a set of `.CEL` files.
This VCF file can be used for demultiplexing 10X scRNA-seq data where multiple samples have been "pooled" and captured together.

## Authors

This workflow was originally developed by [@nbartonicek](https://github.com/nbartonicek) as a collection of bash and SGE scripts.
These scripts were then refactored as part of the Swarbrick Lab [souporcell workflow](https://git.gimr.garvan.org.au/CTP/soup-or-cell) (VPN required) by [@dlroden](https://github.com/dlroden), as an extension of the [original souporcell workflow](https://github.com/wheaton5/souporcell) by [@wheaton5](https://github.com/wheaton5) et al.
Parts of the Swarbrick Lab souporcell workflow were then transferred to the Swarbrick Lab [demuxafy workflow](https://github.com/swarbricklab/demuxafy) by [@dlroden](https://github.com/dlroden) and [@BeataKiedik](https://github.com/BeataKiedik), as an extension of the [original demuxafy workflow](https://github.com/drneavin/Demultiplexing_Doublet_Detecting_Docs) by [@drneavin](https://github.com/drneavin).
Finally, the genotyping steps in the Swarbrick Lab demuxafy workflow were extracted and refactored as a standalone workflow (this repo) by [@johnyaku](https://github.com/johnyaku).

## Overview

SNP microarray data is stored in `.CEL` files, one per array, listed in a sample sheet (`donors.csv`) with one row and one id per array.
This workflow converts the genotyping information in these `.CEL` files into a VCF file containing high-confidence variant calls, with one sample per array, named by the array's id.
Actually, two versions of this VCF file are produced: one for the `hg19` assembly (build 37) and another for the `hg38` assembly (build 38). 

The genotype belongs to the array: two arrays of one person, such as a blood array and a tumour array, are two samples, and the workflow makes no claim about which arrays share a donor.
Linking arrays to donors is left to the workflow's consumers.

The workflow also creates a `.psam` file, ready for use with `plink`.
The array IDs in this `.psam` file are reformatted (if necessary) by replacing hyphens with underscores, so `id_map.tsv` is provided for switching back and forth between the original and reformatted IDs.

The reports the genotyping tools write about the arrays and the probe sets, and the calls, confidences, signal summaries and cluster models behind each genotype, are kept in a `qc/` folder beside the VCFs: see [Tool reports](#tool-reports) and [Call evidence](#call-evidence).

This workflow uses the [Analysis Power Tools](https://www.thermofisher.com/au/en/home/life-science/microarray-analysis/microarray-analysis-partners-programs/affymetrix-developers-network/affymetrix-power-tools.html) (APT) by ThermoFisher Scientific.
Annotation of the VCF file is based on the NetAffx annotation for the [Axiom UK Biobank array](https://www.thermofisher.com/order/catalog/product/902502) (also by ThermoFisher Scientific), which in turn is based on the `hg19` assembly of the human genome. 
This worklow formats the VCF file by adding header contigs for `hg19` and reformatting the chomosome names from 1, 2, 3, ... to chr1, chr2, chr3, ...
Finally, the formatted `hg19` VCF file is lifted over to the `hg38` assembly.

The workflow, defined by the [Snakefile](workflow/Snakefile) runs as shown by the following rule graph:

![Rulegraph](docs/rulegraph.svg)

See the individual rule definitions to understand the function of each rule.

Further reading: [Axiom Genotyping Solution Data Analysis User Guide](https://assets.thermofisher.com/TFS-Assets/LSG/manuals/axiom_genotyping_solution_analysis_guide.pdf)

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
| `qc/snpolisher/Recommended.ps` | `ps-classification` | The probe sets of the recommended classes (`PolyHighResolution`, `NoMinorHom`, `MonoHighResolution` and `Hemizygous`). On the default route `apt-format-result` writes these probe sets to the VCF, one record each; on the legacy route `otv-caller` reads them |
| `qc/snpolisher/OTV.keep.ps` | `otv-caller` | Legacy route only (`qc.legacy_otv_export: true`): the probe sets `apt-format-result` writes to the VCF, one record each |
| `qc/snpolisher/OTV.remove.ps` | `otv-caller` | Legacy route only: the recommended probe sets it removes |
| `qc/liftover/reject.vcf.gz` | `bcftools +liftover` | The records of the hg19 VCF that cannot be lifted to hg38, as the plugin's `--reject` option writes them: at their hg19 positions, with `chr` names. The plugin in the pinned image gives no reason |

The APT report and the two metric tables begin with APT's `#%` header lines.
The workflow leaves out the one that holds the time the tool ran, `#%affymetrix-algorithm-param-apt-time-str`, as it leaves the time stamps out of the VCFs: it is the only line in which two runs on the same CELs differ.

### Early QC and physical plates

The UKB QC1 and SNP-specific Step 1 XMLs run on every submitted CEL. Set `refs.apt.dqc_arg_file` and `refs.apt.step1_arg_file` to the kit files. Both keys are optional: a step whose key is not set does not run, its columns of `qc/arrays.genotyping.tsv` are empty, and `qc/plates.genotyping.tsv` is written only when both are set. Dish QC requires an image containing `apt-geno-qc-axiom`. Set `containers.dish_qc` when the calling image lacks it. The native reports are retained under `qc/dish/` and `qc/step1/`, the Step 1 report less APT's time line.

In `qc/arrays.genotyping.tsv`, `dish_qc_pass` uses DQC ≥ 0.82 and `step1_pass` uses Step 1 call rate ≥ 97 percent. The final fit includes all arrays, and `apt_call_rate` records its separate call rate. Biological donors may have multiple arrays. Physical plate and well come from the CEL metadata reported by APT. Missing measurements are blank. `qc/plates.genotyping.tsv` reports both measures' coverage, the dual-pass fraction over submitted arrays assigned to the plate and the mean Step 1 rate among dual passers. Arrays without a physical plate remain in the array table.

## Run record

`qc/run.json` identifies the CELs, kit library, references, calling cohort and tool versions used for genotyping. Each VCF has separate digests for its sample columns, ordered sites and full records. Each retained call matrix names its row and column axes. The two steps have their own calls and confidences. The calling step supplies the genotypes in the VCF.

The run ID is a digest of the module and units version, inputs, tools and parameters. Compare the recorded workflow commit and product digests as well when combining runs. The commit is read when the record is written, so it names the code that wrote the outputs, and a move of the module's pin that changes no rule and no script plans nothing over a finished run. For a source archive without Git metadata the commit is unavailable. The parameters listed are those the run reads from its config and argument file; the options the rules pass to the tools are fixed in the rules, and the commit names them.

## Call evidence

The default export takes the native classifier's `Recommended.ps` straight to `apt-format-result`, reading the original APT batch. `qc/apt/AxiomGT1.calls.txt.gz` and `AxiomGT1.confidences.txt.gz` retain every fitted probe, including no-calls. Join each VCF record to its probe ID and use the CEL-to-array map for its sample column. The selected XML sets the confidence cutoff.

For a historical comparison, `qc.legacy_otv_export: true` recalls the recommended probes, keeps the OTV text matrices and supplies their keep list to the exporter. The binary genotypes still come from the original APT fit. The OTV-only entries in the tables below, including `qc/array_calls.genotyping.tsv.gz`, belong to that mode.

In the calls, confidences and signal summaries, each row is a probe set (one row per allele in the summaries), with its id in the first column, and each column is an array, headed by its CEL file name in the order of the header row.
The cluster models and the BIC have one row per probe set and no column per array.
The sample sheet links a CEL file name (the file name of `cel_files`) to the array's id (`sample_id`), which names its column in the VCFs.
Each text matrix begins with the tool's `#%` header lines and is gzipped.
The matrices are large: on 360 arrays the calling step's confidences are 2.4 GB of text and the OTV step's signal summaries 6.0 GB, and gzip takes the first to a tenth of that and the second to a half.

| File | Step | Rows | What a value is |
|---|---|---|---|
| `qc/apt/AxiomGT1.calls.txt.gz` | calling | every probe set of the library | The call, as a code: `0` AA, `1` AB, `2` BB, `-1` no call (the header's `#%call-code-` lines) |
| `qc/apt/AxiomGT1.confidences.txt.gz` | calling | as the calls | The confidence of the call, from 0 to 1: smaller is more confident. The selected library sets the cutoff (`brlmmp-MS` in the APT header). The tested UKB configuration uses 0.15. A no call also has a confidence value |
| `qc/apt/AxiomGT1.snp-posteriors.txt.gz` | calling | one per probe set; the X, Y and MT probe sets have a row `<probeset_id>:1` with the model for one copy, and the Y and MT ones only that row | The cluster model of each genotype (`BB`, `AB`, `AA`) and `CV`, each as the numbers of the `#%data-order` line |
| `qc/apt/AxiomGT1.summary.txt.gz` | calling | one row per native summary, CEL columns | Measured signal from the SNP-specific Step 2 XML |
| `qc/apt/AxiomGT1.summary.a5` | calling | two per probe set, `<probeset_id>-A` and `<probeset_id>-B` | The signal of each allele. APT's HDF5 format, kept as it is. Written in place of the text summary when the argument file sets `summary-a5-output`, as the vendor's `AxiomCN_GT1` argument file does, so a config written for that file keeps running |
| `qc/otv_caller/OTV.calls.txt.gz` | OTV | the probe sets of `OTV.keep.ps`, in the calling step's order | The call, as a code: `0` AA, `1` AB, `2` BB, `-1` no call, `-2` the off-target variant cluster |
| `qc/otv_caller/OTV.confidences.txt.gz` | OTV | as its calls | The confidence of its call, smaller more confident, written without trailing zeros (`0` for `0.00000`) |
| `qc/otv_caller/OTV.snp-posteriors.txt.gz` | OTV | as its calls | The cluster models it fitted: `BB`, `AB`, `AA`, `CV` and `OTV` |
| `qc/otv_caller/OTV.summary.txt.gz` | OTV | two per probe set, `<probeset_id>-A` and `<probeset_id>-B` | The signal of each allele, as text |
| `qc/otv_caller/OTV.BIC.txt.gz` | OTV | one per probe set, with no array columns | `Best_prior` and `BIC`, otv-caller's choice of cluster model |

What records when a tool ran is left out of each copy, so a rerun on the same CELs writes the same bytes: APT's time line in each text matrix, the `#%guid=` line of `AxiomGT1.snp-posteriors.txt` (a new id on every run), and, in `AxiomGT1.summary.a5`, the HDF5 objects' modification times and the run's time text, which are set to time 0.
`AxiomGT1.summary.a5` is not gzipped: on 360 arrays gzip makes it 11 per cent smaller at any level, and an HDF5 reader opens it in place.
The calling step's binary call file for Axiom Analysis Suite (`All_genotypes_by_snps.CHP.bin`, 6.4 GB on 360 arrays), from which `apt-format-result` reads the calls, is not kept: `AxiomGT1.calls.txt.gz` holds the same calls.

The calls and confidences are always kept. The signal summaries and cluster models of both steps, the larger part, can be left out with `qc.keep_summaries_and_models: false` (see the [config template](config/template.yaml)).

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

## Installation and use

- [Installation](docs/installation.md) -- installing this workflow as a git submodule
- [Configuration](config/README.md) -- the config file and the sample sheet
- [Running the workflow](docs/run.md) -- environment, profiles and the run scripts
- [Prior art and citations](docs/prior-art.md) -- how to cite the tools this workflow drives, and how it relates to existing Axiom genotyping pipelines
- [Known limitations](docs/limitations.md) -- chrY/chrMT calls, supported array types, and other caveats

## Third-party software

The genotyping rules call the [Analysis Power Tools](https://www.thermofisher.com/au/en/home/life-science/microarray-analysis/microarray-analysis-partners-programs/affymetrix-developers-network/affymetrix-power-tools.html) (APT) and SNPolisher, which are **proprietary software** distributed by Life Technologies Corporation (ThermoFisher Scientific) under an End User License Agreement.
The EULA grants a non-transferable licence, with no right to sublicense, to use the software on computers you own or control, for research use only, and prohibits distributing or electronically transmitting it -- alone or combined with other products.
APT is not open source: the 2.x downloads ship no source code, and the GPL terms that search results often surface apply to the retired 1.x series.

APT is therefore **not covered by the licence for this repository, and cannot be redistributed with it**.
To run the `apt`, `ps_metrics`, `ps_classification`, `otv_caller` and `make_vcf` rules you must obtain APT from ThermoFisher yourself, under your own acceptance of their terms, and build a container image using the [`Dockerfile`](containers/apt/Dockerfile) in `containers/apt/`.
Point the workflow at the result with `containers.apt` in your config file, as either a reference to a registry you control or the path to a local Singularity image:

```yaml
containers:
  apt: "docker://your-private-registry/apt:2.12.0"
```

The [`prep.sh`](prep.sh) script does this for you — it builds the image, converts it for Singularity if needed, puts it where `containers.apt` points, and checks that APT runs inside it:

```
./modules/genotyping/prep.sh --configfile config/genotyping/config.yaml
```

Because APT cannot be redistributed, any registry you use must be one you control (a private or institutional registry) -- do not push the image to a public registry such as Docker Hub, GHCR, or Quay.
See [preparing the APT container](docs/run.md#preparing-the-apt-container) for the options, including clusters such as NCI Gadi that provide Singularity but not Docker, and [`containers/apt/README.md`](containers/apt/README.md) for the licensing background.

The array library and annotation files referenced under `refs.apt` in the config file (`Axiom_UKB_WCSG.*`) are vendor-supplied and likewise cannot be redistributed here.
ThermoFisher reserves all rights in them, and they are not covered by the APT EULA, which applies only to the software.
`prep.sh` downloads them for you and checks them against recorded checksums:

```
./modules/genotyping/prep.sh --configfile config/genotyping/config.yaml --what resources
```

Note that the config file names three of these files, but APT reads ten: the arg file is an XML document that references seven further library files by bare filename, which APT resolves against the directory the arg file lives in.
They therefore all have to be downloaded into that one directory.
See [fetching the Axiom array files](docs/run.md#fetching-the-axiom-array-files).

The remaining rules use openly licensed containers: [bcftools](https://github.com/samtools/bcftools) (MIT/Expat) and [samtools](https://github.com/samtools/samtools) (MIT/Expat) via [BioContainers](https://biocontainers.pro/), and the [bcftools +liftover](https://github.com/freeseek/score) plugin (MIT).

## Tools, references and citations

This section records the provenance a citing manuscript needs. Full citations, with DOIs/PMIDs, and how to cite tools that have no dedicated paper (APT, SNPolisher) are in [docs/prior-art.md](docs/prior-art.md#how-to-cite-the-dependencies).

### Platform

| Item | Value | Source |
|---|---|---|
| Array | Applied Biosystems™ UK Biobank Axiom™ Array (`Axiom_UKB_WCSG`) | CEL headers (`affymetrix-array-type`) |
| Array design citation | Bycroft C, et al. *Nature* 2018;562:203–209. doi:10.1038/s41586-018-0579-z | |
| Library package | `Axiom_UKB_WCSG` **r5** | `refs.apt` filenames |
| Annotation build | **na35** (GRCh37/hg19) | `Axiom_UKB_WCSG.na35.annot.db` |
| Genotyping facility | Ramaciotti Centre for Genomics, UNSW Sydney | service records |

### Tools

| Tool | Version | Container | Role |
|---|---|---|---|
| Analysis Power Tools (APT) | `apt-genotype-axiom` **2.10.0** (calling step; the manuscript version) | built from [`containers/apt/`](containers/apt/README.md) | genotype calling, metrics, classification, OTV, VCF export |
| SNPolisher | bundled in the APT image | as above | probeset classification |
| bcftools | 1.21 | `quay.io/biocontainers/bcftools:1.21--h8b25389_0` | VCF formatting |
| bcftools `+liftover` | bcftools 1.18 + [liftover plugin](https://github.com/freeseek/score) | `yangyxt/bcftools_liftover:1.18` | hg19 → hg38 liftover |
| samtools | 1.21 | `quay.io/biocontainers/samtools:1.21--h50ea8bc_0` | FASTA indexing |
| Snakemake | 7.32.4 | conda ([`env/snakemake_7.32.4.yaml`](env/snakemake_7.32.4.yaml)) | workflow engine |

See [containers/apt/README.md](containers/apt/README.md#versions) for how to build the container, including pinning the manuscript's APT 2.10.0.

### Reference data

| Reference | Build | How it is obtained |
|---|---|---|
| hg19 FASTA | UCSC hg19 | `dvc import-url` (UCSC goldenPath) |
| hg38 FASTA | GRCh38, Ensembl release-98 (main chromosomes) | 25 `dvc import-url` stages + the `prepare_hg38` rule |
| liftover chain | UCSC hg19ToHg38 | `dvc import-url` (UCSC gbdb) |
| Axiom library | `Axiom_UKB_WCSG` r5 | Thermo Fisher (`prep.sh --what resources`) |
| Axiom annotation | na35 | Thermo Fisher |

### Citing this workflow

A [`CITATION.cff`](CITATION.cff) at the repository root provides citation metadata, which GitHub surfaces via *Cite this repository*.

Known caveats of the workflow's output are documented in [docs/limitations.md](docs/limitations.md).

## Test data

The test dataset is four human induced pluripotent stem cell lines from [GEO series GSE224950](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE224950), run on the same Axiom UK Biobank array as our own data and deposited by the Powell lab at the Garvan Institute for [Neavin et al. 2023](https://pubmed.ncbi.nlm.nih.gov/37296104/).
Two are female and two male, so the sex calls in the `.psam` are exercised.

These `.CEL` files are not redistributed here.
They are fetched from GEO and checked against recorded checksums by [`prep.sh`](prep.sh):
```
./prep.sh --what testdata
```
See [fetching the test data](docs/run.md#fetching-the-test-data).

Earlier releases tested against SNP microarray measurements from our own donors, which are potentially identifiable and not publicly redistributable.
Those files are no longer referenced here; researchers wanting them should refer to the data availability statement of the associated publication.

The bundled test dataset (`config/test.yaml`) is reproducible outside the lab: `prep.sh --what all --configfile config/test.yaml` fetches the APT container, the public Axiom array files, and the public test CEL files ([GEO GSE224950](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE224950)), and the reference genomes are public [DVC](https://dvc.org/) `import-url` stages pulled with `dvc update`. Every input is publicly obtainable -- the repository has no private data imports.

The workflow itself does not depend on any private data -- it can be run on any set of Axiom `.CEL` files by pointing the config file at them.

## Releases

Projects using this workflow pin a specific revision of it as a git submodule, so that published results can always be traced back to the exact code that produced them.
Revisions used for published analyses are tagged with a `paper/` prefix -- see the [tags](../../tags).

Standalone releases are tagged with a semantic version (e.g. `v1.0.0`) and archived on Zenodo with a citable DOI -- see [Citing this workflow](#citing-this-workflow).

## License

This repository is released under the [MIT License](LICENSE), with the exception of the third-party software noted above.


### Array and probe QC tables

`workflow/schemas/qc_columns.tsv` defines every column of the tables below. `qc/run.json` is written only when each table matches it: its columns, their types and their allowed values.

Each submitted CEL has one row in `qc/arrays.genotyping.tsv`. Join its `array_id` to a VCF sample and its `plink_iid` to the PSAM. The table records APT's final-call report separately from the genotype counts computed over the exported hg38 records. The chrX heterozygosity denominator counts fully called diploid genotypes.

Each named unit of the selected array CDF has one row in `qc/probesets.genotyping.tsv.gz`, including units absent from the native calls. The collector log counts the CDF's separately indexed, unnamed QC units. The table records the classification, recommendation, OTV decisions, export to hg19 and outcome of liftover for each probe. The delivered genotypes come from the calling batch. OTV supplies the keep list for export.

Join a probe's outcome first on `probeset_id`. Each lifted ALT has its own row in `qc/probeset_alleles.genotyping.tsv.gz`, keyed by `probeset_id` and the one-based `alt_index`. The hg19 allele list and `hg19_allele_index` trace that ALT back to the source allele, including an original reference allele at index zero. A rejected probe has no allele row. The three tables are recorded in `qc/run.json`.

The allele table also gives the vendor's A/B, REF/ALT and strand statements from the same annotation that the exporter opened. For forward-strand biallelic SNVs at matching autosomal positions, `vendor_hg19_pair_status` compares the ordered vendor REF/ALT with the hg19 export. It records absent statements and unsupported contexts separately. An allele discrepancy needs further evidence before any genotype correction.
