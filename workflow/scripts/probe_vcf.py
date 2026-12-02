"""Read site identifiers from the export and retain liftover allele order."""

import csv
import gzip
import io
from contextlib import contextmanager


@contextmanager
def output_tsv(path):
    with open(path, "wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as zipped:
            with io.TextIOWrapper(zipped, encoding="utf8", newline="") as text:
                yield csv.writer(text, delimiter="\t", lineterminator="\n")


def records(path):
    opener = gzip.open if str(path).endswith(".gz") else open
    ordinal = 0
    with opener(path, "rt") as source:
        for line in source:
            if line.startswith("#"):
                continue
            ordinal += 1
            chrom, pos, probe, ref, alts, _, filt, info = line.rstrip("\r\n").split(
                "\t", 8
            )[:8]
            if not probe or probe == ".":
                raise ValueError("VCF record has no probe ID")
            yield probe, (ordinal, chrom, pos, ref, alts, filt, info)


def keyed_records(path):
    result = {}
    for probe, record in records(path):
        if probe in result:
            raise ValueError(f"Duplicate probe ID in VCF: {probe}")
        result[probe] = record
    return result


ALLELE_COLUMNS = (
    "probeset_id",
    "alt_index",
    "chrom",
    "pos",
    "ref",
    "alt",
    "hg19_record_number",
    "hg19_chrom",
    "hg19_pos",
    "hg19_ref",
    "hg19_alts",
    "hg19_allele_index",
    "lift_flip",
    "lift_swap",
    "lift_status",
)


def allele_rows(hg19, hg38):
    source = keyed_records(hg19)
    target = keyed_records(hg38)
    for probe in sorted(target):
        if probe not in source:
            raise ValueError(f"Lifted probe absent at hg19: {probe}")
        ordinal, src_chrom, src_pos, src_ref, src_alts, _, _ = source[probe]
        _, chrom, pos, ref, alts, _, info = target[probe]
        if alts == ".":
            continue
        flags = dict(
            item.split("=", 1) if "=" in item else (item, True)
            for item in info.split(";")
        )
        swap = int(flags.get("SWAP", 0))
        source_count = 1 if src_alts == "." else len(src_alts.split(",")) + 1
        target_count = len(alts.split(",")) + 1
        if swap == -1 and target_count == source_count + 1:
            indices = [None, *range(source_count)]
        elif 0 <= swap < source_count and source_count == target_count:
            indices = list(range(source_count))
            indices[0], indices[swap] = indices[swap], indices[0]
        else:
            raise ValueError(f"Unexpected SWAP or allele cardinality for {probe}")
        for i, alt in enumerate(alts.split(","), 1):
            yield (
                probe,
                i,
                chrom,
                pos,
                ref,
                alt,
                ordinal,
                src_chrom,
                src_pos,
                src_ref,
                src_alts,
                indices[i],
                str("FLIP" in flags).lower(),
                flags.get("SWAP", ""),
                "lifted",
            )


def collect(hg19, hg38, annotation, output):
    import sys

    sys.dont_write_bytecode = True
    from vendor_statements import COLUMNS, annotate

    with output_tsv(output) as out:
        out.writerow((*ALLELE_COLUMNS, *COLUMNS))
        out.writerows(annotate(allele_rows(hg19, hg38), annotation))


if __name__ == "__main__":
    collect(
        snakemake.input.hg19,
        snakemake.input.hg38,
        snakemake.input.annotation,
        snakemake.output.table,
    )
