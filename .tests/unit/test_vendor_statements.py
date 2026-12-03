import sqlite3

import pytest

from vendor_statements import annotate


def test_source_statements(tmp_path):
    annotation = tmp_path / "vendor.db"
    with sqlite3.connect(annotation) as db:
        db.execute("""CREATE TABLE Annotations (
            ProbeSet_ID, Chr_id, Start, Strand, Strand_Vs_dbSNP,
            Allele_A, Allele_B, Ref_Allele, Alt_Allele)""")
        for probe, strand, ref, alt in [
            ("one", "+", "A", "G"),
            ("three", "+", "G", "A"),
            ("two", "-", "G", "A"),
        ]:
            db.execute(
                "INSERT INTO Annotations VALUES (?,?,?,?,?,?,?,?,?)",
                (probe, 1, 17, strand, "reverse", alt, ref, ref, alt),
            )

    def allele(probe):
        return (
            probe,
            1,
            "chr1",
            "20",
            "A",
            "G",
            1,
            "1",
            "17",
            "A",
            "G",
            1,
            "false",
            "",
            "lifted",
        )

    rows = list(annotate(map(allele, ["absent", "one", "three", "two"]), annotation))
    assert [row[-1] for row in rows] == [
        "missing_statement",
        "agrees",
        "contradicts",
        "unsupported",
    ]
    assert rows[1][-6:-1] == ("reverse", "G", "A", "A", "G")
    with sqlite3.connect(annotation) as db:
        db.execute(
            "INSERT INTO Annotations VALUES ('one', 1, 17, '+', 'reverse', 'A', 'G', 'G', 'A')"
        )
    with pytest.raises(ValueError, match="repeated"):
        list(annotate(map(allele, ["two"]), annotation))
    with pytest.raises(ValueError, match="repeated"):
        list(annotate([allele("one")], annotation))
