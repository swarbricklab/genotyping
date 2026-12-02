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
    "otv_kept",
    "otv_removed",
    "unknown_position",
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


def unique(sequence, name):
    values = set()
    for key in sequence:
        if not key or key in values:
            raise ValueError("Empty or duplicate probe ID in " + name)
        values.add(key)
    return values


def collect(inputs, output, log):
    submitted, n_qc = cdf_names(inputs.cdf)
    flags = {k: unique(ids(inputs[k]), k) for k in STAGES[:4]}
    metadata = {}
    with gzip.open(inputs.performance, "rt") as source:
        rows = csv.DictReader(
            (s for s in source if not s.startswith("#")), delimiter="\t"
        )
        for row in rows:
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
    for k in STAGES[4:]:
        flags[k] = unique((key for key, _ in records(inputs[k])), k)
    for stage, members in flags.items():
        if members - submitted:
            raise ValueError("Unknown CDF probe in " + stage)
    if (
        flags["otv_kept"] & flags["otv_removed"]
        or (flags["otv_kept"] | flags["otv_removed"]) - flags["recommended"]
    ):
        raise ValueError("Inconsistent OTV lists")
    for base, first, second in [
        ("otv_kept", "unknown_position", "exported_hg19"),
        ("exported_hg19", "lifted_hg38", "lift_rejected"),
    ]:
        if flags[first] & flags[second] or flags[first] | flags[second] != flags[base]:
            raise ValueError("Unreconciled probes at " + base)
    reasons = {
        probe: rec[5] if rec[5] not in {"PASS", "."} else ""
        for probe, rec in records(inputs.lift_rejected)
    }
    with output_tsv(output) as out:
        out.writerow(("probeset_id", *METRICS, *STAGES, "outcome", "reject_reason"))
        for probe in sorted(submitted):
            if probe in flags["lifted_hg38"]:
                outcome = "lifted"
            elif probe in flags["lift_rejected"]:
                outcome = "lift_rejected"
            elif probe in flags["unknown_position"]:
                outcome = "unknown_position"
            elif probe in flags["otv_removed"]:
                outcome = "otv_removed"
            elif probe in flags["recommended"]:
                outcome = "no_otv_decision"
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
