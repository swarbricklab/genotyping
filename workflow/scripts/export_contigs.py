"""Write APT's numeric contig dictionary and verify both rCRS references."""

import hashlib

RCRS_MD5 = "c68f52674c9fb33aef52dcf399755519"
CODES = {"chr" + str(i): i for i in range(1, 23)}
CODES.update(chrX=24, chrY=25, chrMT=26)


def index(path):
    with open(path) as source:
        return {row[0]: row for row in (line.rstrip().split("\t") for line in source)}


def check_rcrs(fasta, entries, contig):
    if contig not in entries:
        raise ValueError(f"{fasta} lacks the required rCRS contig {contig}")
    _, size, offset, bases, width, *_ = entries[contig]
    size, offset, bases, width = map(int, (size, offset, bases, width))
    if size != 16569:
        raise ValueError(f"Wrong length for {fasta} {contig}: {size}")
    with open(fasta, "rb") as handle:
        handle.seek(offset)
        nbytes = size + (size - 1) // bases * (width - bases)
        seq = b"".join(handle.read(nbytes).splitlines()).upper()
    if hashlib.md5(seq).hexdigest() != RCRS_MD5:
        raise ValueError(f"{fasta} {contig} differs from rCRS")


def write_contigs(source, source_fai, target, target_fai, output):
    entries = index(source_fai)
    check_rcrs(source, entries, "chrMT")
    check_rcrs(target, index(target_fai), "chrM")
    with open(output, "w") as dest:
        for name, code in CODES.items():
            print(code, *entries[name][1:], sep="\t", file=dest)


if __name__ == "__main__":
    write_contigs(*snakemake.input, snakemake.output[0])
