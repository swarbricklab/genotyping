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


rule keep_dqc_report:
    """
    Keeps apt-geno-qc-axiom's Dish QC report on every submitted array, with its plate and well.
    """
    input:
        dqc_dir=rules.dqc.output.dqc_dir,
        report=rules.dqc.output.report,
    output:
        report=qc_dir / "dish/apt2-genotype.report.txt",
    run:
        keep_files.keep(input.report, output.report, drop_apt_time=True)


rule keep_step1_report:
    """
    Keeps the report of the Step 1 call-rate pass on the arrays that pass Dish QC (all of them when qc.exclude_failing_dqc is false).
    """
    input:
        cr_dir=rules.call_rate_qc.output.cr_dir,
        report=rules.call_rate_qc.output.report,
    output:
        report=qc_dir / "step1/AxiomGT1.report.txt",
    run:
        keep_files.keep(input.report, output.report, drop_apt_time=True)


rule keep_unknown_position_records:
    """
    Keeps the records apt-format-result writes for probe sets with no position, which format_vcf drops.
    """
    input:
        vcf=exported_vcf,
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
        # even though the folder stays.
        recommended=rules.ps_classification.output.recommended,
        off_target=rules.ps_classification.output.off_target,
    output:
        performance=qc_dir / "snpolisher/Ps.performance.txt.gz",
        recommended=qc_dir / "snpolisher/Recommended.ps",
        classes=expand(qc_dir / "snpolisher/{ps_class}.ps", ps_class=PS_CLASSES),
    run:
        # Of these files, only the performance table holds APT's time line.
        for kept in output:
            source = Path(input.class_dir) / Path(kept).name.removesuffix(".gz")
            keep_files.keep(source, kept, drop_apt_time=kept == output.performance)


# The call evidence: the matrices behind each call, with one row per probe set
# and one column per array (its CEL file name). apt-genotype-axiom writes them
# for every probe set into its batch folder, and apt-format-result writes the
# VCFs' genotypes from that batch, but for the probe sets the OTV recall
# recovers, whose genotypes come from otv-caller's matrices (kept below).
#
# These are large: on 360 arrays the calling step's confidences are 2.4 GB of
# text. So each is kept by a cluster job (resources in
# profiles/workflow/config.yaml) that reads and writes it a block at a time,
# under the tool's own name, gzipped at gzip's default level: on 11.0 GB of
# text matrices from 360 arrays level 6 gives 3.4 GB in 9 min of CPU, against
# 3.9 GB in 2 min at level 1 and 3.4 GB in 40 min at level 9. What records
# when a tool ran is left out, as for the reports above, so a rerun writes the
# same bytes: APT's time line and the guid line of the calling step's cluster
# models (see keep_files.py). The calls and confidences are always kept; the
# signal summaries and cluster models, the larger part, unless
# qc.keep_summaries_and_models is false. The OTV recall's matrices hold only
# the OffTargetVariant class (1,915 probe sets on 360 arrays), so they are
# kept in the Snakemake process.
keep_summaries_and_models = (config.get("qc") or {}).get(
    "keep_summaries_and_models", True
)


rule keep_apt_calls:
    """
    Keeps apt-genotype-axiom's call and confidence matrices, from which the VCFs' genotypes are written.
    """
    input:
        apt_dir=out_dir / "apt",
        calls=rules.apt.output.axiom_calls,
    output:
        calls=qc_dir / "apt/AxiomGT1.calls.txt.gz",
        confidences=qc_dir / "apt/AxiomGT1.confidences.txt.gz",
    run:
        for kept in output:
            source = Path(input.apt_dir) / Path(kept).stem
            keep_files.keep(source, kept, drop_apt_time=True)


rule keep_apt_models:
    """
    Keeps apt-genotype-axiom's cluster models for each probe set and its signal summaries.
    """
    input:
        apt_dir=out_dir / "apt",
        posteriors=rules.apt.output.axiom_snp_posteriors,
        summaries=rules.apt.output.axiom_summary,
    output:
        posteriors=qc_dir / "apt/AxiomGT1.snp-posteriors.txt.gz",
        summaries=qc_dir / "apt/AxiomGT1.summary.txt.gz",
    run:
        keep_files.keep(
            input.posteriors, output.posteriors, drop_apt_time=True, drop_guid=True
        )
        keep_files.keep(input.summaries, output.summaries, drop_apt_time=True)


rule keep_otv_recall:
    """
    Keeps what the OTV recall writes: otv-caller's lists and its call and confidence matrices, and the second classification's metrics, performance table and recommended list (the recovered probe sets).
    """
    input:
        otv_dir=out_dir / "otv_caller",
        calls=rules.otv_caller.output.calls,
        posteriors=rules.otv_caller.output.posteriors,
        metrics=rules.ps_metrics_otv.output.metrics,
        class_dir=out_dir / "otv_classification",
        recommended=rules.ps_classification_otv.output.recommended,
    output:
        keep_list=qc_dir / "otv_recall/OTV.keep.ps",
        remove_list=qc_dir / "otv_recall/OTV.remove.ps",
        calls=qc_dir / "otv_recall/OTV.calls.txt.gz",
        confidences=qc_dir / "otv_recall/OTV.confidences.txt.gz",
        metrics=qc_dir / "otv_recall/metrics.txt.gz",
        performance=qc_dir / "otv_recall/Ps.performance.txt.gz",
        recommended=qc_dir / "otv_recall/Recommended.ps",
    # Runs in the VCF-writing job, as add_call_quality there reads what it keeps.
    group:
        "vcf_writing"
    run:
        otv_dir, class_dir = Path(input.otv_dir), Path(input.class_dir)
        for name in ("OTV.keep.ps", "OTV.remove.ps"):
            keep_files.keep(otv_dir / name, qc_dir / "otv_recall" / name)
        for name in ("OTV.calls.txt", "OTV.confidences.txt"):
            keep_files.keep(
                otv_dir / name,
                qc_dir / "otv_recall" / (name + ".gz"),
                drop_apt_time=True,
            )
        keep_files.keep(input.metrics, output.metrics, drop_apt_time=True)
        keep_files.keep(
            class_dir / "Ps.performance.txt", output.performance, drop_apt_time=True
        )
        keep_files.keep(input.recommended, output.recommended)


rule keep_otv_models:
    """
    Keeps otv-caller's signal summaries, cluster models and choice of model (BIC), for the probe sets it keeps.
    """
    input:
        otv_dir=out_dir / "otv_caller",
        calls=rules.otv_caller.output.calls,
        posteriors=rules.otv_caller.output.posteriors,
        summary=rules.otv_caller.output.summary,
    output:
        summaries=qc_dir / "otv_recall/OTV.summary.txt.gz",
        posteriors=qc_dir / "otv_recall/OTV.snp-posteriors.txt.gz",
        bic=qc_dir / "otv_recall/OTV.BIC.txt.gz",
    run:
        for kept in output:
            source = Path(input.otv_dir) / Path(kept).stem
            keep_files.keep(source, kept, drop_apt_time=True)


rule collect_array_calls:
    """
    Lists each call the OTV recall gives otherwise than the calling step, with both calls in the tools' codes.
    """
    input:
        apt_calls=rules.keep_apt_calls.output.calls,
        otv_calls=rules.keep_otv_recall.output.calls,
        sample_map=rules.map_donors.output.mapping,
    output:
        table=qc_dir / "array_calls.genotyping.tsv.gz",
    log:
        logs / "collect_array_calls.log",
    params:
        # A parameter, not an input: a new checkout of the module changes the
        # file's time, which would make an input rerun the rule.
        dictionary=scripts_dir.parent / "schemas" / "qc_columns.tsv",
    script:
        "../scripts/array_calls.py"
