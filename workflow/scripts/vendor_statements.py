"""Read probe allele statements from the Axiom annotation used by the exporter."""

import sqlite3
from contextlib import closing
from pathlib import Path

COLUMNS = (
    "vendor_annotation",
    "vendor_strand_raw",
    "vendor_strand_vs_dbsnp_raw",
    "vendor_allele_a_raw",
    "vendor_allele_b_raw",
    "vendor_ref_raw",
    "vendor_alt_raw",
    "vendor_hg19_pair_status",
)


def statements(path):
    uri = Path(path).resolve().as_uri() + "?mode=ro&immutable=1"
    sql = """SELECT ProbeSet_ID, Chr_id, Start, Strand, Strand_Vs_dbSNP,
                    Allele_A, Allele_B, Ref_Allele, Alt_Allele
             FROM Annotations ORDER BY ProbeSet_ID COLLATE BINARY"""
    with closing(sqlite3.connect(uri, uri=True)) as db:
        previous = None
        for raw in db.execute(sql):
            row = tuple("" if value is None else str(value) for value in raw)
            if not row[0] or (previous and row[0] == previous[0]):
                raise ValueError("Missing or repeated vendor probe ID")
            if previous is not None:
                yield previous
            previous = row
        if previous is not None:
            yield previous


def annotate(rows, annotation):
    source = iter(statements(annotation))
    vendor = next(source, None)
    for row in rows:
        probe = row[0]
        while vendor and vendor[0] < probe:
            vendor = next(source, None)
        if vendor is None or vendor[0] != probe:
            yield (*row, Path(annotation).name, *("",) * 6, "missing_statement")
            continue
        _, chrom, pos, strand, dbsnp, a, b, ref, alt = vendor
        src_chrom, src_pos, src_ref, src_alt = row[7:11]
        # Comparison is defined here only for matching autosomal positions and
        # forward-strand, biallelic SNVs on the annotation's source build.
        chrom = chrom.removeprefix("chr")
        match = (
            chrom in AUTOSOMES
            and src_chrom.removeprefix("chr") == chrom
            and str(src_pos) == pos
        )
        concrete = all(x in {"A", "C", "G", "T"} for x in (ref, alt, src_ref, src_alt))
        if not match or not concrete or strand != "+":
            status = "unsupported"
        elif (ref, alt) == (src_ref, src_alt):
            status = "agrees"
        else:
            status = "contradicts"
        yield (*row, Path(annotation).name, strand, dbsnp, a, b, ref, alt, status)


AUTOSOMES = {str(i) for i in range(1, 23)}
