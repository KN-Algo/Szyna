# Śnieg jako niemierzone zakłócenie — raport

Status: **punkt kontrolny 2 z 7 zrobiony** (przestrzeń stanu + testy równoważności). Gałąź `snieg-zaklocenie`.

> **GDZIE SKOŃCZYŁEM — czytaj sekcję 6 na końcu pliku.**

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

**Punkt 2 — przestrzeń stanu + testy równoważności. ZAKOŃCZONE, 7/7 testów zielonych.**

Nowe pliki:

| Plik | Co robi |
|---|---|
| `model_stanowy_szyny.py` | jeden dyskretny model stanowy całej szyny (5 stanów: pogoda, słońce×2, grzanie×2), wejścia `[AT, słońce, moc_u]`, wyjścia `[HRT, CRT]`. Plus `rozszerz_o_zaklocenie()` (6. stan = d) i `rzad_obserwowalnosci()` |
| `testy/jednostkowe/test_model_stanowy.py` | 7 testów |
| `testy/jednostkowe/conftest.py` | ścieżki importu |
| `pytest.ini` | `testpaths = testy/jednostkowe` — **celowo** zawęża pytest, żeby nie zbierał skryptów `testy/test_*.py` (to wielogodzinne przebiegi, nie testy) |

**Najważniejsze znalezisko techniczne punktu 2:** symulator liczy kanały grzania w niestandardowej konwencji — `y_k = C·x_{k+1} + D·u_k`, czyli z JUŻ zaktualizowanego stanu, podczas gdy kanały pogodowy i słoneczne idą przez `dlsim`, czyli standardowo `y_k = C·x_k + D·u_k`. Te dwie konwencje różnią się o krok. Model stanowy odtwarza to **dokładnie** przez podstawienie `C' = C·A`, `D' = C·B + D` (przekształcenie algebraiczne, nie przybliżenie). Bez tego estymator widziałby stałą rozbieżność i brał ją za śnieg.

Zweryfikowane testami: równoważność z symulatorem dla dt = 1 s i dt = 10 s (atol 1e-9), wzmocnienia statyczne zgodne z K_W/K_H/K_HC/K_S, model rozszerzony z d = 0 ≡ model bazowy, d = −400 W daje ten sam skutek na HRT co zmniejszenie mocy o 400 W i nie rusza CRT, model rozszerzony obserwowalny przy pomiarze HRT+CRT.

### Środowisko

Lokalnie **nie ma** Pythona ze scipy/numba (systemowy `D:\python.exe` jest zepsuty, `Identyfikacja/termowizja/.venv` nie ma scipy). Postawiony venv roboczy:

```
C:/Users/ostro/AppData/Local/Temp/claude/ed84a82d2187d8e4/2f387498-84d2-4837-b5fd-7d003f6a40e9/scratchpad/venv_bench/Scripts/python.exe
```

numpy 2.5.5, scipy 1.18.1, numba 0.68.1, pandas, pytest. **To katalog tymczasowy — może zniknąć.** Odtworzenie: `py -m venv <ścieżka> && pip install numpy pandas scipy numba pytest`. Docelowo warto postawić venv w repo i dopisać go do `.gitignore` (dziś `.gitignore` nie ma wpisu na venv).

Uruchomienie testów: `cd Benchmark_crt/benchmark && <venv>/python.exe -m pytest`

### Następny krok: punkt 3 — domknięcie pętli śnieg → szyna

Konkretnie do zrobienia:

1. W `Model_sniegu_SnowClim/snowclim_physical_model.py` — `_snowclim_update_core` ma **zwracać pobrane ciepło** (dziś `g_rail` jest liczone lokalnie i przepada). Uwaga na drugi upust: kanał gołoledzi w linii ~390 też bierze ciepło z szyny tym samym `h_rail_contact`, i dziś robi to **niezależnie od `g_rail`** — przy współistnieniu lodu i śniegu to samo ciepło jest liczone dwa razy. Do naprawienia przy okazji.
2. W `symulacja_fizyczna.uruchom_kontroler` — podać `d_true` z **poprzedniego** kroku na tor mocy: `u_eff = u_delayed + d_prev/7712` (bez tego powstaje pętla algebraiczna: HRT zależy od śniegu, śnieg od HRT w tym samym kroku).
3. Flaga wstecznej zgodności: **domyślnie wyłączona**, włączana np. `SZYNA_SPRZEZENIE_SNIEGU=1`. Flaga dotyczy **nowego sprzężenia**, nie samego modelu śniegu (SnowClim jedzie zawsze) — patrz rozbieżność 5 w sekcji 2.
4. Test regresyjny: z wyłączoną flagą energia i metryki identyczne co do bitu.
5. Test bilansu energii: ciepło zabrane szynie = ogrzanie śniegu do 0 °C + ciepło topnienia (z tolerancją), M ≥ 0 zawsze.
6. Decyzja do opisania: plateau 0 °C z briefu **nie jest nakładane na HRT**, bo HRT to temperatura masy szyny/czujnika, a nie powierzchni styku ze śniegiem. Skończone h·A_c = 8 W/K samo ogranicza strumień. Uzasadnić w sekcji 2 raportu.

Dalej: punkt 4 (estymator + kalibracja na danych suchych), 5 (testy syntetyczne i wrażliwość), 6 (zima + `algorytm_z_normy`), 7 (raport).

### Nierozstrzygnięte, do wyjaśnienia przy okazji

- **`LITERATURA_opoznienia.md` nie istnieje** w tym repo. Opóźnienia z briefu (CRT ← słońce 110 min, HRT ← 142 min) nie zgadzają się z repo (stałe czasowe 94 min i 584 min). Skąd te liczby? Inny projekt („Szyna" zamiast „Szyna_2")?
- **Rozbieżność 7,7 kW / 14 kW** — na razie obchodzimy ją (decyzja 6), ale energia [kWh] w całym benchmarku jest liczona z mocy ~1,8× większej niż ta, przy której zidentyfikowano model. Do osobnej decyzji, bo poprawka unieważnia stare wyniki z klastra.
- `A_eff` (powierzchnia zbierania śniegu) przyjęta równa `A_c`. Jeśli firma poda realną geometrię ZNOR3, podmienić.

