"""Reconcile the named CDF probe sets with calling, classification, export and lift."""

import csv
import gzip
import struct
import sys

sys.dont_write_bytecode = True
from probe_vcf import records, output_tsv

METRICS = {
    "ps_call_rate": "CR",
    "fld": "FLD",
    "hom_fld": "HomFLD",
    "het_so": "HetSO",
    "hom_ro": "HomRO",
    "n_aa": "n_AA",
    "n_ab": "n_AB",
    "n_bb": "n_BB",
    "n_no_call": "n_NC",
    "hwe_statistic": "H.W.statistic",
    "hwe_p": "H.W.p-Value",
    "classification": "ConversionType",
    "best_raw": "BestProbeset",
}
STAGES = (
    "attempted",
    "recommended",
    "otv_candidate",
    "otv_recovered",
    "unknown_position",
    "no_reference_allele",
    "exported_hg19",
    "lifted_hg38",
    "lift_rejected",
)


def cdf_names(path):
    """Read the named-unit index of an XDA CDF and the separate QC-unit count."""
    with open(path, "rb") as source:

        def read(n):
            data = source.read(n)
            if len(data) != n:
                raise ValueError("Truncated CDF name index")
            return data

        def skip_string():
            (length,) = struct.unpack("<I", read(4))
            source.seek(length, 1)

        magic, version = struct.unpack("<II", read(8))
        if magic != 67 or version not in (1, 2, 3, 4):
            raise ValueError("Unsupported XDA CDF version")
        if version == 4:
            skip_string()
            read(32)
            for _ in range(read(1)[0]):
                skip_string()
        _, _, n_units, n_qc = struct.unpack("<HHII", read(12))
        skip_string()
        names = unique(
            (read(64).split(b"\0", 1)[0].decode("ascii") for i in range(n_units)), "CDF"
        )
        return names, n_qc


def ids(path):
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt") as source:
        lines = (line for line in source if line.strip() and not line.startswith("#"))
        header = next(lines, "").split("\t", 1)[0].strip()
        if header != "probeset_id":
            raise ValueError("Missing probeset_id header in " + str(path))
        for line in lines:
            yield line.split("\t", 1)[0].rstrip("\r\n")


def performance(path):
    """Yield the rows of a gzipped ps-classification performance table."""
    with gzip.open(path, "rt") as source:
        yield from csv.DictReader(
            (s for s in source if not s.startswith("#")), delimiter="\t"
        )


def unique(sequence, name):
    values = set()
    for key in sequence:
        if not key or key in values:
            raise ValueError("Empty or duplicate probe ID in " + name)
        values.add(key)
    return values


def collect(inputs, output, log):
    submitted, n_qc = cdf_names(inputs.cdf)
    flags = {k: unique(ids(inputs[k]), k) if inputs[k] else set() for k in STAGES[:4]}
    metadata = {}
    for row in performance(inputs.performance):
        probe = row["probeset_id"]
        if probe in metadata or probe not in flags["attempted"]:
            raise ValueError("Unexpected or duplicate performance probe " + probe)
        # ps-classification 2.12.0 names the Hardy-Weinberg statistic
        # H.W.chisquared.statistic; earlier versions, H.W.statistic.
        if "H.W.statistic" not in row:
            row["H.W.statistic"] = row["H.W.chisquared.statistic"]
        metadata[probe] = tuple(
            "" if row[k] in {"NA", "NaN", "nan", "---"} else row[k]
            for k in METRICS.values()
        )
    # The class the second classification gives each recalled probe set.
    recalled_class = {}
    for row in performance(inputs.otv_performance) if inputs.otv_performance else ():
        probe = row["probeset_id"]
        if probe in recalled_class or probe not in flags["otv_candidate"]:
            raise ValueError("Unexpected or duplicate recalled probe " + probe)
        recalled_class[probe] = row["ConversionType"]
    for k in STAGES[4:]:
        flags[k] = unique((key for key, _ in records(inputs[k])), k)
    for stage, members in flags.items():
        if members - submitted:
            raise ValueError("Unknown CDF probe in " + stage)
    # A recovered probe set is a candidate that the first classification did
    # not recommend; the VCFs hold the recommended and the recovered ones.
    if (
        flags["otv_recovered"] - flags["otv_candidate"]
        or flags["otv_candidate"] & flags["recommended"]
        or flags["otv_recovered"] - set(recalled_class)
    ):
        raise ValueError("Inconsistent OTV lists")
    flags["exported"] = flags["recommended"] | flags["otv_recovered"]
    # Each probe set of a stage must be in exactly one of the sets after it.
    for base, *parts in [
        ("exported", "unknown_position", "no_reference_allele", "exported_hg19"),
        ("exported_hg19", "lifted_hg38", "lift_rejected"),
    ]:
        if sorted(p for k in parts for p in flags[k]) != sorted(flags[base]):
            raise ValueError("Unreconciled probes at " + base)
    reasons = {
        probe: rec[5] if rec[5] not in {"PASS", "."} else ""
        for probe, rec in records(inputs.lift_rejected)
    }
    with output_tsv(output) as out:
        out.writerow(
            (
                "probeset_id",
                *METRICS,
                "classification_after_recall",
                *STAGES,
                "outcome",
                "reject_reason",
            )
        )
        for probe in sorted(submitted):
            if probe in flags["lifted_hg38"]:
                outcome = "lifted"
            elif probe in flags["lift_rejected"]:
                outcome = "lift_rejected"
            elif probe in flags["unknown_position"]:
                outcome = "unknown_position"
            elif probe in flags["no_reference_allele"]:
                outcome = "no_reference_allele"
            elif probe in metadata:
                outcome = "not_recommended"
            elif probe in flags["attempted"]:
                outcome = "unclassified"
            else:
                outcome = "absent_from_calls"
            out.writerow(
                (
                    probe,
                    *metadata.get(probe, ("",) * len(METRICS)),
                    recalled_class.get(probe, ""),
                    *(str(probe in flags[k]).lower() for k in STAGES),
                    outcome,
                    reasons.get(probe, ""),
                )
            )
    with open(log, "w") as target:
        print("named_cdf_units", len(submitted), sep="\t", file=target)
        print("unnamed_cdf_qc_units", n_qc, sep="\t", file=target)
        for stage in STAGES:
            print(stage, len(flags[stage]), sep="\t", file=target)


if __name__ == "__main__":
    collect(snakemake.input, snakemake.output.table, snakemake.log[0])
