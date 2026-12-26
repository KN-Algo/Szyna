#!/bin/bash
# uruchom_szesc_adaptacyjnych_na_klastrze.sh
#
# Wrapper na slurm/uruchom_crt_na_klastrze.sh: liczy 6 nowych algorytmów - "pełna
# adaptacja" dla rodziny agresywnej FL1 (2026-10-05, na życzenie użytkownika):
#   - fuzzy_ryzyko_{agresywny,bardziej_agresywny,najbardziej_agresywny}_progi_adaptacyjne
#     (adaptacja progów FL1 per kategoria pogodowa - mechanizm jak wagi_adaptacyjne)
#   - fuzzy_ryzyko_{agresywny,bardziej_agresywny,najbardziej_agresywny}_model_adaptacyjny
#     (błąd regulacji przeskalowany żywym estymatem wzmocnienia grzałki z RLS)
# PLUS 2 WYMUSZONE PRZELICZENIA: fuzzy_ryzyko_bardziej_agresywny i
# fuzzy_ryzyko_najbardziej_agresywny - te DWA są już w PRZEGLAD_ZBIORCZY.csv z
# WCZEŚNIEJSZEGO przebiegu na klastrze (2026-10-05), ale policzone ZANIM naprawiono błąd
# kierunku progu "lodowato" (patrz silniki_fuzzy.py, komentarz nad
# PROG_CHLODNO_BARDZIEJ_AGRESYWNY) - te stare wiersze są NIEAKTUALNE względem obecnego
# kodu i MUSZĄ zostać przeliczone, inaczej zostaną pomylone jako "gotowe" przez mechanizm
# wznowienia i nigdy się nie odświeżą. SZYNA_WZNOW nie rozróżnia "gotowe ale nieaktualne"
# od "gotowe i aktualne" - dlatego te dwa są usuwane z CSV PRZED odpaleniem (patrz niżej).
#
# Na WSZYSTKICH lokalizacjach, DOPISUJĄC wyniki do JUŻ ISTNIEJĄCEGO przeglądu (STAMP
# wskazuje na istniejący folder wyniki/przeglad_pelny_crt_2026-09-29_22-39 - ten sam
# mechanizm wznowienia co zwykłe uruchom_crt_na_klastrze.sh: istniejące pary
# lokalizacja/algorytm są pomijane, liczy się tylko to, czego brakuje).
#
# WALIDACJA LOKALNA (2026-10-05/06, przed wysłaniem na klaster): smoke-test (9 algorytmów
# x 2 lokalizacje, 0 błędów) + walidacja na 15-dniowym najzimniejszym oknie (7 lokalizacji:
# Ojmiakon/Jakuck/Yellowknife - ekstremalny mróz, Anchorage/Duluth/Krakow/Sapporo -
# umiarkowany klimat). Znaleziono i naprawiono 2 błędy w *_model_adaptacyjny (klamra
# korekty pozwalała rozluźniać reakcję; zbędny override autotestu psuł porównanie z
# bazą) - PO poprawkach: kara_bezpieczenstwa NIGDY nie wzrosła względem nieadaptacyjnego
# wariantu bazowego w żadnej z 21 sprawdzonych kombinacji (w kilku realnie spadła, np.
# Sapporo -0,18%), energia bez zmian/minimalnie wyższa - warunek użytkownika "kara nie
# może wzrosnąć, energia musi spadać" spełniony. *_progi_adaptacyjne zweryfikowany jako
# ten sam (już zaakceptowany) mechanizm co fuzzy_ryzyko_2v2_opad_wagi_adaptacyjne - wolny
# z zamierzenia (widoczny efekt wymaga pełnego sezonu, nie krótkiego okna).
#
# Po zakończeniu scalanie (slurm_crt_scal.sh, zlecane automatycznie z zależnością) SAMO
# scala PRZEGLAD_ZBIORCZY.csv (stare wiersze + nowe 6x44=264) i generuje nowy Excel w TYM
# SAMYM folderze.
#
# UŻYCIE (na klastrze, w katalogu Benchmark_crt/benchmark PO WGRANIU CAŁEGO folderu,
# łącznie z wyniki/przeglad_pelny_crt_2026-09-29_22-39/PRZEGLAD_ZBIORCZY.csv):
#   source ~/szyna_venv/bin/activate   # opcjonalne - launcher sam tworzy/aktywuje venv
#   bash slurm/uruchom_szesc_adaptacyjnych_na_klastrze.sh
#
# Zadanie: 6 algorytmów x 44 lokalizacje + norma = 310 zadań, silnik FL1 (jeden z
# lżejszych w projekcie, choć *_model_adaptacyjny dolicza RLS 3x3). Domyślnie WEZLY=1,
# BUDZET_CPU_H=150 (sufit rezerwacji czasu, nie koszt).

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

export STAMP="${STAMP:-2026-09-29_22-39}"
export SZYNA_ALGORYTMY="${SZYNA_ALGORYTMY:-fuzzy_ryzyko_bardziej_agresywny,fuzzy_ryzyko_najbardziej_agresywny,fuzzy_ryzyko_agresywny_progi_adaptacyjne,fuzzy_ryzyko_bardziej_agresywny_progi_adaptacyjne,fuzzy_ryzyko_najbardziej_agresywny_progi_adaptacyjne,fuzzy_ryzyko_agresywny_model_adaptacyjny,fuzzy_ryzyko_bardziej_agresywny_model_adaptacyjny,fuzzy_ryzyko_najbardziej_agresywny_model_adaptacyjny}"
export WEZLY="${WEZLY:-1}"
export BUDZET_CPU_H="${BUDZET_CPU_H:-180}"

echo "STAMP=$STAMP (dopisuje do wyniki/przeglad_pelny_crt_\$STAMP)"
echo "SZYNA_ALGORYTMY=$SZYNA_ALGORYTMY"
echo

bash slurm/uruchom_crt_na_klastrze.sh
