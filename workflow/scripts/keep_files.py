"""Keep the files APT and SNPolisher write, under the workflow's qc/ folder.

The tools write into folders that the workflow marks temporary, and Snakemake
deletes such a folder once the last rule that reads it has run. The rules that
keep a tool's file (workflow/rules/keep.smk) name that folder as an input, so the
folder is still there when they copy from it.

A kept file keeps the tool's own name and format. A name that ends in .gz is
written with gzip, with no file name and a time of 0 in the gzip header, so a
rerun on the same input writes the same bytes. For the same reason the copies
leave out what records when a tool ran: APT's time line in a text file and the
guid line of the cluster models; otherwise a kept file holds the tool's bytes.

Standard library only, so the rules, which load it in the Snakemake process
(load_script in the Snakefile), and the unit tests can use it.
"""

import gzip
import os
import shutil
from pathlib import Path

# gzip's own default level.
GZIP_LEVEL = 6

# apt-format-result writes a record for each probe set that has no position in
# the annotation, with CHROM 2147483648, POS 0 and an INFO flag spelt
# UNKNOWNPOSITION by APT 2.10.2.x and UKNOWNPOSITION (sic) by 2.10.0.
# format_vcf (measured_ploidy.awk) drops every line that holds KNOWNPOSITION,
# the part both spellings share, and with it the flag's ##INFO header line.
UNKNOWN_POSITION_MARK = b"KNOWNPOSITION"

# A header line that holds the day the file was written. remove_timestamps
# drops it from the two VCFs the workflow delivers.
FILE_DATE = b"##fileDate="

# The header line in which APT writes the time a tool ran, such as
# "#%affymetrix-algorithm-param-apt-time-str=Mon Nov 30 23:50:10 2026". APT's
# report (AxiomGT1.report.txt) and SNPolisher's metrics.txt and
# Ps.performance.txt each hold one, and it is the only line in which two runs
# on the same CELs differ. So do the call, confidence and model matrices of
# apt-genotype-axiom and otv-caller.
APT_TIME = b"#%affymetrix-algorithm-param-apt-time-str="

# The header line of apt-genotype-axiom's cluster models
# (AxiomGT1.snp-posteriors.txt) that holds an id the tool draws afresh on each
# run, such as "#%guid=7dd547d6-7c9b-4b3a-126c-ac7eece4c158".
APT_GUID = b"#%guid="

def _write_atomically(dst, write):
    """Call write(raw) on a new file beside dst, then rename it to dst.

    A file at dst is then either complete or absent, never cut short. If dst
    ends in .gz, write() is given a gzip stream with a fixed header.
    """
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_name(dst.name + ".part")
    with open(part, "wb") as raw:
        if dst.suffix == ".gz":
            # filename="" leaves the name out of the header, and mtime=0 the
            # time, as `gzip -n` does.
            with gzip.GzipFile(
                filename="", mode="wb", compresslevel=GZIP_LEVEL, fileobj=raw, mtime=0
            ) as stream:
                write(stream)
        else:
            write(raw)
    os.replace(part, dst)


def keep(src, dst, drop_apt_time=False, drop_guid=False):
    """Copy the file src to dst, compressing it with gzip if dst ends in .gz.

    With drop_apt_time, APT's header line that holds the time the tool ran is
    left out, and with drop_guid the line that holds the run's guid; every
    other line is copied as it is. The file is read and written a block at a
    time, so a matrix of several GB takes little memory. Returns the number of
    lines left out.
    """
    if Path(src).suffix == ".gz":
        raise ValueError(f"{src} is compressed already; keep it under its own name")
    dropped = tuple(
        key for key, drop in ((APT_TIME, drop_apt_time), (APT_GUID, drop_guid)) if drop
    )
    n_dropped = 0

    def write(out):
        nonlocal n_dropped
        with open(src, "rb") as source:
            if dropped:
                # APT's header lines come first, each starting with "#". Copy
                # them less the lines named above, up to and including the
                # first line that is not one; the rest is copied as it is
                # below.
                for line in source:
                    if line.startswith(dropped):
                        n_dropped += 1
                    else:
                        out.write(line)
                    if not line.startswith(b"#"):
                        break
            shutil.copyfileobj(source, out, 1 << 20)

    _write_atomically(dst, write)
    return n_dropped


def keep_unknown_position_records(vcf, dst):
    """Write the records of apt-format-result's VCF that format_vcf drops.

    These are the records marked as having no position. The header comes with
    them, less its ##fileDate= line: the #CHROM line names the CEL file of each
    genotype column, and without the date a rerun writes the same bytes.
    Returns the number of records written.
    """
    n_records = 0

    def write(out):
        nonlocal n_records
        with open(vcf, "rb") as source:
            for line in source:
                if line.startswith(b"#"):
                    if not line.startswith(FILE_DATE):
                        out.write(line)
                elif UNKNOWN_POSITION_MARK in line:
                    out.write(line)
                    n_records += 1

    _write_atomically(dst, write)
    return n_records
