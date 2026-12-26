# Człony zjawisk (śnieg / deszcz / lód) w modelu E – wyniki 2026-12-20

Algorytm: `fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model_crt_zjawiska`.

## Koncepcja (ustalona z użytkownikiem)

1. **Wykrycie zjawiska** z tych samych flag co funkcja ryzyka:
   - lód = marznący deszcz;
   - śnieg = opad śniegu;
   - deszcz = pozostały opad;
   - próg opadu jak w funkcji ryzyka: 0,0001 mm/s.
2. **Model E HRT** dostaje w czasie zjawiska 3 uczone człony, **osobny zestaw na zjawisko**:
   - **opóźnienie grzania d** – bank 5 kandydatów 0/15/30/45/60 min; każdy ma własny RLS, wybierany ten o najmniejszym błędzie predykcji;
   - **zmiana wzmocnienia dK** – część mocy idzie na topnienie;
   - **przesunięcie temperatury o** – chłodzenie przez opad.

   `HRT = AT_f + a + b·GHI_f/100 + [okno: c0 + (K + dK_z)·P_f(t − d_z)] + o_z`

   W blokach zjawiska model bazowy się nie uczy, inaczej wchłonąłby efekt. Wyuczone wartości zostają do następnego zdarzenia.
3. **Funkcja ryzyka bez zmian.** Przeszukiwanie dostało kandydatów (start, stop), czyli „grzej od bloku s do e”, w sumie 37 kandydatów. Koszt „grzej teraz” nie jest już zawyżony energią grzania do końca horyzontu. Jeśli inercja szyny wystarcza, wygrywa krótsze grzanie.
4. **Symulator nietknięty.** Fizyczny śnieg włącza istniejąca flaga `SZYNA_SPRZEZENIE_SNIEGU=1`: spadający śnieg odbiera 100 W/m² na mm/h.

## Pliki

- `Algorytmy/model_obiektu_rls_e_zjawiska.py` – model + predyktor.
- `Algorytmy/funkcja_fuzzy_..._model_crt_zjawiska.py` – algorytm. Ablacje: env `SZYNA_ZJ_ABLACJA=cel_blokowy|czlony|okno`.
- `Algorytmy/przeszukiwanie_momentu_zalaczenia.py` – dopisane `wybierz_okno_grzania_z_modelu`.
- Rejestr + `generuj_excel_podsumowanie.py` – dopisane.
- `testy/test_zjawiska_synteza.py` – test syntetyczny ze znaną prawdą, przesiew parametrów.
- `testy/podsumowanie_zjawiska.py` – tabela z logów.
- `wyniki/zjawiska/`:
  - `podsumowanie_petla.csv`;
  - logi;
  - `synteza_*.csv`;
  - `uruchom_zjawiska.sh [ablacja]`;
  - `v0/` – stara wersja, nieważna;
  - `v1_cel_blokowy/`.

## Test syntetyczny (znana prawda: struktura modelu E + efekty zjawisk + szum AR)

| Scenariusz | Model E bez członów, RMSE 2 h | Z członami, RMSE 2 h | Odzyskane parametry |
|---|---|---|---|
| typowy (śnieg 30 min / K×0,6 / −1,5 °C; deszcz, lód inne) | 6,07 | 1,49 | d trafione 100%, dK ±0,01·K, o ±0,1 °C |
| silny (śnieg 60 min / K×0,4 / −3 °C) | 8,40 | 1,77 | jw. |
| zero (brak efektu) | 0,62 | 0,62 | człony ≈ 0 |
| zero_ciagle (zjawisko 90% czasu, stała moc) | 2,32 | 2,32 | człony wyłączone przez zabezpieczenie kontrastu |

RMSE z członami liczone od 3. doby, więc obejmuje też okres uczenia.

**Przesiew parametrów** (λ_z 0,99/0,995/0,999 × λ wyniku 0,95/0,98/0,99 × min. bloków 12/24/48):
- λ prawie bez znaczenia;
- min = 12 bloków daje fałszywe uczenie bez efektu (RMSE 1,03 vs 0,62);
- min = 48 – wolniejsze uczenie;
- wybrane: 0,995 / 0,98 / 24.

**Błędy znalezione i naprawione po drodze:**
1. Filtr opóźnionej mocy liczony raz na 5 min zamiast na kroku. Przy K ≈ 6 °C/kW dawało to kilka °C błędu.
2. Flaga śniegu obejmowała też zalegającą pokrywę z estymatora, który topi dopiero przy CRT > 0. W Suwałkach dawało to zjawisko 90% czasu i człony w granicach (dK −80%, o +2) także bez efektu. Teraz liczy się tylko padający opad.
3. Współliniowość o i dK przy stałej mocy. Naprawa: P0 dla dK 4 → 0,25 i przycinanie kowariancji (anti-windup).
4. Zabezpieczenie kontrastu: człony działają tylko, gdy zjawisko ≤ 50% ostatnich 48 h.

## Pętla zamknięta, 30 najzimniejszych dni, 3 lokalizacje

Kara bezpieczeństwa (energia kWh, min HRT).

| | `_model_crt` (bazowy) | `_zjawiska` (domyślny) |
|---|---|---|
| Wrocław, śnieg fizyczny | 28 015 (33, −4,9) | **27 547 (−1,7%)** (34, −4,9) |
| Suwałki, śnieg fizyczny | 3 340 064 (1551, −6,1) | 3 340 046 (1550, **−5,4**) |
| Abisko, śnieg fizyczny | 12 181 840 (1811, −8,1) | 12 179 977 (1812, **−5,9**) |
| Wrocław, bez sprzężenia | 84 759 (26) | 84 486 (−0,3%) (26) |
| Suwałki, bez sprzężenia | 3 495 674 (1536) | 3 503 188 (+0,2%) (1528) |
| Abisko, bez sprzężenia | 12 188 934 (1804) | 12 186 225 (1806) |

**Ablacja (Wrocław, śnieg fizyczny):**

| Wariant | Kara |
|---|---|
| bazowy | 28 015 |
| same człony (stare przeszukiwanie startu) | 28 130 |
| człony + kandydaci stop (domyślny) | **27 547** |
| + cel obniżany po prognozowanym końcu opadu (`cel_blokowy`) | 30 585 (+9%) |
| okno bez członów | 30 637 |

Obniżanie celu szkodzi, bo prognoza opadu za wcześnie przewiduje koniec. Dlatego domyślnie cel jest stały.

**Lepsze min HRT** (Suwałki −6,1 → −5,4; Abisko −8,1 → −5,9) daje kandydat stop. Ablacja `czlony` ma −6,1 / −6,2.

**Czego człony nauczyły się w pętli** (to potwierdza koncepcję):

| | Ze sprzężeniem śniegu | Bez sprzężenia |
|---|---|---|
| Suwałki | o −1,80 °C | o −0,18 °C |
| Abisko | dK −16% K | dK −1% K |
| Wrocław (słaby śnieg) | człony małe, niejednoznaczne: dK +16%, o +0,03 | — |

- W Suwałkach i Abisko model sam wykrył fizyczny efekt śniegu, który jest w symulatorze. Bez efektu człony zostały małe.
- Opóźnienie wybrane 0 – zgodnie z symulatorem, w którym śnieg nie wprowadza opóźnienia.
- Deszcz i lód w symulatorze nie zmieniają szyny, więc w pętli nie ma czego się uczyć. Dla nich dowodem jest test syntetyczny.

## Ograniczenia / do decyzji użytkownika

- **Próg opadu w funkcji ryzyka 0,0001 mm/s = 0,36 mm/h** (stan sprzed tej pracy) pomija słaby śnieg:

  | Lokalizacja | Pada | Powyżej progu |
  |---|---|---|
  | Suwałki | 15% czasu | 1,4% |
  | Abisko | 7,6% | 0,8% |

  Funkcja ryzyka i człony nie widzą ~90% opadów śniegu w tych lokalizacjach. NIE zmieniane (funkcja ryzyka ma zostać bez zmian).
- **Wcześniejsze wyłączenie przed końcem zjawiska** ani razu (licznik 0). Zysk daje krótsze planowanie grzania, nie wyłączanie po końcu opadu, bo prognoza końca opadu jest za mało pewna.
- **Pierwsze 48 h ciągłego zjawiska:** człon może nauczyć się fałszywej wartości, zanim zabezpieczenie kontrastu zadziała. Później nieużywana, ale zostaje w pamięci.
- **Zyski są małe** (0–1,7% kary). Główna wartość to model, który sam rozpoznaje wpływ zjawiska (prawdziwe dane z opadem by to rozstrzygnęły).
- Nic nie commitowane.

## Ciężkie warunki + nastawy uczenia (2026-12-20, druga część)

**Nastawy** (`SZYNA_ZJ_NASTAWY` / `mz.ustaw_nastawy`): wolne (λ_z 0,999, P0 małe, min 48), domyslne, szybkie
(λ_z 0,98, min 12), bardzo_szybkie (λ_z 0,95, min 6), pesymistyczny_start (domyślne + start śnieg o −1,5 °C,
dK −30% K; lód −1 °C, −30%; deszcz −0,5 °C, −10%).

**Poprawka zabezpieczenia:** próg udziału zjawisk 0,5 → 0,9 + test przydatności (człon używany tylko, gdy jego
ważony błąd a priori < 0,8 × błąd bez członów). Stary próg wyłączał poprawnie nauczone człony przy częstych
zjawiskach (scenariusz 'czeste', ~70% czasu: RMSE 2 h 8,06 → 0,96 °C). Koszt: 'zero_ciagle' 2,30 → 2,41 °C.
Pętla 30 dni po poprawce bez zmian (Wrocław 27 547, Suwałki 3 340 204, Abisko 12 179 977) - logi `wyniki/zjawiska/v2_prog09/`.

**Syntetyka** (`testy/test_zjawiska_ciezkie.py`, `wyniki/zjawiska/ciezkie_zbiorczo.csv`), RMSE 2 h [°C], średnia 3 ziaren:

| scenariusz | model E | wolne | domyślne | szybkie | b. szybkie | pesym. start |
|---|---|---|---|---|---|---|
| typowy | 6,07 | 1,70 | 1,49 | 1,62 | 1,70 | **0,98** |
| silny | 8,40 | 2,02 | 1,77 | 1,84 | 1,91 | **1,21** |
| ekstremalny (−5 °C, K×0,3, 60 min) | 9,98 | 2,81 | 2,61 | 2,60 | 2,58 | **1,75** |
| zmienny (zmiana prawdy w 10. dobie) | 8,87 | 3,92 | 3,22 | **2,89** | **2,88** | 3,01 |
| czeste (~70% czasu) | 7,99 | 0,96 | 0,96 | 0,98 | 1,10 | **0,76** |
| poza_bankiem (d = 90 min) | 9,24 | 3,54 | 3,33 | 3,37 | 3,55 | **3,12** |

Po zmianie prawdy (doby 10-13): wolne 5,49, domyślne 4,71, szybkie 3,86, b. szybkie 3,55. Po nauczeniu (doby 14-20)
wszystkie ~0,5 °C. Bank do 120 min (próba): poza_bankiem 3,33 → 1,95, ale 'zero' z1 0,62 → 1,56 - NIE włączony.

**Pętla, 14 dni z największą sumą opadu śniegu** (`SZYNA_RLS_OKNO=snieg`, `wyniki/zjawiska/ciezkie/`,
`uruchom_ciezkie.sh`), kara (s1 = śnieg fizyczny, s0 = bez):

| | bazowy s0 | zjawiska s0 | bazowy s1 | domyślne | wolne | szybkie | b. szybkie | pesym. |
|---|---|---|---|---|---|---|---|---|
| Wrocław | 78 869 | 78 657 | 26 348 | **25 881** | **25 881** | 26 503 | 27 949 | 26 086 |
| Suwałki | 418 128 | 417 698 | 57 187 | 56 905 | **56 718** | **56 718** | **56 718** | 58 104 |
| Abisko | 194 814 | **190 667** | 0 | 0 | 0 | 0 | 0 | 0 |

Kary s0 i s1 nie są porównywalne między sobą (inna fizyka śniegu) - porównywać w obrębie kolumn tej samej fizyki.
Szybkie nastawy w pętli uczą się szumu (Suwałki lód dK −77%, o +2 = granice; Wrocław śnieg d 45, dK −48%).
Wniosek: domyślne zostają; wolne ≈ domyślne; szybkie tylko gdy efekt zjawiska się zmienia; pesymistyczny start
najlepszy w syntetyce (prawda zgodna z priorem), w pętli neutralny/gorszy (+1,6% Suwałki).

## Porównanie z algorytmem z normy (2026-12-20, te same warunki)

`testy/porownanie_z_norma.py`, `wyniki/zjawiska/uruchom_norma.sh`, logi `wyniki/zjawiska/norma/`. Kara / energia [kWh];
zmiana = wariant _zjawiska względem normy.

| okno | śnieg fiz. | lokalizacja | norma | _model_crt | _zjawiska | kara vs norma | energia vs norma |
|---|---|---|---|---|---|---|---|
| 30 najzimniejszych | tak | Wrocław | 24 710 / 44 | 28 015 / 33 | 27 547 / 34 | +11% | −23% |
| | tak | Suwałki | 3 306 073 / 1592 | 3 340 064 / 1551 | 3 340 046 / 1550 | +1,0% | −2,6% |
| | tak | Abisko | 11 763 604 / 2058 | 12 181 840 / 1811 | 12 179 977 / 1812 | +3,5% | −12% |
| | nie | Wrocław | 27 003 / 36 | 84 759 / 26 | 84 486 / 26 | ×3,1 | −28% |
| | nie | Suwałki | 3 332 383 / 1577 | 3 495 674 / 1536 | 3 503 188 / 1528 | +5,1% | −3,1% |
| | nie | Abisko | 11 768 167 / 2058 | 12 188 934 / 1804 | 12 186 225 / 1806 | +3,6% | −12% |
| 14 najbardziej śnieżnych | tak | Wrocław | 23 553 / 36 | 26 348 / 32 | 25 881 / 32 | +9,9% | −11% |
| | tak | Suwałki | 49 918 / 69 | 57 187 / 46 | 56 905 / 48 | +14% | −30% |
| | tak | Abisko | 0 / 325 | 0 / 352 | 0 / 351 | 0 | +8% |
| | nie | Wrocław | 25 738 / 29 | 78 869 / 26 | 78 657 / 26 | ×3,1 | −10% |
| | nie | Suwałki | 278 076 / 56 | 418 128 / 35 | 417 698 / 35 | +50% | −38% |
| | nie | Abisko | 6 353 / 303 | 194 814 / 329 | 190 667 / 329 | ×30 | +9% |

Wniosek: rodzina RLS-E (z członami i bez) zużywa mniej energii niż norma (−3…−38%), ale ma WYŻSZĄ karę
bezpieczeństwa we wszystkich przypadkach poza Abiskiem-śnieżnym-z-fizyką (0 = 0). Człony zjawisk zmniejszają dystans
do normy tylko nieznacznie (np. Wrocław 30 dni: +13,4% → +11,5%). Bez śniegu fizycznego różnica jest duża (×3 Wrocław,
×30 Abisko w śnieżnym oknie) - do zbadania, skąd (prawdopodobnie gałąź śniegu funkcji ryzyka + przeszukiwanie
odraczające grzanie, a kara bez sprzężenia liczy śnieg z modelu SnowClim inaczej).

## Rozkład kary i koszt na CRT (2026-12-20, wariant `..._zjawiska_kosztcrt`)

**Rozkład kary** (`testy/porownanie_z_norma.py` liczy składniki; `wyniki/zjawiska/rozklad/`): we Wrocławiu i Suwałkach
~98-100 % kary = marznący deszcz na CRT (deszcz przy AT > 0, CRT lub AT <= 1 °C, CRT < 2 °C -> (2 - CRT)·dt);
w Abisku 100 % = CRT < -10 °C. Śnieg > 5 mm: 0 u wszystkich. Nasza strata do normy = średnio o ~0,1 °C zimniejsza CRT
przez ~6 h marznącego deszczu w miesiącu (Wrocław: niedobór 1,23 vs 1,14 °C). Norma wygrywa, bo grzeje więcej.

**Przesiew** (`wyniki/zjawiska/kosztcrt/`, `uruchom_kosztcrt.sh`, listy `lista_etap1-4.txt`), kara / energia [kWh],
norma: Wrocław 30 dni 24 710 / 44, Suwałki 14 dni śnieżnych 49 918 / 69:
- Etap 1-2, koszt TYLKO na CRT: wymaganie = progi kary -> algorytm przestaje grzać poza marznącym deszczem, CRT się
  wychładza, kara ×3-13; wymaganie = cel T* na CRT -> kara −32…−42 %, ale energia +105…+142 %; niestabilne przy małej wadze.
- Etap 3-4, wariant ŁĄCZONY (dotychczasowy koszt HRT, w_H = 20, + kara CRT < 2 °C tylko w blokach marznącego deszczu,
  kandydaci z poziomem mocy):

| w_C | moc maks. | Wrocław | Suwałki |
|---|---|---|---|
| 20 | 15 % | 27 508 / 37 | 50 652 / 60 |
| 100 | 15 % | 26 543 / 38 | **49 854 / 61** (−0,1 % / −12 %) |
| 20 | 20 % | 25 528 / 41 (+3,3 % / −7 %) | **43 761 / 68** (−12 % / −1 %) |
| 100 | 20 % | 25 274 / 43 (+2,3 % / −2 %) | 42 749 / 71 (−14 % / +3 %) |
| 20 | 30 % | 23 488 / 48 (−5 % / +9 %) | 31 177 / 88 |
| 200 | 100 % | 16 664 / 64 | 12 566 / 121 |
| 1000 | 100 % | 14 906 / 78 | 5 334 / 128 |

Wniosek: Suwałki - punkt lepszy od normy w obu miarach (w_C 20, 20 %: kara −12 %, energia −1 %). Wrocław - remis z normą
(najbliżej: +2,3 % kary przy −2 % energii). Kara jest na szynie zimnej, do której dociera ~10 % ciepła grzałki, więc
każde zmniejszenie kary kosztuje energię; norma i nasze warianty leżą na podobnej krzywej kara-energia we Wrocławiu.

## Licznik śniegu + bramka śniegu + mocniejsza kara za śnieg (2026-12-20)

Decyzje użytkownika: licznik śniegu (spadło / stopiło się, topnienie z CRT bez zmian), bramka "nie grzej przy śniegu,
dopóki przewidywana pokrywa w 2 h <= 5 mm", kara za pokrywę > 5 mm w koszcie przeszukiwania (w_S = 20) i w symulatorze
(env `SZYNA_KARA_WAGA_SNIEG`, domyślnie 0,05; test z 1,0). Tylko wariant `_kosztcrt`. Logi `wyniki/zjawiska/snieg_bramka/`.

Kara przy wadze śniegu 0,05 (dotychczasowa) / energia [kWh]; w nawiasie kara przy wadze 1,0:

| przypadek | norma | _zjawiska | _kosztcrt bez bramki | _kosztcrt z bramką |
|---|---|---|---|---|
| Wrocław 30 zimne | 24 710 / 44 | 27 547 / 34 | 25 528 / 41 | 78 560 / 28 (1 058 905) |
| Wrocław 14 śnieżne | 23 553 / 36 | 25 881 / 32 | 23 927 / 38 | 76 622 / 24 (1 050 559) |
| Suwałki 14 śnieżne | 49 918 / 69 | 56 905 / 48 | 43 761 / 68 | 42 889 / 69 (68 920) |
| Suwałki 30 zimne | 3 306 073 / 1592 | 3 340 204 / 1550 (3 850 075) | 3 341 917 / 1550 (3 852 301) | 3 344 614 / 1541 (3 917 590) |
| Abisko 30 zimne | 11 763 604 / 2058 | 12 179 977 / 1812 | 12 154 127 / 1827 | 12 154 709 / 1824 |
| Abisko 14 śnieżne | 0 / 325 | 0 / 351 | 0 / 412 | 0 / 408 |

1. **Bramka szkodzi**: licznik sterownika liczy mm OPADU, a symulator mierzy grubość pokrywy na szynie - we Wrocławiu
   licznik 8,8 mm, prawdziwa pokrywa do 24 mm (30 h > 5 mm). Próg 5 mm w liczniku != 5 mm na szynie (~2,7x).
   Bramka domyślnie WYŁĄCZONA (`SZYNA_SNIEG_BRAMKA=1` włącza).
2. **Ukryty problem**: Suwałki 30 zimne - wszystkie nasze warianty mają pokrywę do 25 mm przez 14,5 h, norma 0 (maks.
   1,8 mm). Przy wadze 0,05 ginęło to w milionach kary za CRT < -10 °C; przy wadze 1,0 to +537 tys. Licznik sterownika:
   spadło 17,8 mm, stopiło się 0 (CRT cały czas < 0) - do zbadania, dlaczego nasz algorytm nie topi tam śniegu, a norma tak.
3. Wariant `_kosztcrt` bez bramki: Suwałki 14 lepiej od normy w obu miarach, Wrocław ~remis (+1,6…+3,3 % kary).

## Naprawa śniegu w `_kosztcrt`: licznik z bilansu ciepła + cel HRT z bilansu (2026-12-20, wieczór)

**Diagnoza (Suwałki, 30 zimnych dni, `testy/diagnostyka_sniegu.py`):** epizod 45 h słabego opadu (0,1-0,2 mm/h w.e.)
przy AT -9 °C. Funkcja ryzyka daje przy śniegu cel 2 °C (wartość CRT z tabeli normy) - nasze HRT ~4,3 °C przy 60 %
mocy, norma HRT 4-7 °C (~5,4). W fizyce symulatora (h = 10 W/m²K, straty do mroźnego powietrza) próg topnienia wypada
właśnie ~4,5-5 °C, więc pokrywa rosła do 25 mm. Licznik sterownika liczył mm opadu w.e. i topił z CRT (< 0 przez cały
czas) - widział 1,9 mm zamiast 23 mm, potem zawisł na 17 mm i przez dni grzał niepotrzebnie ('zalegający śnieg').
Drugi przypadek (Suwałki, 14 śnieżnych dni): wyjątek funkcji ryzyka 'CRT ociepli się w ~30 min -> nie grzej' przy
CRT ~0 °C i opadzie 1,4 mm/h (prognoza +0,02 °C) - pokrywa 6,3 mm.

**Zmiany (tylko wariant `_kosztcrt`, wspólna funkcja ryzyka i symulator bez zmian; wzory w nagłówku pliku):**
1. Licznik śniegu w jednostkach kary symulatora (grubość pokrywy [mm]): w.e. z bilansu ciepła
   q = h_k·HRT⁺ + q_opad·s·[HRT>0] + a_ot·AT + 0,2·GHI (h_k 10 W/m²K - założenie jak w symulatorze, a_ot 5 W/m²K,
   q_opad 100 W/m² na mm/h), grubość = w.e. / gęstość świeżego śniegu Anderson (1976). Env `SZYNA_SNIEG_LICZNIK=crt`
   = stary licznik.
2. Cel HRT przy śniegu (dźwignie 1 i 3: pomoc powietrza i słońca obniża cel) = najniższa HRT, przy której bilans topi
   opad + to, co leży, w 1 h, + 1 °C zapasu, w [cel funkcji ryzyka, 10 °C]. Przykład: AT -9,4 °C, 0,15 mm/h -> 5,6 °C;
   AT -2 °C -> 2 °C. Env `SZYNA_SNIEG_CEL=stary`.
3. Wyjątek 'ocieplenie w ~30 min' tylko gdy rzut bilansu (szyna = prognoza CRT - 1 °C, opad trwa >= 30 min) zostawia
   <= 1 mm w 2 h.
4. Dźwignia 2: pusta szyna + opad trwa < 15 min + prognoza nie widzi opadu w najbliższym bloku -> czekamy 15 min
   (`SZYNA_SNIEG_POTWIERDZENIE=0` wyłącza). W testach bez mierzalnego wpływu (wynik identyczny z 0 i 1).
5. Poziomy mocy w przeszukiwaniu domyślnie 'fuzzy', 20, 50 % (było 'fuzzy', 20). Po usunięciu zbędnego grzania kara
   CRT < -10 °C wzrosła (Suwałki 3,92 mln przy 1068 kWh); w_C 100/400 bez efektu (za słabe poziomy mocy), poziom 50 %
   przywraca ją poniżej normy; poziomy do 100 %: Suwałki 1786 kWh/2,49 mln, Abisko 3342 kWh/8,80 mln (+62 % energii
   względem normy) - odrzucone. W_S domyślnie 0.

**Wynik końcowy** (`wyniki/zjawiska/snieg_bilans/log_final_*`, `uruchom_snieg_bilans.sh final`; norma z
`wyniki/zjawiska/snieg_bramka/`; kara z wagą śniegu 1,0 - pokrywa > 5 mm nie występuje już nigdzie, więc przy wadze
0,05 liczby są te same):

| przypadek | norma kara / kWh | `_kosztcrt` przed (zawieszony licznik) | `_kosztcrt` teraz | Δ kara / Δ energia vs norma |
|---|---|---|---|---|
| Wrocław 30 zimnych | 24 710 / 44 | 25 528 / 41 | 25 038 / 40 | +1,3 % / -9 % |
| Wrocław 14 śnieżnych | 23 553 / 36 | 23 927 / 38 | 23 436 / 37 | -0,5 % / +3 % |
| Suwałki 30 zimnych | 3 306 073 / 1592 | 3 852 301 / 1550 (25 mm śniegu) | 3 214 337 / 1438 | -2,8 % / -10 % |
| Suwałki 14 śnieżnych | 49 918 / 69 | 43 761 / 68 | 44 433 / 67 | -11 % / -3 % |
| Abisko 30 zimnych | 11 763 604 / 2058 | 12 154 127 / 1827 | 11 693 348 / 2013 | -0,6 % / -2 % |
| Abisko 14 śnieżnych | 0 / 325 | 0 / 412 | 203 / 249 | (+203) / -23 % |

Maks. pokrywa: 0,8-2,0 mm we wszystkich przypadkach (norma 0,8-2,1). Kara we Wrocławiu to w całości marznący deszcz na
CRT (~6 h/mies.). Zastrzeżenie: h_k = 10 W/m²K w liczniku/celu to ta sama wartość co w symulatorze (wspólne założenie
literaturowe, nie pomiar) - wynik śniegowy jest w tym sensie optymistyczny; wrażliwość na h_k nie liczona.

## Zimniejsze okna + cały sezon (2026-12-21)

`wyniki/zjawiska/uruchom_zimne_okna.sh` -> `wyniki/zjawiska/zimne_okna/` (norma vs `_kosztcrt` w stanie z 2026-12-20,
waga śniegu 1,0, sprzężenie śniegu ON; `testy/porownanie_z_norma.py` ma nowe `SZYNA_RLS_OKNO=calosc`). Średnie AT okien:
7 najzimniejszych dni Wrocław -2,8 / Suwałki -15,4 / Abisko -22,7 °C; 14 dni -1,3 / -11,8 / -19,8 °C.

| okno | lokalizacja | norma kara / kWh | `_kosztcrt` kara / kWh | Δ kara | Δ energia |
|---|---|---|---|---|---|
| cały sezon XI-III | Wrocław | 36 334 / 95 | 37 162 / 55 | +2,3 % | -42 % |
| cały sezon XI-III | Suwałki | 4 100 045 / 2447 | 3 955 571 / 2129 | -3,5 % | -13 % |
| cały sezon XI-III | Abisko | 20 107 408 / 5627 | 19 543 404 / 5530 | -2,8 % | -1,7 % |
| 14 najzimniejszych | Wrocław | 572 / 37 | 650 / 19 | +14 % (+78 abs.) | -49 % |
| 14 najzimniejszych | Suwałki | 1 153 054 / 760 | 1 132 488 / 671 | -1,8 % | -12 % |
| 14 najzimniejszych | Abisko | 9 055 689 / 1200 | 8 961 598 / 1246 | -1,0 % | +3,8 % |
| 7 najzimniejszych | Wrocław | 0 / 31 | 0 / 17 | 0 | -45 % |
| 7 najzimniejszych | Suwałki | 2 157 656 / 480 | 2 067 851 / 513 | -4,2 % | +6,9 % |
| 7 najzimniejszych | Abisko | 6 029 162 / 659 | 6 040 185 / 655 | +0,2 % | -0,6 % |

Wnioski: im zimniej, tym mniejszy zysk - kara w mrozie to prawie wyłącznie CRT < -10 °C (CRT do -23 °C, grzanie
podnosi CRT najwyżej o K_HC ~4,7 °C, założenie), więc obie strategie płacą podobnie, a energia rozjeżdża się o ±5 %.
Duży zysk energii jest w umiarkowanym klimacie (Wrocław -42…-49 %) przy podobnej karze.
**Nowy problem:** Abisko cały sezon - śnieg > 5 mm przez 13,9 h (maks. 7,9 mm), kara śniegu 106 657 vs norma 30 753
(5,2 h, maks. 7,4 mm). Nie widać tego w oknach 7/14/30 dni - do diagnozy (`testy/diagnostyka_sniegu.py`, SZYNA_RLS_OKNO
nie obsługuje jeszcze 'calosc' w tym skrypcie).

## Diagnoza śniegu w Abisko - błąd symulatora (2026-12-21)

Epizody: 2026-02-15 02:36-08:21 i 02-15 23:52 -> 02-16 08:00; AT -12…-15 °C, wiatr < 1 m/s, noc, opad 0,1-0,3 mm/h.
Przyczyna: model śniegu (`snowclim_physical_model.py`) liczy zachmurzenie nocy z OSTATNIEJ DZIENNEJ chwili, ale
aktualizuje tę pamięć tylko wewnątrz gałęzi `if exist_snow` - czyli tylko gdy na szynie leży śnieg. Noc "pamięta"
zachmurzenie z ostatniego dnia ze śniegiem (czasem sprzed kilku dni), więc ZALEŻY OD HISTORII GRZANIA: w tej samej
nocy dla `_kosztcrt` wyszło 0,2, dla normy 0,7. Przy bezchmurnym niebie bilans długofalowy (~ -105 W/m² przy -13 °C)
przeważa i nawet stała HRT 9 °C nie topi (czysty model śniegu, stała HRT, 02-14 06:00 -> 02-16 09:00):

| stała HRT | zachm. z modelu | zachm. 0 | zachm. 1 |
|---|---|---|---|
| 4 °C | 7,4 mm | 14,4 mm | 0,6 mm |
| 9 °C | 7,3 mm | 7,3 mm | 0,6 mm |
| 15 °C | 2,0 mm | 2,0 mm | 0,6 mm |

Poprawka (flaga, domyślnie WYŁĄCZONA = stare wyniki bit-identyczne): `SZYNA_SNIEG_CHMURY_ZAWSZE=1` -> parametr
`P_CHMURY_ZAWSZE` w modelu śniegu, pamięć zachmurzenia aktualizowana w każdym dziennym kroku. Wynik (cały sezon,
`wyniki/zjawiska/uruchom_chmury.sh` -> `wyniki/zjawiska/chmury/`):

| lokalizacja | norma kara / kWh | `_kosztcrt` kara / kWh | Δ kara | Δ energia | maks. śnieg (norma / nasz) |
|---|---|---|---|---|---|
| Abisko | 20 081 945 / 5622 | 19 437 042 / 5528 | -3,2 % | -1,7 % | 1,9 / 1,9 mm |
| Suwałki | 4 096 546 / 2442 | 3 954 525 / 2129 | -3,5 % | -12,8 % | 1,5 / 1,5 mm |

Regresja śniegowa w Abisko znika całkowicie (0 h > 5 mm u obu) - była artefaktem symulatora, nie regulatora.
Licznik regulatora nadal nie zna promieniowania długofalowego (strata a_ot·AT ≈ 65 W/m² vs ~105 W/m² w symulatorze
przy czystym niebie) - nie zmieniany, bo po poprawce symulatora nie powoduje kary. Decyzja o domyślnym włączeniu
flagi - do użytkownika (zmienia wyniki wszystkich algorytmów, choć minimalnie).

### Lokalizacje spoza strojenia (2026-12-21, cały sezon, `SZYNA_SNIEG_CHMURY_ZAWSZE=1`, waga śniegu 1,0)

| lokalizacja | norma kara / kWh | `_kosztcrt` kara / kWh | Δ kara | Δ energia | maks. śnieg (norma / nasz) |
|---|---|---|---|---|---|
| Kraków | 129 369 / 914 | 209 725 / 681 | **+62 %** | -25 % | 1,4 / 1,4 mm |
| Sapporo | 1 749 310 / 2190 | 1 661 350 / 1838 | -5,0 % | -16 % | 1,5 / **11,6 mm** (2,3 h > 5 mm) |

Kraków: wzrost w całości z floor_CRT (CRT < -10 °C: 32 289 -> 114 782); marznący deszcz bez zmian.
Sapporo: kara śniegu 18 562 (norma 0) - pierwszy przypadek > 5 mm po poprawce symulatora. Oba do diagnozy.

### 1a: zapas w wymaganiu mrozowym kosztu CRT (2026-12-21)

Człon CRT < -10 °C BYŁ w koszcie (`wym_k = -10`), ale bez zapasu (błąd prognozy CRT 2 h ~2,7 °C) i z kwadratem, który
przy małym niedoborze był tańszy niż energia. Nowe env `SZYNA_CRT_ZAPAS_MROZU` = Δ: `wym_k = -10 + Δ` w suchym mrozie
(marznący deszcz bez zmian), ten sam próg w warunku `zagrozenie`. Domyślnie 0 (do decyzji). Cały sezon, chmury ON:

| lokalizacja | norma kara / kWh | Δ=0 | Δ=1 | Δ=2 |
|---|---|---|---|---|
| Kraków | 129 369 / 914 | 209 725 / 681 (+62 % / -25 %) | 127 964 / 767 (-1,1 % / -16 %) | 97 451 / 912 (-25 % / -0,2 %) |
| Wrocław | 37 080 / 96 | 42 461 / 56 (+14,5 % / -42 %) | bez zmian | bez zmian |

Kraków: floor_CRT 114 782 -> 33 021 (Δ=1) -> 2 508 (Δ=2). Wrocław: CRT nigdy < -7,3 °C, Δ nie działa; NOWE: po
poprawce chmur kara śniegu Wrocław 5 402 vs norma 976 (1,9 h > 5 mm, maks. 6,0) + marzn_deszcz_HRT 574 vs 0 -> +14,5 %.

### 7 lokalizacji, cały sezon, chmury ON (2026-12-21) - Δ kara / Δ energia względem normy

| lokalizacja | Δ=0 | Δ=1 | Δ=2 |
|---|---|---|---|
| Wrocław | +14,5 % / -42 % | +14,5 % / -42 % | +14,5 % / -42 % |
| Kraków (spoza strojenia) | +62 % / -25 % | -1,1 % / -16 % | -25 % / -0,2 % |
| Oslo (spoza strojenia) | - | -17 % / -17 % | -20 % / -9,7 % |
| Białowieża (spoza strojenia) | - | -13 % / -3,9 % | -17 % / +6,2 % |
| Suwałki | -3,5 % / -13 % | -12,5 % / -2,9 % | -16 % / +6,9 % |
| Abisko | -3,2 % / -1,7 % | -5,7 % / +3,5 % | -6,8 % / +10 % |
| Sapporo (spoza strojenia) | -5,0 % / -16 % (śnieg 11,6 mm, 2,3 h > 5 mm) | (liczy się) | - |

Δ=1 = jedyne ustawienie z niższą karą i (prawie wszędzie) niższą energią. Wrocław: problem śniegu, nie mrozu.

## Wariant „tylko CRT” (2026-12-21, decyzje użytkownika)

Kara: `SZYNA_KARA_TYLKO_CRT=1` (symulator) - kara = dt·[W_ś·max(0, śnieg_CRT - 5) + (2 - CRT) przy marznącym
deszczu + max(0, -10 - CRT)]; człony HRT zerowane (wypisywane informacyjnie). Śnieg na CRT: drugi model SnowClim
(te same parametry, flaga chmur jak pierwszy), topiony temperaturą CRT; nie oddziałuje zwrotnie na CRT. Pierwszy
model (HRT) bez zmian (zakłócenie śniegowe, SNIEG_GRUBOSC_MM). Kolumna historii `Snieg_CRT_mm`.
Algorytm (`_kosztcrt`, env): `SZYNA_CRT_WH=0` (bez członu HRT), `SZYNA_CRT_LINIOWO=1` (niedobór CRT i nadmiar
śniegu liniowo), `SZYNA_SNIEG_LICZNIK=bilans_crt` (licznik śniegu topiony CRT), `SZYNA_CRT_WS` (śnieg w koszcie;
topnienie od planu h_k·ΔCRT/L_f), `SZYNA_CRT_ZAPAS_MROZU=1`, `SZYNA_CRT_WYPRZEDZANIE=1`. Funkcja ryzyka i regulator
mocy nadal używają HRT jako pomiaru. Uwaga z testu 3 dni Suwałki: bez członu HRT szyna grzana spada do -18,5 °C
(nowa kara tego nie liczy). Przebiegi: `wyniki/zjawiska/uruchom_tylko_crt.sh` -> `wyniki/zjawiska/tylko_crt/`.

### Wyniki „tylko CRT” (7 lokalizacji, cały sezon) - Δ kara / Δ energia względem normy (kara tylko CRT)

| lokalizacja | stary `_kosztcrt` Δ=1 | crt20 | crt60 | śnieg na CRT u normy (h > 5 mm / maks.) |
|---|---|---|---|---|
| Wrocław | +26 % / -42 % | +24 % / -54 % | -13 % / +57 % | 57 h / 29 mm |
| Kraków | +83 % / -16 % | +149 % / -47 % | +132 % / -3 % | 195 h / 50 mm |
| Suwałki | +2 % / -3 % | +365 % / -54 % | +5 % / -4 % | 244 h / 56 mm |
| Abisko | -1 % / +3,5 % | +6,5 % / -52 % | -13 % / +12 % | 1479 h / 164 mm |
| Oslo | +0,4 % / -17 % | +18 % / -66 % | -2,5 % / -24 % | 238 h / 55 mm |
| Białowieża | -1 % / -4 % | +3 % / -54 % | -2 % / -6 % | 293 h / 85 mm |
| Sapporo | +5 % / -12 % | +27 % / -65 % | +3 % / -15 % | 698 h / 144 mm |

Wniosek: śnieg na CRT to 90-99 % kary U WSZYSTKICH (także normy) - CRT zimą < 0 °C, a grzanie podnosi CRT
najwyżej ~4,7 °C po godzinach, więc śnieg na CRT jest praktycznie niesterowalny; kara mierzy pogodę, nie algorytm.
Warianty crt20/crt60 tracą ochronę szyny grzanej: śnieg na HRT 33-154 mm (norma 1,3-5,3 mm), HRT min do -16 °C.
Decyzja o definicji kary - do użytkownika.

### Warianty definicji kary (2026-12-22, przeliczone z logów `tylko_crt/`, kara liniowa w składnikach)

A = CRT (marzn. deszcz + mróz) + śnieg na HRT; B = CRT + 0,05·śnieg CRT; C = CRT bez śniegu; D = A + 0,05·śnieg CRT.
Δ kara względem normy (energia jak w tabeli wyżej):

| lokalizacja | A stary Δ=1 | A crt60 | C stary Δ=1 | C crt60 | B crt60 |
|---|---|---|---|---|---|
| Wrocław | +13 % | +3164 % | +1 % | -9 % | -12 % |
| Kraków | -0,6 % | +13231 % | -0,6 % | -49 % | +97 % |
| Suwałki | -12,5 % | +108 % | -12,5 % | -16 % | -12 % |
| Abisko | -5,7 % | +449 % | -5,7 % | -7 % | -10 % |
| Oslo | -17 % | +381 % | -17 % | -23 % | -15 % |
| Białowieża | -13 % | +214 % | -13 % | -18 % | -13 % |
| Sapporo | -9 % | +1278 % | -10 % | -15 % | -2 % |

Kara A: stary `_kosztcrt` Δ=1 lepszy od normy w 6/7 (Wrocław +13 % - śnieg na HRT). crt60 najlepiej trzyma CRT
(C), ale zasypuje szynę grzaną. Następny krok: hybryda (koszt CRT liniowy + wyprzedzanie + w_H 20 dla HRT):
hyb60 / hyb30 (`uruchom_tylko_crt.sh`), ocena karą A.

### Hybryda (koszt CRT liniowy + wyprzedzanie + Δ=1 + w_H 20), ocena karą A (2026-12-22)

| lokalizacja | stary Δ=1 | hyb30 | hyb60 |
|---|---|---|---|
| Wrocław | +13 % / -42 % | +15 % / -44 % | **-13 % / -29 %** (śnieg HRT 4,7 mm, 0 h > 5) |
| Kraków | -0,6 % / -16 % | +41 % / -20 % | -45 % / +7 % |
| Suwałki | -12,5 % / -3 % | +15 % / -27 % | -16,5 % / +9 % |
| Abisko | -5,7 % / +3,5 % | +5,6 % / -16 % | -6,9 % / +12 % |
| Oslo | -17 % / -17 % | +18,5 % / -31 % | **-22 % / -9 %** |
| Białowieża | -13 % / -4 % | +14 % / -26 % | -18 % / +7 % |
| Sapporo | -9 % / -12 % | +8 % / -21 % | **-15 % / -1,4 %** |

hyb60: kara A niższa wszędzie (-7…-45 %), marznący deszcz na CRT -11…-64 %, szyna grzana chroniona (Wrocław
naprawiony), ale energia +6…+12 % w 4 zimnych miejscach. hyb30 za słaby. Dalej: hyb45, hyb60 bez zapasu Δ.

| lokalizacja | hyb45 | **hyb60z0** (w_C 60 liniowo, Δ=0, w_H 20, wyprzedzanie) |
|---|---|---|
| Wrocław | +14 % / -41 % | **-13 % / -29 %** |
| Kraków | +39 % / -19 % | **-27 % / -11 %** |
| Suwałki | +11 % / -24 % | **-13 % / -1,8 %** |
| Abisko | +4 % / -13 % | -6 % / **+5,4 %** |
| Oslo | +11 % / -28 % | **-18,5 % / -15,5 %** |
| Białowieża | +12 % / -24 % | **-14 % / -2,8 %** |
| Sapporo | +5 % / -19 % | **-12 % / -8,4 %** (śnieg HRT 11,7 mm, 1,5 h > 5) |

hyb60z0 = najlepszy: kara A niższa w 7/7, energia niższa w 6/7 (Abisko +5,4 %). Uwaga: między w_C 45 a 60 jest
próg (45 ≈ 30, oba gorsze od normy) - wynik wrażliwy na w_C, warto sprawdzić 50/75. Nie ustawione jako domyślne.

### Czułość na w_C (hybryda, Δ=0) i nowe ustawienia domyślne (2026-12-22)

| lokalizacja | w_C 50 | w_C 60 | **w_C 75 (domyślne)** |
|---|---|---|---|
| Wrocław | +14 % / -41 % | -13 % / -29 % | -14 % / -27 % |
| Kraków | +53 % / -23 % | -27 % / -11 % | -39 % / -9 % |
| Suwałki | +8 % / -23 % | -13 % / -1,8 % | -14 % / +0,9 % |
| Abisko | +2 % / -10 % | -6 % / +5,4 % | -6 % / +6,3 % |
| Oslo | +10 % / -29 % | -18,5 % / -15,5 % | -20 % / -14,5 % |
| Białowieża | +10 % / -24 % | -14 % / -2,8 % | -15 % / -1,4 % |
| Sapporo | +2,5 % / -19,5 % | -12 % / -8,4 % | -14,5 % / -5,8 % |

Próg między w_C 50 a 60; powyżej wynik stabilny. Domyślne `_kosztcrt` od teraz: SZYNA_CRT_LINIOWO=1, WC=75, WH=20,
WYPRZEDZANIE=1, ZAPAS_MROZU=0 (zweryfikowane: domyślne == jawne env, Suwałki 3 dni identycznie). Kara A w symulatorze:
`SZYNA_KARA_CRT_SNIEG_HRT=1` (domyślnie wyłączona, jak `SZYNA_SNIEG_CHMURY_ZAWSZE`).
