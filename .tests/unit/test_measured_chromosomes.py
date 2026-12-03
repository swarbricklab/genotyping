import subprocess
from pathlib import Path


def test_measured_ploidy(tmp_path):
    report = tmp_path / "report.tsv"
    report.write_text("cel_files\tcomputed_gender\na\tmale\nb\tfemale\nc\tunknown\n")
    vcf = tmp_path / "calls.vcf"
    head = "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\ta\tb\tc\n"
    lines = [
        (24, 60000, "1/1", "0/1", "1/1"),
        (24, 60001, "0/1", "0/1", "0/1"),
        (25, 3000000, "0/1", "1/1", "0/0"),
        (26, 50, "1/1", "0/1", "./."),
    ]
    vcf.write_text(head + "".join(
        f"{chrom}\t{pos}\tp\tA\tT\t.\tPASS\t.\tGT\t{x}\t{y}\t{z}\n"
        for chrom, pos, x, y, z in lines
    ))
    script = Path(__file__).resolve().parents[2] / "workflow/scripts/measured_ploidy.awk"
    output = subprocess.check_output(["awk", "-f", script, report, vcf], text=True)
    assert [r.split("\t")[-3:] for r in output.splitlines()[1:]] == [
        ["1", "0/1", "."], ["0/1", "0/1", "0/1"], [".", ".", "."], ["1", ".", "."]
    ]
