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
