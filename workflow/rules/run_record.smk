# Identify the caller inputs and the ordered axes of the delivered evidence.
record_bcf_image = workflow.get_rule("format_vcf").container_img


def record_sources(w):
    sources = {
        "sample_sheet": config["deps"]["donors"],
        # The argument file of the calling step, whose calls the VCFs hold.
        "apt_arguments": config["refs"]["apt"]["step2_arg_file"],
        "ps2snp": config["refs"]["apt"]["ps2snp"],
        "annotation": config["refs"]["apt"]["annotation"],
        "hg19_fasta_gz": config["refs"]["genomes"]["hg19"],
        "lift_chain_gz": config["refs"]["genomes"]["chain"],
    }
    sources.update(apt_library(sources["apt_arguments"]))
    # The list of X, Y, MT and pseudoautosomal probe sets that ps-metrics reads.
    sources["special_snps"] = config["refs"]["apt"]["special_snps"]
    # The argument files of the two QC steps before the calling step, Dish QC
    # and the Step 1 call rate, each with the library files it selects.
    for stage, key in [("dqc", "dqc_arg_file"), ("step1", "step1_arg_file")]:
        xml = config["refs"]["apt"][key]
        sources[stage + "_arguments"] = xml
        sources.update(
            {stage + "_" + name: path for name, path in apt_library(xml).items()}
        )
    if config["refs"]["apt"].get("discrepancies"):
        sources["independent_discrepancies"] = config["refs"]["apt"]["discrepancies"]
    for chrom, path in zip(GRCH38_CHR_ORDER, rules.prepare_hg38.input.src):
        sources["hg38_chromosome_" + chrom] = path
    return sources


record_logs = {
    "apt-geno-qc-axiom": rules.dqc.log.qc,
    "apt-genotype-axiom-step1": rules.call_rate_qc.log.axiom,
    "apt-genotype-axiom": rules.apt.log.axiom,
    "ps-metrics": rules.ps_metrics.log.ps,
    "ps-classification": rules.ps_classification.log.ps,
    "otv-caller": rules.otv_caller.log.otv,
    "apt-format-result": rules.make_vcf.log.apt,
}

if not otv_recall:
    del record_logs["otv-caller"]


rule fingerprint_vcf:
    input:
        vcf=lambda w: {"hg19": vcf_hg19, "hg38": vcf_hg38}[w.build],
        script=scripts_dir / "vcf_axes.sh",
    output:
        temp(qc_dir / "axes/{build}.txt"),
    log:
        logs / "qc/axes_{build}.log",
    wildcard_constraints:
        build="hg19|hg38",
    container:
        record_bcf_image
    shell:
        "bash {input.script:q} {input.vcf:q} {output:q} 2>{log:q}"


rule samtools_version:
    output:
        temp(qc_dir / "versions/samtools.txt"),
    container:
        workflow.get_rule("prepare_hg19").container_img
    shell:
        "samtools --version-only >{output:q}"


rule liftover_version:
    output:
        temp(qc_dir / "versions/liftover.txt"),
    container:
        workflow.get_rule("liftover").container_img
    shell:
        # The pinned plugin prints its own release in its help banner.
        # Some builds return 1 after printing help.
        r"""
        help=$(bcftools +liftover -h 2>&1) || test $? -eq 1
        release=$(printf '%s\n' "$help" | sed -n 's/^About:.*(version \([^ )]*\).*/\1/p')
        test -n "$release"
        bcftools --version-only >{output:q}
        printf '%s\n' "$release" >>{output:q}
        """


rule write_run_record:
    input:
        source_files=lambda w: list(record_sources(w).values()),
        cels=[a.cel_path for a in record_arrays],
        tool_logs=list(record_logs.values()),
        sam_version=rules.samtools_version.output[0],
        lift_version=rules.liftover_version.output[0],
        vcf_axes=expand(qc_dir / "axes/{build}.txt", build=["hg19", "hg38"]),
        matrices=list(rules.keep_apt_calls.output)
        + (
            [
                rules.keep_otv_recall.output.calls,
                rules.keep_otv_recall.output.confidences,
            ]
            if otv_recall
            else []
        )
        + (
            list(rules.keep_apt_models.output)
            + (list(rules.keep_otv_models.output) if otv_recall else [])
            if keep_summaries_and_models
            else []
        ),
        qc_tables=[
            rules.collect_arrays.output.table,
            rules.collect_arrays.output.plates,
            rules.collect_probesets.output.table,
            rules.collect_probe_alleles.output.table,
        ]
        + ([rules.collect_array_calls.output.table] if otv_recall else []),
        # The QC front end's own summaries (rules/qc.smk), fingerprinted as
        # they are: comma-separated files outside the column dictionary.
        qc_summaries=[
            rules.filter_dqc.output.summary,
            rules.filter_call_rate.output.summary,
            rules.plate_qc.output.plate_report,
        ],
        psam=psam,
        id_map=id_map,
        image=apt_image_file,
    output:
        qc_dir / "run.json",
    params:
        input_names=lambda w: list(record_sources(w)),
        array_ids=[a.array_id for a in record_arrays],
        executables=list(record_logs),
        apt_image=apt_container,
        otv_recall=otv_recall,
        keep_models=keep_summaries_and_models,
        # The sample QC gates (rules/qc.smk): they decide which arrays the
        # calling step fits.
        qc_gates={
            "dqc_threshold": float(_dqc_threshold),
            "call_rate_threshold": float(_cr_threshold),
            "plate_call_rate_threshold": float(_plate_cr_threshold),
            "plate_pass_rate_threshold": float(_plate_pass_threshold),
            "exclude_failing_dqc": _exclude_failing_dqc,
            "exclude_failing_call_rate": _exclude_failing_call_rate,
            "exclude_failing_plates": _exclude_failing_plates,
        },
        # A parameter, not an input: a new checkout of the module changes the
        # file's time, which would make an input rerun the rule.
        dictionary=scripts_dir.parent / "schemas" / "qc_columns.tsv",
        bcf_image=record_bcf_image,
        lift_image=workflow.get_rule("liftover").container_img,
        sam_image=workflow.get_rule("prepare_hg19").container_img,
    script:
        "../scripts/run_record.py"
