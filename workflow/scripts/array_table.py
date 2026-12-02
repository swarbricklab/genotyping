"""Collect the submitted arrays, final-call report and exported genotype counts."""

import csv
import gzip
from collections import Counter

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
    "n_x_het",
)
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
                    if called and len(alleles) == 2:
                        counts[sample]["n_x_diploid_called"] += 1
                        counts[sample]["n_x_het"] += int(het)
                else:
                    counts[sample][
                        "n_autosomal_called" if called else "n_autosomal_missing"
                    ] += 1
                    counts[sample]["n_autosomal_het"] += int(het)
    if samples is None:
        raise ValueError("Missing VCF sample header")
    return counts


def collect(sample_map, id_map, report, vcf, output):
    submitted = read_map(sample_map)
    iids = read_map(id_map)
    counts = genotype_counts(vcf)
    if (set(iids) | set(counts)) - set(submitted.values()):
        raise ValueError("Unknown array in VCF or ID map")
    reports = {}
    with open(report) as source:
        rows = csv.DictReader(
            (s for s in source if not s.startswith("#")), delimiter="\t"
        )
        for row in rows:
            cel = row["cel_files"]
            if cel not in submitted or cel in reports:
                raise ValueError("Unexpected or repeated CEL in final-call report")
            reports[cel] = row
    columns = [
        "array_id",
        "cel_file",
        "plink_iid",
        "apt_reported",
        "exported_hg38",
        *REPORT,
        *COUNTS,
        "share_x_het",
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
            if array in counts:
                row.update({key: counts[array][key] for key in COUNTS})
                denominator = row["n_x_diploid_called"]
                if denominator:
                    row["share_x_het"] = row["n_x_het"] / denominator
            writer.writerow(row)


if __name__ == "__main__":
    collect(
        snakemake.input.sample_map,
        snakemake.input.id_map,
        snakemake.input.report,
        snakemake.input.vcf,
        snakemake.output.table,
    )
