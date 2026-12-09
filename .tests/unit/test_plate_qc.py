import csv

from array_table import metric, plate_summary


def test_physical_plate_denominator_includes_missing_and_failed(tmp_path):
    def row(dish, step1):
        return dict(dish_qc_pass=dish, step1_pass=step1, step1_call_rate=97)

    destination = tmp_path / "plates.tsv"
    plate_summary(
        {"P1": [row("true", "true"), row("true", "")], "P2": [row("false", "true")]},
        destination,
    )
    with destination.open() as stream:
        first, second = csv.DictReader(stream, delimiter="\t")
    assert (first["n_submitted"], first["n_assessed"], first["n_missing"]) == ("2", "1", "1")
    assert first["fraction_pass"] == "0.5"
    assert second["n_pass"] == "0" and second["mean_step1_rate_pass"] == ""
    assert metric({"x": "0.82"}, "x", 0.82) == (0.82, "true")
    assert metric({}, "x", 0.82) == ("", "")


def test_an_array_a_gate_removed_keeps_its_row_and_plate(tmp_path):
    from array_table import collect

    sample_map = tmp_path / "map"
    sample_map.write_text("a.CEL\tA1\nb.CEL\tA2\n")
    ids = tmp_path / "ids"
    ids.write_text("A1\tA1\n")
    head = "cel_files\taffymetrix-plate-barcode\taffymetrix-plate-peg-wellposition"
    report = tmp_path / "final"
    report.write_text(f"#%header\n{head}\tcall_rate\na.CEL\tP1\tA01\t99.5\n")
    dish = tmp_path / "dish"
    dish.write_text(f"{head}\taxiom_dishqc_DQC\na.CEL\tP1\tA01\t0.97\nb.CEL\tP1\tA02\t0.5\n")
    step1 = tmp_path / "step1"
    step1.write_text(f"#%header\n{head}\tcall_rate\na.CEL\tP1\tA01\t99.1\n")
    vcf = tmp_path / "calls.vcf"
    vcf.write_text("#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tA1\n")
    table, plates = tmp_path / "arrays.tsv", tmp_path / "plates.tsv"

    collect(sample_map, ids, report, vcf, table, dish, step1, plates, 0.82, 97.0)

    with table.open() as stream:
        a, b = csv.DictReader(stream, delimiter="\t")
    assert (a["dish_qc_pass"], a["step1_pass"], a["apt_reported"]) == ("true", "true", "true")
    assert (b["dish_qc_pass"], b["step1_call_rate"], b["apt_reported"]) == ("false", "", "false")
    assert (b["plate_id"], b["well"]) == ("P1", "A02")
    with plates.open() as stream:
        (plate,) = csv.DictReader(stream, delimiter="\t")
    assert (plate["n_submitted"], plate["n_pass"], plate["n_missing"]) == ("2", "1", "1")
    assert plate["mean_step1_rate_pass"] == "99.1"
