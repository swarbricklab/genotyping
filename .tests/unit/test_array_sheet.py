"""The sample sheet is read as text and names each array one way.

The sheet has one row per array, and its id column is named sample_id, or
donor as sheets named it before. Each array has four values that later steps
join on: the CEL path, the CEL file name, the array's id and the PLINK id. A
sheet where two rows share any of them, or where an id or CEL file name would
not reach every step as written, must stop before APT runs. Each negative
control changes one thing in a valid sheet and must give exactly the one
problem line of its own check.

The tests named with psam or pandas need pandas; the others need the standard
library only.
"""

import io
import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

import check_qc_tables
from array_sheet import (
    MISSING_WORDS,
    SheetError,
    read_sheet,
    write_cel_list,
    write_sample_map,
)

DATA = Path(__file__).parent / "data"
SCRIPTS = Path(__file__).resolve().parents[2] / "workflow" / "scripts"
WHITESPACE = (
    "holds whitespace, and bcftools reheader would end the VCF's sample name "
    "at the first space or tab"
)
# The two names of the id column: the checks must hold under either, and each
# message names the column the sheet used.
ID_NAMES = ["sample_id", "donor"]
BOTH_GIVE = "a sheet with both columns must give the same id in each"


def sheet(tmp_path, text):
    path = tmp_path / "donors.csv"
    path.write_bytes(text.encode("utf-8"))
    return path


def problems(path):
    with pytest.raises(SheetError) as error:
        read_sheet(path)
    return str(error.value).splitlines()[1:]


def run_make_psam(tmp_path, sample_map, apt_report):
    """Run make_psam.py as Snakemake would, and return the PSAM and id map text."""
    psam = tmp_path / "arrays.psam"
    id_map = tmp_path / "id_map.tsv"
    snakemake = SimpleNamespace(
        input=SimpleNamespace(sample_map=str(sample_map), apt_report=str(apt_report)),
        output=SimpleNamespace(psam=str(psam), id_map=str(id_map)),
        log=[str(tmp_path / "make_psam.log")],
    )
    runpy.run_path(str(SCRIPTS / "make_psam.py"), init_globals={"snakemake": snakemake})
    return psam.read_text(), id_map.read_text()


# Valid sheets


def test_valid_sheet_writes_the_files_the_rules_wrote_before(tmp_path):
    arrays = read_sheet(DATA / "sheets" / "arrays.csv")
    write_sample_map(arrays, tmp_path / "sample_map.txt")
    write_cel_list(arrays, tmp_path / "cel_list.txt")

    assert (tmp_path / "sample_map.txt").read_text() == (
        "ARR-01_A01.CEL\tARR-01\n" "ARR02_A02.CEL\tARR02\n" "1001_B01.CEL\t1001\n"
    )
    assert (tmp_path / "cel_list.txt").read_text() == (
        "cel_files\n"
        "cels/plate1/ARR-01_A01.CEL\n"
        "cels/plate1/ARR02_A02.CEL\n"
        "cels/plate2/1001_B01.CEL\n"
    )
    assert [a.plink_id for a in arrays] == ["ARR_01", "ARR02", "1001"]


def test_psam_writer_derives_the_plink_ids_the_sheet_check_tested(tmp_path):
    arrays = read_sheet(DATA / "sheets" / "arrays.csv")
    write_sample_map(arrays, tmp_path / "sample_map.txt")
    psam, id_map = run_make_psam(
        tmp_path, tmp_path / "sample_map.txt", DATA / "apt" / "AxiomGT1.report.txt"
    )

    assert psam == (
        "#FID\tIID\tPAT\tMAT\tSEX\tProvided_Ancestry\n"
        "0\tARR_01\t0\t0\t2\tNONE\n"
        "0\tARR02\t0\t0\t1\tNONE\n"
        "0\t1001\t0\t0\t0\tNONE\n"
    )
    assert id_map == "ARR-01\tARR_01\nARR02\tARR02\n1001\t1001\n"


def test_psam_writer_stops_on_a_reported_array_missing_from_the_map(tmp_path):
    sample_map = tmp_path / "sample_map.txt"
    sample_map.write_text("ARR-01_A01.CEL\tARR-01\nARR02_A02.CEL\tARR02\n")
    with pytest.raises(ValueError, match="with no id in the sample map: 1001_B01.CEL"):
        run_make_psam(tmp_path, sample_map, DATA / "apt" / "AxiomGT1.report.txt")


def test_psam_writer_keeps_a_cel_file_name_that_holds_a_hash(tmp_path):
    report = tmp_path / "AxiomGT1.report.txt"
    report.write_text(
        "#%guid=00000000-0000-0000-0000-000000000000\n"
        "cel_files\tcomputed_gender\tcall_rate\n"
        "P#1_A01.CEL\tfemale\t99.5\n"
        "P#1_A02.CEL\tmale\t99.1\n"
    )
    sample_map = tmp_path / "sample_map.txt"
    sample_map.write_text("P#1_A01.CEL\tA1\nP#1_A02.CEL\tA2\n")
    psam, id_map = run_make_psam(tmp_path, sample_map, report)

    assert psam.splitlines()[1:] == ["0\tA1\t0\t0\t2\tNONE", "0\tA2\t0\t0\t1\tNONE"]
    assert id_map == "A1\tA1\nA2\tA2\n"


@pytest.mark.parametrize("value", ["0123", "+7", "1.50", "1e5"])
def test_an_id_that_reads_as_a_number_keeps_its_spelling(tmp_path, value):
    path = sheet(tmp_path, f"sample_id,cel_files\n{value},c/1.CEL\n2,c/2.CEL\n")
    write_sample_map(read_sheet(path), tmp_path / "sample_map.txt")
    assert (tmp_path / "sample_map.txt").read_text() == (
        f"1.CEL\t{value}\n2.CEL\t2\n"
    )


def test_hyphen_alone_is_allowed(tmp_path):
    arrays = read_sheet(
        sheet(tmp_path, "sample_id,cel_files\nA-B,c/1.CEL\nC,c/2.CEL\n")
    )
    assert [(a.array_id, a.plink_id) for a in arrays] == [("A-B", "A_B"), ("C", "C")]


def test_a_space_in_a_folder_is_allowed(tmp_path):
    arrays = read_sheet(sheet(tmp_path, "sample_id,cel_files\nA,run 1/a.CEL\n"))
    write_cel_list(arrays, tmp_path / "cel_list.txt")
    assert (tmp_path / "cel_list.txt").read_text() == "cel_files\nrun 1/a.CEL\n"


# A byte-order mark, Windows line ends, blank lines and a short row read as
# pandas reads them.
@pytest.mark.parametrize(
    "text",
    [
        "\ufeffsample_id,cel_files\nA,c/1.CEL\nB,c/2.CEL\n",
        "sample_id,cel_files\r\nA,c/1.CEL\r\nB,c/2.CEL\r\n",
        "\n\nsample_id,cel_files\nA,c/1.CEL\n\nB,c/2.CEL\n",
    ],
    ids=["byte-order mark", "windows line ends", "blank lines"],
)
def test_sheet_layouts_read_as_before(tmp_path, text):
    arrays = read_sheet(sheet(tmp_path, text))
    assert [(a.array_id, a.cel_path) for a in arrays] == [
        ("A", "c/1.CEL"),
        ("B", "c/2.CEL"),
    ]


def test_short_row_reads_as_padded_with_empty_fields(tmp_path):
    path = sheet(tmp_path, "sample_id,array_type,cel_files\nA,UKB,c/1.CEL\nB,UKB\n")
    assert problems(path) == ["  line 3: 'cel_files' is empty"]


# The id column: sample_id, or donor in a sheet written before that name. The
# same arrays give the same files under either name, and under both.


@pytest.mark.parametrize(
    "text",
    [
        "sample_id,cel_files,array_type\nA-1,c/a.CEL,UKB\n0123,d/b.CEL,UKB\n",
        "donor,cel_files,array_type\nA-1,c/a.CEL,UKB\n0123,d/b.CEL,UKB\n",
        "sample_id,donor,cel_files\nA-1,A-1,c/a.CEL\n0123,0123,d/b.CEL\n",
        "donor,cel_files,sample_id\nA-1,c/a.CEL,A-1\n0123,d/b.CEL,0123\n",
    ],
    ids=["sample_id", "donor", "both", "both, donor first"],
)
def test_either_id_column_writes_the_same_files(tmp_path, text):
    arrays = read_sheet(sheet(tmp_path, text))
    write_sample_map(arrays, tmp_path / "sample_map.txt")
    write_cel_list(arrays, tmp_path / "cel_list.txt")
    assert (tmp_path / "sample_map.txt").read_text() == "a.CEL\tA-1\nb.CEL\t0123\n"
    assert (tmp_path / "cel_list.txt").read_text() == "cel_files\nc/a.CEL\nd/b.CEL\n"


def test_psam_writer_gives_the_same_files_for_either_id_column(tmp_path):
    files = {}
    for name in ID_NAMES:
        folder = tmp_path / name
        folder.mkdir()
        text = (DATA / "sheets" / "arrays.csv").read_text()
        path = sheet(folder, text.replace("sample_id,", name + ",", 1))
        write_sample_map(read_sheet(path), folder / "sample_map.txt")
        files[name] = run_make_psam(
            folder, folder / "sample_map.txt", DATA / "apt" / "AxiomGT1.report.txt"
        )
    assert files["sample_id"] == files["donor"]
    assert files["donor"][1] == "ARR-01\tARR_01\nARR02\tARR02\n1001\t1001\n"


@pytest.mark.parametrize(
    "header",
    ["id,cel_files", "Sample_ID,cel_files", "sampleid,cel_files", "donor_id,cel_files"],
)
def test_a_sheet_with_neither_id_column_stops(tmp_path, header):
    path = sheet(tmp_path, header + "\nA,c/1.CEL\n")
    assert problems(path) == [
        "  there is no 'sample_id' column, nor 'donor', its earlier name"
    ]


def test_sample_id_and_donor_that_differ_stop_on_each_row(tmp_path):
    path = sheet(
        tmp_path,
        "sample_id,donor,cel_files\n"
        "A,A,c/1.CEL\n"
        "B,C,c/2.CEL\n"
        "D,D,c/3.CEL\n"
        "E,e,c/4.CEL\n",
    )
    assert problems(path) == [
        f"  line 3: 'sample_id' is 'B' but 'donor' is 'C'; {BOTH_GIVE}",
        f"  line 5: 'sample_id' is 'E' but 'donor' is 'e'; {BOTH_GIVE}",
    ]


def test_ids_are_read_from_sample_id_wherever_it_stands(tmp_path):
    path = sheet(tmp_path, "donor,cel_files,sample_id\nC,c/1.CEL,B\n")
    assert problems(path) == [
        f"  line 2: 'sample_id' is 'B' but 'donor' is 'C'; {BOTH_GIVE}"
    ]


@pytest.mark.parametrize(
    "donor", ["A ", "", "0A"], ids=["trailing space", "empty", "other spelling"]
)
def test_sample_id_and_donor_are_compared_as_written(tmp_path, donor):
    path = sheet(tmp_path, f'sample_id,donor,cel_files\nA,"{donor}",c/1.CEL\n')
    assert problems(path) == [
        f"  line 2: 'sample_id' is 'A' but 'donor' is {donor!r}; {BOTH_GIVE}"
    ]


def test_a_row_whose_two_ids_differ_is_not_compared_with_other_rows(tmp_path):
    path = sheet(tmp_path, "sample_id,donor,cel_files\nA,A,c/1.CEL\nA,B,c/2.CEL\n")
    assert problems(path) == [
        f"  line 3: 'sample_id' is 'A' but 'donor' is 'B'; {BOTH_GIVE}"
    ]


def test_a_repeated_donor_column_beside_sample_id_stops(tmp_path):
    path = sheet(tmp_path, "sample_id,donor,cel_files,donor\nA,A,c/1.CEL,A\n")
    assert problems(path) == ["  the 'donor' column appears 2 times"]


# Negative controls: one problem line each, under either name of the id column


@pytest.mark.parametrize("column", ID_NAMES)
def test_ids_that_become_one_plink_id_stop(tmp_path, column):
    path = sheet(tmp_path, f"{column},cel_files\nA-B,c/1.CEL\nA_B,c/2.CEL\n")
    assert problems(path) == [
        "  the ids 'A-B' and 'A_B' (lines 2 and 3) both become the PLINK id 'A_B', "
        "since the PSAM writes '-' as '_'"
    ]


@pytest.mark.parametrize("column", ID_NAMES)
def test_two_paths_with_one_file_name_stop(tmp_path, column):
    path = sheet(tmp_path, f"{column},cel_files\nA,run1/x.CEL\nB,run2/x.CEL\n")
    assert problems(path) == [
        "  the CEL file name 'x.CEL' is on lines 2 and 3 ('run1/x.CEL' and "
        "'run2/x.CEL'); APT reports an array by its file name, so these arrays "
        "cannot be told apart"
    ]


@pytest.mark.parametrize("column", ID_NAMES)
def test_repeated_id_stops(tmp_path, column):
    path = sheet(tmp_path, f"{column},cel_files\nA,c/1.CEL\nB,c/2.CEL\nA,c/3.CEL\n")
    assert problems(path) == [f"  the '{column}' id 'A' is on lines 2 and 4"]


@pytest.mark.parametrize("column", ID_NAMES)
def test_repeated_path_stops(tmp_path, column):
    path = sheet(tmp_path, f"{column},cel_files\nA,c/1.CEL\nB,c/1.CEL\n")
    assert problems(path) == ["  the CEL path 'c/1.CEL' is on lines 2 and 3"]


@pytest.mark.parametrize("column", ID_NAMES)
@pytest.mark.parametrize("value", ["", "  ", "\t"], ids=["empty", "spaces", "tab"])
def test_empty_id_stops(tmp_path, column, value):
    path = sheet(
        tmp_path,
        f"{column},cel_files,array_type\nA,c/1.CEL,UKB\n{value},c/2.CEL,UKB\n",
    )
    assert problems(path) == [f"  line 3: '{column}' is empty"]


def test_empty_cel_path_stops(tmp_path):
    path = sheet(tmp_path, "sample_id,cel_files,array_type\nA,c/1.CEL,UKB\nB,,UKB\n")
    assert problems(path) == ["  line 3: 'cel_files' is empty"]


@pytest.mark.parametrize("column", ID_NAMES)
@pytest.mark.parametrize(
    "value",
    ["A B", "A ", " A", "A\tB", "A\u00a0B"],
    ids=["inner space", "trailing space", "leading space", "tab", "no-break space"],
)
def test_whitespace_in_an_id_stops(tmp_path, column, value):
    path = sheet(tmp_path, f'{column},cel_files\nB,c/1.CEL\n"{value}",c/2.CEL\n')
    assert problems(path) == [f"  line 3: the '{column}' id {value!r} {WHITESPACE}"]


@pytest.mark.parametrize("cel_path", ["c/my file.CEL", "c/2.CEL ", "c/2\t.CEL"])
def test_whitespace_in_a_cel_file_name_stops(tmp_path, cel_path):
    path = sheet(tmp_path, f'sample_id,cel_files\nA,c/1.CEL\nB,"{cel_path}"\n')
    name = cel_path.split("/")[-1]
    assert problems(path) == [f"  line 3: the CEL file name {name!r} {WHITESPACE}"]


@pytest.mark.parametrize("column", ID_NAMES)
@pytest.mark.parametrize("value", ["NA", "nan", "None", "NaN", "NULL", "#N/A"])
def test_an_id_spelled_as_a_missing_value_stops(tmp_path, column, value):
    path = sheet(tmp_path, f"{column},cel_files\nB,c/1.CEL\n{value},c/2.CEL\n")
    assert problems(path) == [
        f"  line 3: the '{column}' id {value!r} is a word that pandas reads as a "
        "missing value, so make_psam.py and later steps would lose it"
    ]


def test_the_sheet_and_the_table_check_share_the_missing_value_words():
    assert MISSING_WORDS == check_qc_tables.MISSING_WORDS


def test_pandas_reads_every_missing_value_word_as_missing():
    pandas = pytest.importorskip("pandas")
    text = "id\n" + "\n".join(MISSING_WORDS) + "\n"
    assert pandas.read_csv(io.StringIO(text), dtype=str)["id"].isna().all()


def test_a_row_with_its_own_problem_is_not_compared_with_other_rows(tmp_path):
    path = sheet(tmp_path, "sample_id,cel_files\nNA,c/1.CEL\nNA,c/2.CEL\n")
    assert len(problems(path)) == 2


@pytest.mark.parametrize("column", ID_NAMES)
def test_missing_column_stops(tmp_path, column):
    path = sheet(tmp_path, f"{column},array_type\nA,UKB\n")
    assert problems(path) == ["  there is no 'cel_files' column"]


@pytest.mark.parametrize("column", ID_NAMES)
def test_repeated_column_stops(tmp_path, column):
    path = sheet(tmp_path, f"{column},cel_files,{column}\nA,c/1.CEL,A\n")
    assert problems(path) == [f"  the '{column}' column appears 2 times"]


def test_longer_row_stops(tmp_path):
    path = sheet(tmp_path, "sample_id,cel_files,array_type\nA,c/1.CEL,UKB,x\n")
    assert problems(path) == ["  line 2 has 4 fields, but the header has 3"]


@pytest.mark.parametrize("column", ID_NAMES)
def test_every_problem_is_listed_at_once(tmp_path, column):
    path = sheet(tmp_path, f"{column},cel_files\nA,c/1.CEL\n,c/2.CEL\nA,c/3.CEL\n")
    assert problems(path) == [
        f"  line 3: '{column}' is empty",
        f"  the '{column}' id 'A' is on lines 2 and 4",
    ]


# A sheet that cannot be read stops with one sentence that names the file


def test_empty_sheet_stops(tmp_path):
    path = sheet(tmp_path, "\n")
    with pytest.raises(SheetError, match=r"^The sample sheet .* is empty\.$"):
        read_sheet(path)


def test_sheet_not_in_utf8_stops(tmp_path):
    path = tmp_path / "donors.csv"
    path.write_bytes("sample_id,cel_files\nZo\u00eb,c/1.CEL\n".encode("cp1252"))
    with pytest.raises(SheetError, match=r"donors\.csv is not UTF-8 text"):
        read_sheet(path)


def test_sheet_that_is_not_csv_stops(tmp_path):
    # A quoted field longer than the csv module's limit of 131,072 characters.
    path = sheet(tmp_path, 'sample_id,cel_files\n"' + "A" * 200000 + '",c/1.CEL\n')
    with pytest.raises(SheetError, match=r"donors\.csv as CSV: field larger"):
        read_sheet(path)


def test_missing_sheet_stops(tmp_path):
    with pytest.raises(SheetError, match=r"Cannot read the sample sheet .*: No such"):
        read_sheet(tmp_path / "donors.csv")


def test_preflight_and_apt_list_use_literal_csv_paths(tmp_path):
    import csv
    import array_sheet

    present = tmp_path / "comma,name.CEL"
    present.write_bytes(b"cel")
    sheet = tmp_path / "sheet.csv"
    with sheet.open("w", newline="") as stream:
        w = csv.writer(stream)
        w.writerow(["sample_id", "donor", "cel_files"])
        w.writerow(["007", "007", str(present)])
        w.writerow(["008", "008", str(tmp_path / "missing.CEL")])
    assert array_sheet.check_cel_files(sheet) == (2, 1)
    output = tmp_path / "cel_list.txt"
    array_sheet.write_cel_list(array_sheet.read_sheet(sheet), output)
    assert output.read_text().splitlines()[1] == str(present)
    for linebreak in ["\n", "\r"]:
        with sheet.open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["cel_files", "donor"])
            writer.writerow(["dir" + linebreak + "other/one.CEL", "007"])
        with pytest.raises(array_sheet.SheetError, match="line break"):
            array_sheet.read_sheet(sheet)
