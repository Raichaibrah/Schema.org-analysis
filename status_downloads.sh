#!/bin/bash
# Suivi des téléchargements WDC par classe.
DATA_DIR="${1:-/data/sanoussi/WDC_Analysis/data}"
cd "$DATA_DIR" || exit 1

printf '%-26s %6s %8s  %s\n' CLASSE PARTS TAILLE DERNIERE_MODIF
for d in */; do
    c="${d%/}"
    n=$(ls "$c"/part_*.gz 2>/dev/null | wc -l)
    s=$(du -sh "$c" | cut -f1)
    t=$(find "$c" -type f -printf '%TY-%Tm-%Td %TH:%TM\n' 2>/dev/null | sort | tail -1)
    printf '%-26s %6s %8s  %s\n' "$c" "$n" "$s" "$t"
done

echo
echo "FICHIERS .part EN COURS :"
find . -name '*.part' -printf '%p  %s octets  %TH:%TM\n'

echo
echo "PROCESSUS :"
ps -u "$USER" -o etime,cmd | grep -E 'download|extraction|merge' | grep -v grep | cut -c1-110

echo
date
