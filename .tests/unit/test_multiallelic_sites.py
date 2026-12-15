"""Records with no reference allele are set aside, and multi-allelic sites flagged."""

import sqlite3

from multiallelic_sites import HEADER_LINE, multiallelic_probesets, split

HEADER = "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\ta.CEL\n"


def record(chrom, pos, probe, ref, alt, info="."):
    return f"{chrom}\t{pos}\t{probe}\t{ref}\t{alt}\t.\t.\t{info}\tGT:GQ\t0/0:50\n"


def test_a_tiled_position(tmp_path):
    # Position 10 has reference G: two probe sets name it, one pairs A with T.
    annotation = tmp_path / "annotation.db"
    with sqlite3.connect(annotation) as db:
        db.execute(
            "CREATE TABLE Annotations (ProbeSet_ID, Chr_id, Start, Ref_Allele, Alt_Allele)"
        )
        db.executemany(
            "INSERT INTO Annotations VALUES (?, ?, ?, ?, ?)",
            [
                ("GA", "1", 10, "G", "A"),
                ("GC", "1", 10, "G", "C"),
                ("AT", "1", 10, ".", "A/T"),
                # Two probe sets for one SNP, and the tiled position's number
                # on another chromosome: neither is multi-allelic.
                ("CT", "1", 20, "C", "T"),
                ("CT2", "1", 20, "C", "T"),
                ("other", "2", 10, "G", "A"),
                ("control", None, None, None, None),
            ],
        )
    flagged = multiallelic_probesets(annotation)
    assert flagged == {"GA", "GC", "AT"}

    vcf, kept, aside = (tmp_path / n for n in ("in.vcf", "kept.vcf", "aside.vcf"))
    no_position = record("2147483648", 0, "control", "N", ".", "UNKNOWNPOSITION")
    none_named = record(1, 10, "AT", "N", "A,T")
    snp = record(1, 20, "CT", "C", "T", "RSID=rs1")
    date = "##fileDate=20261215\n"
    vcf.write_text(
        "##fileformat=VCFv4.3\n" + date + HEADER
        + no_position + record(1, 10, "GA", "G", "A", "RSID=rs2")
        + none_named + record(1, 10, "GC", "G", "C") + snp
    )  # fmt: skip
    assert split(vcf, flagged, kept, aside) == (2, 1)
    assert kept.read_text() == (
        "##fileformat=VCFv4.3\n" + date + HEADER_LINE + HEADER
        + no_position + record(1, 10, "GA", "G", "A", "RSID=rs2;MULTIALLELIC")
        + record(1, 10, "GC", "G", "C", "MULTIALLELIC") + snp
    )  # fmt: skip
    assert aside.read_text() == "##fileformat=VCFv4.3\n" + HEADER + none_named
