"""Shared set-up for the unit tests.

The scripts under test live in workflow/scripts/, which is not a package.
Snakemake appends a script's own folder to the module search path when it runs
the script, and this file appends the same folder for the tests, so a test
imports a script by its name and a script finds its sibling as it does in a
run. The folder goes at the end of the path, so a script cannot shadow a
standard-library module of the same name.

data/ holds small made-up input files, one folder per kind of file. Every id
in them is made up.
"""

import sys
from pathlib import Path

SCRIPTS = str(Path(__file__).resolve().parents[2] / "workflow" / "scripts")
if SCRIPTS not in sys.path:
    sys.path.append(SCRIPTS)
