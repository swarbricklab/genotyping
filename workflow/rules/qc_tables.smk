rule collect_arrays:
    """Summarize every submitted CEL and its exported hg38 calls."""
    input:
        sample_map=rules.map_donors.output.mapping,
        id_map=id_map,
        report=rules.keep_apt_report.output.report,
        dish=rules.keep_dqc_report.output.report,
        step1=rules.keep_step1_report.output.report,
        vcf=vcf_hg38,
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
        otv_kept=rules.keep_otv_lists.output.keep_list,
        otv_removed=rules.keep_otv_lists.output.remove_list,
        unknown_position=rules.keep_unknown_position_records.output.records,
        exported_hg19=vcf_hg19,
        lifted_hg38=vcf_hg38,
        lift_rejected=rules.liftover_rejects.output.reject,
    output:
        table=qc_dir / "probesets.genotyping.tsv.gz",
    log:
        logs / "collect_probesets.log",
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
