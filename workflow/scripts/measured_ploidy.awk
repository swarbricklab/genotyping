# Read APT's CEL-keyed sex report, then the VCF with its original sample names.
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
    }
}
/^#/ { print; next }
/KNOWNPOSITION/ { next }
$1 == 24 || $1 == 25 || $1 == 26 {
    # GRCh37 pseudoautosomal intervals, one-based and inclusive.
    par = ($1 == 24 && (($2 >= 60001 && $2 <= 2699520) || ($2 >= 154931044 && $2 <= 155260560))) || ($1 == 25 && (($2 >= 10001 && $2 <= 2649520) || ($2 >= 59034050 && $2 <= 59363566)))
    n = split($9, fmt, ":")
    g = 0
    for (j = 1; j <= n; j++) if (fmt[j] == "GT") g = j
    if (!g) exit 1
    for (i = 10; i <= NF; i++) {
        male = column_sex[i] == "male"
        female = column_sex[i] == "female"
        m = split($i, fields, ":")
        if ($1 == 25 && !male) fields[g] = "."
        else if ($1 == 26 || (male && !par)) {
            k = split(fields[g], allele, /[\/|]/)
            fields[g] = ((k == 1 || (k == 2 && allele[1] == allele[2])) ? allele[1] : ".")
        } else if (!par && !female) fields[g] = "."
        $i = fields[1]
        for (j = 2; j <= m; j++) $i = $i ":" fields[j]
    }
}
{ print }
