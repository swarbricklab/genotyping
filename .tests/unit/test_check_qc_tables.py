"""Tests of workflow/scripts/check_qc_tables.py on the made-up tables in data/qc/.

data/qc/qc_columns.tsv declares two tables and has the optional definition and
values columns. array_pairs.example is keyed by a symmetric pair of array ids.
Its relation column lists the words it allows, its relation_raw column keeps a
tool's NA, and n_called_1, n_called_2, plate_id_1 and plate_id_2 describe one
member each: they follow their member, and on some rows the _1 value sorts
after the _2 value. sites.example has an int key part, so 2 sorts before 10.

Each negative control changes one passing file in one way and must give
exactly one failure line, from its own check.

The script is loaded from its path, so this file needs nothing from
conftest.py. The four paths below are the only lines that depend on where a
repository keeps the script, its dictionary and the test data.
"""

import gzip
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "workflow" / "scripts" / "check_qc_tables.py"
REPO_DICTIONARY = REPO / "workflow" / "schemas" / "qc_columns.tsv"
DATA = Path(__file__).resolve().parent / "data" / "qc"

_spec = importlib.util.spec_from_file_location("check_qc_tables", SCRIPT)
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)

DICTIONARY = DATA / "qc_columns.tsv"
PAIRS = DATA / "array_pairs.example.tsv"
SITES = DATA / "sites.example.tsv"

# The words pandas' read_csv reads as a missing value by default, less the
# empty string. Listed here, not read from the script, so that a word dropped
# from the script fails its own test.
PANDAS_MISSING_WORDS = [
    "#N/A",
    "#N/A N/A",
    "#NA",
    "-1.#IND",
    "-1.#QNAN",
    "-NaN",
    "-nan",
    "1.#IND",
    "1.#QNAN",
    "<NA>",
    "N/A",
    "NA",
    "NULL",
    "NaN",
    "None",
    "n/a",
    "nan",
    "null",
]


def read(path):
    return [line.split("\t") for line in path.read_text().splitlines()]


def write(path, rows, end="\n"):
    path.write_bytes("".join("\t".join(row) + end for row in rows).encode("utf-8"))
    return path


def failures(tables, dictionary=DICTIONARY):
    return check.check_tables(str(dictionary), [str(t) for t in tables])


def column(rows, name):
    return rows[0].index(name)


# Passing tables


def test_made_up_tables_pass():
    assert failures([PAIRS, SITES]) == []


def test_member_columns_of_a_pair_are_not_compared():
    rows = read(PAIRS)
    for name in ("n_called", "plate_id"):
        first, second = column(rows, name + "_1"), column(rows, name + "_2")
        assert any(row[first] > row[second] for row in rows[1:])
    assert failures([PAIRS]) == []


def test_raw_column_keeps_the_tools_na():
    # relation_raw is of type category: its name, not its type, lets it keep NA.
    rows = read(PAIRS)
    assert [row[column(rows, "relation_raw")] for row in rows].count("NA") == 2
    assert failures([PAIRS]) == []


def test_equal_pair_passes(tmp_path):
    rows = read(PAIRS)
    rows[1][1] = rows[1][0]  # A01 and A01, still before A01 and A10
    assert failures([write(tmp_path / PAIRS.name, rows)]) == []


def test_negative_int_key_part_passes(tmp_path):
    rows = read(SITES)
    rows[1][1] = "-5"
    assert failures([write(tmp_path / SITES.name, rows)]) == []


def test_gzipped_table_passes(tmp_path):
    table = tmp_path / (PAIRS.name + ".gz")
    table.write_bytes(gzip.compress(PAIRS.read_bytes(), mtime=0))
    assert failures([table]) == []


def test_header_only_table_passes(tmp_path):
    assert failures([write(tmp_path / PAIRS.name, read(PAIRS)[:1])]) == []


@pytest.mark.parametrize(
    "kept", [[], ["definition"], ["values"]], ids=["nine", "definition", "values"]
)
def test_dictionary_with_fewer_optional_columns_passes(tmp_path, kept):
    rows = read(DICTIONARY)
    keep = list(range(9)) + [rows[0].index(name) for name in kept]
    rows = [[row[i] for i in keep] for row in rows]
    assert failures([PAIRS, SITES], write(tmp_path / DICTIONARY.name, rows)) == []


def test_repository_dictionary_has_an_allowed_header_and_reads_cleanly():
    header = REPO_DICTIONARY.read_text().splitlines()[0].split("\t")
    assert header[:9] == check.DICTIONARY_COLUMNS
    assert all(name in ("definition", "values") for name in header[9:])
    assert check.read_dictionary(str(REPO_DICTIONARY))[1] == []


# Negative controls on the pairs table: the edit, and a phrase of the one
# failure line it must give.


def repeat_a_key_row(rows):
    rows.insert(2, list(rows[1]))


def empty_a_key_value(rows):
    # The row is left out of the order check, so A10 after A02 is not reported.
    rows[2][0] = ""


def swap_the_key_columns(rows):
    for row in rows:
        row[0], row[1] = row[1], row[0]


def swap_two_rows(rows):
    rows[1], rows[2] = rows[2], rows[1]


def reverse_a_pair(rows):
    # B07 and B10 become B10 and B07; the rows stay in key order.
    rows[4][0], rows[4][1] = rows[4][1], rows[4][0]


def add_a_column(rows):
    rows[0].append("n_extra")
    for row in rows[1:]:
        row.append("1")


def repeat_a_column(rows):
    rows[0].append("n_sites")
    for row in rows[1:]:
        row.append("1")


def drop_a_column(rows):
    i = column(rows, "share_discordant")
    for row in rows:
        del row[i]


def drop_a_key_column(rows):
    for row in rows:
        del row[1]


def drop_a_field(rows):
    del rows[2][-1]


def word_outside_the_listed_values(rows):
    rows[1][column(rows, "relation")] = "sibling"


CONTROLS = [
    (
        repeat_a_key_row,
        "no key may be written on two rows; 1 of 5 rows break it, first at line 3",
    ),
    (
        empty_a_key_value,
        "no key value may be empty; 1 of 4 rows break it, first at line 3",
    ),
    (swap_the_key_columns, "the key columns must come first, in key_position order"),
    (
        swap_two_rows,
        "the rows must be in key order; 1 of 4 rows break it, first at line 3",
    ),
    (
        reverse_a_pair,
        "array_id_1 must sort before array_id_2 or equal it, in byte order; "
        "1 of 4 rows break it, first at line 5 (B10, B07)",
    ),
    (add_a_column, "columns missing from the dictionary: n_extra"),
    (repeat_a_column, "a column must be written once; repeated: n_sites"),
    (drop_a_column, "dictionary columns missing from the table: share_discordant"),
    (drop_a_key_column, "dictionary columns missing from the table: array_id_2"),
    (
        drop_a_field,
        "every row must have the 11 fields of the header; 1 of 4 rows break it",
    ),
    (
        word_outside_the_listed_values,
        "relation must hold duplicate, related or unrelated, or be empty; "
        "1 of 4 rows break it, first at line 2 (sibling)",
    ),
]


@pytest.mark.parametrize(
    "edit, expected", CONTROLS, ids=[c[0].__name__ for c in CONTROLS]
)
def test_negative_control_fails_one_check(tmp_path, edit, expected):
    rows = read(PAIRS)
    edit(rows)
    found = failures([write(tmp_path / PAIRS.name, rows)])
    assert len(found) == 1, found
    assert expected in found[0]


@pytest.mark.parametrize("word", PANDAS_MISSING_WORDS)
def test_missing_value_word_fails(tmp_path, word):
    rows = read(PAIRS)
    rows[1][column(rows, "n_sites")] = word
    found = failures([write(tmp_path / PAIRS.name, rows)])
    assert len(found) == 1, found
    assert "n_sites must not hold a missing-value word" in found[0]
    assert f"first at line 2 ({word})" in found[0]


@pytest.mark.parametrize(
    "name", ["share_discordant", "relation", "plate_id_1", "n_called_2"]
)
def test_missing_value_word_fails_in_every_type_of_column(tmp_path, name):
    rows = read(PAIRS)
    rows[1][column(rows, name)] = "NA"
    found = failures([write(tmp_path / PAIRS.name, rows)])
    assert len(found) == 1, found
    assert f"{name} must not hold a missing-value word" in found[0]


def pairs_with_a_bool_column(tmp_path):
    """The pair table with a bool column, same_plate, and a dictionary that lists it."""
    dictionary = read(DICTIONARY)
    like = next(row for row in dictionary if row[1] == "plate_id_2")
    dictionary.append([like[0], "same_plate", "", "bool"] + like[4:])
    rows = read(PAIRS)
    first, second = column(rows, "plate_id_1"), column(rows, "plate_id_2")
    rows[0].append("same_plate")
    for row in rows[1:]:
        row.append("true" if row[first] == row[second] else "false")
    return rows, write(tmp_path / DICTIONARY.name, dictionary)


def test_table_with_a_bool_column_passes(tmp_path):
    rows, dictionary = pairs_with_a_bool_column(tmp_path)
    assert failures([write(tmp_path / PAIRS.name, rows)], dictionary) == []


@pytest.mark.parametrize(
    "name, kind, value",
    [
        ("n_sites", "int", "many"),
        ("n_sites", "int", "3.5"),
        ("n_sites", "int", "007"),
        ("n_sites", "int", "+3"),
        ("share_discordant", "float", "inf"),
        ("share_discordant", "float", "half"),
        ("share_discordant", "float", "0,5"),
        ("share_discordant", "float", " 0.5"),
        ("same_plate", "bool", "True"),
        ("same_plate", "bool", "1"),
        ("same_plate", "bool", "yes"),
    ],
)
def test_value_of_another_type_fails(tmp_path, name, kind, value):
    rows, dictionary = pairs_with_a_bool_column(tmp_path)
    rows[1][column(rows, name)] = value
    found = failures([write(tmp_path / PAIRS.name, rows)], dictionary)
    assert len(found) == 1
    assert f"{name} is of type {kind} and must hold" in found[0]
    assert f"1 of 4 rows break it, first at line 2 ({value})" in found[0]


@pytest.mark.parametrize(
    "name, value",
    [
        ("n_sites", "0"),
        ("n_sites", "-4"),
        ("share_discordant", "3"),
        ("share_discordant", "-0.5"),
        ("share_discordant", ".5"),
        ("share_discordant", "1e-05"),
        ("share_discordant", "2.5E+3"),
        ("share_discordant", ""),
        ("same_plate", ""),
    ],
)
def test_value_of_the_declared_type_passes(tmp_path, name, value):
    rows, dictionary = pairs_with_a_bool_column(tmp_path)
    rows[1][column(rows, name)] = value
    assert failures([write(tmp_path / PAIRS.name, rows)], dictionary) == []


def test_raw_column_of_a_number_type_keeps_the_tools_na(tmp_path):
    # A _raw column copies a tool's value, so NA stays, and any other word fails.
    dictionary = read(DICTIONARY)
    for row in dictionary:
        if row[1] == "n_sites":
            row[1] = "n_sites_raw"
    dictionary = write(tmp_path / DICTIONARY.name, dictionary)
    rows = read(PAIRS)
    rows[0][column(rows, "n_sites")] = "n_sites_raw"
    rows[1][column(rows, "n_sites_raw")] = "NA"
    assert failures([write(tmp_path / PAIRS.name, rows)], dictionary) == []
    rows[1][column(rows, "n_sites_raw")] = "many"
    found = failures([write(tmp_path / PAIRS.name, rows)], dictionary)
    assert len(found) == 1 and "n_sites_raw is of type int" in found[0]


def test_failure_counts_the_rows_and_names_the_first(tmp_path):
    rows = read(PAIRS)
    rows[2][column(rows, "n_sites")] = "nan"
    rows[4][column(rows, "n_sites")] = "NA"
    found = failures([write(tmp_path / PAIRS.name, rows)])
    assert len(found) == 1, found
    assert found[0].endswith("2 of 4 rows break it, first at line 3 (nan)")


def test_windows_line_ends_fail_once(tmp_path):
    table = write(tmp_path / PAIRS.name, read(PAIRS), end="\r\n")
    assert failures([table]) == [f"{table}: {check.WINDOWS_LINE_ENDS}"]


def test_one_windows_line_end_fails_once(tmp_path):
    table = tmp_path / PAIRS.name
    table.write_text(PAIRS.read_text().replace("\nA02", "\r\nA02"))
    found = failures([table])
    assert len(found) == 1, found
    assert "every line must end in a line feed alone; 1 of 4 rows break it" in found[0]


# Negative controls on the sites table


def test_int_key_sorted_as_text_fails(tmp_path):
    # C locale text order puts 10 before 2; an int key part sorts as a number.
    rows = read(SITES)
    rows[2], rows[3] = rows[3], rows[2]
    found = failures([write(tmp_path / SITES.name, rows)])
    assert len(found) == 1, found
    assert (
        "the rows must be in key order; 1 of 3 rows break it, first at line 4 (chr2, 2)"
        in found[0]
    )


def test_text_key_sorted_as_numbers_fails(tmp_path):
    # chr10 sorts before chr2 in byte order, so chr2 first is out of order.
    rows = read(SITES)
    rows[1:] = [rows[2], rows[3], rows[1]]
    found = failures([write(tmp_path / SITES.name, rows)])
    assert len(found) == 1, found
    assert (
        "the rows must be in key order; 1 of 3 rows break it, first at line 4 (chr10, 5)"
        in found[0]
    )


# 02 beside 2 is one number written as two keys. \u0661\u0660 is 10 in
# Arabic-Indic digits, which Python's int() reads.
@pytest.mark.parametrize(
    "spelling",
    ["2a", "02", "010", " 10", "10 ", "+10", "1_0", "10.0", "-0", "\u0661\u0660"],
)
def test_int_key_that_is_not_an_integer_fails(tmp_path, spelling):
    rows = read(SITES)
    rows[3][1] = spelling
    found = failures([write(tmp_path / SITES.name, rows)])
    assert len(found) == 1, found
    assert (
        "a key column of type int must hold integers, written with no plus sign, "
        "space or leading zero; 1 of 3 rows break it, first at line 4" in found[0]
    )


# Faults of the file itself


@pytest.mark.parametrize(
    "name, expected",
    [
        ("array_pairs.example.csv", "the file name must end in .tsv or .tsv.gz"),
        ("other.example.tsv", "table other.example must have rows in the dictionary"),
    ],
)
def test_table_name_must_match_the_dictionary(tmp_path, name, expected):
    found = failures([write(tmp_path / name, read(PAIRS))])
    assert len(found) == 1, found
    assert expected in found[0]


def test_empty_table_fails(tmp_path):
    table = tmp_path / PAIRS.name
    table.write_bytes(b"")
    assert failures([table]) == [
        f"{table}: the file is empty; its first line must be the header"
    ]


def test_table_not_in_utf8_fails(tmp_path):
    table = tmp_path / PAIRS.name
    table.write_bytes(PAIRS.read_bytes().replace(b"P2", b"P\xeb"))
    found = failures([table])
    assert len(found) == 1, found
    assert "the file must be UTF-8 text" in found[0]


@pytest.mark.parametrize("problem", ["not gzip", "no such file"])
def test_unreadable_table_fails(tmp_path, problem):
    table = tmp_path / (PAIRS.name + ".gz")
    if problem == "not gzip":
        table.write_bytes(PAIRS.read_bytes())
    found = failures([table])
    assert len(found) == 1, found
    assert "the file cannot be read" in found[0]


# Negative controls on the dictionary. Rows 1 to 11 declare array_pairs.example
# (row 2 is array_id_2, row 3 n_sites, row 7 relation_raw) and rows 12 to 14
# sites.example. Column 10 is values.


def type_raw(rows):
    rows[7][3] = "raw"


def column_listed_twice(rows):
    rows.append(list(rows[3]))


def gap_in_key_positions(rows):
    rows[2][2] = "3"


def repeated_key_position(rows):
    rows[2][2] = "1"


def no_key_declared(rows):
    rows[12][2] = ""
    rows[13][2] = ""


def header_column_missing(rows):
    for row in rows:
        del row[8]


def header_column_unknown(rows):
    rows[0].append("notes")
    for row in rows[1:]:
        row.append("")


def header_columns_out_of_order(rows):
    for row in rows:
        row[3], row[4] = row[4], row[3]


def header_column_repeated(rows):
    rows[0].append("values")
    for row in rows[1:]:
        row.append("")


def row_missing_a_field(rows):
    del rows[5][-1]


def table_name_without_a_module(rows):
    for row in rows[12:]:
        row[0] = "sites"


def table_name_with_capitals(rows):
    for row in rows[12:]:
        row[0] = "Sites.example"


def table_name_with_four_parts(rows):
    for row in rows[12:]:
        row[0] = "sites.example.by_chrom.extra"


def empty_column_name(rows):
    rows[14][1] = ""


def values_on_an_int_column(rows):
    rows[3][10] = "0|1"


DICTIONARY_CONTROLS = [
    (
        type_raw,
        "type of array_pairs.example relation_raw must be one of id, int, float, "
        "bool, category; found 'raw'",
    ),
    (column_listed_twice, "array_pairs.example n_sites is listed twice"),
    (gap_in_key_positions, "must run from 1 to 2 without gaps or repeats; found 1, 3"),
    (
        repeated_key_position,
        "must run from 1 to 2 without gaps or repeats; found 1, 1",
    ),
    (no_key_declared, "sites.example must declare its key columns"),
    (header_column_missing, "the header must be table, column"),
    (header_column_unknown, "the header must be table, column"),
    (header_columns_out_of_order, "the header must be table, column"),
    (header_column_repeated, "the header must be table, column"),
    (row_missing_a_field, "10 fields where the header has 11"),
    (table_name_without_a_module, "the table name 'sites' must be <unit>.<module>"),
    (table_name_with_capitals, "the table name 'Sites.example' must be"),
    (table_name_with_four_parts, "the table name 'sites.example.by_chrom.extra'"),
    (empty_column_name, "table and column must not be empty"),
    (
        values_on_an_int_column,
        "values are listed for array_pairs.example n_sites, which is not of type "
        "category",
    ),
]


@pytest.mark.parametrize(
    "edit, expected",
    DICTIONARY_CONTROLS,
    ids=[c[0].__name__ for c in DICTIONARY_CONTROLS],
)
def test_dictionary_control_fails_one_check(tmp_path, edit, expected):
    rows = read(DICTIONARY)
    edit(rows)
    found = failures([PAIRS, SITES], write(tmp_path / DICTIONARY.name, rows))
    assert len(found) == 1, found
    assert expected in found[0]


@pytest.mark.parametrize("position", ["second", "0", "02", "+2", " 2", "\u00b2"])
def test_dictionary_key_position_must_be_a_whole_number(tmp_path, position):
    # The fault is reported on its row only, not again as a key that starts at 2.
    rows = read(DICTIONARY)
    rows[1][2] = position
    found = failures([PAIRS, SITES], write(tmp_path / DICTIONARY.name, rows))
    assert len(found) == 1, found
    assert "key_position of array_pairs.example array_id_1 must be empty" in found[0]


def test_dictionary_with_windows_line_ends_fails_once(tmp_path):
    dictionary = write(tmp_path / DICTIONARY.name, read(DICTIONARY), end="\r\n")
    assert failures([PAIRS, SITES], dictionary) == [
        f"{dictionary}: {check.WINDOWS_LINE_ENDS}"
    ]


def test_dictionary_row_with_a_windows_line_end_fails_once(tmp_path):
    dictionary = tmp_path / DICTIONARY.name
    dictionary.write_text(
        DICTIONARY.read_text().replace("\nsites.example\tpos", "\r\nsites.example\tpos")
    )
    found = failures([PAIRS, SITES], dictionary)
    assert found == [f"{dictionary} line 13: must end in a line feed alone"]


def test_empty_dictionary_fails(tmp_path):
    dictionary = tmp_path / DICTIONARY.name
    dictionary.write_bytes(b"")
    found = failures([PAIRS, SITES], dictionary)
    assert len(found) == 1, found
    assert "the dictionary is empty" in found[0]


def test_dictionary_not_in_utf8_fails(tmp_path):
    dictionary = tmp_path / DICTIONARY.name
    dictionary.write_bytes(
        DICTIONARY.read_bytes().replace(b"chromosome", b"chromosom\xe9")
    )
    found = failures([PAIRS, SITES], dictionary)
    assert len(found) == 1, found
    assert "the file must be UTF-8 text" in found[0]


# The command


def run_command(*tables):
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--dictionary", str(DICTIONARY)]
        + [str(t) for t in tables],
        capture_output=True,
        text=True,
    )


def test_command_passes():
    result = run_command(PAIRS, SITES)
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("2 tables checked against")


def test_command_prints_one_line_per_failure(tmp_path):
    rows = read(PAIRS)
    repeat_a_key_row(rows)
    rows[1][column(rows, "n_sites")] = "NA"
    result = run_command(write(tmp_path / PAIRS.name, rows), SITES)
    assert result.returncode == 1
    lines = result.stderr.splitlines()
    assert len(lines) == 2, lines
    assert "no key may be written on two rows" in lines[0]
    assert "n_sites must not hold a missing-value word" in lines[1]
