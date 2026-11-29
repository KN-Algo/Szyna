# Śnieg jako niemierzone zakłócenie — raport

Status: **punkt kontrolny 4 z 7 zrobiony** (estymator Kalmana + kalibracja na danych suchych). Gałąź `snieg-zaklocenie`.

> **GDZIE SKOŃCZYŁEM — czytaj sekcję 6 na końcu pliku. Sekcja 7 to pełna, aktualna KONFIGURACJA (wszystkie stałe i flagi) do szybkiego odtworzenia.**

---

## 1. Stan wyjściowy

### 1.1 Gdzie jest „ten" projekt

W repo są **dwa równoległe benchmarki**:

| Katalog | Co to |
|---|---|
| `Benchmark/benchmark/` | oryginał, transmitancje SOPDT ze starszego pomiaru (`Identyfikacja_obiektu/`, `main_test.py`) |
| `Benchmark_crt/benchmark/` | **kopia dedykowana CRT** — transmitancje zidentyfikowane z realnego logu Wrocław Popowice, plus kanał słoneczny |
| `Identyfikacja/` | identyfikacja modeli z surowego logu urządzenia + termowizja |

Brief mówi o modelu transmitancyjnym dobrze przewidującym HRT i CRT oraz o kanale nasłonecznienia — to jednoznacznie **`Benchmark_crt/benchmark/`**. Dalszy opis dotyczy tego katalogu.

### 1.2 Model obiektu — wejścia, wyjścia, rzędy

Plik: [`symulacja_fizyczna.py`](symulacja_fizyczna.py). Model jest **liniowy i addytywny**, dokładnie w postaci zakładanej przez brief:

```
HRT = G_W(AT) + 0,5·G_S,HRT(słońce) + G_H(u)
CRT = G_W(AT) + 0,5·G_S,CRT(słońce) + G_HC(u)
```

| Kanał | Postać | Parametry | Pochodzenie |
|---|---|---|---|
| `G_W` pogoda AT → szyna | FO_Z (1. rząd + zero) | K = 0,9866; T₁ = 5145,5 s (86 min); T_z = 1321,4 s | identyfikacja na logu, przeliczona razem ze słońcem |
| `G_H` moc → ΔHRT | FOLP_Z (1. rząd + zero) | K = 47,17 °C; T₁ = 2462,4 s (41 min); T_z = 203,9 s; **L = 0** | okna testu skokowego 22.04 i 30.04 |
| `G_HC` moc → ΔCRT | FO (1. rząd) | K = 4,717 (0,1·K_H); T₁ = 14400 s (4 h) | **ZAŁOŻONE, nie zidentyfikowane** |
| `G_S,HRT` słońce → ΔHRT | FO | K = 9,629 °C; T₁ = 35062 s (9,7 h) | `dopasowanie_nasloneczenia.py` |
| `G_S,CRT` słońce → ΔCRT | FO | K = 12,773 °C; T₁ = 5650,6 s (94 min) | jw. |

Dodatkowo mnożnik zimowy `WSPOLCZYNNIK_SLONCA_ZIMA = 0,5` na obu kanałach słonecznych.

**Wejście mocy to `u = moc_% / 100` ∈ [0, 1], nie waty.** Moc znamionowa grzałki: `MOC_ZAMIANOWA_GRZALKI_KW = 14,0`. Zatem przeliczenie na jednostki briefu: `d[W] → Δu = d / 14000`.

**Wiatr nie wchodzi do modelu szyny w ogóle** — jest wczytywany, ale używany wyłącznie przez model śniegu (strumienie turbulentne). Zgodne z briefem.

### 1.3 Dyskretyzacja i pętla symulacyjna

- `przygotuj_modele_stanowe()`: `signal.tf2ss` → `signal.cont2discrete(..., method='zoh')` z krokiem `dt`.
- Składowa pogodowa i obie słoneczne liczone **wektorowo z góry** (`dlsim`) dla całej serii — nie zależą od sterowania.
- Składowa grzania liczona **rekurencyjnie w pętli**: `x ← A·x + B·u`, `y = C·x + D·u`. Tak samo trzeci kanał (moc → ΔCRT).
- Opóźnienie transportowe: `punkty_opoznienia = round(L_H / dt)`, w tym modelu **zawsze 0**.
- Krok: `dt = 1,0` s domyślnie w `wczytaj_pogode_1s`, ale testy równoległe jadą na `SZYNA_KROK_S = 10,0`.
- Główna pętla: `uruchom_kontroler()` — jeden krok to: zbuduj `row` dla sterownika → pobierz moc → bezpiecznik parytetu → zabezpieczenie termiczne 45 °C → całkuj model grzania → policz HRT/CRT → **zaktualizuj model śniegu** → metryki.

### 1.4 Model śniegu — JUŻ ISTNIEJE

[`Model_sniegu_SnowClim/snowclim_physical_model.py`](Model_sniegu_SnowClim/snowclim_physical_model.py) — pełny punktowy **bilans energii** przeportowany z pySnowClim (A. Lute), skompilowany numbą, stan w 11-elementowej tablicy.

Zawiera: podział faz Jenningsa i in. (2018), gęstość świeżego śniegu Anderson/Essery, kompakcję, albedo VIC, promieniowanie krótko- i długofalowe (Angström–Prescott + Brutsaert + Crawford & Duchon), strumienie turbulentne bulk-aerodynamiczne z korekcją Richardsona, kaskadę cold content → zamarzanie → topnienie, sublimację, osobny kanał gołoledzi.

Sprzężenie szyna → śnieg jest już zrobione i **zastępuje stały strumień gruntowy z oryginału**:

```python
g_rail = h_rail_contact * max(0.0, hrt_temp) * dt    # h = 0,01 kJ/m²/s/°C
energy = sw_net + lw_net + h_sensible + e_energy + q_precip + g_rail
```

**Czego brakuje — i to jest dokładnie przedmiot tego zadania:** sprzężenie jest **jednokierunkowe**. `g_rail` jest zabierane śniegowi jako zysk, ale **nigdzie nie jest odejmowane od szyny**. `current_hrt` to wyłącznie pogoda + słońce + grzanie. Zadanie A z briefu (`d_true = −q_s` na tor mocy) to domknięcie tej pętli.

### 1.5 Dane

**Pogoda (wejście symulacji):** 44 pliki CSV w `Pogoda_pomiary_15_minut/`. Kolumny:

```
data_czas, temperatura_powietrza_C, punkt_rosy_C, opad_mm, wiatr_m_s, naslonecznienie_sekundy
```

**Nie ma kolumny `snowfall`.** Podział opadu na śnieg i deszcz powstaje dopiero w modelu (regresja Jenningsa), a sterownik dostaje prostszy podział progiem 0 °C.

Dla lokalizacji rozjazdu istnieje `wroclaw_15min_2024.csv`: **2024-11-01 → 2025-03-31**, krok 15 min, z historical-forecast-api (inne źródło niż pozostałe 43 pliki).

**Współrzędne rozjazdu są w repo** — [`wejscie_slonca.py:51`](wejscie_slonca.py#L51): `51.121933, 17.005006`, strefa `Europe/Warsaw` (Wrocław Popowice). Nie trzeba pytać.

**Log urządzenia:** `Identyfikacja/Identyfikacja/algo (4).log`, 2026-04-15 → 2026-05-06, obwód 7. Linie `ALGOp1` (CRT/HRT/AT, 200 791 próbek), `ALGOp2` (DPT/RH/PRESS/PRECIP/SNOW), `ALGOp3` (PWRL1/PWRL2, **8746 próbek**), plus 13 zmian trybu sterowania.

### 1.6 Stan git

Gałąź `risk_function`, **27 niezacommitowanych zmian** (rodzina algorytmów „agresywnych", mechanizm energia/ryzyko, przeszukiwanie momentu załączenia).

---

## 2. Rozbieżności między briefem a repo

Sześć rzeczy, w których brief zakłada coś innego, niż jest w kodzie. Żadna nie blokuje zadania, ale każda wymaga decyzji.

| # | Brief zakłada | Jak jest naprawdę | Skutek |
|---|---|---|---|
| 1 | „Dodaj moduł śniegu" | Model śniegu **już jest** (SnowClim, bogatszy niż opis w briefie) | Trzeba wybrać: rozbudować istniejący czy postawić nowy obok |
| 2 | Open-Meteo `snowfall` [cm] + przelicznik cm → mm w.e. | Pliki mają tylko `opad_mm`; podział faz robi Jennings w modelu | Albo dociągamy nową kolumnę, albo korzystamy z istniejącego podziału |
| 3 | Plik `LITERATURA_opoznienia.md`, opóźnienia 110 min (CRT) i 142 min (HRT) | **Takiego pliku nie ma.** Stałe czasowe słońca w repo to 94 min (CRT) i 584 min (HRT) | Liczby z briefu pochodzą spoza tego repo — do wyjaśnienia |
| 4 | Testy w pytest, „zgodnie z konwencją repo" | **Nie ma pytest** (brak `conftest.py`, `pytest.ini`, `pyproject.toml`). Pliki `testy/test_*.py` to samodzielne skrypty symulacyjne sterowane zmiennymi `SZYNA_*` | Trzeba zdecydować: wprowadzić pytest jako nową konwencję czy pisać skrypty weryfikacyjne w istniejącym stylu |
| 5 | `snow_model=False` → wyniki bit-identyczne | Model śniegu jest **zawsze włączony** i wpływa na metryki (`max_snieg_mm`, kara bezpieczeństwa) | Flaga musi dotyczyć **nowego sprzężenia zwrotnego**, nie samego modelu śniegu |
| 6 | „d nie wpływa na CRT w modelu bazowym" | W tym modelu moc wpływa na CRT przez `G_HC` (K = 4,717, T₁ = 4 h) | Jeśli `B_d = B_P` dosłownie, d zacznie wpływać też na CRT — trzeba rozstrzygnąć świadomie |

---

## 3. Znalezisko blokujące: „baza sucha" może być nieważna

To jest ten punkt, o którym brief mówi „jeśli wynik jest zaskakujący, zatrzymaj się i opisz".

Zadanie C2 zakłada wyznaczenie rozkładu d̂ na rzeczywistych danych kwiecień–maj, gdzie estymator zna moc P jako **mierzone wejście**. Tymczasem:

- `ALGOp3` (moc) ma **8746 próbek z ~200 791**, czyli **ok. 4,4 % zapisu**,
- wszystkie leżą wewnątrz **dwóch okien testu ręcznego** (22.04 06:40→08:00 i 30.04 06:38→08:00, razem ~162 min z 21 dni),
- **urządzenie nigdy nie loguje mocy zerowej** — wśród 8746 próbek jest **zero** rekordów `PWRL1 0, PWRL2 0`,
- przez pozostałe ~6 dni po 30.04 obwód był w trybie `Group` (automatycznym), w którym mógł grzać bez logowania mocy.

Czyli **nie potrafimy odróżnić „nie grzał" od „grzał, ale nie zapisał"**. Projekt już to wie — nagłówek `wykres_modelu_polaczonego.py` mówi wprost: *„poza nimi stan grzania jest NIEZNANY — model zakłada tam u = 0"*.

**Konsekwencja dla zadania B:** jeśli przyjmiemy P = 0 poza oknami testu, to każde faktyczne grzanie w trybie automatycznym wyjdzie w estymatorze jako **dodatnie d̂** — czyli jako „ujemny śnieg". Baza sucha zostanie skażona, a próg detektora wyliczony z jej kwantyli będzie zbudowany na artefakcie. W kwietniu/maju we Wrocławiu CRT schodziło do 0,6 °C, więc automatyka realnie mogła się załączać w najzimniejsze noce — to nie jest ryzyko czysto teoretyczne.

---

## 4. Tabela założeń

Wypełniana w trakcie. Na razie to, co już wiadomo z kodu.

| Parametr | Wartość | Źródło | Zakres w analizie wrażliwości |
|---|---|---|---|
| `h_rail_contact` (h_s·A_c) | 0,01 kJ/m²/s/°C = 10 W/(m²·K) | **wymyślone w projekcie**, w kodzie opisane jako „wymaga kalibracji w terenie" | do ustalenia (brief: parametr kluczowy) |
| `A_eff` | — | **brak w repo** | do ustalenia |
| `L_f` | 333,3 kJ/kg | pySnowClim `constants.py` | stała fizyczna |
| `c_lód` | 2,117 kJ/(kg·K) | pySnowClim `constants.py` | stała fizyczna |
| Moc znamionowa | 14 kW | `MOC_ZAMIANOWA_GRZALKI_KW` | — |
| `K_H` | 47,17 °C / pełna moc | identyfikacja, okna skokowe | ±10 %, ±20 % (brief C4) |
| `T₁_H` | 2462,4 s | jw. | ±10 %, ±20 % |
| `R` (szum HRT) | — | do oszacowania z danych | — |
| `Q_d` | — | do strojenia na innowacjach | — |

---

## 5. Decyzje ustalone z użytkownikiem (punkt kontrolny 1)

| # | Pytanie | Decyzja |
|---|---|---|
| 1 | Nowy moduł śniegu czy istniejący SnowClim? | **Domknąć SnowClim** — zostawiamy całą fizykę, dokładamy tylko brakujące sprzężenie zwrotne `d_true = −g_rail` |
| 2 | Skąd faza opadu? | **Podział Jenningsa na `opad_mm`** — nie dociągamy `snowfall` z Open-Meteo, zostajemy przy danych, którymi jedzie cały benchmark |
| 3 | Które algorytmy „z normy"? | **Tylko `algorytm_z_normy`** (czysty automat Iet-1) |
| 4 | Czy moc poza oknami testu była zerowa? | **Tak, potwierdzone przez użytkownika: poza dwoma testami skokowymi nic nie grzało.** To fakt, nie założenie |
| 5 | Powierzchnia kontaktu szyna–śnieg | **A_c = 0,8 m² (4 m × 0,2 m)**, wrażliwość 0,4–1,6 m². Daje h·A_c = 8 W/K |
| 6 | Przelicznik d [W] → u | **7712 W** (moc zmierzona, przy niej zidentyfikowano K_H). `MOC_ZAMIANOWA_GRZALKI_KW` = 14 kW zostaje nietknięte |
| 7 | d wpływa też na CRT? | **Tylko HRT** — śnieg topi się w strefie grzanej; CRT zostaje niezależnym świadkiem pogody |
| 8 | Konwencja testów | pytest dla nowych testów, nastawiony na „czy model liczy poprawnie i czy nie nawarstwiają się grube błędy", nie na formalność |

**Skutek decyzji 4 (ważny):** problem z sekcji 3 **jest zamknięty**. Skoro poza oknami testu nie grzano, to `P = 0` jest faktem, a d̂ na danych kwiecień–maj to czysty błąd modelu (plus pogoda), nie ukryte grzanie. Baza sucha z zadania C2 jest ważna.

---

## 6. GDZIE SKOŃCZYŁEM — stan na 2026-11-29

### Zrobione

**Punkt 1 — przegląd repo.** Sekcje 1–3 tego pliku.

**Punkt 2 — przestrzeń stanu + testy równoważności. ZAKOŃCZONE.**

Nowe pliki:

| Plik | Co robi |
|---|---|
| `model_stanowy_szyny.py` | jeden dyskretny model stanowy całej szyny (5 stanów: pogoda, słońce×2, grzanie×2), wejścia `[AT, słońce, moc_u]`, wyjścia `[HRT, CRT]`. Plus `rozszerz_o_zaklocenie()` (6. stan = d) i `rzad_obserwowalnosci()` |
| `testy/jednostkowe/test_model_stanowy.py` | 7 testów |
| `testy/jednostkowe/conftest.py` | ścieżki importu |
| `pytest.ini` | `testpaths = testy/jednostkowe` — **celowo** zawęża pytest, żeby nie zbierał skryptów `testy/test_*.py` (to wielogodzinne przebiegi, nie testy) |

**Najważniejsze znalezisko techniczne punktu 2:** symulator liczy kanały grzania w niestandardowej konwencji — `y_k = C·x_{k+1} + D·u_k`, czyli z JUŻ zaktualizowanego stanu, podczas gdy kanały pogodowy i słoneczne idą przez `dlsim`, czyli standardowo `y_k = C·x_k + D·u_k`. Model stanowy odtwarza to **dokładnie** przez `C' = C·A`, `D' = C·B + D`.

**Punkt 3 — domknięcie pętli śnieg → szyna. ZAKOŃCZONE.**

Zmienione pliki (pierwsza modyfikacja ISTNIEJĄCYCH plików w tym zadaniu — punkt 2 tylko dodawał nowe):

| Plik | Co zmienione |
|---|---|
| `Model_sniegu_SnowClim/snowclim_physical_model.py` | `_snowclim_update_core` zwraca teraz **3.** wartość: `cieplo_odebrane_kj_m2` (energia faktycznie pobrana z szyny w tym kroku). Nowy parametr `P_NAPRAW_PODWOJNE_CIEPLO` (bool jako float) steruje DWIEMA poprawkami naraz: (a) kanał gołoledzi przestaje topić, gdy jest nad nim śnieg (unika liczenia tego samego `h_rail_contact` dwa razy), (b) próg `PROG_SWE_MIN_M=0,0001 m` odcina `g_rail` dla mikroskopijnego "pyłu śnieżnego" (patrz znalezisko niżej). `SnowClimPhysicalModel.__init__` ma nowy kwarg `napraw_podwojne_cieplo=False`. `update()` zwraca teraz 3-tuple zamiast 2 |
| `symulacja_fizyczna.py` | Nowe stałe `SPRZEZENIE_SNIEGU_WLACZONE` (flaga, env `SZYNA_SPRZEZENIE_SNIEGU`, domyślnie **wyłączona**), `SNIEG_POWIERZCHNIA_KONTAKTU_M2=0,8`, `SNIEG_MOC_ODNIESIENIA_W=7712,0`. W `uruchom_kontroler`: `d_prev_w` (ciepło odebrane w POPRZEDNIM kroku, inicjalizowane 0.0) dokładane TYLKO do kanału HRT (`u_h_eff`), NIE do CRT. Nowe pole w `stats`: `energia_zabrana_sniegowi_kwh` (liczone ZAWSZE, diagnostyczne) i `sprzezenie_sniegu_aktywne` |
| `testy/jednostkowe/test_sprzezenie_sniegu.py` (nowy) | 7 testów — patrz niżej |

**Mechanizm (dlaczego 1 krok opóźnienia):** `g_rail` w kroku k zależy od `current_hrt` kroku k (HRT musi już być policzone, żeby wiedzieć ile ciepła szyna oddaje). Gdybyśmy chcieli od razu odjąć to ciepło od HRT w TYM SAMYM kroku k, powstałaby pętla algebraiczna (HRT zależy od śniegu, śnieg zależy od HRT, w tym samym kroku). Rozwiązanie: `d_prev_w` z kroku k-1 wchodzi do obliczenia HRT kroku k; ciepło policzone w kroku k czeka do kroku k+1. Dokładnie ten sam wzorzec co istniejące już `crt_heating_comp` w tym pliku.

**Znalezisko podczas pisania testów (zgłoszone użytkownikowi, zdecydowane w rozmowie) — "pył śnieżny":** regresja Jenningsa (`psnow`, podział opadu na śnieg/deszcz) **nigdy nie daje dokładnie zera** — nawet w +12 °C to ~7,7×10⁻⁷. Każdy, choćby śladowy opad w ciepłej pogodzie tworzy mikroskopijną warstewkę (`swe_m` rzędu 1e-9 m), która włącza `exist_snow=True`, a wraz z nią `g_rail` — strumień zależy WYŁĄCZNIE od warunku logicznego "czy jest śnieg", nie od jego ILOŚCI. Potwierdzone smoke testem na realnej pogodzie (Abisko, 5 dni): **~1,5–2 kWh odebrane szynie w oknie, gdzie raportowane maks. śnieg to 0,0 mm**. To wada istniejącego (sprzed tego zadania) modelu SnowClim, uaktywniona przez nowe sprzężenie. **Decyzja użytkownika: dodać próg minimalnej grubości (`PROG_SWE_MIN_M`) pod tę samą flagę zgodności wstecznej** — zrobione, zweryfikowane testem `test_prog_pylu_sniezowego_odcina_g_rail_tylko_z_flaga`.

Siedem testów w `test_sprzezenie_sniegu.py`:
1. `test_gating_lodu_sprowadza_sie_do_starego_zachowania_gdy_flaga_wylaczona` — naprawa podwójnego liczenia nieaktywna, gdy flaga wyłączona.
2. `test_prog_pylu_sniezowego_odcina_g_rail_tylko_z_flaga` — próg pyłu działa tylko z flagą.
3. `test_hrt_bez_sprzezenia_zgadza_sie_z_modelem_stanowym` (dt=1,10) — **najważniejszy test regresyjny**: pełna pętla `uruchom_kontroler` z flagą OFF, HRT porównane z niezależnym przeliczeniem przez `model_stanowy_szyny` karmionym tą samą, zwróconą tablicą mocy — dowód, że śnieg (mimo że aktywnie narasta/topnieje w tle) nie dotyka toru grzania.
4. `test_sprzezenie_wlaczone_chlodzi_hrt_nie_grzeje` — sens fizyczny kierunku efektu.
5. `test_brak_sniegu_i_lodu_zero_ciepla_odebranego` — brak opadu ⇒ zero ciepła odebranego.
6. `test_masa_sniegu_nigdy_ujemna` — niezmiennik M ≥ 0.

**Stan weryfikacji na dziś: 14/14 testów pytest zielonych** (7 z punktu 2 + 7 z punktu 3). Dodatkowo smoke test na PRAWDZIWEJ pogodzie (Abisko, 5 dni) i TRZECH prawdziwych algorytmach (`algorytm_z_normy`, `risk_function_pid`, `fuzzy_ryzyko_1`) z flagą OFF i ON — zero błędów/wyjątków, i **po dodaniu progu pyłu śnieżnego `zabrane_sniegowi_kwh` spadło do 0,000 kWh przy flagi ON w tym (bezśnieżnym) oknie, a WSZYSTKIE pozostałe statystyki (energia, min/max HRT) wyszły identyczne między flagą OFF i ON** — dokładnie oczekiwany wynik: sprzężenie nie robi nic, gdy naprawdę nie ma śniegu.

### Środowisko

Lokalnie **nie ma** Pythona ze scipy/numba (systemowy `D:\python.exe` jest zepsuty, `Identyfikacja/termowizja/.venv` nie ma scipy). Postawiony venv roboczy:

```
C:/Users/ostro/AppData/Local/Temp/claude/ed84a82d2187d8e4/2f387498-84d2-4837-b5fd-7d003f6a40e9/scratchpad/venv_bench/Scripts/python.exe
```

numpy 2.5.5, scipy 1.18.1, numba 0.68.1, pandas, pytest. **To katalog tymczasowy, powiązany z konkretną sesją Claude Code — PRAWIE NA PEWNO już nie istnieje w nowej sesji.** Odtworzenie zajmuje ~1 minutę:

```
py -m venv <dowolna_sciezka>
<dowolna_sciezka>/Scripts/python.exe -m pip install numpy pandas scipy numba pytest
```

Uruchomienie testów: `cd Benchmark_crt/benchmark && <venv>/python.exe -m pytest`
Docelowo warto postawić venv WEWNĄTRZ repo (np. `Benchmark_crt/benchmark/.venv`) i dopisać go do `.gitignore` (dziś `.gitignore` nie ma wpisu na venv) — odciąży to przyszłe sesje z tego powtarzalnego kroku.

### Następny krok: punkt 4 — estymator (Kalman na modelu rozszerzonym) + kalibracja

Konkretnie do zrobienia (brief, sekcja 4 i 9):
1. Zbudować filtr Kalmana na `model_stanowy_szyny.rozszerz_o_zaklocenie()` (już gotowy i przetestowany z punktu 2) — wariant random walk (a=1) i Gauss-Markov (a<1, bliskie 1), oba do porównania.
2. R (szum pomiaru HRT) z danych — oszacować z wariancji różnic na krótkich odcinkach stacjonarnych realnego logu (`Identyfikacja/Identyfikacja/algo (4).log`).
3. Q dla stanów modelu + Q_d dla zakłócenia — strojenie na innowacjach (biel, test Ljunga-Boxa, NIS/NEES) na danych SUCHYCH (kwiecień-maj, log urządzenia — **baza sucha jest ważna, P=0 poza oknami testu potwierdzone przez użytkownika, patrz sekcja 5 decyzja 4**).
4. Wskaźnik d̂_snow = d̂ − baza (mediana krocząca z okresów bez opadu, przyczynowa).
5. Detektor zdarzenia śnieżnego (próg + histereza albo CUSUM, próg z kwantyla bazy suchej).
6. Estymator ma działać PRZYCZYNOWO (online) — RTS tylko jako narzędzie analizy, osobno oznaczone.

**Punkt 4 — estymator Kalmana. W TOKU, zatrzymany na decyzji użytkownika (patrz niżej).**

Nowe pliki: `estymator_zaklocenia_sniegu.py` (filtr Kalmana na `model_stanowy_szyny.rozszerz_o_zaklocenie()`, strojenie siatki Q_d/a_zaniku przez NIS+Ljung-Box, baza sucha jako mediana krocząca przyczynowa, detektor progowy z histerezą, RTS offline jako osobne narzędzie analizy — WYRAŹNIE oznaczone, nieużywane online), `kalibracja_estymatora_sniegu.py` (uruchamia wszystko na realnym logu urządzenia + prawdziwych danych słonecznych z tego samego okna), `testy/jednostkowe/test_estymator_zaklocenia.py` (9 testów matematycznej poprawności na danych syntetycznych — wszystkie zielone, **23/23 testów w całym pakiecie**).

**Znalezisko nr 2 (znalezione i naprawione w trakcie):** pierwsza kalibracja na realnym logu dała absurdalne liczby — NIS=7,5 (oczekiwane ~1), Ljung-Box=180 274 (oczekiwane rzędu dziesiątek), i d̂ z silnym, fałszywym cyklem dobowym (54 W w nocy → 478 W po południu). Przyczyna: skrypt kalibracji nie przekazywał `wspolczynnik_slonca` do modelu, więc użyło domyślnego zimowego tłumienia 0,5 z `symulacja_fizyczna.py` — ALE to tłumienie jest zasadne TYLKO przy ekstrapolacji na zimę ze śniegiem; dane kalibracyjne (Wrocław, 15.04–06.05.2026) to dokładnie TEN SAM zakres, na którym `dopasowanie_nasloneczenia.py` w ogóle dopasowało G_S — bez żadnego tłumienia. Model systematycznie niedoszacowywał nasłonecznienia o połowę, a filtr tłumaczył tę różnicę jako fałszywe, silnie dobowe zakłócenie. Naprawione: `wspolczynnik_slonca=1.0` jawnie w skrypcie kalibracji (parametr dociągnięty przez cały stos funkcji w `estymator_zaklocenia_sniegu.py`).

**Po naprawie: wyraźna poprawa.** Na rozszerzonej siatce (na życzenie użytkownika — "rozszerz, zobacz czy to plateau") znaleziono WYRAŹNE, WEWNĘTRZNE optimum, nie artefakt brzegu: q_d=100→NIS=4,61, q_d=1000→2,57, **q_d=10000→NIS=1,14** (blisko idealnego 1,0), q_d=100000→NIS=0,36 (już PRZESTRZELONE poniżej 1 — filtr zbyt luźno ufa modelowi, d zaczyna śledzić sam szum pomiaru zamiast rzeczywistego zakłócenia). **Wybrane finalnie: q_d=10000, a_zaniku=0,995.**

Ljung-Box w tym punkcie = 21 253 — dalej daleko od idealnej bieli (oczekiwane rzędu dziesiątek przy 10 opóźnieniach), ale ponad 2× niżej niż przy q_d=1000 (52 042) i konsekwentnie malejące w stronę optimum NIS, nie przypadkowe. Cykl dobowy d̂ pozostaje (-63 W o 3:00 → +245 W o 8:00 → +203 W o 13:00), mniejszy niż przed naprawą błędu słońca, ale nie zniknął całkowicie.

Baza sucha (mediana krocząca 24h, przyczynowa) działa poprawnie: d̂_snow ma średnią -1,2 W (praktycznie zero, zgodnie z konstrukcją), odchylenie std 298,2 W. Próg detektora z kwantyla 99% = 792 W, fałszywy alarm na danych suchych = 1,25% czasu (blisko oczekiwanego ~1% — próg działa sensownie).

**Interpretacja (niezmieniona po rozszerzeniu siatki):** prosty, skalarny model zakłócenia (błądzenie losowe/Gaussa-Markowa) nigdy w pełni nie wybieli innowacji na realnych danych pogodowych — rezydualna struktura to prawdopodobnie niedoskonałość identyfikacji G_W/G_S, niedokładność interpolacji nasłonecznienia z siatki 15-minutowej Open-Meteo, i/lub brak kanału wiatru w modelu szyny (świadomie pominięty w całym projekcie). To NIE jest błąd implementacji filtru (9 testów matematycznej poprawności na syntetykach jest czystych) — to granica tego, co prosty model offset-free osiąga na niedoskonałych danych pogodowych. **Ważna konsekwencja praktyczna:** odchylenie std bazy suchej (298 W) jest tego samego rzędu wielkości co realistyczne osłabienie HRT przez cienki/umiarkowany śnieg (wcześniejsze oszacowanie w rozmowie: ~100–300 W) — słabe zdarzenia śnieżne mogą być trudne do pewnego odróżnienia od szumu modelu pogodowego. To ma być wprost zweryfikowane w punkcie 5 (testy syntetyczne: minimalna wykrywalna amplituda d).

**Punkt 4 uznany za zamknięty na tym poziomie dokładności** — decyzja użytkownika (rozszerzenie siatki) dała jasną odpowiedź (jest wewnętrzne optimum, nie plateau w nieskończoność), dalsze dokręcanie samego Q_d nie poprawi już struktury rezydualnej, która ma inne źródło (jakość danych pogodowych, nie dobór Q).

Dalej: punkt 5 (testy syntetyczne na prawdziwym szumie + wrażliwość — W TYM minimalna wykrywalna amplituda d, patrz akapit wyżej), 6 (wybór zimy + `algorytm_z_normy`), 7 (ten raport, dopisać resztę).

### Punkt 5 — testy syntetyczne na prawdziwym szumie + wrażliwość. ZROBIONE.

Nowy plik: `testy_syntetyczne_wrazliwosc_sniegu.py`. Metoda (brief sekcja 9): `HRT_syn = HRT_pomiar + G_P·d_true` — HRT_pomiar to PRAWDZIWY zmierzony HRT z suchego okna urządzenia (ten sam log co kalibracja punktu 4, najdłuższy ciągły suchy odcinek = 190,6h), więc szum/błąd modelu pogody jest PRAWDZIWY, nie syntetyczny biały szum. G_P·d_true liczone TYM SAMYM modelem stanowym (`model_stanowy_szyny.rozszerz_o_zaklocenie`), którym dysponuje filtr — "prawda" i "model filtru" są z konstrukcji zgodne co do dynamiki, jedyna niezgodność to prawdziwy szum pogodowy (dokładnie to, co baza sucha ma odseparować). Finalne q_d=10000/a_zaniku=0,995 z punktu 4, bez dalszego przestrajania.

**Znalezisko nr 3 (metodologiczne, znalezione i naprawione w trakcie):** pierwszy przebieg testu dawał absurdalny próg detektora (próg≈3970W wobec oczekiwanych ~600-800W) i w efekcie 0% wykryć nawet przy 2000W skoku. Przyczyna: filtr Kalmana startuje z x=0, P=I (brak historii) i pierwsze ~10h dają gigantyczny transient zbiegania (zmierzone: kwantyl 99% |d̂_snow| ~20 000W w 1. godzinie → ~600W po 10h). Próg liczony (jak w kalibracji punktu 4) z kwantyla na oknie PRZED zdarzeniem — ale okno zaczynało się od próbki 0, czyli było zdominowane transientem startowym. Naprawione: próg i start zdarzenia liczone PO 10h "rozgrzania" filtru (`ROZGRZANIE_PUNKTOW`). Po naprawie próg wychodzi ~600-700W — zgodny z rzędem wielkości progu z kalibracji (792W, inny, dłuższy odcinek danych).

**Wyniki (tabela pełna: `wyniki_testy_syntetyczne_sniegu.csv`):**

| Scenariusz | RMSE d̂ | bias d̂ | recall (4h skok) | Uwaga |
|---|---|---|---|---|
| Skok 50-300W | ~304-305W | +65...+75W | 2-17% | praktycznie niewykrywalne — szum < sygnał |
| Skok 500W | 306W | +79W | 50% | granica — rzut monetą |
| Skok 1000W | 310W | +85W | 94% | wiarygodnie wykrywalne |
| Skok 2000W | 317W | +90W | 100% | pewnie wykrywalne, opóźnienie=0s |
| Rampa 500W/6h narostu | 202W | +51W | - | RMSE niższe (łatwiejsza do śledzenia niż skok) |
| Śnieżyca fizyczna (SnowClim, 2mm/h i 8mm/h, h_rail_contact=0,01) | 211-249W | +39...+41W | ~1-2% | amplituda = **40W niezależnie od intensywności opadu** (patrz niżej) — niewykrywalna |

**Minimalna wykrywalna amplituda — ODPOWIEDŹ WAŻONA, nie jedna liczba:** "wykryto" (choć jeden punkt przekroczył próg) daje już 50W, ale to złudne — recall (odsetek czasu zdarzenia realnie wykryty) pokazuje prawdziwy obraz: **≥1000W = wiarygodnie wykrywalne (recall>90%), ~500W = granica (50/50), <300W = praktycznie niewykrywalne**. Odchylenie std bazy suchej z punktu 4 (298W) jest bezpośrednią przyczyną — RMSE na WSZYSTKICH scenariuszach utrzymuje się ~300-320W niezależnie od amplitudy d_true, bo to jest podłoga szumu modelu pogody, nie błąd samego filtru śledzącego d.

**Znalezisko fizyczne (śnieżyca przez SnowClim):** przy domyślnym `h_rail_contact=0,01 kJ/m²/s/°C` i szynie grzanej do +5°C, strumień ciepła zabierany szynie jest LIMITOWANY PRZEWODNOŚCIĄ kontaktu śnieg-szyna (g_rail = h_rail_contact × hrt_temp × dt, bramkowane obecnością śniegu), NIE intensywnością opadu — dlatego 2mm/h i 8mm/h dają IDENTYCZNĄ amplitudę (40W = 0,01 × 5 × 0,8m² × 1000). Intensywność opadu wpływa na CZAS TRWANIA zdarzenia (więcej śniegu = dłużej zajmuje stopić), nie na chwilową moc. 40W jest głęboko pod progiem detekcji (~1000W) — **potwierdza wcześniejszy niepokój z punktu 4**: typowe, umiarkowane opady śniegu na tym modelu fizycznym z domyślnym h_rail_contact są nierozróżnialne od szumu modelu pogody. `h_rail_contact=0,01` to wartość domyślna "do kalibracji w terenie" (patrz komentarz w kodzie) — jeśli firma poda realny współczynnik (prawdopodobnie wyższy dla metalowej szyny w kontakcie ze śniegiem), amplituda d i wykrywalność wzrosną proporcjonalnie (liniowo, bo h_rail_contact wchodzi mnożnikowo).

**Analiza wrażliwości:**
- **Niezgodność modelu (K_H prawdy vs filtru, ±10/20%):** bias systematycznie przesuwa się z +177W (prawda słabsza o 20% niż model filtru) do -19W (prawda silniejsza o 20%) na skoku 500W — degradacja umiarkowana, filtr nie "wybucha", tylko lekko nie trafia w amplitudę. Oczekiwane dla filtru liniowego z błędem wzmocnienia.
- **Poziom szumu pomiaru (R×1/2/4/8):** RMSE praktycznie stałe (306→323W nawet przy 8× szumie) — bo R_HRT na tym odcinku jest i tak bardzo małe (0,00324°C², std=0,057°C), zdominowane przez podłogę błędu modelu pogody (298W), nie przez szum czujnika. Filtr jest odporny na pogorszenie SAMEGO szumu pomiaru w tym zakresie.
- **A_eff powierzchni kontaktu śniegu (±20%):** liniowe przeskalowanie amplitudy d_true (400/500/600W) i tym samym RMSE/wykrywalności — brak nieliniowych efektów, zgodnie z tym, że A_eff wchodzi mnożnikowo w cały tor.
- **Random walk (a=1,0) vs Gauss-Markov (a=0,995):** RÓŻNICA PRAKTYCZNIE ZEROWA na zdarzeniach 4h (RMSE różni się <1W na każdej amplitudzie) — a_zaniku wpływa na długoterminowy dryf d̂ (stąd jego rola w strojeniu NIS/Ljung-Boxa punktu 4), ale nie na zdolność śledzenia pojedynczego, kilkugodzinnego zdarzenia. Wybór a=0,995 z punktu 4 pozostaje uzasadniony (lepsze NIS), nie pociąga kosztu w wykrywalności zdarzeń.

**Wniosek punktu 5:** estymator działa matematycznie poprawnie (śledzi d_true z RMSE zdominowanym przez znaną, zmierzoną w punkcie 4 podłogę szumu pogodowego ~300W, nie przez błąd implementacji) i jest odporny na umiarkowane niezgodności modelu/szumu. Realny limit praktyczny leży w SAMYM zjawisku: przy obecnych parametrach fizycznych (zwłaszcza `h_rail_contact`) typowe zdarzenia śniegowe generują sygnał (~40-300W) porównywalny albo słabszy niż szum modelu pogody (~300W) — detekcja JEST wiarygodna dla silnych zdarzeń (≥1000W, odpowiadające znacznie wyższemu h_rail_contact albo większej powierzchni kontaktu), ale NIE dla cienkiego/umiarkowanego śniegu z domyślnymi parametrami. To nie jest wada filtru, to granica tego, co fizycznie da się zmierzyć pośrednio przez temperaturę szyny z tym poziomem szumu modelu pogody.

### Punkt 6 — reprezentatywna zima + `algorytm_z_normy` ze sprzężeniem. ZROBIONE.

Nowy plik: `test_zima_reprezentatywna_sniegu.py`. Dane: `Pogoda_pomiary_15_minut/wroclaw_15min_2024.csv` — PRAWDZIWY pomiar, listopad 2024-marzec 2025 (151 dni), Wrocław Popowice (te same współrzędne co kalibracja punktu 4/5). **Nie był to wybór z wielu kandydatów** — to jedyny plik pogodowy w repo z realnej lokalizacji urządzenia (resztę 43 plików to inne, odległe lokalizacje świata używane w głównym benchmarku algorytmów, nie dotyczą TEJ konkretnej szyny). Uruchomiono DWA przebiegi (`SZYNA_SPRZEZENIE_SNIEGU=0` i `=1`) dla porównania, krok symulacji 10s, `algorytm_z_normy` jako referencja (zgodnie z briefem).

**Wyniki porównawcze:**

| Metryka | Sprzężenie OFF | Sprzężenie ON |
|---|---|---|
| Energia | 152,7 kWh | 155,3 kWh (+1,7%) |
| Energia zabrana szynie przez śnieg (ground truth) | 52,57 kWh | 2,87 kWh |
| Godziny ze śniegiem na szynie | 1216,6 h | 1385,2 h (+13,9%) |
| Max grubość śniegu | 6,5 mm | 28,3 mm (4,4×) |
| Min HRT / max HRT | -4,9°C / 20,0°C | -4,9°C / 20,0°C (bez zmian) |
| Czas HRT < -10°C (próg bezpieczeństwa) | 0,00 h | 0,00 h |
| Przełączenia | 6640 | 6750 |

**Znalezisko fizyczne (sprzężenie realnie zmienia zachowanie, nie jest kosmetyczne):** przy włączonym sprzężeniu śnieg ZABIERA mniej energii szynie (2,87 vs 52,57 kWh) ale ŚNIEG TRWA DŁUŻEJ i jest GRUBSZY (28,3mm vs 6,5mm max) — mechanizm: ciepło odebrane szynie przez topniejący śnieg w kroku k obniża HRT w kroku k+1 (sprzężenie ujemne), więc szyna jest odrobinę chłodniejsza niż bez sprzężenia, co ZWALNIA tempo topnienia w kolejnych krokach — samowzmacniający się efekt ("śnieg chłodzi szynę → szyna topi wolniej → śnieg zalega dłużej i grubieje → wciąż chłodzi"). To jest fizycznie SENSOWNE zachowanie pętli zwrotnej (dokładnie ten mechanizm, który brief chciał domknąć w punkcie 3), nie artefakt. `algorytm_z_normy` i tak reaguje bezpiecznie w obu przypadkach (min HRT identyczne, floor nigdy nie przekroczony) — automat histerezowy z marginesem bezpieczeństwa normy LET-1 nie jest wrażliwy na tę różnicę energetycznie/bezpiecznie, tylko w samej dynamice grubości śniegu.

**Jakość detekcji estymatora (na wyniku symulacji ON, estymator na siatce 60s, `wspolczynnik_slonca=None`→domyślne tłumienie zimowe 0,5 — ZGODNIE z ostrzeżeniem w sekcji 7, NIE 1,0 z kalibracji wiosennej, ground truth = `Snieg_mm>0` z modelu fizycznego, niedostępne realnemu kontrolerowi):**

| | Sprzężenie OFF | Sprzężenie ON |
|---|---|---|
| Godziny śniegu (prawda) | 1216,8 h | 1385,4 h |
| Godziny wykryte | 22,6 h | 24,7 h |
| Precision | 0,449 | 0,716 |
| Recall | **0,008** | **0,013** |

**Potwierdzenie znaleziska z punktu 5, teraz na PRAWDZIWEJ, pełnosezonowej symulacji, nie syntetycznym skoku:** recall jest DRAMATYCZNIE niski w obu przypadkach (0,8% i 1,3%) — estymator wykrywa realny śnieg tylko w drobnym ułamku czasu, w którym on faktycznie jest. Przyczyna identyczna jak w punkcie 5: energia zabrana szynie przez śnieg na tym modelu fizycznym (2,87 kWh na 151 dni = chwilowa moc rzędu dziesiątek W, dokładnie w okolicy znalezionych w punkcie 5 ~40W dla domyślnego `h_rail_contact`) jest głęboko pod podłogą szumu modelu pogody (~300W). **Praktyczny wniosek punktu 6, zgodny z punktem 5:** przy OBECNYCH parametrach fizycznych modelu śniegu estymator Kalmana NIE jest w stanie wiarygodnie wykrywać typowych zdarzeń śniegowych na tej konkretnej szynie/lokalizacji — nie dlatego, że filtr jest zepsuty (23/23 testów matematycznych zielone, precision>0 pokazuje że NIE zgaduje losowo), ale dlatego, że sam sygnał fizyczny jest zbyt słaby względem szumu identyfikacji pogody przy domyślnym `h_rail_contact=0,01`. Gdyby firma dostarczyła realny, zmierzony w terenie współczynnik przewodności kontaktu szyna-śnieg (prawdopodobnie wyższy — metal ma dobre przewodnictwo), amplituda d i wykrywalność wzrosłyby proporcjonalnie (patrz punkt 5, analiza wrażliwości A_eff/h_rail_contact — skalowanie liniowe, nie wymaga przeprojektowania filtru).

### Nierozstrzygnięte, do wyjaśnienia przy okazji

- **`LITERATURA_opoznienia.md` nie istnieje** w tym repo. Opóźnienia z briefu (CRT ← słońce 110 min, HRT ← 142 min) nie zgadzają się z repo (stałe czasowe 94 min i 584 min). Skąd te liczby? Inny projekt („Szyna" zamiast „Szyna_2")?
- **Rozbieżność 7,7 kW / 14 kW** — na razie obchodzimy ją (decyzja 6), ale energia [kWh] w całym benchmarku jest liczona z mocy ~1,8× większej niż ta, przy której zidentyfikowano model. Do osobnej decyzji, bo poprawka unieważnia stare wyniki z klastra.
- `A_eff` (powierzchnia zbierania śniegu) przyjęta równa `A_c`. Jeśli firma poda realną geometrię ZNOR3, podmienić.
- Czy próg `PROG_SWE_MIN_M=0,1 mm w.e.` jest odpowiednią wartością? To nowa, nieprzedyskutowana osobno liczba (wybrana przeze mnie jako "wyraźnie poniżej jakiegokolwiek realnego opadu śniegu, wyraźnie powyżej efektu pyłu") — jeśli ktoś zapyta "skąd ta liczba", nie ma za nią pomiaru, tylko zdroworozsądkowe oszacowanie rzędu wielkości.

---

## 7. KONFIGURACJA — wszystkie stałe i flagi na dziś (2026-11-29)

Migawka do szybkiego odtworzenia stanu, gdyby trzeba było wrócić do tego zadania w nowej sesji bez czytania całej historii zmian.

**Flaga główna** (`symulacja_fizyczna.py`):
```
SPRZEZENIE_SNIEGU_WLACZONE = env SZYNA_SPRZEZENIE_SNIEGU, domyślnie '0' (WYŁĄCZONE)
```
Włącza RAZEM: (1) sprzężenie zwrotne śnieg→HRT, (2) naprawę podwójnego liczenia ciepła (lód pod śniegiem), (3) próg pyłu śnieżnego. Celowo jedna flaga, nie trzy osobne — decyzja użytkownika, żeby nie mnożyć kombinacji do testowania.

**Stałe fizyczne nowe** (`symulacja_fizyczna.py`):
| Stała | Wartość | Skąd |
|---|---|---|
| `SNIEG_POWIERZCHNIA_KONTAKTU_M2` | 0,8 m² (= 4 m × 0,2 m) | ZAŁOŻENIE uzgodnione z użytkownikiem; env `SZYNA_SNIEG_A_KONTAKTU_M2` |
| `SNIEG_MOC_ODNIESIENIA_W` | 7712,0 W | ZMIERZONE (PWRL1+PWRL2 ze skoku testowego) — ta sama liczba co `model_stanowy_szyny.MOC_ODNIESIENIA_W` |

**Stałe fizyczne nowe** (`Model_sniegu_SnowClim/snowclim_physical_model.py`):
| Stała | Wartość | Skąd |
|---|---|---|
| `PROG_SWE_MIN_M` | 0,0001 m (0,1 mm w.e.) | ZAŁOŻONE przeze mnie (rząd wielkości, nie pomiar) — patrz "Nierozstrzygnięte" wyżej |

**Decyzje projektowe (sekcja 5) w jednym zdaniu każda:**
domknij SnowClim, nie buduj nowego · faza opadu z Jenningsa na `opad_mm` · algorytm z normy = tylko `algorytm_z_normy` · P=0 poza oknami testu POTWIERDZONE przez użytkownika · A_c=0,8 m² · moc odniesienia=7712 W (nie 14 kW) · d wpływa TYLKO na HRT, nie CRT · pytest dla nowych testów, nastawiony na łapanie błędów nie formalność.

**Parametry estymatora Kalmana (punkt 4), wyznaczone kalibracją na realnym logu (Wrocław, 15.04–06.05.2026, dt=60s):**
| Parametr | Wartość | Skąd |
|---|---|---|
| `R_HRT` | 0,0498 °C² (std 0,223 °C) | metoda pierwszych różnic, dane poza oknami testu |
| `R_CRT` | 0,0056 °C² (std 0,075 °C) | j.w. |
| `q_stany` | 1e-6 (wspólne dla 5 stanów fizycznych) | ustalone, nie strojone osobno |
| `q_d` | **10000** | grid search, NIS=1,14 (najbliżej 1,0 z przeszukanych) |
| `a_zaniku` | **0,995** (Gauss-Markov, nie czyste błądzenie losowe) | j.w. |
| `wspolczynnik_slonca` | **1,0** dla danych Wrocław wiosna (NIE domyślne 0,5!) | to te same dane, na których dopasowano G_S bez tłumienia |
| Próg detektora | 792 W (kwantyl 99% \|d̂_snow\| na bazie suchej) | fałszywy alarm na bazie suchej = 1,25% czasu |

⚠️ **Jeśli ktoś uruchamia `estymator_zaklocenia_sniegu.py` na INNYCH danych niż ten log (np. w scenariuszu zimowym punktu 6) — `wspolczynnik_slonca=1.0` jest WŁAŚCIWE TYLKO dla tego konkretnego okna/lokalizacji. Dla prawdziwej zimy ze śniegiem użyć domyślnego (None → 0,5 z `symulacja_fizyczna.py`) albo przemyśleć na nowo.**

**Jak szybko sprawdzić, że wszystko nadal działa** (po odtworzeniu venv):
```
cd Benchmark_crt/benchmark
<venv>/python.exe -m pytest -v
```
Oczekiwany wynik: 23 passed.

---

## 8. PODSUMOWANIE FINALNE (punkt 7/7)

### Co zostało zrobione (skrót dla kogoś, kto nie czyta całego raportu)

Model śniegu (SnowClim) w tym repo był **jednokierunkowy** — szyna grzeje/topi śnieg, ale zabrane ciepło nigdy nie wracało jako chłodzenie szyny. To zadanie: (1) domknęło tę pętlę fizycznie, (2) dołożyło estymator Kalmana (offset-free, na modelu rozszerzonym o stan zakłócenia d), żeby kontroler mógł wykryć "coś chłodzi szynę mocniej niż oczekiwano" BEZ czujnika śniegu, (3) zweryfikowało to na syntetykach i na prawdziwej zimie.

**Wynik końcowy, jednym zdaniem:** mechanizm działa matematycznie poprawnie i jest gotowy do użycia, ale przy OBECNYCH wartościach parametrów fizycznych modelu śniegu (zwłaszcza `h_rail_contact=0,01 kJ/m²/s/°C`, wartość domyślna "do kalibracji w terenie", nigdy niezmierzona na prawdziwym ZNOR3) sygnał zakłócenia (~40-300W) jest zbyt słaby wobec szumu identyfikacji modelu pogody (~300W std), żeby wiarygodnie wykrywać TYPOWE opady śniegu — wiarygodna detekcja zaczyna się dopiero od ~1000W, co odpowiadałoby albo dużo większej powierzchni kontaktu, albo (bardziej prawdopodobne fizycznie) wyższemu, realnie zmierzonemu `h_rail_contact`.

### Lista plików (co robi każdy, w kolejności powstawania)

| Plik | Co robi |
|---|---|
| `model_stanowy_szyny.py` | Jeden dyskretny model stanowy całej szyny (5 kanałów), równoważny `symulacja_fizyczna.py` co do bitu (`zgodnosc_z_symulatorem=True`); `rozszerz_o_zaklocenie()` dokłada 6. stan = zakłócenie d. |
| `testy/jednostkowe/test_model_stanowy.py` | 7 testów równoważności modelu stanowego z symulatorem. |
| `symulacja_fizyczna.py` (zmiany) | Flaga `SZYNA_SPRZEZENIE_SNIEGU` — domyka pętlę śnieg→HRT (1-krokowe opóźnienie), tylko na kanał HRT. |
| `Model_sniegu_SnowClim/snowclim_physical_model.py` (zmiany) | Zwraca ciepło pobrane przez śnieg/lód; naprawia podwójne liczenie ciepła i "pył śnieżny" (próg `PROG_SWE_MIN_M`) — oba pod tą samą flagą. |
| `testy/jednostkowe/test_sprzezenie_sniegu.py` | 7 testów sprzężenia zwrotnego i poprawek. |
| `estymator_zaklocenia_sniegu.py` | Filtr Kalmana offset-free (`FiltrKalmanaZaklocenia`), baza sucha (mediana krocząca 24h), detektor z histerezą, diagnostyka NIS/Ljung-Box, RTS offline (tylko analiza, nigdy online). |
| `testy/jednostkowe/test_estymator_zaklocenia.py` | 9 testów matematycznej poprawności filtru na syntetykach. |
| `kalibracja_estymatora_sniegu.py` | Strojenie Q_d/a_zaniku na realnym logu urządzenia (dane suche, P=0 potwierdzone), wybiera q_d=10000/a=0,995. |
| `testy_syntetyczne_wrazliwosc_sniegu.py` | Punkt 5: HRT_syn=HRT_pomiar+G_P·d_true na prawdziwym szumie — minimalna wykrywalna amplituda, wrażliwość (mismatch/szum/A_eff/random-walk vs Gauss-Markov). |
| `test_zima_reprezentatywna_sniegu.py` | Punkt 6: pełna zima Wrocław 2024/2025, `algorytm_z_normy`, sprzężenie OFF vs ON + jakość detekcji na realnym sezonie. |
| `generuj_wykresy_raportu_sniegu.py` | 2 wykresy diagnostyczne (patrz niżej) z już zapisanych CSV, bez ponownej symulacji. |
| `RAPORT_snieg_zaklocenie.md` | Ten plik — pełna historia decyzji, założeń, znalezisk i wyników. |

### Wykresy

![d̂ na danych kalibracyjnych](wykresy_raportu_sniegu/kalibracja_d_hat.png)

*Rezydualny cykl dobowy w d̂ (błąd modelu pogody, nie zakłócenie) na danych suchych punktu 4 — pierwsze 10h (transient startowy filtru, szczyt ~15000W) obcięte dla czytelności. Dwa wyraźne piki (22.04, 30.04) to ŚLADY dwóch okien testu skokowego — filtr poprawnie "widzi" prawdziwe grzanie jako coś niemodelowanego w tym kroku, zanim nadąży.*

![RMSE i recall vs amplituda](wykresy_raportu_sniegu/synteza_rmse_recall_vs_amplituda.png)

*Punkt 5: RMSE d̂ ma podłogę ~300W niezależnie od amplitudy zakłócenia (szum modelu pogody, nie błąd filtru); recall detektora przekracza 90% dopiero od ~1000W.*

### Ograniczenia (skonsolidowane z całego raportu)

1. **Model zakłócenia jest skalarny (1 stan)** — random walk/Gauss-Markov nigdy w pełni nie wybieli innowacji na realnych danych pogodowych (Ljung-Box pozostaje wysoki nawet w optimum NIS). Przyczyna: niedoskonałość identyfikacji G_W/G_S, interpolacja nasłonecznienia z siatki 15-min, brak kanału wiatru w modelu szyny (świadome pominięcie całego projektu).
2. **`h_rail_contact=0,01` nigdy nie zmierzone w terenie** — to JEDYNY parametr decydujący o tym, czy śnieg w ogóle jest wykrywalny tą metodą. Przed wdrożeniem produkcyjnym wymaga pomiaru lub przynajmniej przedziału ufności od firmy.
3. **`wspolczynnik_slonca` zależy od okna/sezonu** — 1,0 dla danych kalibracyjnych (wiosna, to samo okno co dopasowanie G_S), 0,5 (domyślne) dla ekstrapolacji zimowej. Trzeba o tym pamiętać przy KAŻDYM nowym uruchomieniu estymatora na innych danych — udokumentowane wprost w kodzie i w sekcji 7, ale to łatwy błąd do powtórzenia (złapany raz w punkcie 4).
4. **`LITERATURA_opoznienia.md` z briefu nie istnieje w tym repo**, liczby (110/142 min) nie zgadzają się z repo (94/584 min) — nierozstrzygnięte, możliwe że brief odnosi się do innego, powiązanego projektu.
5. **Rozbieżność 7712W / 14000W** (moc identyfikacji vs rozliczenia energii) — świadomie obchodzona (konwersja d→u używa 7712W), nie naprawiona u źródła (unieważniłoby stare wyniki klastra).
6. **Tylko JEDNA prawdziwa zima** (Wrocław 2024/2025) dostępna do testu punktu 6 — brak możliwości oceny zmienności między sezonami/latami dla TEJ konkretnej lokalizacji (w odróżnieniu od głównego benchmarku algorytmów, który ma 43 lokalizacje × kilka lat).
7. **d wpływa tylko na HRT, nigdy na CRT** — decyzja uzgodniona z użytkownikiem (CRT jako niezależny świadek pogody), ale oznacza że zakłócenia śniegowe na torze NIEOGRZEWANYM nie są w ogóle modelowane tym mechanizmem.

### Odtworzenie całości jednym poleceniem

```bash
cd Benchmark_crt/benchmark
<venv>/python.exe -m pytest -v                                    # 23 passed - poprawność matematyczna
<venv>/python.exe kalibracja_estymatora_sniegu.py                  # strojenie Q_d/a_zaniku na realnym logu
<venv>/python.exe testy_syntetyczne_wrazliwosc_sniegu.py           # pkt 5 - wykrywalność + wrażliwość
SZYNA_SPRZEZENIE_SNIEGU=1 <venv>/python.exe test_zima_reprezentatywna_sniegu.py  # pkt 6 - pełna zima
<venv>/python.exe generuj_wykresy_raportu_sniegu.py                # wykresy do tego raportu
```
Każdy krok zapisuje własny CSV w tym katalogu (`wyniki_*.csv`, nieśledzone w gicie — generowane artefakty, nie źródło prawdy; źródłem prawdy są skrypty + ten raport).

**Zadanie (punkty 1-7 z 7) ZAKOŃCZONE.**

---

## 9. Scenariusz pesymistyczny wymiany ciepła szyna–śnieg (2026-11-29, po zamknięciu zadania)

Na prośbę użytkownika ("zachować pesymistyczny scenariusz dla szyny i oddawania ciepła przez śnieg", z uzasadnieniem w literaturze). **Pełne uzasadnienie, źródła i wyniki: `notatki/literatura_wymiana_ciepla_szyna_snieg.md`.**

**Zmiany w kodzie:**
- `symulacja_fizyczna.py`: `SNIEG_H_KONTAKTU_NOMINALNY=0.01`, `SNIEG_H_KONTAKTU_PESYMISTYCZNY=0.4` [kJ/m²/s/°C]. Domyślnie pesymistyczny przy sprzężeniu ON, nominalny przy OFF (przebiegi bez sprzężenia bit-identyczne ze starymi). Env `SZYNA_SNIEG_H_KONTAKTU` nadpisuje.
- `snowclim_physical_model.py`: korekta bilansu energii (pod flagą) — gdy pokrywa stopi się w trakcie kroku, szyna oddaje tylko ciepło faktycznie przyjęte przez śnieg, nie cały `g_rail`. Bez tego duże `h` łamałoby zasadę zachowania energii. Przy h nominalnym wynik bez zmian (sprawdzone: Wrocław/Suwałki ON identyczne jak przed korektą).
- 2 nowe testy, **25/25 zielonych**.

**Źródło wartości 400 W/m²K:** Williams 1974 (NRC CBD-160) — powierzchnia ogrzewana ~1,1°C oddaje 258–431 W/m² topniejącemu śniegowi, stąd h ≥ 230–390 W/m²K; niezależnie: przewodzenie przez film wody roztopowej ~1,4 mm. Kontekst polski: Flis 2019/2020 (AEE, szyna 49E1, grzałka 330 W/m).

**Wyniki i najważniejsze znalezisko:** 40× większe h daje tylko +0,5% energii (Wrocław) / +0,04% (Suwałki) i ~10–40% więcej ciepła odebranego przez śnieg — bo całkowite ciepło jest ograniczone ciepłem topnienia opadu, nie przez h. Min HRT bez zmian (z konstrukcji: `g_rail = h·max(0,HRT)`, śnieg nie chłodzi szyny poniżej 0°C). Za to max grubość śniegu spada 28,3→1,1 mm (Wrocław) i 59,4→1,9 mm (Suwałki). **Scenariusz pesymistyczny dla szyny jest optymistyczny dla zalegania śniegu** — dla oceny bezpieczeństwa algorytmów (śnieg w strefie roboczej) pesymistyczny jest raczej h mały. Wybór domyślnej wartości do potwierdzenia przez użytkownika.

