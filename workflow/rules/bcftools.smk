# Add the probe sets the OTV recall recovers to the direct export (rules
# otv_caller to export_recalled in apt.smk). With none recovered the direct
# export passes through unchanged, so the VCFs are the same bytes as without
# the recall.
rule add_recalled_records:
    """
    Appends the recovered probe sets' records, flagged OTV_RECALLED, to the direct export.

    """
    input:
        vcf=rules.make_vcf.output.vcf_file,
        recalled=rules.export_recalled.output.vcf_file,
        script=scripts_dir / "add_recalled.awk",
    output:
        vcf_file=temp(out_dir / "otv_export/combined.b37.vcf"),
    log:
        logs / "add_recalled_records.log",
    group:
        "vcf_writing"
    container:
        "docker://quay.io/biocontainers/bcftools:1.21--h8b25389_0"
    shell:
        """
        if grep -q -v '^#' {input.recalled:q}; then
            awk -f {input.script:q} {input.recalled:q} {input.vcf:q} >{output.vcf_file:q} 2>{log:q}
        else
            cp {input.vcf:q} {output.vcf_file:q}
        fi
        """


# The export the VCFs are formatted from: with the OTV recall, the direct
# export and the recovered probe sets.
exported_vcf = (
    rules.add_recalled_records.output.vcf_file
    if otv_recall
    else rules.make_vcf.output.vcf_file
)


# The export writes each genotype as GT alone. The confidence of each call is
# joined in here as FORMAT/GQ, while the records still carry the probe set id
# and the samples their CEL file names, the keys of the confidence matrices.
rule add_call_quality:
    """
    Gives every genotype of the export the Phred scale of the caller's confidence, as FORMAT/GQ.
    """
    input:
        vcf=exported_vcf,
        # The kept matrices outlive the temporary export, so their times are
        # left out of the comparison: a kept copy newer than the delivered
        # VCFs would otherwise plan APT and every rule after it again. They
        # are named by path, as rules/keep.smk, which writes them, is included
        # after this file.
        confidences=ancient(qc_dir / "apt/AxiomGT1.confidences.txt.gz"),
        recalled=(
            ancient(qc_dir / "otv_recall/OTV.confidences.txt.gz") if otv_recall else []
        ),
    output:
        vcf_file=temp(out_dir / "call_quality/combined.b37.vcf"),
    log:
        logs / "add_call_quality.log",
    group:
        "vcf_writing"
    script:
        "../scripts/call_quality.py"


rule flag_multiallelic_sites:
    """
    Sets aside the records whose probe set names no reference allele, and flags the records at multi-allelic sites.
    """
    input:
        vcf=rules.add_call_quality.output.vcf_file,
        annotation=config["refs"]["apt"]["annotation"],
    output:
        vcf_file=temp(out_dir / "multiallelic/combined.b37.vcf"),
        no_reference=qc_dir / "apt/no_reference_allele.vcf",
    log:
        logs / "flag_multiallelic_sites.log",
    group:
        "vcf_writing"
    script:
        "../scripts/multiallelic_sites.py"


# Replace CEL file names by sample names
rule format_vcf:
    """
    Formats the generated VCF by removing unknown positions, reheadering, renaming chromosomes, and sorting it.

    """
    input:
        vcf=rules.flag_multiallelic_sites.output.vcf_file,
        donors=rules.map_donors.output.mapping,
        # The kept report outlives this rule's temporary inputs, so its time is
        # left out of the comparison: a kept copy newer than the delivered VCFs
        # would otherwise plan APT and every rule after it again. The awk
        # script writes genotypes, so an edit to it still runs this rule.
        report=ancient(qc_dir / "apt/AxiomGT1.report.txt"),
        ploidy=scripts_dir / "measured_ploidy.awk",
        intxy_map=rules.prepare_chromosome_maps.output.intxy_map,
        int_fai_hg19=rules.prepare_int_fai.output.int_fai,
    output:
        vcf_hg19=temp(out_dir / "format/combined.hg19.vcf"),
        # Each array's X calls outside the pseudoautosomal regions as APT
        # made them, before the ploidy rule changes any, for the arrays table.
        x_counts=qc_dir / "apt/x_nonpar_calls.raw.tsv",
    log:
        logs / "format_vcf.log",
    group:
        "vcf_writing"
    container:
        "docker://quay.io/biocontainers/bcftools:1.21--h8b25389_0"
    shell:
        """
        # Drop apt-format-result's no-position control-probe markers. The tag
        # is spelled UNKNOWNPOSITION by APT 2.10.2.x but UKNOWNPOSITION (sic)
        # by 2.10.0, and the marker line is otherwise invalid (POS 0, an
        # overflowed CHROM), so bcftools chokes on it if it survives. Match
        # the common substring to catch both spellings. The awk script also
        # writes chrX, chrY and MT calls at their ploidy (measured_ploidy.awk).
        awk -v x_counts={output.x_counts:q} -f {input.ploidy:q} {input.report:q} {input.vcf:q} \
            | bcftools reheader --fai {input.int_fai_hg19} \
            | bcftools reheader -s {input.donors} \
            | bcftools annotate --rename-chrs {input.intxy_map} \
            | bcftools sort \
            | bcftools view - -o {output.vcf_hg19} \
                2>{log}
        """


rule liftover:
    """
    Lifts over the VCF file from the hg19 reference genome to the hg38 reference genome using a chain file.

    Mitochondrial records are not lifted. The array's MT positions are positions
    on the revised Cambridge Reference Sequence (rCRS, NC_012920.1), which is
    the chrM of GRCh38. The UCSC chain describes the older hg19 chrM
    (NC_001807), so lifting the records would shift them by one or two bases.
    They are renamed to chrM, checked against the GRCh38 sequence and written
    at their own positions with their own alleles.
    """
    input:
        vcf_hg19=rules.format_vcf.output.vcf_hg19,
        chr_map=rules.prepare_chromosome_maps.output.chr_map,
        chain=rules.prepare_chain.output.chain,
        src_fa=rules.prepare_hg19.output.fa,
        # The plugin reads the index beside the source FASTA. As an input the
        # temporary index is still there when the lift runs; otherwise it is
        # rebuilt by the job and left behind as a file no rule owns.
        src_fai=rules.prepare_hg19.output.fai,
        target_fa=rules.prepare_hg38.output.fa,
        target_fai=rules.prepare_hg38.output.fai,
    output:
        vcf_hg38=temp(out_dir / "liftover/combined.hg38.vcf"),
    log:
        logs / "liftover.log",
    group:
        "vcf_writing"
    container:
        "docker://yangyxt/bcftools_liftover:1.18"
    shell:
        """
        # norm -c e stops the run if an MT record's REF is not the GRCh38 base.
        (
            bcftools view -t ^MT {input.vcf_hg19} \
                | bcftools annotate --rename-chrs {input.chr_map} \
                | bcftools +liftover -- \
                    --chain {input.chain} \
                    --src-fasta-ref {input.src_fa} \
                    --fasta-ref {input.target_fa}
            bcftools view -t MT {input.vcf_hg19} \
                | bcftools annotate --rename-chrs {input.chr_map} \
                | bcftools norm -N -c e -f {input.target_fa} \
                | bcftools view -H
        ) | bcftools sort -o {output.vcf_hg38} \
            2>{log}
        """


rule liftover_rejects:
    """
    Writes the records of the hg19 VCF that bcftools +liftover cannot lift to hg38, with the plugin's --reject option.
    """
    input:
        # The delivered hg19 VCF holds the records the liftover rule reads, and
        # its header has no time stamps, so the rejects are the same bytes on
        # a rerun.
        vcf_hg19=vcf_hg19,
        chr_map=rules.prepare_chromosome_maps.output.chr_map,
        chain=rules.prepare_chain.output.chain,
        src_fa=rules.prepare_hg19.output.fa,
        src_fai=rules.prepare_hg19.output.fai,
        target_fa=rules.prepare_hg38.output.fa,
        target_fai=rules.prepare_hg38.output.fai,
    output:
        reject=qc_dir / "liftover/reject.vcf.gz",
    log:
        logs / "liftover_rejects.log",
    group:
        "probe_tables"
    container:
        "docker://yangyxt/bcftools_liftover:1.18"
    shell:
        # The lift runs again here, with the lifted records discarded, because
        # the liftover rule's hg38 VCF records the plugin's options in its
        # header: adding --reject there would change that file. --no-version
        # keeps bcftools from adding its command line, with a time, to the
        # header of the rejects. MT records are left out, as the liftover rule
        # does not lift them.
        """
        bcftools view --no-version -t ^MT {input.vcf_hg19} \
            | bcftools annotate --no-version --rename-chrs {input.chr_map} \
            | bcftools +liftover --no-version -Ou -o /dev/null -- \
                --chain {input.chain} \
                --src-fasta-ref {input.src_fa} \
                --fasta-ref {input.target_fa} \
                --reject {output.reject} \
                --reject-type z \
                2>{log}
        """


rule remove_timestamps:
    input:
        hg19=rules.format_vcf.output.vcf_hg19,
        hg38=rules.liftover.output.vcf_hg38,
    output:
        vcf_hg19=vcf_hg19,
        vcf_hg38=vcf_hg38,
    log:
        logs / "remove_timestamps.log",
    group:
        "vcf_writing"
    container:
        "docker://quay.io/biocontainers/bcftools:1.21--h8b25389_0"
    shell:
        # Strip the timestamp lines (`; Date=...` and `##fileDate=`) so the VCFs
        # are byte-reproducible. Inlined rather than a bash function: snakemake's
        # `{{ }}` escaping of a function body trips shfmt's indentation and makes
        # `snakefmt --check` non-idempotent.
        # apt-format-result names its annotation's build in ##reference (APT
        # 2.12.0 in three lines), and the lift keeps them, so the hg38 VCF is
        # given its own build in one line.
        """
        sed 's/; Date=.*//' {input.hg19} | sed '/^##fileDate=/d' | bgzip -c >{output.vcf_hg19}
        sed 's/; Date=.*//' {input.hg38} | sed -e '/^##fileDate=/d' -e '/^##reference=genome-version-/d' -e 's/^##reference=NCBI37$/##reference=GRCh38/' | bgzip -c >{output.vcf_hg38}
        """
