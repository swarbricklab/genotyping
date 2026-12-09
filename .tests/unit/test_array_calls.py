"""The table of the calls the OTV step changed lists every such call and nothing else.

workflow/scripts/array_calls.py pairs apt-genotype-axiom's call matrix with
otv-caller's, row by row, and writes one row per array and probe set whose two
codes differ: qc/array_calls.genotyping.tsv.gz, keyed by array_id and
probeset_id in byte order. The made-up matrices in data/apt/ hold three
arrays and five probe sets:

    calling step        a9   B2   a10       OTV step     a9   B2   a10
    AFFX-KIT-01          0    1    2        (not called again)
    AX-9                 0    1   -1        AX-9          1    1    0
    AX-10                2    2    1        AX-10         1   -2    1
    AX-11                1    0    0        AX-11         1    0    0
    AX-12               -1    1    2        AX-12        -1   -1    2

so five calls changed: a no call at the calling step that the OTV step
called (a10 at AX-9), a call moved to the off-target cluster (B2 at AX-10), a
call the OTV step could not make (B2 at AX-12), and two calls of a9. A no call
at both steps (a9 at AX-12) and every unchanged call have no row.
"""

import gzip
import runpy
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from array_calls import (
    COLUMNS,
    MatrixError,
    changed_calls,
    read_sample_map,
    write_changed_calls,
    write_table,
)
from check_qc_tables import check_tables
from keep_files import keep

DATA = Path(__file__).parent / "data" / "apt"
APT_CALLS = DATA / "AxiomGT1.calls.txt"
OTV_CALLS = DATA / "OTV.calls.txt"
SAMPLE_MAP = DATA / "sample_map.txt"
WORKFLOW = Path(__file__).resolve().parents[2] / "workflow"
DICTIONARY = WORKFLOW / "schemas" / "qc_columns.tsv"
SCRIPT = WORKFLOW / "scripts" / "array_calls.py"
TABLE = "array_calls.genotyping.tsv.gz"

# In byte order: upper-case B before lower-case a, a10 before a9, AX-10 before AX-9.
EXPECTED = [
    ("B2", "AX-10", "2", "-2"),
    ("B2", "AX-12", "1", "-1"),
    ("a10", "AX-9", "-1", "0"),
    ("a9", "AX-10", "2", "1"),
    ("a9", "AX-9", "0", "1"),
]


def table_rows(path):
    lines = gzip.decompress(Path(path).read_bytes()).decode().splitlines()
    return lines[0].split("\t"), [tuple(line.split("\t")) for line in lines[1:]]


def write_matrix(path, header, rows, comment="#%affymetrix-algorithm-param-apt-version=2.10.0"):
    with open(path, "w") as out:
        out.write(comment + "\n")
        out.write("\t".join(header) + "\n")
        for row in rows:
            out.write("\t".join(row) + "\n")
    return path


def matrix(path):
    """Return the header row and the rows of a made-up matrix, less its '#' lines."""
    lines = [line.split("\t") for line in Path(path).read_text().splitlines() if not line.startswith("#")]
    return lines[0], lines[1:]


def test_every_changed_call_has_one_row_and_nothing_else_has_one():
    rows, counts = changed_calls(APT_CALLS, OTV_CALLS, read_sample_map(SAMPLE_MAP))

    assert rows == EXPECTED
    assert counts == {"n_probesets_apt": 5, "n_probesets_otv": 4, "n_arrays": 3, "n_changed": 5}


def test_the_written_table_passes_the_check_against_the_dictionary(tmp_path):
    counts = write_changed_calls(APT_CALLS, OTV_CALLS, SAMPLE_MAP, tmp_path / TABLE)

    header, rows = table_rows(tmp_path / TABLE)
    assert header == COLUMNS == ["array_id", "probeset_id", "apt_call_raw", "otv_call_raw"]
    assert rows == EXPECTED
    assert counts["n_changed"] == 5
    assert check_tables(DICTIONARY, [tmp_path / TABLE]) == []


def test_steps_that_agree_give_a_header_only_table_that_passes_the_check(tmp_path):
    # Where the OTV step gives every call as the calling step does, the table
    # has its header and no row, and it is still a valid table.
    header, rows = matrix(APT_CALLS)
    otv = write_matrix(tmp_path / "OTV.calls.txt", header, rows[1:])

    counts = write_changed_calls(APT_CALLS, otv, SAMPLE_MAP, tmp_path / TABLE)

    assert counts == {"n_probesets_apt": 5, "n_probesets_otv": 4, "n_arrays": 3, "n_changed": 0}
    assert gzip.decompress((tmp_path / TABLE).read_bytes()) == b"array_id\tprobeset_id\tapt_call_raw\totv_call_raw\n"
    assert check_tables(DICTIONARY, [tmp_path / TABLE]) == []


def test_the_check_sees_rows_out_of_key_order(tmp_path):
    # Negative control: the same rows in the matrices' order (a9 first, AX-9
    # before AX-10) break the row order rule.
    write_table(sorted(EXPECTED, key=lambda r: (r[0] != "a9", r[1] != "AX-9")), tmp_path / TABLE)

    failures = check_tables(DICTIONARY, [tmp_path / TABLE])
    assert len(failures) == 1 and "the rows must be in key order" in failures[0]


def test_the_check_sees_a_code_the_dictionary_does_not_list(tmp_path):
    # Negative control: a code outside the tools' codes is reported.
    write_table([("B2", "AX-10", "2", "3")], tmp_path / TABLE)

    failures = check_tables(DICTIONARY, [tmp_path / TABLE])
    assert len(failures) == 1 and "otv_call_raw must hold -2, -1, 0, 1 or 2" in failures[0]


def test_the_table_is_the_same_bytes_from_the_kept_gzip_copies(tmp_path):
    # The rule reads the kept copies, gzipped and less APT's time line.
    keep(APT_CALLS, tmp_path / "AxiomGT1.calls.txt.gz", drop_apt_time=True)
    keep(OTV_CALLS, tmp_path / "OTV.calls.txt.gz", drop_apt_time=True)

    write_changed_calls(APT_CALLS, OTV_CALLS, SAMPLE_MAP, tmp_path / "plain" / TABLE)
    write_changed_calls(
        tmp_path / "AxiomGT1.calls.txt.gz", tmp_path / "OTV.calls.txt.gz", SAMPLE_MAP, tmp_path / "kept" / TABLE
    )

    assert (tmp_path / "plain" / TABLE).read_bytes() == (tmp_path / "kept" / TABLE).read_bytes()


def test_a_rerun_writes_the_same_bytes_with_no_name_or_time(tmp_path):
    write_changed_calls(APT_CALLS, OTV_CALLS, SAMPLE_MAP, tmp_path / "first" / TABLE)
    write_changed_calls(APT_CALLS, OTV_CALLS, SAMPLE_MAP, tmp_path / "second" / TABLE)

    data = (tmp_path / "first" / TABLE).read_bytes()
    assert data == (tmp_path / "second" / TABLE).read_bytes()
    # gzip header: flags byte 3 (no FNAME bit) and the time field, bytes 4 to 7.
    assert data[3] & 0x08 == 0 and data[4:8] == b"\0\0\0\0"
    assert [p.name for p in (tmp_path / "first").iterdir()] == [TABLE]


def run_as_the_rule(tmp_path, dictionary):
    """Run array_calls.py as the rule's script: directive does, with a stand-in snakemake object."""
    rule = SimpleNamespace(
        input=SimpleNamespace(apt_calls=str(APT_CALLS), otv_calls=str(OTV_CALLS), sample_map=str(SAMPLE_MAP)),
        output=SimpleNamespace(table=str(tmp_path / TABLE)),
        params=SimpleNamespace(dictionary=str(dictionary)),
        log=[str(tmp_path / "collect_array_calls.log")],
    )
    runpy.run_path(str(SCRIPT), init_globals={"snakemake": rule}, run_name="__main__")


def test_the_rule_writes_the_table_and_its_counts(tmp_path):
    run_as_the_rule(tmp_path, DICTIONARY)

    assert table_rows(tmp_path / TABLE)[1] == EXPECTED
    assert (tmp_path / "collect_array_calls.log").read_text() == (
        "n_probesets_apt\t5\nn_probesets_otv\t4\nn_arrays\t3\nn_changed\t5\n"
    )


def test_the_rule_stops_on_a_fault_of_the_table(tmp_path):
    # Negative control: a dictionary in which the table lacks a column.
    dictionary = tmp_path / "qc_columns.tsv"
    dictionary.write_text("".join(line for line in DICTIONARY.read_text().splitlines(True) if "\totv_call_raw\t" not in line))

    with pytest.raises(SystemExit, match="columns missing from the dictionary: otv_call_raw"):
        run_as_the_rule(tmp_path, dictionary)
    assert "columns missing from the dictionary" in (tmp_path / "collect_array_calls.log").read_text()


def test_the_otv_step_columns_in_another_order_give_the_same_rows(tmp_path):
    header, rows = matrix(OTV_CALLS)
    order = [0, 3, 1, 2]
    otv = write_matrix(tmp_path / "OTV.calls.txt", [header[i] for i in order], [[r[i] for i in order] for r in rows])

    assert changed_calls(APT_CALLS, otv, read_sample_map(SAMPLE_MAP))[0] == EXPECTED


def test_a_column_with_no_array_id_stops(tmp_path):
    # Negative control: a CEL file the sample map does not name.
    sample_map = tmp_path / "sample_map.txt"
    sample_map.write_text("array_a9.CEL\ta9\narray_a10.CEL\ta10\n")

    with pytest.raises(MatrixError, match="no array id in the sample map: array_B2.CEL"):
        changed_calls(APT_CALLS, OTV_CALLS, read_sample_map(sample_map))


def test_rows_out_of_the_calling_steps_order_stop(tmp_path):
    # Negative control: the OTV step's rows must follow the calling step's,
    # since one pass over each file pairs them.
    header, rows = matrix(OTV_CALLS)
    otv = write_matrix(tmp_path / "OTV.calls.txt", header, [rows[1], rows[0], *rows[2:]])

    with pytest.raises(MatrixError, match=r"row 2 \(AX-9\) is not in .*, or not in its order"):
        changed_calls(APT_CALLS, otv, read_sample_map(SAMPLE_MAP))


def test_a_probe_set_the_calling_step_lacks_stops(tmp_path):
    header, rows = matrix(OTV_CALLS)
    otv = write_matrix(tmp_path / "OTV.calls.txt", header, [*rows, ["AX-99", "0", "0", "0"]])

    with pytest.raises(MatrixError, match=r"\(AX-99\) is not in"):
        changed_calls(APT_CALLS, otv, read_sample_map(SAMPLE_MAP))


def test_matrices_of_different_arrays_stop(tmp_path):
    header, rows = matrix(OTV_CALLS)
    otv = write_matrix(tmp_path / "OTV.calls.txt", [*header[:3], "array_x.CEL"], rows)
    sample_map = tmp_path / "sample_map.txt"
    shutil.copy(SAMPLE_MAP, sample_map)
    with open(sample_map, "a") as out:
        out.write("array_x.CEL\tx\n")

    with pytest.raises(MatrixError, match="name different CEL files: array_a10.CEL, array_x.CEL"):
        changed_calls(APT_CALLS, otv, read_sample_map(sample_map))


def test_a_row_of_the_wrong_width_stops(tmp_path):
    header, rows = matrix(OTV_CALLS)
    otv = write_matrix(tmp_path / "OTV.calls.txt", header, [rows[0][:3], *rows[1:]])

    with pytest.raises(MatrixError, match="AX-9: 3 calls in .* and 2 in"):
        changed_calls(APT_CALLS, otv, read_sample_map(SAMPLE_MAP))


def test_equal_truncated_rows_stop(tmp_path):
    header, rows = matrix(OTV_CALLS)
    calls = write_matrix(tmp_path / "calls.txt", header, [rows[0][:-1]])
    with pytest.raises(MatrixError, match="2 calls in .*for 3 CEL files"):
        changed_calls(calls, calls, read_sample_map(SAMPLE_MAP))
