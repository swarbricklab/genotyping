import csv
import gzip
import struct

import pytest

from array_table import collect, genotype_counts
from probe_table import cdf_names
from probe_vcf import allele_rows


def vcf(path, records, samples=()):
    header = "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO"
    if samples:
        header += "\tFORMAT\t" + "\t".join(samples)
    path.write_text(header + "\n" + "\n".join("\t".join(r) for r in records) + "\n")
    return path


def test_arrays(tmp_path):
    sample_map = tmp_path / "map"
    sample_map.write_text("a.CEL\t007\nb.CEL\t009\n")
    iids = tmp_path / "ids"
    iids.write_text("007\t007\n")
    report = tmp_path / "report"
    report.write_text("cel_files\tcomputed_gender\na.CEL\tfemale\n")
    path = vcf(
        tmp_path / "calls.vcf",
        [
            ("chr1", "1", "p", "A", "T", ".", ".", ".", "GT:DP", "0|1:4"),
            ("2", "2", "q", "A", "G", ".", ".", ".", "DP:GT", "7:0/."),
            ("X", "3", "r", "C", "G", ".", ".", ".", "GT", "1"),
            ("X", "4", "s", "C", "G", ".", ".", ".", "GT", "0/1"),
        ],
        ["007"],
    )
    x_raw = tmp_path / "x_raw"
    x_raw.write_text(
        "cel_file\tn_x_nonpar_called_raw\tn_x_nonpar_het_raw\n"
        "a.CEL\t4\t1\nb.CEL\t0\t0\n"
    )
    output = tmp_path / "out.tsv"
    collect(sample_map, iids, report, path, output, x_raw=x_raw)
    with output.open() as stream:
        a, b = csv.DictReader(stream, delimiter="\t")
    assert (a["array_id"], a["plink_iid"], a["share_x_nonpar_het_raw"]) == (
        "007",
        "007",
        "0.25",
    )
    assert (
        a["n_autosomal_het"]
        == a["n_autosomal_missing"]
        == a["n_x_diploid_called"]
        == a["n_x_haploid_called"]
        == "1"
    )
    assert b["apt_reported"] == "false" and b["n_autosomal_called"] == ""
    # No call outside the pseudoautosomal regions gives no share.
    assert (b["n_x_nonpar_called_raw"], b["share_x_nonpar_het_raw"]) == ("0", "")
    x_raw.write_text(
        "cel_file\tn_x_nonpar_called_raw\tn_x_nonpar_het_raw\nother.CEL\t1\t0\n"
    )
    with pytest.raises(ValueError, match="Unexpected"):
        collect(sample_map, iids, report, path, output, x_raw=x_raw)
    report.write_text("cel_files\tcomputed_gender\nother.CEL\tmale\n")
    with pytest.raises(ValueError, match="Unexpected"):
        collect(sample_map, iids, report, path, output)


def test_source_alleles(tmp_path):
    a = vcf(
        tmp_path / "a.vcf",
        [
            ("1", "1", "p", "A", "G,T", ".", ".", "."),
            ("1", "1", "q", "A", "G", ".", ".", "."),
            ("1", "1", "r", "A", "G", ".", ".", "."),
        ],
    )
    b = vcf(
        tmp_path / "b.vcf",
        [
            ("1", "7", "p", "T", "G,A", ".", ".", "SWAP=2;FLIP"),
            ("1", "7", "q", "C", "A,G", ".", ".", "SWAP=-1"),
        ],
    )
    rows = list(allele_rows(a, b))
    assert [(r[0], r[1], r[11]) for r in rows] == [
        ("p", 1, 1),
        ("p", 2, 0),
        ("q", 1, 0),
        ("q", 2, 1),
    ]
    assert rows[0][12] == "true"
    with b.open("a") as source:
        source.write("1\t8\tp\tA\tG\t.\t.\t.\n")
    with pytest.raises(ValueError, match="Duplicate"):
        list(allele_rows(a, b))


def test_cdf_named_and_unnamed_units(tmp_path):
    cdf = tmp_path / "library.cdf"
    cdf.write_bytes(
        struct.pack("<IIHHIII", 67, 3, 1, 1, 2, 4, 0)
        + b"control".ljust(64, b"\0")
        + b"snp".ljust(64, b"\0")
    )
    assert cdf_names(cdf) == ({"control", "snp"}, 4)
    cdf.write_bytes(cdf.read_bytes()[:-3])
    with pytest.raises(ValueError, match="Truncated"):
        cdf_names(cdf)


# ps-classification 2.12.0 renamed the Hardy-Weinberg statistic.
@pytest.mark.parametrize("hw_name", ["H.W.statistic", "H.W.chisquared.statistic"])
def test_probe_fates(tmp_path, hw_name):
    from types import SimpleNamespace
    from probe_table import METRICS, collect as collect_probes

    class Inputs(SimpleNamespace):
        def __getitem__(self, key):
            return getattr(self, key)

    inputs = Inputs(
        cdf=tmp_path / "library.cdf",
        performance=tmp_path / "performance.gz",
        otv_performance=tmp_path / "otv_performance.gz",
    )
    # r and s are OTV candidates; the recall recovers r alone.
    names = ["p", "q", "ctrl", "missing", "r", "s", "n"]
    inputs.cdf.write_bytes(
        struct.pack("<IIHHIII", 67, 3, 1, 1, len(names), 0, 0)
        + b"".join(n.encode().ljust(64, b"\0") for n in names)
    )
    for stage, members in {
        "attempted": ["p", "q", "ctrl", "r", "s", "n"],
        "recommended": ["p", "q", "ctrl", "n"],
        "otv_candidate": ["r", "s"],
        "otv_recovered": ["r"],
    }.items():
        path = tmp_path / stage
        path.write_text("probeset_id\n" + "".join(n + "\n" for n in members))
        setattr(inputs, stage, path)
    with gzip.open(inputs.performance, "wt") as source:
        writer = csv.writer(source, delimiter="\t")
        header = [hw_name if k == "H.W.statistic" else k for k in METRICS.values()]
        writer.writerow(["probeset_id", *header])
        for n in ["p", "q", "ctrl", "r", "s", "n"]:
            writer.writerow([n, *["1"] * len(METRICS)])
    with gzip.open(inputs.otv_performance, "wt") as source:
        writer = csv.writer(source, delimiter="\t")
        writer.writerow(["probeset_id", *METRICS.values()])
        writer.writerow(["r", *["1"] * (len(METRICS) - 2), "PolyHighResolution", "1"])
        writer.writerow(["s", *["1"] * (len(METRICS) - 2), "Other", "1"])
    for stage, members in {
        "unknown_position": ["ctrl"],
        "no_reference_allele": ["n"],
        "exported_hg19": ["p", "q", "r"],
        "lifted_hg38": ["p", "r"],
        "lift_rejected": ["q"],
    }.items():
        path = vcf(
            tmp_path / stage, [("1", "1", n, "A", "G", ".", ".", ".") for n in members]
        )
        setattr(inputs, stage, path)
    out, log = tmp_path / "out.gz", tmp_path / "log"
    collect_probes(inputs, out, log)
    with gzip.open(out, "rt") as source:
        rows = {r["probeset_id"]: r for r in csv.DictReader(source, delimiter="\t")}
    assert [rows[n]["outcome"] for n in names] == [
        "lifted",
        "lift_rejected",
        "unknown_position",
        "absent_from_calls",
        "lifted",
        "not_recommended",
        "no_reference_allele",
    ]
    assert rows["q"]["reject_reason"] == "" and rows["missing"]["attempted"] == "false"
    assert rows["p"]["hwe_statistic"] == "1"
    assert [rows[n]["classification_after_recall"] for n in ("p", "r", "s")] == [
        "",
        "PolyHighResolution",
        "Other",
    ]
    assert [rows[n]["otv_recovered"] for n in ("p", "r", "s")] == ["false", "true", "false"]
    # A recovered probe set must be a candidate.
    recovered = inputs.otv_recovered
    inputs.otv_recovered = tmp_path / "not_a_candidate"
    inputs.otv_recovered.write_text("probeset_id\np\n")
    with pytest.raises(ValueError, match="Inconsistent OTV"):
        collect_probes(inputs, out, log)
    inputs.otv_recovered = recovered
    # A recovered probe set missing from the VCFs does not reconcile.
    inputs.otv_recovered = inputs.otv_candidate
    with pytest.raises(ValueError, match="Unreconciled"):
        collect_probes(inputs, out, log)
    inputs.otv_recovered = tmp_path / "otv_recovered"
    inputs.lift_rejected = inputs.lifted_hg38
    with pytest.raises(ValueError, match="Unreconciled"):
        collect_probes(inputs, out, log)
