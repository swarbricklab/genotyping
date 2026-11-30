# Keep the small files APT and SNPolisher write, under qc/ beside the VCFs.
#
# The tools write into folders marked temp(), which Snakemake deletes once the
# last rule that reads them has run. Each rule here names the temporary folder
# it copies from as an input, so the folder is still there when it runs, and
# any temporary file inside it that another rule declares on its own. The
# copies keep the tools' own file names and formats. The two metric tables are
# gzipped: on a cohort of a few hundred arrays they are about 70 and 100 MB,
# and gzip makes them a fifth to a sixth of that. The probe set lists stay
# plain text, as the tools read them (under 10 MB each).
#
# APT writes the time a tool ran in one header line of the report and of the
# two metric tables, the only line in which two runs on the same CELs differ.
# The copies of those three files leave that line out, as remove_timestamps
# leaves the time stamps out of the VCFs, so a rerun writes the same bytes.
# Every other file, and every other line, is the tool's own. See keep_files.py.
keep_files = load_script("keep_files")

# The lists ps-classification writes for a human array: one per class of probe
# set, and Recommended.ps, the union of the classes it recommends.
PS_CLASSES = [
    "CallRateBelowThreshold",
    "Hemizygous",
    "MonoHighResolution",
    "NoMinorHom",
    "OffTargetVariant",
    "Other",
    "PolyHighResolution",
]


rule keep_apt_report:
    """
    Keeps APT's report on each array's final calls: call rate, heterozygosity, the computed sex, plate and well.
    """
    input:
        apt_dir=out_dir / "apt",
        report=out_dir / "apt/AxiomGT1.report.txt",
    output:
        report=qc_dir / "apt/AxiomGT1.report.txt",
    run:
        keep_files.keep(input.report, output.report, drop_apt_time=True)


rule keep_unknown_position_records:
    """
    Keeps the records apt-format-result writes for probe sets with no position, which format_vcf drops.
    """
    input:
        vcf=rules.make_vcf.output.vcf_file,
    output:
        records=qc_dir / "apt/unknown_position.vcf",
    run:
        keep_files.keep_unknown_position_records(input.vcf, output.records)


rule keep_ps_metrics:
    """
    Keeps the metrics SNPolisher's ps-metrics computes for each probe set.
    """
    input:
        metrics=out_dir / "ps_metrics/metrics.txt",
    output:
        metrics=qc_dir / "snpolisher/metrics.txt.gz",
    run:
        keep_files.keep(input.metrics, output.metrics, drop_apt_time=True)


rule keep_ps_classification:
    """
    Keeps what SNPolisher's ps-classification writes: each probe set's metrics with its class, the list of the probe sets in each class, and the recommended list.
    """
    input:
        class_dir=out_dir / "ps_classification",
        # A temporary file inside the temporary folder needs its own entry:
        # Snakemake removes it once no unfinished job lists the file itself,
        # which is when otv_caller ends, even though the folder stays.
        recommended=rules.ps_classification.output.recommended,
    output:
        performance=qc_dir / "snpolisher/Ps.performance.txt.gz",
        recommended=qc_dir / "snpolisher/Recommended.ps",
        classes=expand(qc_dir / "snpolisher/{ps_class}.ps", ps_class=PS_CLASSES),
    run:
        # Of these files, only the performance table holds APT's time line.
        for kept in output:
            source = Path(input.class_dir) / Path(kept).name.removesuffix(".gz")
            keep_files.keep(source, kept, drop_apt_time=kept == output.performance)


rule keep_otv_lists:
    """
    Keeps the lists SNPolisher's otv-caller writes: the recommended probe sets it passes on to the VCF, and those it removes.
    """
    input:
        otv_dir=out_dir / "otv_caller",
        keep_list=out_dir / "otv_caller/OTV.keep.ps",
    output:
        keep_list=qc_dir / "snpolisher/OTV.keep.ps",
        remove_list=qc_dir / "snpolisher/OTV.remove.ps",
    run:
        keep_files.keep(input.keep_list, output.keep_list)
        keep_files.keep(Path(input.otv_dir) / "OTV.remove.ps", output.remove_list)
