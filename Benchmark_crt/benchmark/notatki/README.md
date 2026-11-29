# Indeks notatek (`notatki/`)

Ten plik indeksuje notatki **bezpośrednio w `notatki/`** (dokumentacja metodologii/wskaźników/obiektu).
Osobne indeksy: [`algorytmy/README.md`](algorytmy/README.md) (opis działania każdego z 68 algorytmów)
i [`wyniki_excel/README.md`](wyniki_excel/README.md) (jak czytać każdy plik Excela z wynikami).

## O OBIEKCIE (transmitancje szyny, model śniegu) — najważniejsze dla zrozumienia fizyki

| Plik | Co opisuje | Aktualność |
|---|---|---|
| [`model_do_wizualizacji.md`](model_do_wizualizacji.md) | **Pełny opis obiektu**: wszystkie transmitancje (pogoda/słońce/grzanie, HRT i CRT), model śniegu SnowClim, z oznaczeniem każdej liczby jako ZMIERZONA / ZAŁOŻONA / WYLICZANA. | Stan na 2026-09-28 (po dodaniu słońca). **NIE opisuje jeszcze sprzężenia śnieg→HRT z 2026-11-29** (patrz `RAPORT_snieg_zaklocenie.md` w katalogu nadrzędnym — ten dokument jest aktualnym źródłem prawdy dla zmian po 11-29, ten plik trzeba będzie dociągnąć). |
| [`srodowisko_symulacyjne.md`](srodowisko_symulacyjne.md) | Całe środowisko: skąd pogoda, jak liczony krok symulacji, co widzi sterownik, bezpiecznik parytetu. | ⚠️ **CZĘŚCIOWO NIEAKTUALNE** — sekcja 4 (transmitancja grzania) opisuje STARY model SOPDT (K_H=51,1, z opóźnieniem transportowym), a kod ma od dawna FOLP_Z (K_H=47,17, L=0, patrz `symulacja_fizyczna.py`). Sekcja 5 (śnieg) zgadza się z kodem fizyki śniegu samej w sobie, ale NIE wspomina sprzężenia zwrotnego z 2026-11-29. Traktuj sekcje 1-3 i 5 jako wiarygodne, sekcję 4 jako historyczną. |
| [`literatura_wymiana_ciepla_szyna_snieg.md`](literatura_wymiana_ciepla_szyna_snieg.md) | Przegląd literatury (Williams 1974 NRC, Flis 2019/2020 AEE, SnowClim 2022, Sturm 1997) uzasadniający współczynnik kontaktu szyna–śnieg `h`: nominalny 10 W/m²K vs **pesymistyczny 400 W/m²K** (domyślny przy sprzężeniu ON). | Aktualny (2026-11-29). |
| [`model_rls_obiektu_do_wizualizacji.md`](model_rls_obiektu_do_wizualizacji.md) | Mechanizm RLS — jak algorytmy "model adaptacyjny" identyfikują obiekt NA ŻYWO z pomiarów (nie ze stałych), używane przez rodzinę `*_model_adaptacyjny*`. | Osobny mechanizm od powyższych dwóch (adaptacyjna identyfikacja, nie stałe transmitancje) — nie koliduje, nie wymaga aktualizacji po zmianach śniegu. |

**Najbardziej aktualny opis transmitancji w ogóle:** `RAPORT_snieg_zaklocenie.md` (katalog nadrzędny), sekcje 1-4 — zawiera pełny zapis matematyczny ze wszystkimi wartościami parametrów, stan na dziś, w tym nowy kanał zakłócenia śniegowego D.

## Wskaźniki jakości i bezpieczeństwa (liczone dla każdego algorytmu)

| Plik | Co opisuje |
|---|---|
| [`IAE_ISE_ITAE.md`](IAE_ISE_ITAE.md) | Jak liczone IAE/ISE/ITAE — jakość regulacji względem WŁASNEGO celu algorytmu. |
| [`kara_bezpieczenstwa.md`](kara_bezpieczenstwa.md) | Jak liczona kara bezpieczeństwa — wynik względem BEZWZGLĘDNYCH progów normy LET-1 (uzupełnia IAE, nie zastępuje). Zawiera też analizę wrażliwości wag kary. |
| [`FLOPs.md`](FLOPs.md) | Dwa sposoby liczenia złożoności obliczeniowej (szacunek analityczny vs licznik rzeczywisty) — nie mylić ze sobą. |

## Funkcja ryzyka (rdzeń większości algorytmów adaptacyjnych)

| Plik | Co opisuje |
|---|---|
| [`funkcja_ryzyka_dokladnie.md`](funkcja_ryzyka_dokladnie.md) | Jak działa funkcja ryzyka krok po kroku, ze słabymi punktami — fragmenty `[zmierzone]` są zweryfikowane uruchomieniem, reszta z czytania kodu. |

## Propozycje — NIEZREALIZOWANE wprost, ale cześciowo wchłonięte

| Plik | Status |
|---|---|
| [`propozycja_auto_strojenie.md`](propozycja_auto_strojenie.md) | Pierwotnie opisana jako "nie zaimplementowana, do dyskusji" — **od tego czasu faktycznie zrealizowana** jako `risk_function_pid_auto` i `fuzzy_ryzyko_adaptacyjny` (patrz `AGENTS.md`, sekcja Status). Ten plik to już tylko zapis PIERWOTNEGO pomysłu, nie opis aktualnego kodu. |

## Gdzie szukać czego innego

- Opis pojedynczego algorytmu → [`algorytmy/<nazwa>.md`](algorytmy/README.md)
- Jak czytać konkretny plik Excela z wynikami → [`wyniki_excel/<nazwa>.md`](wyniki_excel/README.md)
- Historia decyzji projektowych, co zrobione/w trakcie → `AGENTS.md` (katalog nadrzędny)
- Zadanie "śnieg jako zakłócenie" (zakończone) → `RAPORT_snieg_zaklocenie.md` (katalog nadrzędny), sekcja 8 (podsumowanie), 9 (scenariusz pesymistyczny)
- Rysunki/wykresy diagnostyczne → `rysunki/`, `rysunki_prognoz/`
