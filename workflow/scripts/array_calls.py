"""List the calls the two steps give differently: qc/array_calls.genotyping.tsv.gz.

apt-genotype-axiom calls every probe set on every array and writes the calls as
a matrix, AxiomGT1.calls.txt: APT's '#' header lines, a header row
(probeset_id, then one CEL file name per array), then one row per probe set.
otv-caller then calls the probe sets of its list again from the same batch and
writes its own matrix of the same form, OTV.calls.txt, for the probe sets it
keeps. Each cell holds the tool's call code: -1 for no call, 0, 1 and 2 for
AA, AB and BB, and, in the OTV step's matrix only, -2 for a call in the
off-target variant cluster.

otv-caller's list is the first classification's OffTargetVariant class. The
VCFs' genotypes are the calling step's calls, but for the probe sets a second
classification of the recalled calls recommends, whose genotypes are the OTV
step's (-2 as missing). A confidence read by probe
set and array from one step's matrix describes that step's call. Where the OTV
step called the same array at the same probe set otherwise, the two steps'
matrices disagree, and this table lists each such call: one row per array and
probe set where the two codes differ, a no call at either step included, with
both codes as the tools wrote them. A call the OTV step gives alike, or never
gives, has no row, so where the two steps agree on every call the table has
its header and no row.

The rows are keyed by array_id and probeset_id, in that order and in byte
order. array_id is the id the sample sheet gives the array, the sample name of
the VCFs, read from the sample map the workflow writes (CEL file name, a tab,
array id). The matrices name an array by its CEL file name.

Both matrices are read as a stream, a row at a time. The OTV step writes its
rows in the calling step's order, a subset of them, so one pass over each
file pairs them; a row out of that order stops with an error. Only the changed
calls are held in memory, to be sorted.

Run by the rule collect_array_calls, the script writes the table, checks it
against the column dictionary with check_qc_tables.py and writes the counts
and any fault to the rule's log; a fault stops the rule. Standard library only.
"""

import csv
import gzip
import os
import sys
from pathlib import Path

COLUMNS = ["array_id", "probeset_id", "apt_call_raw", "otv_call_raw"]
ID_COLUMN = "probeset_id"
GZIP_LEVEL = 6


class MatrixError(ValueError):
    """The two call matrices, or the sample map, cannot be paired."""


def _open_text(path):
    if str(path).endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8", newline="\n")
    return open(path, encoding="utf-8", newline="\n")


def _rows(path):
    """Yield the CEL file names of a call matrix, then (probeset_id, row) per row.

    row is the text after the probe set id and its tab, without the line end.
    """
    with _open_text(path) as handle:
        for line in handle:
            if not line.startswith("#"):
                break
        else:
            raise MatrixError(f"{path} has no header row")
        header = line.rstrip("\n").split("\t")
        if header[0] != ID_COLUMN or len(header) < 2:
            raise MatrixError(
                f"{path}: the header row must be {ID_COLUMN} and one column per "
                f"CEL file; found {header[:3]}"
            )
        yield header[1:]
        for line in handle:
            probeset_id, _, row = line.rstrip("\n").partition("\t")
            yield probeset_id, row


def read_sample_map(path):
    """Return {CEL file name: array id} from the sample map (no header)."""
    with open(path, newline="", encoding="utf-8") as handle:
        return {
            fields[0]: fields[1]
            for fields in csv.reader(handle, delimiter="\t")
            if fields
        }


def _array_ids(path, cels, sample_map):
    repeated = sorted({c for c in cels if cels.count(c) > 1})
    if repeated:
        raise MatrixError(f"{path} names a CEL file twice: {', '.join(repeated)}")
    unknown = [c for c in cels if c not in sample_map]
    if unknown:
        raise MatrixError(
            f"{path} has CEL files with no array id in the sample map: "
            + ", ".join(unknown)
        )
    return [sample_map[c] for c in cels]


def changed_calls(apt_calls, otv_calls, sample_map):
    """Return the calls the two steps give differently, and counts of what was read.

    apt_calls and otv_calls are the two call matrices (plain or gzipped), and
    sample_map maps each CEL file name to its array id. Returns (rows, counts):
    rows is a list of (array_id, probeset_id, apt_call, otv_call), in key
    order, and counts holds n_probesets_apt, n_probesets_otv, n_arrays and
    n_changed.
    """
    apt = _rows(apt_calls)
    otv = _rows(otv_calls)
    apt_cels = next(apt)
    otv_cels = next(otv)
    array_ids = _array_ids(apt_calls, apt_cels, sample_map)
    _array_ids(otv_calls, otv_cels, sample_map)
    if sorted(otv_cels) != sorted(apt_cels):
        raise MatrixError(
            f"{otv_calls} and {apt_calls} name different CEL files: "
            + ", ".join(sorted(set(otv_cels) ^ set(apt_cels)))
        )
    # The OTV column of each calling-step column; the identity when the two
    # files list the arrays in one order, as the tools do.
    otv_position = {cel: i for i, cel in enumerate(otv_cels)}
    order = [otv_position[cel] for cel in apt_cels]
    same_order = order == list(range(len(order)))
    width = len(apt_cels)

    changes = []
    n_apt = n_otv = 0
    for probeset_id, otv_row in otv:
        n_otv += 1
        for apt_id, apt_row in apt:
            n_apt += 1
            if apt_id == probeset_id:
                break
        else:
            raise MatrixError(
                f"{otv_calls} row {n_otv} ({probeset_id}) is not in {apt_calls}, "
                "or not in its order"
            )
        # Most rows are the same text in both files.
        if same_order and otv_row == apt_row and apt_row.count("\t") + 1 == width:
            continue
        apt_codes = apt_row.split("\t")
        otv_codes = otv_row.split("\t")
        if len(apt_codes) != width or len(otv_codes) != width:
            raise MatrixError(
                f"{probeset_id}: {len(apt_codes)} calls in {apt_calls} and "
                f"{len(otv_codes)} in {otv_calls}, for {width} CEL files"
            )
        for j, apt_code in enumerate(apt_codes):
            otv_code = otv_codes[order[j]]
            if apt_code != otv_code:
                # One string object per code, shared by every row: on 360
                # arrays the OTV step changed 3.4 million calls.
                changes.append(
                    (array_ids[j], probeset_id, sys.intern(apt_code), sys.intern(otv_code))
                )
    n_apt += sum(1 for _ in apt)
    # Python orders strings by code point, which is the byte order of their
    # UTF-8 text, and no key is repeated, so this is byte order of the key.
    changes.sort()
    counts = {
        "n_probesets_apt": n_apt,
        "n_probesets_otv": n_otv,
        "n_arrays": width,
        "n_changed": len(changes),
    }
    return changes, counts


def write_table(rows, path):
    """Write the rows under the header as gzipped tab-separated text.

    The gzip header holds no file name and a time of 0, so a rerun on the same
    matrices writes the same bytes. The file is written beside path and renamed.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    with open(part, "wb") as raw:
        with gzip.GzipFile(
            filename="", mode="wb", compresslevel=GZIP_LEVEL, fileobj=raw, mtime=0
        ) as out:
            out.write(("\t".join(COLUMNS) + "\n").encode("utf-8"))
            for row in rows:
                out.write(("\t".join(row) + "\n").encode("utf-8"))
    os.replace(part, path)


def write_changed_calls(apt_calls, otv_calls, sample_map_path, table):
    """Write the table of changed calls; return the counts of changed_calls()."""
    rows, counts = changed_calls(apt_calls, otv_calls, read_sample_map(sample_map_path))
    write_table(rows, table)
    return counts


if __name__ == "__main__" and "snakemake" in globals():
    # Snakemake puts this folder on the module search path. No __pycache__
    # folder is written into workflow/, which consumers list as a DVC
    # dependency.
    sys.dont_write_bytecode = True
    from check_qc_tables import check_tables

    counts = write_changed_calls(
        snakemake.input.apt_calls,
        snakemake.input.otv_calls,
        snakemake.input.sample_map,
        snakemake.output.table,
    )
    faults = check_tables(snakemake.params.dictionary, [snakemake.output.table])
    with open(snakemake.log[0], "w") as log:
        log.writelines(f"{name}\t{value}\n" for name, value in counts.items())
        log.writelines(f"{fault}\n" for fault in faults)
    if faults:
        sys.exit("\n".join(faults))
