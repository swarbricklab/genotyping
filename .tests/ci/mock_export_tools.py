#!/usr/bin/env python3
"""Minimal file contracts for the export cleanup regression."""

import csv
import sys
from pathlib import Path

tool = Path(sys.argv[0]).name


def argument(name):
    return Path(sys.argv[sys.argv.index(name) + 1])


def native(path, text="fixture\n"):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(text)


def report(path, column, value):
    """An APT report with one row per CEL file of --cel-files."""
    with argument("--cel-files").open() as source:
        cels = [Path(row["cel_files"]).name for row in csv.DictReader(source)]
    native(path, f"#%header\ncel_files\t{column}\n" + "".join(f"{c}\t{value}\n" for c in cels))


if tool == "apt-geno-qc-axiom":
    report(argument("--out-dir") / "apt2-genotype.report.txt", "axiom_dishqc_DQC", "0.99")
elif tool == "apt-genotype-axiom" and "--batch-folder" not in sys.argv:
    report(argument("--out-dir") / "AxiomGT1.report.txt", "call_rate", "99.5")
elif tool == "apt-genotype-axiom":
    batch = argument("--batch-folder")
    for name in ("calls", "snp-posteriors", "summary"):
        native(batch / f"AxiomGT1.{name}.txt")
    native(batch / "AxiomGT1.confidences.txt", "probeset_id\tx.CEL\nprobe1\t0.00010\n")
    report(batch / "AxiomGT1.report.txt", "computed_gender", "female")
    native(batch / "AxiomAnalysisSuiteData/All_genotypes_by_snps.CHP.bin")
elif tool == "ps-metrics":
    for name in ("--call-file", "--posterior-file", "--summary-file", "--report-file"):
        assert argument(name).is_file(), name
    native(argument("--metrics-file"))
elif tool == "ps-classification":
    batch = argument("--output-dir")
    # The second classification, on the recalled calls, recommends one
    # candidate and writes no list for an empty class.
    recall = "otv" in argument("--metrics-file").parent.name
    classes = ("CallRateBelowThreshold", "Hemizygous", "MonoHighResolution", "NoMinorHom",
               "OffTargetVariant", "Other", "PolyHighResolution")
    for name in classes if not recall else ():
        native(batch / f"{name}.ps", "probeset_id\nprobe1\n")
    native(batch / "Recommended.ps", "probeset_id\n" + ("otv1\n" if recall else "probe1\n"))
    native(batch / "Ps.performance.txt")
elif tool == "otv-caller":
    out = argument("--output-dir")
    assert argument("--pid-file").name == "OffTargetVariant.ps"
    for name in ("OTV.keep.ps", "OTV.remove.ps"):
        native(out / name, "probeset_id\n")
    for name in ("calls", "snp-posteriors", "summary", "BIC"):
        native(out / f"OTV.{name}.txt")
    native(out / "OTV.confidences.txt", "probeset_id\tx.CEL\notv1\t0.001\n")
elif tool == "apt-format-result":
    if "--calls-file" in sys.argv:
        assert argument("--calls-file").name == "OTV.calls.txt"
    else:
        batch = argument("--batch-folder")
        assert (batch / argument("--batch-folder-data-dir") / "All_genotypes_by_snps.CHP.bin").is_file()
    probes = argument("--snp-list-file").read_text().split()[1:]
    native(
        argument("--export-vcf-file"),
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tx.CEL\n"
        + "".join(f"1\t1\t{p}\tA\tG\t.\t.\t.\tGT\t0/0\n" for p in probes),
    )
else:
    raise ValueError(tool)
