"""Read the sample sheet as text and check that it names each array one way.

The sheet has one row per array, that is one row per CEL file, and its id
column names that array. The workflow makes no claim about the person an array
came from: two arrays of one person are two rows with two ids, and linking
arrays to donors is left to the workflow's consumers.

An array travels through the workflow under four values, and each step joins
on one of them:

- the CEL path, which APT reads from cel_list.txt;
- the CEL file name, which APT writes in its report and which keys
  sample_map.txt for `bcftools reheader` and for the PSAM writer;
- the array id from the sheet's id column, written to both VCFs and to the
  first column of id_map.tsv;
- the PLINK id, the array id with '-' written as '_', written to the PSAM and
  to the second column of id_map.tsv.

If two rows shared one of these values, APT, the VCFs, the PSAM and the id map
could each describe a different set of arrays without any error. So every
value is read as literal text (an id such as 0123 keeps its leading zero), and
each of the four values must be unique over the sheet's rows. That makes every
pair of them a one-to-one map, in both directions.

Each value must also reach every step as written:

- An id or a CEL file name may not hold whitespace. `bcftools reheader -s`
  reads sample_map.txt as columns separated by whitespace, so it would end the
  VCF's sample name at the first space or tab while the PSAM kept the whole
  id. The folder part of a CEL path reaches only cel_list.txt, which APT reads
  one path per line, so it may hold spaces.
- An id may not be a word that pandas reads as a missing value by default
  (NA, nan, None and the others in MISSING_WORDS). make_psam.py reads the ids
  with pandas, and so do later steps that read the PSAM and id_map.tsv.

Standard library only, so the Snakefile, make_psam.py and the unit tests can
all import it.
"""

import csv
from collections import namedtuple
from pathlib import Path

# The columns that can hold each array's id, looked up here and nowhere else.
# The column is named sample_id. A sheet written before that name calls it
# donor, and it is read as before. A sheet may hold both while it moves from
# one name to the other: the ids are read from sample_id, and donor must give
# the same id on every row.
ARRAY_ID_COLUMNS = ("sample_id", "donor")
NO_ID_COLUMN = "there is no 'sample_id' column, nor 'donor', its earlier name"
CEL_COLUMN = "cel_files"
# The words pandas' read_csv reads as a missing value by default, less the
# empty string: the list MISSING_WORDS of check_qc_tables.py, which a unit test
# keeps equal to this one.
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
WHITESPACE = (
    "holds whitespace, and bcftools reheader would end the VCF's sample name "
    "at the first space or tab"
)

Array = namedtuple("Array", ["cel_path", "cel_name", "array_id", "plink_id"])


class SheetError(ValueError):
    """The sample sheet does not name each array one way."""


def plink_id(array_id):
    """Return the id the PSAM and id_map.tsv give an array: '-' written as '_'."""
    return array_id.replace("-", "_")


def id_columns(header):
    """Return the id columns the header holds, the one the ids are read from first."""
    return [name for name in ARRAY_ID_COLUMNS if name in header]


def read_sheet(path):
    """Return one Array per row of the sample sheet at `path`, in sheet order.

    Raises SheetError with one line per problem: a missing or repeated column,
    a row with more fields than the header, an empty id or path, whitespace in
    an id or a CEL file name, an id that pandas reads as a missing value, a
    row whose sample_id and donor differ, or a CEL path, CEL file name, array
    id or PLINK id that two rows share. A sheet that is not UTF-8 text or not
    CSV raises SheetError too.
    """
    try:
        # utf-8-sig drops the byte-order mark a spreadsheet may write.
        with open(path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.reader(handle)
            # Blank lines are skipped, before the header too, as pandas skips them.
            header = next((fields for fields in reader if fields), None)
            rows = [(reader.line_num, fields) for fields in reader if fields]
    except UnicodeDecodeError as error:
        raise SheetError(
            f"The sample sheet {path} is not UTF-8 text ({error.reason}). "
            "Save it as UTF-8, which a spreadsheet program calls CSV UTF-8."
        )
    except csv.Error as error:
        raise SheetError(f"Cannot read the sample sheet {path} as CSV: {error}")
    except OSError as error:
        raise SheetError(f"Cannot read the sample sheet {path}: {error.strerror}")
    if header is None:
        raise SheetError(f"The sample sheet {path} is empty.")

    id_names = id_columns(header)
    problems = [] if id_names else [NO_ID_COLUMN]
    for name in id_names + [CEL_COLUMN]:
        if name not in header:
            problems.append(f"there is no '{name}' column")
        elif header.count(name) > 1:
            problems.append(f"the '{name}' column appears {header.count(name)} times")
    if problems:
        raise SheetError(_message(path, problems))

    # Messages name the column the ids are read from. A second id column is
    # read only to check that it gives every row the same id.
    id_name, *other_names = id_names
    id_index = header.index(id_name)
    other_indexes = [(name, header.index(name)) for name in other_names]
    cel_index = header.index(CEL_COLUMN)
    arrays = []
    lines = []
    for line, fields in rows:
        if len(fields) > len(header):
            problems.append(
                f"line {line} has {len(fields)} fields, but the header has {len(header)}"
            )
            continue
        # A short row reads as if padded with empty fields, as in pandas.
        fields = fields + [""] * (len(header) - len(fields))
        array = _array(fields[id_index], fields[cel_index])
        found = _row_problems(array, id_name)
        found += [
            f"'{id_name}' is {fields[id_index]!r} but '{name}' is {fields[index]!r}; "
            "a sheet with both columns must give the same id in each"
            for name, index in other_indexes
            if fields[index] != fields[id_index]
        ]
        problems += [f"line {line}: {problem}" for problem in found]
        if not found:
            arrays.append(array)
            lines.append(line)

    problems += _shared_values(arrays, lines, id_name)
    if problems:
        raise SheetError(_message(path, problems))
    return arrays


def _array(array_id, cel_path):
    return Array(cel_path, Path(cel_path).name, array_id, plink_id(array_id))


def _row_problems(array, id_name):
    """Describe what is wrong with one row's id and CEL path on their own."""
    problems = []
    if not array.array_id.strip():
        problems.append(f"'{id_name}' is empty")
    elif any(c.isspace() for c in array.array_id):
        problems.append(f"the '{id_name}' id {array.array_id!r} {WHITESPACE}")
    elif array.array_id in MISSING_WORDS:
        problems.append(
            f"the '{id_name}' id {array.array_id!r} is a word that pandas reads as "
            "a missing value, so make_psam.py and later steps would lose it"
        )
    if not array.cel_path.strip():
        problems.append(f"'{CEL_COLUMN}' is empty")
    elif "\r" in array.cel_path or "\n" in array.cel_path:
        problems.append("the CEL path contains a line break")
    elif any(c.isspace() for c in array.cel_name):
        problems.append(f"the CEL file name {array.cel_name!r} {WHITESPACE}")
    return problems


def _shared_values(arrays, lines, id_name):
    """Describe each CEL path, CEL file name, array id or PLINK id two rows share."""
    problems = []
    for field in Array._fields:
        rows_by_value = {}
        for line, array in zip(lines, arrays):
            rows_by_value.setdefault(getattr(array, field), []).append((line, array))
        for value, shared in rows_by_value.items():
            if len(shared) == 1:
                continue
            on_lines = _join(str(line) for line, _ in shared)
            paths = [array.cel_path for _, array in shared]
            ids = [array.array_id for _, array in shared]
            if field == "cel_path":
                problems.append(f"the CEL path '{value}' is on lines {on_lines}")
            elif field == "array_id":
                problems.append(f"the '{id_name}' id '{value}' is on lines {on_lines}")
            # A repeated path or id is reported once, above, not again here.
            elif field == "cel_name" and len(set(paths)) > 1:
                problems.append(
                    f"the CEL file name '{value}' is on lines {on_lines} "
                    f"({_join(repr(path) for path in paths)}); APT reports an array "
                    "by its file name, so these arrays cannot be told apart"
                )
            elif field == "plink_id" and len(set(ids)) > 1:
                problems.append(
                    f"the ids {_join(repr(i) for i in ids)} (lines {on_lines}) "
                    f"{'both' if len(ids) == 2 else 'all'} become the PLINK id "
                    f"'{value}', since the PSAM writes '-' as '_'"
                )
    return problems


def _join(items):
    items = list(items)
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def _message(path, problems):
    lines = ["  " + problem for problem in problems]
    return f"The sample sheet {path} cannot be used:\n" + "\n".join(lines)


def write_sample_map(arrays, path):
    """Write sample_map.txt: CEL file name, a tab, array id, with no header.

    `bcftools reheader -s` reads it to name the VCF columns, and make_psam.py
    to join APT's report to the array ids. csv.writer gets the settings that
    pandas' to_csv gives it, so the file has the bytes pandas writes.
    """
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerows((array.cel_name, array.array_id) for array in arrays)


def write_cel_list(arrays, path):
    """Write cel_list.txt: the header APT expects, then one CEL path per line."""
    with open(path, "w", newline="", encoding="utf-8") as handle:
        handle.write(CEL_COLUMN + "\n")
        for array in arrays:
            handle.write(array.cel_path + "\n")


def check_cel_files(sheet):
    """Return the submitted and missing-or-empty file counts for preflight."""
    arrays = read_sheet(sheet)
    missing = 0
    for array in arrays:
        path = Path(array.cel_path)
        if not path.is_file() or path.stat().st_size == 0:
            missing += 1
    return len(arrays), missing


if __name__ == "__main__":
    import sys

    try:
        print(*check_cel_files(sys.argv[1]))
    except (OSError, SheetError) as error:
        sys.exit(str(error))
