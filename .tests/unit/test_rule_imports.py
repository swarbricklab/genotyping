"""The Snakefile and the rule files import no script of workflow/scripts/ by its name.

Snakemake runs the Snakefile and the rule files it includes as Python, with
their own folders on the module search path but not workflow/scripts/, so
`import keep_files` there stops the run with "No module named 'keep_files'".
The other unit tests import the scripts by name (conftest.py puts their folder
on the path), so they pass all the same. The Snakefile's load_script() loads a
script from its path instead. A script run by a rule's script: directive may
import a sibling by name, since Snakemake puts the script's folder on its
search path.
"""

import re
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[2] / "workflow"
SCRIPTS = {path.stem for path in (WORKFLOW / "scripts").glob("*.py")}

# "from a.b import c" and "import a.b, d as e", at the start of a line.
IMPORT = re.compile(r"^[ \t]*(?:from[ \t]+([\w.]+)[ \t]+import\b|import[ \t]+([\w., \t]+))", re.M)


def imported_modules(text):
    """Return the top-level names of the modules a file's import statements name."""
    names = set()
    for from_name, import_names in IMPORT.findall(text):
        if from_name:
            names.add(from_name.split(".")[0])
        else:
            names.update(part.split()[0].split(".")[0] for part in import_names.split(",") if part.strip())
    return names


def workflow_files():
    return [WORKFLOW / "Snakefile", *sorted((WORKFLOW / "rules").glob("*.smk"))]


def test_no_rule_file_imports_a_script_by_its_name():
    found = {
        f"{path.relative_to(WORKFLOW)} imports {name}"
        for path in workflow_files()
        for name in imported_modules(path.read_text()) & SCRIPTS
    }
    assert not found, "load these with load_script(): " + "; ".join(sorted(found))


def test_the_check_finds_an_import_by_name():
    # Negative control: the statements that stop the run are found, and the
    # imports the Snakefile makes are not taken for scripts.
    assert {"keep_files", "array_sheet"} <= SCRIPTS
    assert imported_modules("from keep_files import keep, keep_unknown_position_records\n") & SCRIPTS == {
        "keep_files"
    }
    assert imported_modules("    import array_sheet as sheet, os\n") & SCRIPTS == {"array_sheet"}
    assert imported_modules((WORKFLOW / "Snakefile").read_text()) >= {"importlib", "pathlib", "snakemake"}
