"""Collect the submitted arrays, the QC and final-call reports and exported genotype counts."""

import csv
import gzip
import math
from collections import Counter, defaultdict
from pathlib import Path

REPORT = {
    "plate_id": "affymetrix-plate-barcode",
    "well": "affymetrix-plate-peg-wellposition",
    "computed_gender": "computed_gender",
    "apt_call_rate": "call_rate",
    "apt_het_rate": "het_rate",
    "apt_hom_rate": "hom_rate",
    "apt_xy_ratio": "cn-probe-chrXY-ratio_gender_ratio",
}
COUNTS = (
    "n_autosomal_called",
    "n_autosomal_missing",
    "n_autosomal_het",
    "n_x_diploid_called",
    "n_x_haploid_called",
)
# Counted by measured_ploidy.awk from the calls as APT made them, before the
# ploidy rule sets a male array's heterozygous X calls to missing, so the share
# can check APT's sex call.
X_RAW = ("n_x_nonpar_called_raw", "n_x_nonpar_het_raw")
AUTOSOMES = {str(n) for n in range(1, 23)}


def read_map(path):
    result = {}
    with open(path, newline="") as source:
        for key, value in csv.reader(source, delimiter="\t"):
            if not key or not value or key in result:
                raise ValueError("Empty or duplicate mapping key")
            result[key] = value
    return result


def genotype_counts(vcf):
    opener = gzip.open if str(vcf).endswith(".gz") else open
    samples = None
    with opener(vcf, "rt") as stream:
        for line in stream:
            if line.startswith("##"):
                continue
            fields = line.rstrip("\r\n").split("\t")
            if fields[0] == "#CHROM":
                samples = fields[9:]
                if len(set(samples)) != len(samples):
                    raise ValueError("Duplicate VCF sample")
                counts = {sample: Counter() for sample in samples}
                continue
            if samples is None or len(fields) != 9 + len(samples):
                raise ValueError("VCF sample count disagrees with header")
            chrom = fields[0].removeprefix("chr")
            if chrom not in AUTOSOMES and chrom != "X":
                continue
            gt_index = fields[8].split(":").index("GT")
            for sample, cell in zip(samples, fields[9:]):
                values = cell.split(":")
                gt = values[gt_index] if gt_index < len(values) else "."
                alleles = gt.replace("|", "/").split("/")
                called = all(a.isdigit() for a in alleles)
                het = called and len(set(alleles)) > 1
                if chrom == "X":
                    if called and len(alleles) in (1, 2):
                        ploidy = "diploid" if len(alleles) == 2 else "haploid"
                        counts[sample]["n_x_" + ploidy + "_called"] += 1
                else:
                    counts[sample][
                        "n_autosomal_called" if called else "n_autosomal_missing"
                    ] += 1
                    counts[sample]["n_autosomal_het"] += int(het)
    if samples is None:
        raise ValueError("Missing VCF sample header")
    return counts


# Dish QC and the Step 1 call rate, from the two QC steps' own reports.
EARLY = ("dish_qc", "dish_qc_pass", "step1_call_rate", "step1_pass")
PLATE = (
    "plate_id",
    "n_submitted",
    "n_assessed",
    "n_pass",
    "n_missing",
    "fraction_pass",
    "mean_step1_rate_pass",
)


def read_report(path, submitted):
    """Return an APT report's rows by CEL file name, or no rows without a path."""
    reports = {}
    if path is None:
        return reports
    with open(path) as source:
        rows = csv.DictReader(
            (line for line in source if not line.startswith("#")), delimiter="\t"
        )
        for row in rows:
            cel = Path(row["cel_files"]).name
            if cel not in submitted or cel in reports:
                raise ValueError(f"Unexpected or repeated CEL in {path}: {cel}")
            reports[cel] = row
    return reports


def metric(row, name, floor):
    """Return a report value and whether it is at least floor, or two blanks."""
    if not row or row[name] in ("", "NA", "NaN", "nan"):
        return "", ""
    value = float(row[name])
    if not math.isfinite(value):
        raise ValueError(f"Unexpected {name}: {value}")
    return value, str(value >= floor).lower()


def plate_summary(groups, output):
    with open(output, "w", newline="") as target:
        writer = csv.writer(target, delimiter="\t", lineterminator="\n")
        writer.writerow(PLATE)
        for plate, rows in sorted(groups.items()):
            assessed = sum(bool(r["dish_qc_pass"] and r["step1_pass"]) for r in rows)
            passing = [
                r["step1_call_rate"]
                for r in rows
                if r["dish_qc_pass"] == r["step1_pass"] == "true"
            ]
            writer.writerow(
                (
                    plate,
                    len(rows),
                    assessed,
                    len(passing),
                    len(rows) - assessed,
                    len(passing) / len(rows),
                    sum(passing) / len(passing) if passing else "",
                )
            )


def read_x_raw(path, submitted):
    rows = {}
    if path is None:
        return rows
    with open(path, newline="") as source:
        for row in csv.DictReader(source, delimiter="\t"):
            cel = row["cel_file"]
            if cel not in submitted or cel in rows:
                raise ValueError(f"Unexpected or repeated CEL in {path}: {cel}")
            rows[cel] = {key: int(row[key]) for key in X_RAW}
    return rows


def collect(
    sample_map,
    id_map,
    report,
    vcf,
    output,
    dish=None,
    step1=None,
    plates=None,
    dqc_threshold=0.82,
    call_rate_threshold=97.0,
    x_raw=None,
):
    submitted = read_map(sample_map)
    iids = read_map(id_map)
    counts = genotype_counts(vcf)
    if (set(iids) | set(counts)) - set(submitted.values()):
        raise ValueError("Unknown array in VCF or ID map")
    reports = read_report(report, submitted)
    dishes = read_report(dish, submitted)
    rates = read_report(step1, submitted)
    x_calls = read_x_raw(x_raw, submitted)
    groups = defaultdict(list)
    columns = [
        "array_id",
        "cel_file",
        "plink_iid",
        "apt_reported",
        "exported_hg38",
        *REPORT,
        *EARLY,
        *COUNTS,
        *X_RAW,
        "share_x_nonpar_het_raw",
    ]
    with open(output, "w", newline="") as target:
        writer = csv.DictWriter(
            target, fieldnames=columns, delimiter="\t", lineterminator="\n"
        )
        writer.writeheader()
        for cel, array in sorted(submitted.items(), key=lambda item: item[1]):
            row = dict(
                array_id=array,
                cel_file=cel,
                plink_iid=iids.get(array, ""),
                apt_reported=str(cel in reports).lower(),
                exported_hg38=str(array in counts).lower(),
            )
            row.update(
                {key: reports.get(cel, {}).get(raw, "") for key, raw in REPORT.items()}
            )
            row["dish_qc"], row["dish_qc_pass"] = metric(
                dishes.get(cel), "axiom_dishqc_DQC", dqc_threshold
            )
            row["step1_call_rate"], row["step1_pass"] = metric(
                rates.get(cel), "call_rate", call_rate_threshold
            )
            # A gate can remove an array before the calling step, so its plate
            # and well are read from whichever report holds it.
            for key in ("plate_id", "well"):
                values = {
                    source[cel].get(REPORT[key])
                    for source in (reports, rates, dishes)
                    if cel in source
                }
                values -= {None, ""}
                if len(values) > 1:
                    raise ValueError(f"Inconsistent {key} for {cel}")
                row[key] = next(iter(values), "")
            if row["plate_id"]:
                groups[row["plate_id"]].append(row)
            if array in counts:
                row.update({key: counts[array][key] for key in COUNTS})
            if cel in x_calls:
                row.update(x_calls[cel])
                if row["n_x_nonpar_called_raw"]:
                    row["share_x_nonpar_het_raw"] = (
                        row["n_x_nonpar_het_raw"] / row["n_x_nonpar_called_raw"]
                    )
            writer.writerow(row)
    if plates is not None:
        plate_summary(groups, plates)


if __name__ == "__main__":
    collect(
        snakemake.input.sample_map,
        snakemake.input.id_map,
        snakemake.input.report,
        snakemake.input.vcf,
        snakemake.output.table,
        snakemake.input.dish,
        snakemake.input.step1,
        snakemake.output.plates,
        snakemake.params.dqc_threshold,
        snakemake.params.call_rate_threshold,
        snakemake.input.x_counts,
    )
