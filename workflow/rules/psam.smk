# Generate a PSAM file with metadata.
rule make_psam:
    """
    Generates a metadata.psam file for samples using sample mapping information and available SEX calls.

    """
    input:
        sample_map=out_dir / "sample_map.txt",
        # The kept copy. APT's own sits in its temporary folder, which this
        # rule does not list, so it would be there only if this rule ran
        # before make_vcf ended.
        # The kept report outlives the temporary sample map this rule shares
        # with format_vcf, so its time is left out of the comparison: a kept
        # copy newer than the delivered files would otherwise plan APT and
        # every rule after it again.
        apt_report=ancient(rules.keep_apt_report.output.report),
    output:
        psam=psam,
        id_map=id_map,
    log:
        logs / "make_psam.log",
    script:
        "../scripts/make_psam.py"
