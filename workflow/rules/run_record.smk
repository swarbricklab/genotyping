# Identify the caller inputs and the ordered axes of the delivered evidence.
record_bcf_image = workflow.get_rule("format_vcf").container_img


def record_sources(w):
    sources = {
        "sample_sheet": config["deps"]["donors"],
        "apt_arguments": config["refs"]["apt"]["arg_file"],
        "ps2snp": config["refs"]["apt"]["ps2snp"],
        "annotation": config["refs"]["apt"]["annotation"],
        "hg19_fasta_gz": config["refs"]["genomes"]["hg19"],
        "lift_chain_gz": config["refs"]["genomes"]["chain"],
    }
    sources.update(apt_library(sources["apt_arguments"]))
    if config["refs"]["apt"].get("discrepancies"):
        sources["independent_discrepancies"] = config["refs"]["apt"]["discrepancies"]
    for stage, xml in [("dqc", dqc_arg_file), ("step1", step1_arg_file)]:
        if not xml:
            continue
        sources[stage + "_arguments"] = xml
        sources.update(
            {stage + "_" + name: path for name, path in apt_library(xml).items()}
        )
    for chrom, path in zip(GRCH38_CHR_ORDER, rules.prepare_hg38.input.src):
        sources["hg38_chromosome_" + chrom] = path
    return sources


early_logs = {}
if dqc_arg_file:
    early_logs["apt-geno-qc-axiom"] = rules.dish_qc.log.apt
if step1_arg_file:
    early_logs["apt-genotype-axiom-step1"] = rules.step1_call_rate.log.apt

record_logs = {
    **early_logs,
    "apt-genotype-axiom": rules.apt.log.axiom,
    "ps-metrics": rules.ps_metrics.log.ps,
    "ps-classification": rules.ps_classification.log.ps,
    "otv-caller": rules.otv_caller.log.otv,
    "apt-format-result": rules.make_vcf.log.apt,
}

if not legacy_otv:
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
        + (list(rules.keep_otv_calls.output) if legacy_otv else [])
        + (
            list(rules.keep_apt_models.output)
            + (list(rules.keep_otv_models.output) if legacy_otv else [])
            if keep_summaries_and_models
            else []
        ),
        qc_tables=[
            rules.collect_arrays.output.table,
            rules.collect_arrays.output.plates,
            rules.collect_probesets.output.table,
            rules.collect_probe_alleles.output.table,
        ]
        + ([rules.collect_array_calls.output.table] if legacy_otv else []),
        psam=psam,
        id_map=id_map,
        image=apt_image_file,
        dish_image=dish_image_file,
    output:
        qc_dir / "run.json",
    conda:
        "../envs/run_record.yaml"
    params:
        input_names=lambda w: list(record_sources(w)),
        array_ids=[a.array_id for a in record_arrays],
        executables=list(record_logs),
        apt_image=apt_container,
        dish_image=dish_container,
        export_list="OTV.keep.ps" if legacy_otv else "Recommended.ps",
        keep_models=keep_summaries_and_models,
        # A parameter, not an input: a new checkout of the module changes the
        # file's time, which would make an input rerun the rule.
        dictionary=scripts_dir.parent / "schemas" / "qc_columns.tsv",
        bcf_image=record_bcf_image,
        lift_image=workflow.get_rule("liftover").container_img,
        sam_image=workflow.get_rule("prepare_hg19").container_img,
    script:
        "../scripts/run_record.py"
