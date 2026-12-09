"""add_recalled.awk adds the recovered records, flagged, to the direct export."""

import subprocess
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "workflow" / "scripts" / "add_recalled.awk"
HEADER = "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\ta.CEL\tb.CEL\n"


def run(tmp_path, recalled_header=HEADER):
    direct = tmp_path / "direct.vcf"
    direct.write_text(
        "##fileformat=VCFv4.1\n" + HEADER + "1\t10\tAX-1\tA\tG\t.\t.\t.\tGT\t0/0\t0/1\n"
    )
    recalled = tmp_path / "recalled.vcf"
    recalled.write_text(
        "##fileformat=VCFv4.1\n"
        + recalled_header
        + "2\t5\tAX-2\tC\tT\t.\t.\t.\tGT\t./.\t1/1\n"
        + "3\t7\tAX-3\tC\tT\t.\t.\tKNOWN\tGT\t0/0\t0/0\n"
    )
    return subprocess.run(
        ["awk", "-f", str(SCRIPT), str(recalled), str(direct)],
        capture_output=True,
        text=True,
    )


def test_recovered_records_are_flagged_and_appended(tmp_path):
    result = run(tmp_path)
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[0] == "##fileformat=VCFv4.1"
    assert lines[1].startswith("##INFO=<ID=OTV_RECALLED,Number=0,Type=Flag,")
    assert lines[2] == HEADER.rstrip("\n")
    assert lines[3] == "1\t10\tAX-1\tA\tG\t.\t.\t.\tGT\t0/0\t0/1"
    assert lines[4] == "2\t5\tAX-2\tC\tT\t.\t.\tOTV_RECALLED\tGT\t./.\t1/1"
    assert lines[5] == "3\t7\tAX-3\tC\tT\t.\t.\tKNOWN;OTV_RECALLED\tGT\t0/0\t0/0"
    assert len(lines) == 6


def test_other_samples_stop(tmp_path):
    result = run(tmp_path, HEADER.replace("b.CEL", "c.CEL"))
    assert result.returncode != 0
    assert "other samples" in result.stderr
    assert "AX-2" not in result.stdout
