# Configuration

Configuring the workflow involves editing two files:
- config file (see [this template](template.yaml) for an example)
- sample sheet (see [this example](donors.csv) used for testing)

### Config file

To use this workflow as a module in a super-project, first copy the template config file from the module to the super project:
```
cd top/of/superproject
mkdir -p config/genotyping
cp modules/genotyping/config/template.yaml config/genotyping/config.yaml
```
(*) This assumes that this workflow module has been installed to `modules/genotyping`.

Next, check the paths in the config file and edit if needed. 
In many cases, the template can be left unchanged.
Refer to the comments in the template for the meaning for each item.

One item usually does need changing: **`containers.apt`**.
This names the container image providing Analysis Power Tools (APT) and SNPolisher, which are proprietary and cannot be redistributed with this workflow.
Build your own image with the [`Dockerfile`](../containers/apt/Dockerfile) in `containers/apt/` and set `containers.apt` to either a reference to a registry you control or the path of a local Singularity image.
Because APT cannot be redistributed, do not push the image to a public registry (Docker Hub, GHCR, Quay) -- use a private or institutional registry, or a local image.

Once this is set, run [`prep.sh`](../prep.sh) to populate it before the first run — it reads this same key, so the two cannot drift apart:
```
./modules/genotyping/prep.sh --configfile config/genotyping/config.yaml
```
See [preparing the APT container](../docs/run.md#preparing-the-apt-container).

The `refs.apt` entries point at ThermoFisher's library and annotation files for the array, which are also not redistributable.
The same script fetches them, into the directory holding `refs.apt.arg_file`:
```
./modules/genotyping/prep.sh --configfile config/genotyping/config.yaml --what resources
```
Note that APT reads eighteen files from that directory even though only some are named here (the arg files reference the rest by bare filename) — see [fetching the Axiom array files](../docs/run.md#fetching-the-axiom-array-files).
Members of project `a56` get these from the DVC remote instead.

The same script also fetches the `.CEL` files for the test dataset, with `--what testdata`; `--what all` does all three stages.
Those are only needed to run [`config/test.yaml`](test.yaml), not your own dataset.

`containers.apt` has no default: if you leave it unset the workflow stops immediately with an error asking you to set it. There is no public APT image to fall back to, so build one (see [`containers/apt/README.md`](../containers/apt/README.md)) and point `containers.apt` at it.

Keys with a default, which a config file may leave out:

| Key | Default | Meaning |
|-----|---------|---------|
| `qc.keep_summaries_and_models` | `true` | Keep the signal summaries and cluster models of the calling step and of the OTV step under `qc/` (see [Call evidence](../docs/outputs.md#call-evidence)). With `false`, only their calls and confidences are kept |

### Sample sheet

The sample sheet links donors to the `.CEL` file for each donor sample.
There should be exactly one row per donor -- no duplicates.

The sample sheet is a CSV file with the following columns:
- donor
- cel_files
- array_type

These column names are fixed, but additional columns can be added if desired.
See [this example](donors.csv).

The meanings of each column are as follows:

| Column | Meaning |
|--------|---------|
| donor | The donor id to use in the VCF header |
| cel_files | The path to the .CEL file for each donor, relative to the top of the super project |
| array_type | The array type. Only 'UKB' is supported, and the workflow does not read this column |

Here 'UKB' refers to the [UK Biobank Array](https://www.thermofisher.com/order/catalog/product/902502). The [Axiom Precision Medicine Diversity Array](https://www.thermofisher.com/order/catalog/product/951962?SID=srch-srp-951962) (PMDA) is not supported; see [known limitations](../docs/limitations.md).

Every value is read as text, exactly as written, so a donor id keeps its spelling in the VCF files, the `.psam` and `id_map.tsv`: `0123` keeps its leading zero, and `+7`, `1.50` and `1e5` stay as they are.

The workflow checks the sheet when it starts, before any rule runs (a dry run included), and stops with a message naming the values at fault if:
- the file is not UTF-8 text (save it as CSV UTF-8 from a spreadsheet program);
- the `donor` or `cel_files` column is missing or appears twice, or a row has more fields than the header;
- a row has an empty `donor` or `cel_files` value;
- a donor id or a `.CEL` file name holds whitespace, such as a trailing space, since `bcftools reheader` would end the sample name in the VCF files at the first space or tab (a folder in a `.CEL` path may hold spaces);
- a donor id is a word that pandas reads as a missing value, such as `NA`, `nan`, `None`, `NULL` or `#N/A`, since later steps read the ids with pandas;
- two rows give the same donor id or the same `.CEL` path;
- two `.CEL` paths in different folders have the same file name, since APT reports each array by its file name and the two could not be told apart;
- two donor ids become one id in the `.psam` once hyphens are replaced with underscores, such as `A-B` and `A_B`.

Make sure that the path to the sample sheet is specified correctly in the config file.

### DVC pipeline

To include this workflow as a stage in a [DVC](https://dvc.org/) pipeline, copy the stage definition from [the template](../.dvc/template.yaml) into the `stages:` block of the `dvc.yaml` file at the top of the super-project:

```
  genotyping:
    cmd: ./modules/genotyping/run_mod.sh
    deps:
      - modules/genotyping/run_mod.sh
      - modules/genotyping/workflow
      - config/genotyping/config.yaml
      - config/genotyping/donors.csv
      - data/snp/microarray
      - resources/genomes/hg19/hg19.fa.gz
      - resources/genomes/GRCh38
      - resources/liftover/hg19ToHg38.over.chain.gz
      - resources/axiom/Axiom_UKB_WCSG.r5.apt-genotype-axiom.AxiomCN_GT1.apt2.xml
      - resources/axiom/Axiom_UKB_WCSG.r5.ps2snp_map.ps
      - resources/axiom/Axiom_UKB_WCSG.na35.annot.db
      - resources/axiom/Axiom_UKB_WCSG.r5.specialSNPs
      - resources/axiom/Axiom_UKB_WCSG.r5.apt-geno-qc.AxiomQC1.xml
      - resources/axiom/Axiom_UKB_WCSG_SNPSpecificPriors_Step1.r5.apt-genotype-axiom.AxiomGT1.apt2.xml
      - resources/axiom/Axiom_UKB_WCSG_SNPSpecificPriors_Step2.r5.apt-genotype-axiom.AxiomGT1.apt2.xml
    outs:
      - data/snp/genotyping
      - logs/snp/genotyping
```

The `deps` and `outs` must be kept in step with the `deps` and `outs` blocks of the config file.
Note that the entries above list only the seven files the config names, not the eighteen in that folder, so DVC will not notice a change to the other eleven.
Listing `resources/axiom` instead would cover all of them, at the cost of changing the stage hash and so forcing a re-run.
Note that `modules/genotyping/workflow` is listed as a dependency, so that DVC will re-run the stage if the workflow code changes.

See [running the workflow](../docs/run.md#running-as-part-of-a-dvc-super-pipeline) for how to then run and freeze the stage.
