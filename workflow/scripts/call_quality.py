"""Give every genotype of apt-format-result's VCF the caller's confidence as FORMAT/GQ.

apt-format-result writes each genotype as GT alone, and its option to export
confidences does not reach the VCF. The caller writes a confidence for every
call in a matrix: APT's '#' header lines, a header row (probeset_id, then one
CEL file name per array), then one row per probe set with one value per array.
apt-genotype-axiom writes AxiomGT1.confidences.txt for every probe set, with
five decimals, and otv-caller writes OTV.confidences.txt for the probe sets it
calls again, without trailing zeros. The confidence is about 1 minus the
posterior probability of the assigned genotype cluster, so smaller is surer.

GQ is the Phred scale of that confidence, -10 log10(confidence) rounded to the
nearest integer, capped at 50: a confidence written as 0.00000 or 0.00001
gives 50, 0.0001 gives 40, 0.01 gives 20 and 0.15 gives 8. The exporter
writes a no call and the recall's off-target cluster as a missing genotype,
and a genotype with a missing allele has a missing GQ.

A record flagged OTV_RECALLED holds the recalled calls of a recovered probe
set, so it reads the recall's matrix; every other record reads the calling
step's. Each record is found by its probe set id (the ID column) and each
genotype by its CEL file name. A record, a CEL file or a value the matrix
does not hold stops the run with a message that names it. GT and every other
column of every record are written as they are read, in the same order.

The calling step's matrix is read once and held as one byte per genotype
(about 300 MB on 360 arrays and 836,000 probe sets), then the VCF is read and
written a record at a time. Standard library only.
"""

import gzip
import math
import sys

ID_COLUMN = "probeset_id"
CAP = 50
FLAG = "OTV_RECALLED"
HEADER_LINE = (
    "##FORMAT=<ID=GQ,Number=1,Type=Integer,Description=\"Genotype quality: "
    "the Phred scale of the genotype caller's confidence, -10 log10 of the "
    "confidence rounded to the nearest integer, capped at 50 because the "
    "caller writes the confidence to five decimals. Missing where the "
    "genotype is missing\">"
)


class QualityError(ValueError):
    """A record, an array or a value has no confidence to read."""


def phred(confidence):
    """Return the GQ of a confidence (a float from 0 to 1)."""
    if not 0 <= confidence <= 1:
        raise ValueError(confidence)
    if confidence == 0:
        return CAP
    return min(CAP, math.floor(-10 * math.log10(confidence) + 0.5))


class _Scale(dict):
    """Map a confidence as written to its GQ, computing each text once."""

    def __init__(self, path):
        super().__init__()
        self.path = path

    def __missing__(self, text):
        try:
            value = phred(float(text))
        except ValueError:
            raise QualityError(
                f"{self.path}: {text!r} is not a confidence from 0 to 1"
            ) from None
        self[text] = value
        return value


def _open_text(path):
    if str(path).endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8", newline="\n")
    return open(path, encoding="utf-8", newline="\n")


def _cel_name(column):
    return column.rpartition("/")[2]


class Confidences:
    """One confidence matrix, as the GQ of each probe set and CEL file."""

    def __init__(self, path):
        self.path = path
        scale = _Scale(path)
        rows = {}
        data = bytearray()
        with _open_text(path) as handle:
            for line in handle:
                if not line.startswith("#"):
                    break
            else:
                raise QualityError(f"{path} has no header row")
            header = line.rstrip("\n").split("\t")
            if header[0] != ID_COLUMN or len(header) < 2:
                raise QualityError(
                    f"{path}: the header row must be {ID_COLUMN} and one column "
                    f"per CEL file; found {header[:3]}"
                )
            cels = [_cel_name(c) for c in header[1:]]
            repeated = sorted({c for c in cels if cels.count(c) > 1})
            if repeated:
                raise QualityError(f"{path} names a CEL file twice: {', '.join(repeated)}")
            width = len(cels)
            for line in handle:
                probeset_id, _, row = line.rstrip("\n").partition("\t")
                values = row.split("\t")
                if len(values) != width:
                    raise QualityError(
                        f"{path}: {probeset_id} has {len(values)} values for "
                        f"{width} CEL files"
                    )
                if probeset_id in rows:
                    raise QualityError(f"{path} has two rows for {probeset_id}")
                rows[probeset_id] = len(rows)
                data.extend(map(scale.__getitem__, values))
        self.cels = cels
        self.width = width
        self.rows = rows
        self.data = data

    def columns(self, samples):
        """Return the matrix column of each VCF sample, or None if in the same order."""
        position = {cel: i for i, cel in enumerate(self.cels)}
        missing = [s for s in samples if _cel_name(s) not in position]
        if missing:
            raise QualityError(
                f"{self.path} has no column for the CEL files {', '.join(missing)}"
            )
        order = [position[_cel_name(s)] for s in samples]
        return None if order == list(range(self.width)) else order

    def row(self, probeset_id, order):
        """Return the GQ values of one probe set, in the VCF's sample order."""
        try:
            start = self.rows[probeset_id] * self.width
        except KeyError:
            raise QualityError(f"{self.path} has no row for {probeset_id}") from None
        values = self.data[start : start + self.width]
        return values if order is None else bytes(values[i] for i in order)


class _Fields(dict):
    """Map a GT text to its GT:GQ texts, one per GQ, computing each GT once.

    A GT with a missing allele maps to its text with a missing GQ at every GQ.
    """

    def __missing__(self, gt):
        if "." in gt:
            texts = [gt + ":."] * (CAP + 1)
        else:
            texts = [f"{gt}:{q}" for q in range(CAP + 1)]
        self[gt] = texts
        return texts


def _with_quality(genotypes, values, fields):
    return [fields[gt][q] for gt, q in zip(genotypes, values)]


def add_quality(vcf, out, confidences, recalled=None):
    """Write vcf to out with FORMAT GT:GQ; return counts of what was written.

    confidences is the calling step's matrix, recalled the recall's (None when
    the recall did not run). Every record of vcf must have FORMAT GT.
    """
    matrices = {False: confidences, True: recalled}
    orders = {}
    counts = {"n_records": 0, "n_records_recalled": 0, "n_gq": 0, "n_gq_missing": 0}
    declared = False
    texts = _Fields()
    with _open_text(vcf) as source, open(out, "w", encoding="utf-8", newline="\n") as sink:
        for line in source:
            if line.startswith("##"):
                if line.startswith("##FORMAT=<ID=GQ,"):
                    raise QualityError(f"{vcf} already declares FORMAT/GQ")
                sink.write(line)
                if line.startswith("##FORMAT=<ID=GT,"):
                    sink.write(HEADER_LINE + "\n")
                    declared = True
                continue
            if line.startswith("#CHROM"):
                if not declared:
                    sink.write(HEADER_LINE + "\n")
                samples = line.rstrip("\n").split("\t")[9:]
                for is_recalled, matrix in matrices.items():
                    if matrix is not None:
                        orders[is_recalled] = matrix.columns(samples)
                sink.write(line)
                continue
            fields = line.rstrip("\n").split("\t")
            if fields[8] != "GT":
                raise QualityError(
                    f"{vcf}: {fields[2]} has FORMAT {fields[8]}, not GT alone"
                )
            if len(fields) != 9 + len(samples):
                raise QualityError(
                    f"{vcf}: {fields[2]} has {len(fields) - 9} genotypes for "
                    f"{len(samples)} samples"
                )
            is_recalled = FLAG in fields[7].split(";")
            matrix = matrices[is_recalled]
            if matrix is None:
                raise QualityError(
                    f"{vcf}: {fields[2]} is flagged {FLAG}, and no confidences "
                    "of the recall were given"
                )
            values = matrix.row(fields[2], orders[is_recalled])
            genotypes = _with_quality(fields[9:], values, texts)
            n_missing = sum(1 for g in genotypes if g[-1] == ".")
            counts["n_records"] += 1
            counts["n_records_recalled"] += is_recalled
            counts["n_gq_missing"] += n_missing
            counts["n_gq"] += len(genotypes) - n_missing
            sink.write("\t".join(fields[:8] + ["GT:GQ"] + genotypes) + "\n")
    return counts


if __name__ == "__main__" and "snakemake" in globals():
    sys.dont_write_bytecode = True
    inputs = snakemake.input
    with open(snakemake.log[0], "w") as log:
        try:
            counts = add_quality(
                inputs.vcf,
                snakemake.output.vcf_file,
                Confidences(inputs.confidences),
                Confidences(inputs.recalled) if inputs.get("recalled") else None,
            )
        except QualityError as error:
            log.write(f"{error}\n")
            sys.exit(str(error))
        log.writelines(f"{name}\t{value}\n" for name, value in counts.items())
