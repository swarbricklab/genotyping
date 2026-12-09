import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "workflow/scripts/measured_ploidy.awk"

# The rule runs the script with the awk of the bcftools image, which is
# BusyBox's; the unit tests run it with the awk on the PATH as well.
AWKS = [["awk"]] + ([["busybox", "awk"]] if shutil.which("busybox") else [])


@pytest.mark.parametrize("awk", AWKS, ids=lambda a: a[0])
def test_measured_ploidy(tmp_path, awk):
    report = tmp_path / "report.tsv"
    report.write_text("cel_files\tcomputed_gender\na\tmale\nb\tfemale\nc\tunknown\n")
    vcf = tmp_path / "calls.vcf"
    head = (
        '##INFO=<ID=UNKNOWNPOSITION,Number=0,Type=Flag,Description="Unknown position">\n'
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\ta\tb\tc\n"
    )
    lines = [
        (24, 60000, "1/1", "0/1", "1/1"),
        (24, 60001, "0/1", "0/1", "0/1"),
        (24, 3000000, "0/1", "0/0", "./."),
        (25, 3000000, "0/1", "1/1", "0/0"),
        (26, 50, "1/1", "0/1", "./."),
    ]
    vcf.write_text(head + "".join(
        f"{chrom}\t{pos}\tp\tA\tT\t.\tPASS\t.\tGT\t{x}\t{y}\t{z}\n"
        for chrom, pos, x, y, z in lines
    ))
    counts = tmp_path / "x_counts.tsv"
    output = subprocess.check_output(
        [*awk, "-v", f"x_counts={counts}", "-f", SCRIPT, report, vcf], text=True
    )
    rows = output.splitlines()
    # The no-position flag's header line is dropped with its records.
    assert not any("KNOWNPOSITION" in r for r in rows)
    assert [r.split("\t")[-3:] for r in rows[1:]] == [
        ["1", "0/1", "."], ["0/1", "0/1", "0/1"], [".", "0/0", "."],
        [".", ".", "."], ["1", ".", "."]
    ]
    # Counted from the calls as APT made them, before the male array's
    # heterozygous X calls are set to missing: position 60001 is
    # pseudoautosomal and left out.
    assert counts.read_text().splitlines() == [
        "cel_file\tn_x_nonpar_called_raw\tn_x_nonpar_het_raw",
        "a\t2\t1",
        "b\t2\t1",
        "c\t1\t0",
    ]


@pytest.mark.parametrize("awk", AWKS, ids=lambda a: a[0])
def test_quality_follows_its_genotype(tmp_path, awk):
    """A genotype set to missing gets a missing GQ; a genotype made haploid keeps its GQ."""
    report = tmp_path / "report.tsv"
    report.write_text("cel_files\tcomputed_gender\na\tmale\nb\tfemale\nc\tunknown\n")
    vcf = tmp_path / "calls.vcf"
    lines = [
        (1, 1000, "0/1:40", "./.:.", "1/1:8"),
        (24, 3000000, "0/1:40", "0/0:47", "0/0:13"),
        (25, 3000000, "1/1:40", "0/0:30", "0/0:20"),
        (26, 50, "1/1:40", "0/1:30", "0/0:20"),
    ]
    vcf.write_text(
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\ta\tb\tc\n"
        + "".join(
            f"{chrom}\t{pos}\tp\tA\tT\t.\tPASS\t.\tGT:GQ\t{x}\t{y}\t{z}\n"
            for chrom, pos, x, y, z in lines
        )
    )
    output = subprocess.check_output([*awk, "-f", SCRIPT, report, vcf], text=True)
    assert [r.split("\t")[-3:] for r in output.splitlines()[1:]] == [
        # An autosomal record passes through unchanged.
        ["0/1:40", "./.:.", "1/1:8"],
        # X outside the pseudoautosomal regions: the male's heterozygous call
        # and the unknown-sex call become missing, with their GQ.
        [".:.", "0/0:47", ".:."],
        # Y: only the male keeps a call, haploid, with its GQ.
        ["1:40", ".:.", ".:."],
        # MT: a homozygous call becomes haploid and keeps its GQ; a mixed
        # call is missing.
        ["1:40", ".:.", "0:20"],
    ]
