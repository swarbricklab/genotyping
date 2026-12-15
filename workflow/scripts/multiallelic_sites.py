"""Set aside the records that name no reference allele, and flag multi-allelic sites.

At 615 disease positions the array tests every pair of the four bases, each
pair with its own probe set. A pair that leaves out the reference base cannot
show it: where the reference is G, the A/T probe set calls a G/G array A/A.
The vendor's annotation gives such a probe set no reference allele, and
apt-format-result writes its REF as N. Those records go to a file of their own.

Every other record at a position where the annotation tests more than one
alternate allele is flagged MULTIALLELIC: its probe set sees one of them.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

FLAG = "MULTIALLELIC"
HEADER_LINE = (
    f"##INFO=<ID={FLAG},Number=0,Type=Flag,Description=\"The array tests more "
    "than one alternate allele at this position, each with its own probe set; "
    "this record cannot show the others\">\n"
)
MULTIALLELIC = """
    SELECT ProbeSet_ID FROM Annotations JOIN (
        SELECT Chr_id AS chrom, Start AS pos FROM Annotations
        WHERE Ref_Allele != '.' GROUP BY Chr_id, Start
        HAVING COUNT(DISTINCT Ref_Allele || '>' || Alt_Allele) > 1
    ) ON Chr_id = chrom AND Start = pos"""


def multiallelic_probesets(annotation):
    uri = Path(annotation).resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        return {probe for (probe,) in db.execute(MULTIALLELIC)}


def split(vcf, flagged, kept, set_aside):
    """Write vcf to kept, with the flag, and its records with REF N to set_aside.

    Returns the number of records flagged and set aside.
    """
    n_flagged = n_aside = 0
    with open(vcf) as source, open(kept, "w") as out, open(set_aside, "w") as aside:
        for line in source:
            if line.startswith("#"):
                if line.startswith("#CHROM"):
                    out.write(HEADER_LINE)
                if not line.startswith("##fileDate="):
                    aside.write(line)
                out.write(line)
                continue
            fields = line.split("\t", 8)
            # A probe set with no position has REF N too; format_vcf drops it.
            if fields[3] == "N" and "KNOWNPOSITION" not in fields[7]:
                aside.write(line)
                n_aside += 1
                continue
            if fields[2] in flagged:
                fields[7] = FLAG if fields[7] == "." else f"{fields[7]};{FLAG}"
                line = "\t".join(fields)
                n_flagged += 1
            out.write(line)
    return n_flagged, n_aside


if __name__ == "__main__":
    n_flagged, n_aside = split(
        snakemake.input.vcf,
        multiallelic_probesets(snakemake.input.annotation),
        snakemake.output.vcf_file,
        snakemake.output.no_reference,
    )
    with open(snakemake.log[0], "w") as log:
        print(f"flagged {FLAG}\t{n_flagged}", file=log)
        print(f"no reference allele\t{n_aside}", file=log)
