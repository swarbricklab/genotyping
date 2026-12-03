"""Fingerprint the files read and written by one Axiom genotyping run."""

import gzip
import hashlib
import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def identity(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def summary_in_hdf5(xml):
    """APT uses text unless its main node selects the A5 summary writer."""
    nodes = ElementTree.parse(xml).iter("Parameter")
    return any(n.get("name") == "summary-a5-output"
               and n.get("analysis", "main") == "main"
               and n.get("currentValue", "").lower() in {"true", "1"} for n in nodes)


def library_files(xml):
    """Library inputs selected by the Axiom argument file, relative to its directory."""
    keys = {"chrX-probes", "chrY-probes", "target-sketch", "qcc-file", "qca-file", "reagent-kit-discriminator", "cdf-file", "probeset-ids", "special-snps", "x-probes-file", "y-probes-file",
            "sketch-target-input-file", "snp-priors-input-file", "snp-specific-param-file"}
    files = {}
    for node in ElementTree.parse(xml).iter("Parameter"):
        key, value = node.get("name"), node.get("currentValue")
        if key in keys and value:
            if key in files and files[key] != str(Path(xml).parent / value):
                raise ValueError(f"Several library inputs named {key} in {xml}")
            files[key] = str(Path(xml).parent / value)
    return files


def module_dir(scriptdir):
    """The module's folder, given the folder Snakemake names for this script.

    Snakemake gives it as written in the rule file, workflow/rules/../scripts,
    so the path is resolved before its parents are taken.
    """
    return Path(scriptdir).resolve().parent.parent


def revision(module_dir):
    """The commit at HEAD of the module's own checkout, or None.

    Read from the checkout's .git, without the git program: the rule that
    writes the record runs in an environment that need not have it. A module
    pinned as a submodule, and a worktree, have a .git file that names the
    folder to read.
    """
    root = Path(module_dir).resolve()
    git_dir = root / ".git"
    try:
        if git_dir.is_file():
            pointer = git_dir.read_text().strip()
            if not pointer.startswith("gitdir:"):
                return None
            git_dir = (root / pointer.split(":", 1)[1].strip()).resolve()
        head = (git_dir / "HEAD").read_text().strip()
        if not head.startswith("ref:"):
            return head
        ref = head.split(":", 1)[1].strip()
        # A worktree keeps its branches in the checkout it was added from.
        shared = git_dir / "commondir"
        common = (git_dir / shared.read_text().strip()).resolve() if shared.is_file() else git_dir
        for home in (git_dir, common):
            if (home / ref).is_file():
                return (home / ref).read_text().strip()
        for line in (common / "packed-refs").read_text().splitlines():
            commit, _, name = line.partition(" ")
            if name == ref:
                return commit
    except OSError:
        pass
    return None


def executable_version(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            match = re.search(r"(?:^|\t)Version:\s*(\S+)", line)
            if match:
                return match.group(1)
    raise ValueError(f"{path}: APT log has no Version line")


def matrix_axes(path):
    """Hash LF-terminated row labels and column labels in their native order."""
    rows = hashlib.sha256()
    content = hashlib.sha256()
    with gzip.open(path, "rb") as handle:
        for line in handle:
            content.update(line)
            if not line.startswith(b"#"):
                break
        else:
            raise ValueError(f"{path}: missing matrix header")
        header = line.rstrip(b"\r\n").split(b"\t")
        if len(header) < 2:
            raise ValueError(f"{path}: missing value columns")
        n = 0
        for line in handle:
            content.update(line)
            label, sep, cells = line.partition(b"\t")
            if not sep or not label or cells.count(b"\t") + 2 != len(header):
                raise ValueError(f"{path}: unexpected width at row {n + 1}")
            rows.update(label + b"\n")
            n += 1
    cols = header[1:]
    return {"n_rows": n, "n_columns": len(cols), "row_axis_sha256": rows.hexdigest(),
            "column_axis_sha256": hashlib.sha256(b"\n".join(cols) + b"\n").hexdigest(),
            "text_sha256": content.hexdigest()}


def hdf_axes(path):
    import h5py

    axes = {}
    with h5py.File(path, "r") as h5:
        if h5["Data"].shape != (len(h5["RowNames"]), len(h5["ColNames"])):
            raise ValueError(f"{path}: the summary matrix and label dimensions disagree")
        for axis, dataset, field in (("row", h5["RowNames"], "probeset_id"),
                                     ("column", h5["ColNames"], "sample_id")):
            digest = hashlib.sha256()
            for start in range(0, len(dataset), 16384):
                for label in dataset.fields(field)[start:start + 16384]:
                    digest.update(bytes(label).rstrip(b"\0") + b"\n")
            axes[axis + "_axis_sha256"] = digest.hexdigest()
        axes["n_rows"], axes["n_columns"] = h5["Data"].shape
    axes["file_sha256"] = file_sha256(path)
    return axes


def vcf_facts(path):
    version, counts, samples, sites, records = Path(path).read_text().splitlines()
    n_samples, n_records = map(int, counts.split())
    return version, {"n_samples": n_samples, "n_records": n_records,
                     "panel_samples_sha256": samples, "site_axis_sha256": sites,
                     "panel_records_sha256": records}


def table_facts(path):
    opener = gzip.open if str(path).endswith(".gz") else open
    digest = hashlib.sha256()
    with opener(path, "rb") as handle:
        header = next(handle)
        digest.update(header)
        n = 0
        for line in handle:
            digest.update(line)
            n += 1
    return {"n_rows": n, "text_sha256": digest.hexdigest()}


def collect(job):
    inp, params = job.input, job.params
    inputs = {}
    for label, path in zip(params.input_names, inp.source_files):
        inputs[label] = {"file": Path(path).name, "file_sha256": file_sha256(path)}
    cohort = [(array, Path(path).name, file_sha256(path))
              for array, path in zip(params.array_ids, inp.cels)]
    inputs["calling_cohort"] = {"n_arrays": len(cohort), "ordered_arrays_cels_sha256": identity(cohort)}
    apt = str(params.apt_image)
    apt_image = {"file_sha256": file_sha256(apt)} if Path(apt).is_file() else {"container": apt}
    tools = {name: {**apt_image, "version": executable_version(path)}
             for name, path in zip(params.executables, inp.tool_logs)}
    dish = str(params.dish_image)
    if dish != apt and "apt-geno-qc-axiom" in tools:
        dish_identity = {"file_sha256": file_sha256(dish)} if Path(dish).is_file() else {"container": dish}
        tools["apt-geno-qc-axiom"] = {**dish_identity, "version": tools["apt-geno-qc-axiom"]["version"]}
    tables = {}
    versions = set()
    for build, path in zip(("hg19", "hg38"), inp.vcf_axes):
        version, tables[build] = vcf_facts(path)
        versions.add(version)
    if len(versions) != 1:
        raise ValueError("The VCFs were fingerprinted with different bcftools versions")
    tools["bcftools"] = {"version": versions.pop(), "container": params.bcf_image}
    lift_bcf, plugin = Path(inp.lift_version).read_text().splitlines()
    tools["bcftools_liftover"] = {"container": params.lift_image, "version": plugin,
                                "bcftools_version": lift_bcf}
    tools["samtools"] = {"container": params.sam_image, "version": Path(inp.sam_version).read_text().strip()}
    for path in inp.matrices:
        path = Path(path)
        key = path.parent.name + "/" + path.name
        tables[key] = hdf_axes(path) if path.suffix == ".a5" else matrix_axes(path)
    # Each table is checked against the column dictionary before the record
    # names it, so a record exists only for tables that match their definitions.
    # Imported here: the Snakefile also loads this file, before the scripts
    # folder is on the module search path.
    sys.dont_write_bytecode = True
    from check_qc_tables import check_tables

    faults = check_tables(str(params.dictionary), [str(path) for path in inp.qc_tables])
    if faults:
        raise ValueError("\n".join(faults))
    for path in inp.qc_tables:
        tables[Path(path).name] = table_facts(path)
    for label, path in (("psam", inp.psam), ("id_map", inp.id_map)):
        tables[label] = {"file_sha256": file_sha256(path)}
    # Only what is read when the run starts. The options the rules pass to
    # the tools are fixed in the rules, and the commit names them.
    parameters = {"export_probe_list": params.export_list, "keep_summaries_and_models": params.keep_models}
    xml = inp.source_files[list(params.input_names).index("apt_arguments")]
    thresholds = {
        p.get("currentValue") for p in ElementTree.parse(xml).iter("Parameter")
        if p.get("name") == "brlmmp-MS" and p.get("currentValue")
    }
    parameters["brlmmp_MS"] = sorted(thresholds)
    record = {"module": "genotyping", "units_version": 1, "tools": tools, "parameters": parameters, "inputs": inputs}
    record["run_id"] = identity(record)[:16]
    # The commit is read here, when the record is written, and is not a
    # parameter of the rule: a parameter that changed with every commit would
    # plan the record again over a finished run whenever the module's pin moved.
    record.update(git_commit=revision(module_dir(job.scriptdir)), tables=tables)
    Path(job.output[0]).write_text(json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    collect(snakemake)
