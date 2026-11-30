"""The kept copies of the tools' files are complete, and a rerun writes the same bytes.

The rules in workflow/rules/qc.smk copy files that APT and SNPolisher write
into temporary folders. A copy keeps the tool's bytes, or the same bytes
gzipped with a fixed header, less APT's time line where the rule asks, so a
rerun on the same input gives the same file.
"""

import gzip
import subprocess
from pathlib import Path

import pytest

from keep_files import (
    HDF5_SIGNATURE,
    MODIFICATION_TIME,
    TIME_ZERO,
    apt_time,
    keep,
    keep_hdf5,
    keep_unknown_position_records,
)

DATA = Path(__file__).parent / "data"

REPORT = DATA / "apt" / "AxiomGT1.report.txt"
EXPORT = DATA / "apt" / "combined.b37.vcf"


def gzip_header(path):
    """Return the flags byte and the time field of a gzip file's header."""
    head = Path(path).read_bytes()[:10]
    assert head[:2] == b"\x1f\x8b", f"{path} is not gzip"
    return head[3], int.from_bytes(head[4:8], "little")


def test_a_plain_copy_keeps_the_bytes(tmp_path):
    keep(REPORT, tmp_path / "qc" / "AxiomGT1.report.txt")

    assert (tmp_path / "qc" / "AxiomGT1.report.txt").read_bytes() == REPORT.read_bytes()
    assert [p.name for p in (tmp_path / "qc").iterdir()] == ["AxiomGT1.report.txt"]


def test_a_gzipped_copy_has_no_name_or_time_and_holds_the_bytes(tmp_path):
    keep(REPORT, tmp_path / "metrics.txt.gz")

    assert gzip_header(tmp_path / "metrics.txt.gz") == (0, 0)
    assert gzip.decompress((tmp_path / "metrics.txt.gz").read_bytes()) == REPORT.read_bytes()


def test_a_rerun_writes_the_same_gzip_bytes(tmp_path):
    keep(REPORT, tmp_path / "first.txt.gz")
    keep(REPORT, tmp_path / "second.txt.gz")

    assert (tmp_path / "first.txt.gz").read_bytes() == (tmp_path / "second.txt.gz").read_bytes()


def test_the_header_check_sees_a_name_and_a_time(tmp_path):
    # Negative control: GzipFile given a file name writes it into the header,
    # with the time, as `gzip` does without -n.
    with gzip.GzipFile(tmp_path / "named.txt.gz", "wb", mtime=1_700_000_000) as out:
        out.write(REPORT.read_bytes())

    flags, mtime = gzip_header(tmp_path / "named.txt.gz")
    assert flags & 0x08, "FNAME flag expected"
    assert mtime == 1_700_000_000


def apt_table(path, when):
    """Write the made-up report with APT's time line in its header, as APT writes it."""
    first, *rest = REPORT.read_text().splitlines(True)
    path.write_text(first + f"#%affymetrix-algorithm-param-apt-time-str={when}\n" + "".join(rest))
    return path


def test_the_time_line_is_left_out_and_every_other_line_kept(tmp_path):
    src = apt_table(tmp_path / "AxiomGT1.report.txt", "Mon Nov 30 23:50:10 2026")

    n_plain = keep(src, tmp_path / "qc" / "AxiomGT1.report.txt", drop_apt_time=True)
    n_gzip = keep(src, tmp_path / "qc" / "metrics.txt.gz", drop_apt_time=True)

    # The made-up report is the source less the time line, byte for byte.
    assert (n_plain, n_gzip) == (1, 1)
    assert (tmp_path / "qc" / "AxiomGT1.report.txt").read_bytes() == REPORT.read_bytes()
    assert gzip.decompress((tmp_path / "qc" / "metrics.txt.gz").read_bytes()) == REPORT.read_bytes()


def test_two_runs_that_differ_in_the_time_give_the_same_bytes(tmp_path):
    first = apt_table(tmp_path / "first.txt", "Mon Nov 30 23:50:10 2026")
    second = apt_table(tmp_path / "second.txt", "Mon Nov 30 23:54:36 2026")
    assert first.read_bytes() != second.read_bytes()

    keep(first, tmp_path / "first.txt.gz", drop_apt_time=True)
    keep(second, tmp_path / "second.txt.gz", drop_apt_time=True)

    assert (tmp_path / "first.txt.gz").read_bytes() == (tmp_path / "second.txt.gz").read_bytes()


def test_without_the_option_the_time_line_is_kept(tmp_path):
    # Negative control: a plain copy keeps the time line, so the two runs'
    # copies differ in it.
    first = apt_table(tmp_path / "first.txt", "Mon Nov 30 23:50:10 2026")
    second = apt_table(tmp_path / "second.txt", "Mon Nov 30 23:54:36 2026")

    assert keep(first, tmp_path / "first.txt.gz") == 0
    keep(second, tmp_path / "second.txt.gz")

    assert gzip.decompress((tmp_path / "first.txt.gz").read_bytes()) == first.read_bytes()
    assert (tmp_path / "first.txt.gz").read_bytes() != (tmp_path / "second.txt.gz").read_bytes()


def test_only_the_header_is_searched_for_the_time_line(tmp_path):
    # Negative control: a line after APT's header that starts like the time
    # line is data, and is copied.
    src = apt_table(tmp_path / "AxiomGT1.report.txt", "Mon Nov 30 23:50:10 2026")
    data_line = "#%affymetrix-algorithm-param-apt-time-str=not a header line\n"
    src.write_text(src.read_text() + data_line)

    assert keep(src, tmp_path / "kept.txt", drop_apt_time=True) == 1
    assert (tmp_path / "kept.txt").read_text() == REPORT.read_text() + data_line


def models(path, guid, when):
    """Write made-up cluster models with the guid and time lines apt-genotype-axiom writes."""
    path.write_text(
        "#%ModelFileFormatVer=1\n"
        f"#%guid={guid}\n"
        "#%data-order=meanX\tvarX\tnObsMean\tnObsVar\tmeanY\tvarY\tcovarXY\n"
        f"#%affymetrix-algorithm-param-apt-time-str={when}\n"
        "id\tBB\tAB\tAA\tCV\n"
        "AX-1\t-1.5,0.1,10,20,11,0.04,0\t0.1,0.1,30,40,11,0.04,0\t1.6,0.1,10,20,11,0.04,0\t-0.1,-0.1\n"
    )
    return path


def test_the_guid_line_is_left_out_when_asked(tmp_path):
    first = models(tmp_path / "first.txt", "7dd547d6-7c9b-4b3a-126c-ac7eece4c158", "Mon Nov 30 23:50:10 2026")
    second = models(tmp_path / "second.txt", "131b5bb5-5223-4cdf-1a8d-33d38dbfb018", "Mon Nov 30 23:54:36 2026")

    assert keep(first, tmp_path / "first.txt.gz", drop_apt_time=True, drop_guid=True) == 2
    keep(second, tmp_path / "second.txt.gz", drop_apt_time=True, drop_guid=True)

    kept = gzip.decompress((tmp_path / "first.txt.gz").read_bytes()).decode().splitlines(True)
    assert kept == [line for line in first.read_text().splitlines(True) if not line.startswith(("#%guid", "#%aff"))]
    assert (tmp_path / "first.txt.gz").read_bytes() == (tmp_path / "second.txt.gz").read_bytes()


def test_without_the_guid_option_the_guid_line_is_kept(tmp_path):
    # Negative control: the time line alone is left out, and the two runs'
    # copies still differ in the guid.
    first = models(tmp_path / "first.txt", "7dd547d6-7c9b-4b3a-126c-ac7eece4c158", "Mon Nov 30 23:50:10 2026")
    second = models(tmp_path / "second.txt", "131b5bb5-5223-4cdf-1a8d-33d38dbfb018", "Mon Nov 30 23:50:10 2026")

    assert keep(first, tmp_path / "first.txt.gz", drop_apt_time=True) == 1
    keep(second, tmp_path / "second.txt.gz", drop_apt_time=True)

    assert b"#%guid=7dd547d6" in gzip.decompress((tmp_path / "first.txt.gz").read_bytes())
    assert (tmp_path / "first.txt.gz").read_bytes() != (tmp_path / "second.txt.gz").read_bytes()


def test_a_binary_file_is_kept_byte_for_byte(tmp_path):
    # The signal summaries are an HDF5 file, kept as it is: no line of it is
    # left out, even one that looks like APT's time or guid line.
    src = tmp_path / "AxiomGT1.summary.a5"
    src.write_bytes(b"\x89HDF\r\n\x1a\n" + bytes(range(256)) * 64 + b"#%guid=\n#%affymetrix-algorithm-param-apt-time-str=")

    assert keep(src, tmp_path / "qc" / "AxiomGT1.summary.a5") == 0
    assert (tmp_path / "qc" / "AxiomGT1.summary.a5").read_bytes() == src.read_bytes()


def summaries(path, when, mtime):
    """Write made-up bytes in the layout of APT's HDF5 summaries, with the run's times.

    Two object header messages "modification time" at 8-byte aligned offsets
    (type 0x0012, size 8, version 1, then the seconds), the run's time text
    among the strings, and data between them. The same bytes at an offset that
    is not a multiple of 8 are data, and stay.
    """
    message = MODIFICATION_TIME + mtime.to_bytes(4, "little")
    data = HDF5_SIGNATURE + bytes(1080 - len(HDF5_SIGNATURE)) + message  # at 1080, a multiple of 8
    data += bytes(range(256)) * 8 + b"\x00\x00\x00" + MODIFICATION_TIME + b"data"  # not at a multiple of 8
    data += bytes(5) + b"affymetrix-algorithm-param-apt-time-str" + bytes(3) + when.encode()
    data += bytes(-len(data) % 8) + message  # back on the grid
    path.write_bytes(data)
    return path


def test_the_hdf5_times_are_set_to_zero_and_two_runs_give_the_same_bytes(tmp_path):
    first = summaries(tmp_path / "first.a5", "Tue Dec  1 04:26:35 2026", 1796059628)
    second = summaries(tmp_path / "second.a5", "Tue Dec  1 04:26:33 2026", 1796059613)
    assert first.read_bytes() != second.read_bytes()

    # A small block size puts matches across block edges.
    n = keep_hdf5(first, tmp_path / "a" / "AxiomGT1.summary.a5", b"Tue Dec  1 04:26:35 2026", block=100)
    keep_hdf5(second, tmp_path / "b" / "AxiomGT1.summary.a5", b"Tue Dec  1 04:26:33 2026", block=100)

    kept = (tmp_path / "a" / "AxiomGT1.summary.a5").read_bytes()
    assert n == (2, 1)
    assert kept == (tmp_path / "b" / "AxiomGT1.summary.a5").read_bytes()
    assert len(kept) == len(first.read_bytes())
    assert kept.count(MODIFICATION_TIME + b"\0\0\0\0") == 2
    assert TIME_ZERO in kept and b"2026" not in kept
    # Every other byte is the tool's.
    differ = [i for i, (x, y) in enumerate(zip(kept, first.read_bytes())) if x != y]
    assert len(differ) <= 2 * 4 + len(TIME_ZERO)


def test_a_time_message_off_the_8_byte_grid_is_left_as_data(tmp_path):
    # Negative control: the unaligned copy of the message keeps its time.
    src = summaries(tmp_path / "s.a5", "Tue Dec  1 04:26:35 2026", 1796059628)

    keep_hdf5(src, tmp_path / "kept.a5", b"Tue Dec  1 04:26:35 2026")

    assert MODIFICATION_TIME + b"data" in (tmp_path / "kept.a5").read_bytes()


def test_without_the_run_time_the_time_text_stays(tmp_path):
    # Negative control: a time text other than the run's is not touched.
    src = summaries(tmp_path / "s.a5", "Tue Dec  1 04:26:35 2026", 1796059628)

    assert keep_hdf5(src, tmp_path / "kept.a5", b"Mon Nov 30 23:50:10 2026") == (2, 0)
    assert b"Tue Dec  1 04:26:35 2026" in (tmp_path / "kept.a5").read_bytes()


def test_a_file_that_is_not_hdf5_is_refused(tmp_path):
    with pytest.raises(ValueError, match="not an HDF5 file"):
        keep_hdf5(REPORT, tmp_path / "kept.a5", None)
    assert not (tmp_path / "kept.a5").exists()


def test_the_run_time_is_read_from_a_text_header(tmp_path):
    src = apt_table(tmp_path / "AxiomGT1.calls.txt", "Tue Dec  1 04:26:35 2026")

    assert apt_time(src) == b"Tue Dec  1 04:26:35 2026"
    assert apt_time(REPORT) is None


def test_a_compressed_source_is_not_compressed_again(tmp_path):
    keep(REPORT, tmp_path / "report.txt.gz")

    with pytest.raises(ValueError, match="compressed already"):
        keep(tmp_path / "report.txt.gz", tmp_path / "again.txt.gz")


def records(lines):
    return [line for line in lines if not line.startswith("#")]


def test_the_records_with_no_position_are_kept_with_the_header(tmp_path):
    # The made-up export holds one marker record in each spelling: APT 2.10.0
    # writes UKNOWNPOSITION, 2.10.2.x UNKNOWNPOSITION.
    n = keep_unknown_position_records(EXPORT, tmp_path / "unknown_position.vcf")

    kept = (tmp_path / "unknown_position.vcf").read_text().splitlines()
    assert n == 2
    assert [r.split("\t")[2] for r in records(kept)] == ["AFFX-SNP-000001", "AFFX-SNP-000002"]
    # Every header line but the date, so a rerun writes the same bytes.
    header = [line for line in EXPORT.read_text().splitlines() if line.startswith("#")]
    assert [line for line in kept if line.startswith("#")] == [
        line for line in header if not line.startswith("##fileDate=")
    ]
    assert len(header) == 12


def test_the_kept_records_are_the_ones_format_vcf_drops(tmp_path):
    # format_vcf passes `grep -v KNOWNPOSITION` of the export to bcftools. The
    # records it passes and the records kept here split the export: each
    # record is in exactly one of them.
    keep_unknown_position_records(EXPORT, tmp_path / "unknown_position.vcf")
    passed = subprocess.run(
        ["grep", "-v", "KNOWNPOSITION", str(EXPORT)], capture_output=True, text=True, check=True
    ).stdout.splitlines()

    kept = records((tmp_path / "unknown_position.vcf").read_text().splitlines())
    exported = records(EXPORT.read_text().splitlines())
    assert len(records(passed)) == 3
    assert not set(kept) & set(records(passed))
    assert sorted(kept + records(passed)) == sorted(exported)


def test_an_export_with_no_marker_keeps_the_header_only(tmp_path):
    # Negative control: records with a position are not kept.
    export = tmp_path / "combined.b37.vcf"
    export.write_text(
        "".join(line for line in EXPORT.read_text().splitlines(True) if "KNOWNPOSITION\t" not in line)
    )

    n = keep_unknown_position_records(export, tmp_path / "unknown_position.vcf")

    assert n == 0
    assert records((tmp_path / "unknown_position.vcf").read_text().splitlines()) == []
