dish_container = config["containers"].get("dish_qc", apt_container)
dish_image_file = [dish_container] if "://" not in dish_container else []

# Each early QC step runs only when its argument file is set, so a config
# written before these steps existed still runs. The arrays table then leaves
# that step's columns empty, and the plates table, which needs both steps, is
# not written.
dqc_arg_file = config["refs"]["apt"].get("dqc_arg_file")
step1_arg_file = config["refs"]["apt"].get("step1_arg_file")

if dqc_arg_file:

    rule dish_qc:
        input:
            image=dish_image_file,
            cels=[a.cel_path for a in record_arrays],
            cel_list=out_dir / "cel_list.txt",
            xml=dqc_arg_file,
            library=lambda w: list(apt_library(dqc_arg_file).values()),
        output:
            report=qc_dir / "dish/apt2-genotype.report.txt",
        log:
            apt=logs / "dish/apt.log",
            console=logs / "dish/console.log",
        container:
            dish_container
        shell:
            r"""
            mkdir -p "$(dirname {output.report:q})/logs"
            for file in {input.library:q}; do
                test -s "$file" || {{ echo "Missing or empty dish QC library input: $file" >&2; exit 1; }}
            done
            apt-geno-qc-axiom --analysis-files-path "$(dirname {input.xml:q})/" \
                --arg-file {input.xml:q} --cel-files {input.cel_list:q} \
                --out-dir "$(dirname {output.report:q})" --log-file {log.apt:q} >{log.console:q} 2>&1
            """


if step1_arg_file:

    rule step1_call_rate:
        input:
            image=apt_image_file,
            cels=[a.cel_path for a in record_arrays],
            cel_list=out_dir / "cel_list.txt",
            xml=step1_arg_file,
            library=lambda w: list(apt_library(step1_arg_file).values()),
        output:
            report=qc_dir / "step1/AxiomGT1.report.txt",
        log:
            apt=logs / "step1/apt.log",
            console=logs / "step1/console.log",
        container:
            apt_container
        shell:
            # APT writes the time it ran as a header line of its report. It is
            # dropped, as from the kept final report, so that a rerun on the
            # same CELs writes the same bytes.
            r"""
            mkdir -p "$(dirname {output.report:q})/logs"
            apt-genotype-axiom --analysis-files-path "$(dirname {input.xml:q})/" \
                --arg-file {input.xml:q} --cel-files {input.cel_list:q} \
                --dual-channel-normalization true --table-output false \
                --out-dir "$(dirname {output.report:q})" --log-file {log.apt:q} >{log.console:q} 2>&1
            sed -i '/^#%affymetrix-algorithm-param-apt-time-str=/d' {output.report:q}
            """
