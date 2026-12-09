# Read APT's CEL-keyed sex report, then the VCF with its original sample names.
# With -v x_counts=<file>, also write per CEL the calls APT made on X outside
# the pseudoautosomal regions and how many are heterozygous, counted before any
# call below is changed and whatever sex APT called, so the share can check
# that call. A genotype this script sets to missing gets a missing GQ too.
BEGIN { FS = OFS = "\t" }
FILENAME == ARGV[1] {
    if ($0 ~ /^#/) next
    if (!cel_column) {
        for (i = 1; i <= NF; i++) {
            if ($i == "cel_files") cel_column = i
            if ($i == "computed_gender") sex_column = i
        }
        if (!cel_column || !sex_column) exit 1
    } else {
        cel = $cel_column
        sub(/^.*\//, "", cel)
        sex[cel] = tolower($sex_column)
    }
    next
}
/^#CHROM/ {
    for (i = 10; i <= NF; i++) {
        cel = $i
        sub(/^.*\//, "", cel)
        if (!(cel in sex)) {
            print "Missing APT sex report row for " cel > "/dev/stderr"
            exit 1
        }
        column_sex[i] = sex[cel]
        column_cel[i] = cel
    }
    columns = NF
}
# Before the header is printed, so that the UNKNOWNPOSITION INFO line goes with
# the records that use it.
/KNOWNPOSITION/ { next }
/^#/ { print; next }
$1 == 24 || $1 == 25 || $1 == 26 {
    # GRCh37 pseudoautosomal intervals, one-based and inclusive.
    par = ($1 == 24 && (($2 >= 60001 && $2 <= 2699520) || ($2 >= 154931044 && $2 <= 155260560))) || ($1 == 25 && (($2 >= 10001 && $2 <= 2649520) || ($2 >= 59034050 && $2 <= 59363566)))
    n = split($9, fmt, ":")
    g = q = 0
    for (j = 1; j <= n; j++) {
        if (fmt[j] == "GT") g = j
        if (fmt[j] == "GQ") q = j
    }
    if (!g) exit 1
    for (i = 10; i <= NF; i++) {
        male = column_sex[i] == "male"
        female = column_sex[i] == "female"
        m = split($i, fields, ":")
        if ($1 == 24 && !par) {
            k = split(fields[g], allele, /[\/|]/)
            called = k > 0
            for (j = 1; j <= k; j++) if (allele[j] !~ /^[0-9]+$/) called = 0
            if (called) {
                x_called[i]++
                if (k == 2 && allele[1] != allele[2]) x_het[i]++
            }
        }
        if ($1 == 25 && !male) fields[g] = "."
        else if ($1 == 26 || (male && !par)) {
            k = split(fields[g], allele, /[\/|]/)
            fields[g] = ((k == 1 || (k == 2 && allele[1] == allele[2])) ? allele[1] : ".")
        } else if (!par && !female) fields[g] = "."
        # A genotype set to missing loses its quality with it.
        if (q && fields[g] == ".") fields[q] = "."
        $i = fields[1]
        for (j = 2; j <= m; j++) $i = $i ":" fields[j]
    }
}
{ print }
END {
    if (x_counts != "" && columns) {
        print "cel_file", "n_x_nonpar_called_raw", "n_x_nonpar_het_raw" > x_counts
        for (i = 10; i <= columns; i++)
            printf "%s\t%d\t%d\n", column_cel[i], x_called[i], x_het[i] > x_counts
        close(x_counts)
    }
}
