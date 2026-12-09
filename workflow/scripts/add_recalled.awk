# Read the VCF of the recovered probe sets, then the direct export, and write
# the direct export with an INFO line for OTV_RECALLED before its column
# header and the recovered records, flagged OTV_RECALLED, after its own.
# format_vcf sorts the records. Both files come from apt-format-result over
# the same CEL files, so their column headers must be the same line.
BEGIN { FS = OFS = "\t" }
FNR == NR {
    if ($0 ~ /^#CHROM/) recalled_header = $0
    else if ($0 !~ /^#/) {
        $8 = ($8 == "." ? "" : $8 ";") "OTV_RECALLED"
        records[++n] = $0
    }
    next
}
/^#CHROM/ {
    if ($0 != recalled_header) {
        print "The recalled calls name other samples than the direct export" > "/dev/stderr"
        failed = 1
        exit 1
    }
    print "##INFO=<ID=OTV_RECALLED,Number=0,Type=Flag,Description=\"Probe set of the OffTargetVariant class recovered by otv-caller and a second ps-classification; genotypes are the recalled calls, with the off-target cluster missing\">"
}
{ print }
END {
    if (failed) exit 1
    for (i = 1; i <= n; i++) print records[i]
}
