import gzip
import hashlib

import pytest

from run_record import executable_version, identity, library_files, matrix_axes, vcf_facts


def test_matrix_axes_distinguish_order_and_values(tmp_path):
    path = tmp_path / "calls.gz"
    def axes(text):
        with gzip.open(path, "wb") as out:
            out.write(text)
        return matrix_axes(path)
    base = b"#%version=1\nprobeset_id\tA\tB\np2\t0\t1\np1\t1\t1\n"
    first = axes(base)
    assert first["row_axis_sha256"] == hashlib.sha256(b"p2\np1\n").hexdigest()
    assert first["column_axis_sha256"] == hashlib.sha256(b"A\nB\n").hexdigest()
    assert axes(base.replace(b"A\tB", b"B\tA"))["column_axis_sha256"] != first["column_axis_sha256"]
    edited = axes(base.replace(b"p2\t0", b"p2\t2"))
    assert edited["row_axis_sha256"] == first["row_axis_sha256"]
    assert edited["text_sha256"] != first["text_sha256"]
    with pytest.raises(ValueError, match="width"):
        axes(base.replace(b"p2\t0\t1", b"p2\t0"))


def test_run_identity_and_library(tmp_path):
    assert identity({"a": 0, "b": 1}) == identity({"b": 1, "a": 0})
    assert identity(["01", "02"]) != identity(["02", "01"])
    xml = tmp_path / "args.xml"
    xml.write_text(
        '<Parameters><Parameter name="cdf-file" currentValue="kit.cdf"/>'
        '<Parameter name="probeset-ids" currentValue="step1.ps"/></Parameters>'
    )
    assert library_files(xml) == {
        "cdf-file": str(tmp_path / "kit.cdf"),
        "probeset-ids": str(tmp_path / "step1.ps"),
    }


def test_version_comes_from_this_executable(tmp_path):
    log = tmp_path / "tool.log"
    log.write_text("date\tINFO\t1\t4\tVersion: 2.10.2.2 release\nCPP version: c++11\n")
    assert executable_version(log) == "2.10.2.2"
    log.write_text("CPP version: c++11\n")
    with pytest.raises(ValueError, match="Version line"):
        executable_version(log)


def test_vcf_record_fields(tmp_path):
    out = tmp_path / "axes"
    out.write_text("1.21\n2\t3\nsamples\nsites\nrecords\n")
    version, record = vcf_facts(out)
    assert version == "1.21"
    assert record == {"n_samples": 2, "n_records": 3, "panel_samples_sha256": "samples",
                      "site_axis_sha256": "sites", "panel_records_sha256": "records"}


def test_revision_reads_the_checkout_without_git(tmp_path):
    """The commit reader against git itself, for the checkouts a module is run from."""
    import os
    import shutil
    import subprocess

    from run_record import module_dir, revision

    if not shutil.which("git"):
        pytest.skip("git is needed to make the test checkouts")
    repo = tmp_path / "module"
    repo.mkdir()
    assert revision(repo) is None

    def git(*args, cwd=repo):
        command = ["git", "-C", str(cwd), "-c", "user.name=test", "-c", "user.email=test@example.invalid",
                   "-c", "commit.gpgsign=false", *args]
        return subprocess.check_output(command, text=True, stderr=subprocess.DEVNULL).strip()

    git("init", "-q", "-b", "main")
    (repo / "file.txt").write_text("one\n")
    git("add", "file.txt")
    git("commit", "-q", "-m", "first")
    assert revision(repo) == git("rev-parse", "HEAD")
    # Snakemake names the script's folder as the rule file writes it.
    (repo / "workflow/rules").mkdir(parents=True)
    (repo / "workflow/scripts").mkdir()
    assert module_dir(str(repo / "workflow/rules/../scripts")) == repo.resolve()
    assert revision(module_dir(str(repo / "workflow/rules/../scripts"))) == git("rev-parse", "HEAD")
    # A folder inside a checkout is not the module's own checkout.
    (repo / "inner").mkdir()
    assert revision(repo / "inner") is None
    # Branches packed into one file, as after a clone or git gc.
    git("pack-refs", "--all")
    assert not (repo / ".git/refs/heads/main").exists()
    assert revision(repo) == git("rev-parse", "HEAD")
    # A commit checked out by its id, as a submodule pin is.
    (repo / "file.txt").write_text("two\n")
    git("commit", "-q", "-am", "second")
    first = git("rev-parse", "HEAD~1")
    git("checkout", "-q", "--detach", first)
    assert revision(repo) == first
    # A worktree: a .git file that names a folder whose branches live in the first checkout.
    tree = tmp_path / "worktree"
    git("worktree", "add", "-q", "-b", "other", str(tree), "main")
    assert (tree / ".git").is_file()
    assert revision(tree) == git("rev-parse", "HEAD", cwd=tree) == git("rev-parse", "main")
    # A submodule's .git file gives the folder by a relative path.
    pointer = (tree / ".git").read_text().split(":", 1)[1].strip()
    (tree / ".git").write_text("gitdir: " + os.path.relpath(pointer, tree) + "\n")
    assert revision(tree) == git("rev-parse", "main")

