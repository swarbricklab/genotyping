#!/usr/bin/env python3
"""Minimal file contracts for the export cleanup regression."""

import sys
from pathlib import Path

tool = Path(sys.argv[0]).name


def argument(name):
    return Path(sys.argv[sys.argv.index(name) + 1])


def native(path, text="fixture\n"):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(text)


if tool == "apt-genotype-axiom":
    batch = argument("--batch-folder")
    for name in ("calls", "snp-posteriors", "report"):
        native(batch / f"AxiomGT1.{name}.txt")
    native(batch / "AxiomAnalysisSuiteData/All_genotypes_by_snps.CHP.bin")
elif tool == "ps-metrics":
    assert argument("--call-file").is_file()
    assert argument("--posterior-file").is_file()
    native(argument("--metrics-file"))
elif tool == "ps-classification":
    batch = argument("--output-dir")
    classes = ("CallRateBelowThreshold", "Hemizygous", "MonoHighResolution", "NoMinorHom",
               "OffTargetVariant", "Other", "PolyHighResolution", "Recommended")
    for name in classes:
        native(batch / f"{name}.ps", "probeset_id\nprobe1\n")
    native(batch / "Ps.performance.txt")
elif tool == "otv-caller":
    native(argument("--output-dir") / "OTV.keep.ps", argument("--pid-file").read_text())
elif tool == "apt-format-result":
    batch = argument("--batch-folder")
    assert (batch / argument("--batch-folder-data-dir") / "All_genotypes_by_snps.CHP.bin").is_file()
    native(argument("--export-vcf-file"), argument("--snp-list-file").read_text())
else:
    raise ValueError(tool)
