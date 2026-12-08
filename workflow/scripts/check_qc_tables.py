#!/usr/bin/env python3
"""Check QC tables against the column dictionary.

A QC table is a tab-separated file named <table>.tsv or <table>.tsv.gz, where
<table> is the table's name in the dictionary: <unit>.<module>, or
<unit>.<module>.<topic> for a second table on the same key, in lower-case
letters, digits and underscores. The file is UTF-8 text, its first line is the
header, every line ends in a line feed with no carriage return, and a missing
value is the empty string.

The dictionary, workflow/schemas/qc_columns.tsv, has one row per table and
column. Its header is table, column, key_position, type, unit, numerator,
denominator, blind_to and written_by, in that order, and it may go on with
definition (one sentence of free text) and values (the allowed words of a
category column, separated by |). key_position is 1, 2, ... for the key
columns of a table and empty for the others. type is one of id, int, float,
bool and category. A column that copies a tool's or a file's value unchanged
has a name that ends in _raw, and it may keep a missing-value word the tool
wrote, such as NA.

The dictionary is checked first, and the tables only when it has no fault.
Each fault in the dictionary gives one line:

- the header, and the line ends;
- each row: its number of fields, a table name of the form above, a column
  name, the type, the key_position, values given for a category column only,
  and each table and column listed once;
- each table: a key is declared, and its key positions run from 1 with no gap
  or repeat.

Each table is checked for these points, and each fault gives one line:

1. File: the name ends in .tsv or .tsv.gz and names a table of the
   dictionary, the file is UTF-8 text with a header line, and every line ends
   in a line feed with no carriage return.
2. Columns: the table has every column the dictionary gives it and no other,
   and names each once.
3. Key columns: they come first, in key_position order.
4. Fields: every row has the header's number of fields.
5. Empty key: no key part is empty.
6. Repeated key: no key is written on two rows.
7. Integer key parts: a key part of type int is written as an integer, that is
   0, or digits that do not start with 0, after an optional minus sign. So 2
   and 02 cannot be two keys that are one number.
8. Row order: the rows are sorted by the key. A key part of type int compares
   as a number, so 2 comes before 10, and any other key part compares as UTF-8
   bytes, which is C locale order.
9. Pairs: a symmetric pair is two key parts named <name>_1 and <name>_2, such
   as two array ids. On every row the _1 value sorts before the _2 value or
   equals it, in byte order. Other columns of a pair table that end in _1 and
   _2, such as n_calls_1 and n_calls_2, describe one member each and follow
   their member, so they are not compared.
10. Missing-value words: outside a column whose name ends in _raw, no value
    is a word that pandas' read_csv reads as a missing value by default (NA,
    nan, None and the others in MISSING_WORDS).
11. Category values: where the dictionary lists values for a category column,
    each value is one of them or empty.
12. Types: a value of a column of type int, float or bool is of that type, or
    empty. An int is an integer written as in point 7. A float is a decimal
    number that may have an exponent, such as 0.25, 3 or 1e-05, so inf and nan
    are faults. A bool is true or false, in lower case. A missing-value word is
    left to point 10, so a column whose name ends in _raw may keep one.

A row with the wrong number of fields is left out of the other row checks, a
row with an empty key part is left out of checks 6 to 9, and a row whose int
key part is not an integer is left out of checks 8 and 9.

The script uses the Python standard library only and runs on Python 3.9 or
later. As a command it prints one line per fault to standard error and exits
with status 1, or prints one summary line and exits with status 0:

    python workflow/scripts/check_qc_tables.py \\
        --dictionary workflow/schemas/qc_columns.tsv TABLE [TABLE ...]

From Python, check_tables(dictionary_path, table_paths) returns the fault
lines, an empty list when every table passes.
"""

import argparse
import gzip
import os
import re
import sys

DICTIONARY_COLUMNS = [
    "table",
    "column",
    "key_position",
    "type",
    "unit",
    "numerator",
    "denominator",
    "blind_to",
    "written_by",
]
OPTIONAL_COLUMNS = ["definition", "values"]
TYPES = ("id", "int", "float", "bool", "category")
# The words pandas' read_csv reads as a missing value by default
# (pandas._libs.parsers.STR_NA_VALUES in pandas 2.1, less the empty string).
# R's read.table reads NA. A table that writes a missing value as the empty
# string holds none of them, and a reader that keeps them as text sees the
# same values as one that does not.
MISSING_WORDS = (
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
)
TABLE_NAME = re.compile(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?")
KEY_POSITION = re.compile(r"[1-9][0-9]*")
INTEGER = re.compile(r"0|-?[1-9][0-9]*")
FLOAT = re.compile(r"-?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
# For each type that has a written form: the test of one value, and the words
# that describe the form in a fault line.
VALUE_FORMS = {
    "int": (
        INTEGER.fullmatch,
        "an integer, written with no plus sign, space or leading zero",
    ),
    "float": (FLOAT.fullmatch, "a decimal number, which may have an exponent"),
    "bool": (("true", "false").__contains__, "true or false"),
}
WINDOWS_LINE_ENDS = (
    "every line must end in a line feed alone; the header ends in a carriage "
    "return and a line feed, as Windows writes a line"
)


def table_name(path):
    """Return the dictionary's table name for a file name, or None."""
    name = os.path.basename(path)
    for suffix in (".tsv.gz", ".tsv"):
        if name.endswith(suffix) and len(name) > len(suffix):
            return name[: -len(suffix)]
    return None


def _lines(path):
    """Yield (line number, fields, ends in CR LF) for each line of a .tsv or .tsv.gz.

    A line ends at a line feed only, so a carriage return is kept and seen.
    """
    if str(path).endswith(".gz"):
        handle = gzip.open(path, "rt", encoding="utf-8", newline="\n")
    else:
        handle = open(path, encoding="utf-8", newline="\n")
    with handle:
        for number, line in enumerate(handle, start=1):
            if line.endswith("\n"):
                line = line[:-1]
            crlf = line.endswith("\r")
            if crlf:
                line = line[:-1]
            yield number, line.split("\t"), crlf


def _unreadable(path, error):
    """Return the one fault line for a file that cannot be read as text."""
    if isinstance(error, UnicodeDecodeError):
        return f"{path}: the file must be UTF-8 text ({error.reason})"
    return f"{path}: the file cannot be read ({error})"


def read_dictionary(path):
    """Read and check the column dictionary.

    Returns (tables, failures). tables maps a table name to a dict of its
    columns in file order, each column to its dictionary row as a dict.
    """
    try:
        return _read_dictionary(path)
    except (UnicodeDecodeError, OSError, EOFError) as error:
        return {}, [_unreadable(path, error)]


def _read_dictionary(path):
    lines = _lines(path)
    first = next(lines, None)
    if first is None:
        return {}, [
            f"{path}: the dictionary is empty; its first line must be the header"
        ]
    _, header, crlf = first
    if crlf:
        return {}, [f"{path}: {WINDOWS_LINE_ENDS}"]
    extra = header[len(DICTIONARY_COLUMNS) :]
    if (
        header[: len(DICTIONARY_COLUMNS)] != DICTIONARY_COLUMNS
        or any(c not in OPTIONAL_COLUMNS for c in extra)
        or len(set(extra)) != len(extra)
    ):
        return {}, [
            f"{path}: the header must be {', '.join(DICTIONARY_COLUMNS)}, then "
            f"optionally {' and '.join(OPTIONAL_COLUMNS)}; found {', '.join(header)}"
        ]

    tables = {}
    failures = []
    bad_names = set()
    # A table with a malformed key_position is reported on that row only.
    bad_positions = set()
    for number, fields, crlf in lines:
        where = f"{path} line {number}"
        if crlf:
            failures.append(f"{where}: must end in a line feed alone")
        if len(fields) != len(header):
            failures.append(
                f"{where}: {len(fields)} fields where the header has {len(header)}"
            )
            continue
        row = dict(zip(header, fields))
        table, column = row["table"], row["column"]
        if not table or not column:
            failures.append(f"{where}: table and column must not be empty")
            continue
        if not TABLE_NAME.fullmatch(table) and table not in bad_names:
            bad_names.add(table)
            failures.append(
                f"{where}: the table name {table!r} must be <unit>.<module> or "
                "<unit>.<module>.<topic>, in lower-case letters, digits and "
                "underscores"
            )
        if row["type"] not in TYPES:
            failures.append(
                f"{where}: type of {table} {column} must be one of {', '.join(TYPES)}; "
                f"found {row['type']!r}"
            )
        position = row["key_position"]
        if position and not KEY_POSITION.fullmatch(position):
            failures.append(
                f"{where}: key_position of {table} {column} must be empty or a whole "
                f"number from 1; found {position!r}"
            )
            row["key_position"] = ""
            bad_positions.add(table)
        if row.get("values") and row["type"] != "category":
            failures.append(
                f"{where}: values are listed for {table} {column}, which is not "
                "of type category"
            )
        columns = tables.setdefault(table, {})
        if column in columns:
            failures.append(f"{where}: {table} {column} is listed twice")
            continue
        columns[column] = row

    for table, columns in tables.items():
        if table in bad_positions:
            continue
        positions = sorted(
            int(r["key_position"]) for r in columns.values() if r["key_position"]
        )
        if not positions:
            failures.append(
                f"{path}: {table} must declare its key columns in key_position"
            )
        elif positions != list(range(1, len(positions) + 1)):
            failures.append(
                f"{path}: the key positions of {table} must run from 1 to "
                f"{len(positions)} without gaps or repeats; "
                f"found {', '.join(map(str, positions))}"
            )
    return tables, failures


class _Rule:
    """A rule checked on every row, with the count of rows that break it and
    the first of them."""

    def __init__(self, message):
        self.message = message
        self.n = 0
        self.first = None

    def add(self, detail):
        self.n += 1
        if self.first is None:
            self.first = detail

    def failure(self, path, n_rows):
        return (
            f"{path}: {self.message}; "
            f"{self.n} of {n_rows} rows break it, first at {self.first}"
        )


def _or_list(words):
    words = list(words)
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " or " + words[-1]


def check_table(tables, path):
    """Check one table against a dictionary from read_dictionary().

    Returns the failure lines, an empty list when the table passes.
    """
    try:
        return _check_table(tables, path)
    except (UnicodeDecodeError, OSError, EOFError) as error:
        return [_unreadable(path, error)]


def _check_table(tables, path):
    name = table_name(path)
    if name is None:
        return [f"{path}: the file name must end in .tsv or .tsv.gz"]
    if name not in tables:
        return [f"{path}: table {name} must have rows in the dictionary; it has none"]
    declared = tables[name]
    key = sorted(
        (c for c, r in declared.items() if r["key_position"]),
        key=lambda c: int(declared[c]["key_position"]),
    )

    lines = _lines(path)
    first = next(lines, None)
    if first is None:
        return [f"{path}: the file is empty; its first line must be the header"]
    _, header, crlf = first
    if crlf:
        return [f"{path}: {WINDOWS_LINE_ENDS}"]
    failures = []

    repeated = sorted({c for c in header if header.count(c) > 1})
    if repeated:
        failures.append(
            f"{path}: a column must be written once; repeated: {', '.join(repeated)}"
        )
    extra = [c for c in dict.fromkeys(header) if c not in declared]
    if extra:
        failures.append(
            f"{path}: columns missing from the dictionary: {', '.join(extra)}"
        )
    absent = [c for c in declared if c not in header]
    if absent:
        failures.append(
            f"{path}: dictionary columns missing from the table: {', '.join(absent)}"
        )
    # A key column that is absent is reported above, once.
    check_key = all(c in header for c in key)
    if check_key and header[: len(key)] != key:
        failures.append(
            f"{path}: the key columns must come first, in key_position order: "
            f"expected {', '.join(key)}; found {', '.join(header[: len(key)])}"
        )

    index = {c: i for i, c in enumerate(header)}
    key_is_int = [declared[c]["type"] == "int" for c in key]
    pairs = [
        (c, c[:-2] + "_2") for c in key if c.endswith("_1") and c[:-2] + "_2" in key
    ]
    na_columns = [c for c in index if not c.endswith("_raw")]
    allowed = {
        c: [v for v in declared[c].get("values", "").split("|") if v]
        for c in index
        if c in declared and declared[c].get("values")
    }

    # An int key column has its own rule below, with the row order check.
    typed = {
        c: VALUE_FORMS[declared[c]["type"]]
        for c in index
        if c in declared
        and declared[c]["type"] in VALUE_FORMS
        and not (c in key and declared[c]["type"] == "int")
    }

    width = _Rule(f"every row must have the {len(header)} fields of the header")
    line_end = _Rule("every line must end in a line feed alone")
    empty_key = _Rule("no key value may be empty")
    repeated_key = _Rule("no key may be written on two rows")
    not_integer = _Rule(
        "a key column of type int must hold integers, written with no plus sign, "
        "space or leading zero"
    )
    order = _Rule("the rows must be in key order")
    pair_rules = {
        p: _Rule(f"{p[0]} must sort before {p[1]} or equal it, in byte order")
        for p in pairs
    }
    na_rules = {
        c: _Rule(
            f"{c} must not hold a missing-value word such as NA, nan or None, "
            "since its name does not end in _raw; a missing value is the empty string"
        )
        for c in na_columns
    }
    value_rules = {
        c: _Rule(f"{c} must hold {_or_list(words)}, or be empty")
        for c, words in allowed.items()
    }

    type_rules = {
        c: _Rule(
            f"{c} is of type {declared[c]['type']} and must hold {words}, or be empty"
        )
        for c, (_, words) in typed.items()
    }
    typed_cells = [(index[c], typed[c][0], type_rules[c]) for c in typed]

    n_rows = 0
    seen = set()
    previous = None
    for number, fields, crlf in lines:
        n_rows += 1
        if crlf:
            line_end.add(f"line {number}")
        if len(fields) != len(header):
            width.add(f"line {number} ({len(fields)} fields)")
            continue
        for c in na_columns:
            if fields[index[c]] in MISSING_WORDS:
                na_rules[c].add(f"line {number} ({fields[index[c]]})")
        for c, words in allowed.items():
            value = fields[index[c]]
            # A missing-value word outside a _raw column is reported once, above.
            if (
                value
                and value not in words
                and not (c in na_rules and value in MISSING_WORDS)
            ):
                value_rules[c].add(f"line {number} ({value})")
        for i, has_form, rule in typed_cells:
            value = fields[i]
            # A missing-value word is reported above, or allowed in a _raw column.
            if value and not has_form(value) and value not in MISSING_WORDS:
                rule.add(f"line {number} ({value})")
        if not check_key:
            continue
        values = tuple(fields[index[c]] for c in key)
        shown = ", ".join(values)
        if "" in values:
            empty_key.add(f"line {number} ({key[values.index('')]})")
            continue
        if values in seen:
            repeated_key.add(f"line {number} ({shown})")
        seen.add(values)
        if any(i and not INTEGER.fullmatch(v) for v, i in zip(values, key_is_int)):
            not_integer.add(f"line {number} ({shown})")
            previous = None
            continue
        sort_key = tuple(
            int(v) if i else v.encode("utf-8") for v, i in zip(values, key_is_int)
        )
        if previous is not None and sort_key < previous:
            order.add(f"line {number} ({shown})")
        previous = sort_key
        for c1, c2 in pairs:
            v1, v2 = fields[index[c1]], fields[index[c2]]
            if v1.encode("utf-8") > v2.encode("utf-8"):
                pair_rules[(c1, c2)].add(f"line {number} ({v1}, {v2})")

    rules = [width, line_end, empty_key, repeated_key, not_integer, order]
    rules += list(pair_rules.values()) + list(na_rules.values())
    rules += list(value_rules.values()) + list(type_rules.values())
    failures.extend(r.failure(path, n_rows) for r in rules if r.n)
    return failures


def check_tables(dictionary_path, table_paths):
    """Check the dictionary, then each table against it; return the failure lines."""
    tables, failures = read_dictionary(dictionary_path)
    if failures:
        return failures
    for path in table_paths:
        failures.extend(check_table(tables, path))
    return failures


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check QC tables against the column dictionary."
    )
    parser.add_argument(
        "--dictionary", required=True, help="the column dictionary (qc_columns.tsv)"
    )
    parser.add_argument(
        "tables", nargs="+", help="tables named <table>.tsv or <table>.tsv.gz"
    )
    args = parser.parse_args(argv)
    failures = check_tables(args.dictionary, args.tables)
    for line in failures:
        print(line, file=sys.stderr)
    if failures:
        return 1
    n = len(args.tables)
    print(
        f"{n} table{'' if n == 1 else 's'} checked against {args.dictionary}: no fault"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
