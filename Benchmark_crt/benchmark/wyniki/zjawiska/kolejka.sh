#!/bin/bash
# Kolejka nocna 2026-12-23: N robotników zdejmuje kolejne wiersze "wariant lokalizacja" z kolejka.txt
# (można dopisywać w trakcie). Blokada przez mkdir.
cd "$(dirname "$0")"
Q=kolejka.txt; L=kolejka.lock
robotnik() {
  while true; do
    until mkdir "$L" 2>/dev/null; do sleep 1; done
    linia=$(head -n 1 "$Q"); [ -n "$linia" ] && sed -i '1d' "$Q"
    rmdir "$L"
    [ -z "$linia" ] && break
    echo "$(date +%H:%M) START $linia" >> kolejka_postep.txt
    bash uruchom_tylko_crt.sh "$linia" > /dev/null 2>&1
    echo "$(date +%H:%M) KONIEC $linia" >> kolejka_postep.txt
  done
}
for i in $(seq 1 ${1:-4}); do robotnik & sleep 2; done
wait
echo WSZYSTKO
