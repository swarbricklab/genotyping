"""call_quality.py gives each genotype of the export the caller's confidence as GQ."""

import gzip
import shutil
from pathlib import Path

import pytest

from call_quality import (
    HEADER_LINE,
    Confidences,
    QualityError,
    add_quality,
    phred,
)

DATA = Path(__file__).parent / "data" / "apt"
EXPORT = DATA / "export.b37.vcf"
CALLING = DATA / "AxiomGT1.confidences.txt"
RECALL = DATA / "OTV.confidences.txt"


def records(path):
    return [line.split("\t") for line in path.read_text().splitlines() if line[0] != "#"]


def run(tmp_path, vcf=EXPORT, calling=CALLING, recall=RECALL):
    out = tmp_path / "out.vcf"
    counts = add_quality(
        vcf, out, Confidences(calling), Confidences(recall) if recall else None
    )
    return out, counts


@pytest.mark.parametrize(
    "confidence, gq",
    [
        (0.0001, 40),
        (0.001, 30),
        (0.01, 20),
        (0.15, 8),
        (0.00002, 47),
        (0.04999, 13),
        (1.0, 0),
    ],
)
def test_phred_values(confidence, gq):
    assert phred(confidence) == gq


def test_phred_cap():
    # Five decimals: the smallest confidence written above zero is the cap,
    # and zero is capped too.
    assert phred(0.00001) == 50
    assert phred(0.0) == 50
    # Negative control: a value under the cap is not capped.
    assert phred(0.00002) == 47


@pytest.mark.parametrize("confidence", [-0.1, 1.5, float("nan")])
def test_phred_out_of_range(confidence):
    with pytest.raises(ValueError):
        phred(confidence)


def test_genotype_quality_of_each_record(tmp_path):
    out, counts = run(tmp_path)
    assert [r[8:] for r in records(out)] == [
        ["GT:GQ", "0/0:50", "0/1:40", "./.:."],
        ["GT:GQ", "1/1:30", "1/1:20", "0/1:8"],
        ["GT:GQ", "./.:.", "./.:.", "./.:."],
        ["GT:GQ", "0/1:50", "0/0:47", "0/0:13"],
        # The recovered record reads the recall's confidences: 50 from
        # 0.00001 there, not 8 from the calling step's 0.14999.
        ["GT:GQ", "./.:.", "./.:.", "1/1:50"],
    ]
    assert counts == {
        "n_records": 5,
        "n_records_recalled": 1,
        "n_gq": 9,
        "n_gq_missing": 6,
    }


def test_gt_and_records_unchanged(tmp_path):
    out, _ = run(tmp_path)
    before = records(EXPORT)
    after = records(out)
    assert [r[:8] for r in after] == [r[:8] for r in before]
    assert [[g.split(":")[0] for g in r[9:]] for r in after] == [r[9:] for r in before]


def test_header_declares_gq_after_gt(tmp_path):
    out, _ = run(tmp_path)
    header = [line for line in out.read_text().splitlines() if line.startswith("#")]
    expected = [line for line in EXPORT.read_text().splitlines() if line.startswith("#")]
    gt = expected.index('##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">')
    expected.insert(gt + 1, HEADER_LINE)
    assert header == expected
    assert "capped at 50" in HEADER_LINE


def test_header_without_gt_line(tmp_path):
    vcf = tmp_path / "no_gt_line.vcf"
    vcf.write_text("".join(
        line for line in EXPORT.read_text().splitlines(True)
        if not line.startswith("##FORMAT")
    ))
    out, _ = run(tmp_path, vcf=vcf)
    lines = out.read_text().splitlines()
    chrom = next(i for i, line in enumerate(lines) if line.startswith("#CHROM"))
    assert lines[chrom - 1] == HEADER_LINE
    assert sum(line.startswith("##FORMAT=<ID=GQ,") for line in lines) == 1


def test_gzipped_matrices(tmp_path):
    zipped = {}
    for path in (CALLING, RECALL):
        zipped[path] = tmp_path / (path.name + ".gz")
        with open(path, "rb") as source, gzip.open(zipped[path], "wb") as sink:
            shutil.copyfileobj(source, sink)
    out, _ = run(tmp_path, calling=zipped[CALLING], recall=zipped[RECALL])
    (tmp_path / "plain").mkdir()
    plain, _ = run(tmp_path / "plain")
    assert out.read_text() == plain.read_text()


def test_samples_in_another_order_and_with_folders(tmp_path):
    lines = EXPORT.read_text().splitlines()
    vcf = tmp_path / "reordered.vcf"
    text = []
    for line in lines:
        if line.startswith("##"):
            text.append(line)
            continue
        fields = line.split("\t")
        if line.startswith("#CHROM"):
            fields[9:] = ["apt/" + c for c in fields[9:]]
        fields[9:] = [fields[11], fields[9], fields[10]]
        text.append("\t".join(fields))
    vcf.write_text("\n".join(text) + "\n")
    out, _ = run(tmp_path, vcf=vcf)
    assert records(out)[1][9:] == ["0/1:8", "1/1:30", "1/1:20"]
    assert records(out)[4][9:] == ["1/1:50", "./.:.", "./.:."]


def test_probe_set_missing_from_calling_step_stops(tmp_path):
    calling = tmp_path / "calling.txt"
    calling.write_text("".join(
        line for line in CALLING.read_text().splitlines(True)
        if not line.startswith("AX-10\t")
    ))
    with pytest.raises(QualityError, match="no row for AX-10"):
        run(tmp_path, calling=calling)


def test_recovered_probe_set_missing_from_recall_stops(tmp_path):
    recall = tmp_path / "recall.txt"
    recall.write_text("".join(
        line for line in RECALL.read_text().splitlines(True)
        if not line.startswith("AX-12\t")
    ))
    with pytest.raises(QualityError, match="no row for AX-12"):
        run(tmp_path, recall=recall)
    # Negative control: the calling step's AX-12 row is not read for it.
    run(tmp_path, calling=CALLING)


def test_recovered_record_without_recall_matrix_stops(tmp_path):
    with pytest.raises(QualityError, match="AX-12 is flagged OTV_RECALLED"):
        run(tmp_path, recall=None)
    # Negative control: without the flagged record no recall matrix is needed.
    vcf = tmp_path / "direct.vcf"
    vcf.write_text("".join(
        line for line in EXPORT.read_text().splitlines(True) if "\tAX-12\t" not in line
    ))
    _, counts = run(tmp_path, vcf=vcf, recall=None)
    assert counts["n_records_recalled"] == 0


def test_array_missing_from_matrix_stops(tmp_path):
    calling = tmp_path / "calling.txt"
    calling.write_text(CALLING.read_text().replace("array_B2.CEL", "array_C3.CEL"))
    with pytest.raises(QualityError, match="no column for the CEL files array_B2.CEL"):
        run(tmp_path, calling=calling)
    # Negative control: an extra array in the matrix is not an error.
    extra = tmp_path / "extra.txt"
    extra.write_text("".join(
        line.rstrip("\n") + ("\tarray_x.CEL\n" if line.startswith("probeset_id")
                             else "\t0.5\n" if not line.startswith("#") else "\n")
        for line in CALLING.read_text().splitlines(True)
    ))
    out, _ = run(tmp_path, calling=extra)
    assert records(out)[1][9:] == ["1/1:30", "1/1:20", "0/1:8"]


@pytest.mark.parametrize("value", ["1.5", "-0.1", "x", ""])
def test_bad_confidence_stops(tmp_path, value):
    calling = tmp_path / "calling.txt"
    calling.write_text(
        CALLING.read_text().replace("AX-10\t0.00100\t", f"AX-10\t{value}\t")
    )
    with pytest.raises(QualityError, match="not a confidence"):
        Confidences(calling)


def test_short_matrix_row_stops(tmp_path):
    calling = tmp_path / "calling.txt"
    calling.write_text(CALLING.read_text().replace("AX-10\t0.00100\t", "AX-10\t"))
    with pytest.raises(QualityError, match="AX-10 has 2 values for 3 CEL files"):
        Confidences(calling)


def test_repeated_probe_set_stops(tmp_path):
    calling = tmp_path / "calling.txt"
    calling.write_text(CALLING.read_text() + "AX-9\t0\t0\t0\n")
    with pytest.raises(QualityError, match="two rows for AX-9"):
        Confidences(calling)


def test_other_format_stops(tmp_path):
    vcf = tmp_path / "gq.vcf"
    vcf.write_text(EXPORT.read_text().replace("\tGT\t0/0\t", "\tGT:GQ\t0/0:1\t"))
    with pytest.raises(QualityError, match="AX-9 has FORMAT GT:GQ, not GT alone"):
        run(tmp_path, vcf=vcf)

