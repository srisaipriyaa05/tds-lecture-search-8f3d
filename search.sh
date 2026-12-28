#!/usr/bin/env bash
# Query small static posting lists. No dependencies beyond curl and POSIX utilities.
set -eu
base=${1%/}
shift
case "$base" in https://*) ;; *) echo 'Use HTTPS' >&2; exit 2 ;; esac
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
# Match the build.py normalization rules; pass keywords, not the whole question.
words=$(printf '%s\n' "$*" | tr '[:upper:]' '[:lower:]' | tr -cs 'a-z0-9' '\n' |
  awk 'length($0)>=2 && length($0)<=36 && $0 !~ /^[0-9]+$/ {
    w=$0
    if (length(w)>5 && w ~ /ing$/) sub(/ing$/, "", w)
    else if (length(w)>4 && w ~ /ed$/) sub(/ed$/, "", w)
    else if (length(w)>4 && w ~ /s$/ && w !~ /(ss|us|is)$/) sub(/s$/, "", w)
    if (!seen[w]++) print w
  }' | head -8)
for word in $words; do
  curl -fsSL --max-time 9 "$base/index/$word.tsv" -o "$tmp/$word.tsv" 2>/dev/null &
done
wait || true
# Sum independently weighted BM25 scores across matched terms, then keep diverse
# timestamps. Same-video windows closer than 150s count as one result.
find "$tmp" -name '*.tsv' -exec cat {} + |
  awk -F '\t' 'NF>=6 && $2 ~ /^[0-9]+$/ && $3 ~ /^[0-9.]+$/ {
    k=$1 FS $2; score[k]+=$3; hits[k]++
    if ($3>best[k]) { best[k]=$3; detail[k]=$4 FS $5 FS $6 }
  } END {for(k in score) printf "%.6f\t%s\t%s\t%d\n",score[k]*(1+0.45*(hits[k]-1)),k,detail[k],hits[k]}' |
  sort -t "$(printf '\t')" -k1,1gr |
  awk -F '\t' '{
      duplicate=0
      for(i=1;i<=n;i++) if (ids[i]==$2 && ($3-ts[i]<150 && ts[i]-$3<150)) duplicate=1
      if (!duplicate && count[$2]<2) {
        n++; ids[n]=$2; ts[n]=$3; count[$2]++
        printf "https://www.youtube.com/watch?v=%s&t=%ss\t%s\t%s\t%s\t%s keyword(s)\n",$2,$3,$4,$5,$6,$7
      }
      if(n>=15) exit
    }'
