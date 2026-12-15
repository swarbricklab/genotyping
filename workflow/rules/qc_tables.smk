rule collect_arrays:
    """Summarize every submitted CEL and its exported hg38 calls."""
    input:
        sample_map=rules.map_donors.output.mapping,
        id_map=id_map,
        # The kept report outlives the temporary sample map this rule shares
        # with format_vcf, so its time is left out of the comparison: a kept
        # copy newer than the delivered files would otherwise plan APT and
        # every rule after it again.
        report=ancient(rules.keep_apt_report.output.report),
        dish=rules.keep_dqc_report.output.report,
        step1=rules.keep_step1_report.output.report,
        vcf=vcf_hg38,
        # Written by format_vcf beside the VCFs; its time is left out as the
        # report's is.
        x_counts=ancient(rules.format_vcf.output.x_counts),
    output:
        table=qc_dir / "arrays.genotyping.tsv",
        plates=qc_dir / "plates.genotyping.tsv",
    log:
        logs / "collect_arrays.log",
    params:
        # The thresholds of the two sample gates (rules/qc.smk).
        dqc_threshold=_dqc_threshold,
        call_rate_threshold=_cr_threshold,
    script:
        "../scripts/array_table.py"


rule collect_probesets:
    """Follow each named CDF unit through calling, classification and both builds."""
    input:
        cdf=lambda w: apt_library(config["refs"]["apt"]["step2_arg_file"])["cdf-file"],
        attempted=rules.keep_apt_calls.output.calls,
        performance=rules.keep_ps_classification.output.performance,
        recommended=rules.keep_ps_classification.output.recommended,
        otv_candidate=rules.keep_ps_classification.output.classes[
            PS_CLASSES.index("OffTargetVariant")
        ],
        otv_recovered=rules.keep_otv_recall.output.recommended if otv_recall else [],
        otv_performance=(rules.keep_otv_recall.output.performance if otv_recall else []),
        unknown_position=rules.keep_unknown_position_records.output.records,
        no_reference_allele=rules.flag_multiallelic_sites.output.no_reference,
        exported_hg19=vcf_hg19,
        lifted_hg38=vcf_hg38,
        lift_rejected=rules.liftover_rejects.output.reject,
    output:
        table=qc_dir / "probesets.genotyping.tsv.gz",
    log:
        logs / "collect_probesets.log",
    group:
        "probe_tables"
    resources:
        mem_mb=8192,
    script:
        "../scripts/probe_table.py"


rule collect_probe_alleles:
    """Map each lifted ALT to the original probe record and allele index."""
    input:
        hg19=vcf_hg19,
        hg38=vcf_hg38,
        annotation=config["refs"]["apt"]["annotation"],
        discrepancies=config["refs"]["apt"].get("discrepancies", []),
        reader=scripts_dir / "vendor_statements.py",
    output:
        table=qc_dir / "probeset_alleles.genotyping.tsv.gz",
    log:
        logs / "collect_probe_alleles.log",
    resources:
        mem_mb=4096,
    script:
        "../scripts/probe_vcf.py"
