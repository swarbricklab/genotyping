# Run affy power-tools on (axiom) SNP arrays
rule apt:
    """
    Runs Affymetrix Power Tools (APT) to perform genotyping on SNP arrays using the provided CEL files and annotation.

    """
    input:
        image=apt_image_file,
        cels=[array.cel_path for array in record_arrays],
        library=lambda w: list(
            apt_library(config["refs"]["apt"]["step2_arg_file"]).values()
        ),
        # The CEL list of the last gate that can remove an array, so failing
        # arrays cannot enter the batch clustering. A gate that only flags passes
        # the same arrays in the same order, so apt does not wait for it.
        cel_list=(
            rules.plate_qc.output.cel_list
            if _exclude_failing_call_rate or _exclude_failing_plates
            else (
                rules.filter_dqc.output.cel_list
                if _exclude_failing_dqc
                else rules.list_cel_files.output.cel_list
            )
        ),
        arg_file=config["refs"]["apt"]["step2_arg_file"],
    output:
        axiom_calls=temp(out_dir / "apt/AxiomGT1.calls.txt"),
        axiom_summary=temp(out_dir / "apt/AxiomGT1.summary.txt"),
        axiom_snp_posteriors=temp(out_dir / "apt/AxiomGT1.snp-posteriors.txt"),
        apt_report=out_dir / "apt/AxiomGT1.report.txt",
        axiom_dir=temp(directory(out_dir / "apt")),
        data_dir=temp(directory(out_dir / "apt/AxiomAnalysisSuiteData")),
    log:
        console=logs / "apt/console.log",
        axiom=logs / "apt/apt-genotype-axiom.log",
    container:
        apt_container
    shell:
        # NOTE: for now I'm assuming the SNP file format is UKB
        #       - TODO: make more generic to process the PMDA array type
        # Uses the Step2 SNP-specific-priors arg file (Best Practices step 7).
        """
        annotation_dir=$(dirname {input.arg_file})
        apt-genotype-axiom \
            --cel-files {input.cel_list} \
            --out-dir {output.axiom_dir} \
            --batch-folder {output.axiom_dir} \
            --arg-file {input.arg_file} \
            --analysis-files-path $annotation_dir \
            --dual-channel-normalization true \
            --summaries --write-models \
            --console-add-neg-select WARNING,summary,debug \
            --log-file {log.axiom} \
            >{log.console} 2>&1
        """


# Run SNPolisher ps-metrics
rule ps_metrics:
    """
    Runs SNPolisher to generate performance metrics for SNPs using posterior and call files.

    """
    input:
        image=apt_image_file,
        axiom_snp_posteriors=out_dir / "apt/AxiomGT1.snp-posteriors.txt",
        axiom_calls=out_dir / "apt/AxiomGT1.calls.txt",
        axiom_summary=out_dir / "apt/AxiomGT1.summary.txt",
        apt_report=out_dir / "apt/AxiomGT1.report.txt",
        special_snps=config["refs"]["apt"]["special_snps"],
    output:
        metrics=temp(out_dir / "ps_metrics/metrics.txt"),
    log:
        ps=logs / "ps_metrics/ps_metrics.log",
        console=logs / "ps_metrics/console.log",
    group:
        "snpolisher"
    container:
        apt_container
    shell:
        # --summary-file, --report-file and --special-snps let ps-metrics judge
        # chrX/Y/MT/PAR probesets by sex, as the Best-Practices SNP QC asks.
        # --do-pHW keeps the Hardy-Weinberg metric. --use-ssp adds the metrics
        # for building SNP-specific priors; it changes no classification and
        # is kept to match cna_profiler.
        """
        ps-metrics --posterior-file {input.axiom_snp_posteriors} \
            --call-file {input.axiom_calls} \
            --summary-file {input.axiom_summary} \
            --report-file {input.apt_report} \
            --special-snps {input.special_snps} \
            --do-pHW true \
            --use-ssp true \
            --metrics-file {output.metrics} \
            --log-file {log.ps} \
            --console-add-neg-select WARNING,summary,debug \
            >{log.console} 2>&1
        """


# Run SNPolisher ps-classification
rule ps_classification:
    """
    Runs SNPolisher to classify SNPs using performance metrics and an annotation file.

    """
    input:
        image=apt_image_file,
        metrics=out_dir / "ps_metrics/metrics.txt",
        ps2snp_file=config["refs"]["apt"]["ps2snp"],
    output:
        recommended=temp(out_dir / "ps_classification/Recommended.ps"),
        off_target=temp(out_dir / "ps_classification/OffTargetVariant.ps"),
        class_dir=temp(directory(out_dir / "ps_classification/")),
    log:
        ps=logs / "ps_classification/ps_classification.log",
        console=logs / "ps_classification/console.log",
    group:
        "snpolisher"
    container:
        apt_container
    params:
        # Read when the job starts: rules/keep.smk, which lists the classes, is
        # included after this file.
        classes=lambda w: PS_CLASSES,
    shell:
        # The classifier writes a class list only for a class with members, so
        # a list with no probe set is written here for a class it leaves out:
        # every list is kept under qc/, and a rule may name one as its input.
        """
        ps-classification --species-type human \
            --metrics-file {input.metrics} \
            --output-dir {output.class_dir} \
            --ps2snp-file {input.ps2snp_file} \
            --log-file {log.ps} \
            --console-add-neg-select WARNING,summary,debug \
            >{log.console} 2>&1
        for ps_class in {params.classes}; do
            test -e {output.class_dir}/$ps_class.ps || echo probeset_id >{output.class_dir}/$ps_class.ps
        done
        """


# Off-target-variant (OTV) recall, as the vendor's guide describes it:
# otv-caller calls again the probe sets the first classification put in its
# OffTargetVariant class, with a fifth cluster for the off-target allele, and
# ps-metrics and ps-classification then classify the recalled calls. The
# probe sets that classification recommends are recovered: the VCFs carry
# them with their recalled calls, flagged OTV_RECALLED (rule
# add_recalled_records in bcftools.smk). Only with qc.otv_recall true, the
# default.
rule otv_caller:
    """
    Runs SNPolisher's otv-caller on the probe sets of the first classification's OffTargetVariant class.

    """
    input:
        rules.apt.output,
        image=apt_image_file,
        off_target=rules.ps_classification.output.off_target,
        axiom_dir=out_dir / "apt/",
        class_dir=out_dir / "ps_classification/",
    output:
        calls=temp(out_dir / "otv_caller/OTV.calls.txt"),
        posteriors=temp(out_dir / "otv_caller/OTV.snp-posteriors.txt"),
        summary=temp(out_dir / "otv_caller/OTV.summary.txt"),
        otv_dir=temp(directory(out_dir / "otv_caller/")),
    log:
        otv=logs / "otv_caller/otv_caller.log",
        console=logs / "otv_caller/console.log",
    group:
        "vcf_writing"
    container:
        apt_container
    shell:
        # ps_classification writes the class list with no probe set when the
        # class is empty. There is then nothing to recall: the run stops here
        # and says how to go on, while the calling step's batch is still on disk.
        """
        if [ -z "$(sed -n 2p {input.off_target:q})" ]; then
            echo "The first classification put no probe set in its OffTargetVariant class, so there is nothing to recall. Set qc.otv_recall to false and run again." | tee {log.console:q} >&2
            exit 1
        fi
        otv-caller --pid-file {input.off_target} \
            --batch-folder {input.axiom_dir} \
            --output-dir {output.otv_dir} \
            --log-file {log.otv} \
            --console-add-neg-select WARNING,summary,debug \
            >{log.console} 2>&1
        """


rule ps_metrics_otv:
    """
    Runs SNPolisher's ps-metrics on the recalled calls and cluster models, with the options of ps_metrics.

    """
    input:
        image=apt_image_file,
        otv_dir=rules.otv_caller.output.otv_dir,
        posteriors=rules.otv_caller.output.posteriors,
        calls=rules.otv_caller.output.calls,
        summary=rules.otv_caller.output.summary,
        # The kept copy: it outlives the calling step's temporary folder. Its
        # time is left out, as in format_vcf.
        apt_report=ancient(qc_dir / "apt/AxiomGT1.report.txt"),
        special_snps=config["refs"]["apt"]["special_snps"],
    output:
        metrics=temp(out_dir / "otv_metrics/metrics.txt"),
    log:
        ps=logs / "otv_metrics/ps_metrics.log",
        console=logs / "otv_metrics/console.log",
    group:
        "vcf_writing"
    container:
        apt_container
    shell:
        # ps-metrics 2.12.0 stops without --summary-file. The report and the
        # special-SNP list score the X, Y and MT probe sets by sex, as in
        # ps_metrics.
        """
        ps-metrics --posterior-file {input.posteriors} \
            --call-file {input.calls} \
            --summary-file {input.summary} \
            --report-file {input.apt_report} \
            --special-snps {input.special_snps} \
            --do-pHW true \
            --use-ssp true \
            --metrics-file {output.metrics} \
            --log-file {log.ps} \
            --console-add-neg-select WARNING,summary,debug \
            >{log.console} 2>&1
        """


rule ps_classification_otv:
    """
    Runs SNPolisher's ps-classification on the metrics of the recalled probe sets; its recommended list holds the recovered probe sets.

    """
    input:
        image=apt_image_file,
        metrics=rules.ps_metrics_otv.output.metrics,
        ps2snp_file=config["refs"]["apt"]["ps2snp"],
    output:
        recommended=temp(out_dir / "otv_classification/Recommended.ps"),
        class_dir=temp(directory(out_dir / "otv_classification/")),
    log:
        ps=logs / "otv_classification/ps_classification.log",
        console=logs / "otv_classification/console.log",
    group:
        "vcf_writing"
    container:
        apt_container
    shell:
        # The classifier writes a class list only for a class with members, so
        # an empty recommended list is written here when it writes none.
        """
        ps-classification --species-type human \
            --metrics-file {input.metrics} \
            --output-dir {output.class_dir} \
            --ps2snp-file {input.ps2snp_file} \
            --log-file {log.ps} \
            --console-add-neg-select WARNING,summary,debug \
            >{log.console} 2>&1
        test -e {output.recommended} || echo probeset_id >{output.recommended}
        """


rule export_recalled:
    """
    Runs apt-format-result on the recalled calls of the recovered probe sets.

    """
    input:
        image=apt_image_file,
        otv_dir=rules.otv_caller.output.otv_dir,
        calls=rules.otv_caller.output.calls,
        class_dir=rules.ps_classification_otv.output.class_dir,
        recovered=rules.ps_classification_otv.output.recommended,
        annotation=config["refs"]["apt"]["annotation"],
    output:
        vcf_file=temp(out_dir / "otv_export/recalled.b37.vcf"),
    log:
        apt=logs / "otv_export/apt_format_result.log",
        console=logs / "otv_export/console.log",
    group:
        "vcf_writing"
    container:
        apt_container
    shell:
        # The exporter writes the off-target cluster's code (-2) as a missing
        # genotype, as it does a no call. With no probe set recovered there is
        # nothing to export, and the file is left empty.
        """
        if [ -n "$(sed -n 2p {input.recovered:q})" ]; then
            apt-format-result --calls-file {input.calls:q} \
                --snp-list-file {input.recovered:q} \
                --annotation-file {input.annotation} \
                --export-vcf-file {output.vcf_file} \
                --log-file {log.apt} \
                --console-add-neg-select WARNING,summary,debug \
                >{log.console} 2>&1
        else
            : >{output.vcf_file}
            : >{log.apt}
            : >{log.console}
        fi
        """


rule make_vcf:
    """
    Runs apt-format-result to generate a VCF file from the APT outputs using the SNP annotation file.

    """
    input:
        image=apt_image_file,
        # The recommended probe sets, as ps-classification lists them. The kept
        # list outlives this rule's temporary outputs, so its time is left out
        # of the comparison: a kept copy newer than the delivered VCFs would
        # otherwise plan APT and every rule after it again.
        probe_list=ancient(qc_dir / "snpolisher/Recommended.ps"),
        batch=rules.apt.output.axiom_dir,
        data_dir=out_dir / "apt/AxiomAnalysisSuiteData/",
        apt_dir=out_dir / "apt",
        annotation=config["refs"]["apt"]["annotation"],
    output:
        vcf_file=temp(out_dir / "make_vcf/combined.b37.vcf"),
    log:
        apt=logs / "make_vcf/apt_format_result.log",
        console=logs / "make_vcf/console.log",
    group:
        "vcf_writing"
    container:
        apt_container
    shell:
        # apt-format-result reads the genotype bin one probe set at a time, which is
        # slow from Lustre, so it reads a job-local copy. The copy is passed relative
        # to the batch folder, which the VCF header names; with an absolute path the
        # export writes nothing.
        """
        local_dir=$(mktemp -d)
        trap 'rm -rf "$local_dir"' EXIT
        cp -r {input.data_dir}/. "$local_dir"
        data_dir=$(realpath --relative-to {input.batch:q} "$local_dir")
        apt-format-result --batch-folder {input.batch:q} \
            --batch-folder-data-dir $data_dir \
            --snp-list-file {input.probe_list:q} \
            --annotation-file {input.annotation} \
            --export-vcf-file {output.vcf_file} \
            --log-file {log.apt} \
            --console-add-neg-select WARNING,summary,debug \
            >{log.console} 2>&1
        """
