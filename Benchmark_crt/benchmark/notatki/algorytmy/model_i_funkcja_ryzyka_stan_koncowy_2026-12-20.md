# Model szyny i funkcja ryzyka: stan końcowy po wszystkich zmianach (2026-12-20)

Jeden dokument ze wszystkimi wzorami, stałymi i kolejnością obliczeń wariantu
`fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model_crt_zjawiska`. Każda wartość została sprawdzona
w kodzie. Na końcu (§11) jest lista do odhaczenia: co jest zgodne z koncepcją, a gdzie są odstępstwa.

Pliki (ścieżki względem `Benchmark_crt/benchmark/Algorytmy/`):

| Co | Plik |
|---|---|
| algorytm (kontroler) | `funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model_crt_zjawiska.py` |
| model HRT (model E) | `model_obiektu_rls_e.py` |
| człony zjawisk | `model_obiektu_rls_e_zjawiska.py` |
| bliźniak CRT | `model_obiektu_crt_e.py` (+ `funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model_crt.py`) |
| funkcja ryzyka | `funkcja_ryzyka_wspolne.py` → `_evaluate_risk_setpoint`, `_poziom_ryzyka_funkcji` |
| przeszukiwanie startu/stopu | `przeszukiwanie_momentu_zalaczenia.py` → `wybierz_okno_grzania_z_modelu` |
| mnożnik energia/ryzyko | `energia_ryzyko_wspolna.py` (wariant MOCNY_PLUS) |
| regulator rozmyty | `silniki_fuzzy.py` (progi „najbardziej agresywny”) |
| estymata śniegu, stałe ogólne | `rdzen_kontrolera.py` |

Oznaczenia: AT – temperatura powietrza, CRT – szyna nieogrzewana, HRT – szyna ogrzewana, P – moc grzałki [kW],
P_nom = 7,712 kW, u = P/P_nom ∈ [0, 1], GHI – promieniowanie [W/m²], „blok” = uśrednienie 5 min (model HRT)
albo 15 min (CRT, prognozy, przeszukiwanie). Krok sterowania 10 s. Horyzont 8 × 15 min = 2 h.

---

## 1. Kolejność obliczeń w jednym kroku sterowania

```
czujniki (AT, CRT, HRT, opad, śnieg, RH) + usłonecznienie + wysokość słońca
  │
  ├─A1  wykrycie zjawiska z bieżącego odczytu  → 'lod' / 'snieg' / 'deszcz' / brak        (§4.1)
  ├─A2  model HRT: filtry; co 5 min uczenie (baza ALBO człon zjawiska)                      (§3, §4.3)
  ├─A3  bliźniak CRT: co 15 min uczenie RLS (a, b)                                          (§5)
  ├─A4  korekta uchybu κ = clip(K0 / K, 1, 2)                                               (§3.4)
  │
  ├─B   FUNKCJA RYZYKA (bez zmian):
  │       estymata pokrywy śniegu D                                                         (§6)
  │       prognoza AT (Kalman) → prognoza CRT (bliźniak CRT + ślad grzania)                 (§5)
  │       kaskada priorytetów → need_heat, cel T*, poziom ryzyka 0–4, deficyt               (§7)
  │
  ├─C1  co 15 min, gdy need_heat: przeszukiwanie (start, stop) predyktorem HRT z członami  (§8)
  │       → czy grzać w tym bloku
  └─C2  moc = klamra( fuzzy((T* − HRT)·κ) × mnożnik energia/ryzyko )                         (§9)
```

---

## 2. Wejścia sterownika

| Wejście | Skąd | Użycie |
|---|---|---|
| AT, CRT, HRT | czujniki | wszystko |
| opad [mm/s], śnieg [mm/s] | czujnik opadu (śnieg = opad przy AT ≤ 0 w danych symulacji) | wykrycie zjawiska, funkcja ryzyka |
| RH, punkt rosy | czujnik | prognoza rodzaju opadu (priorytet 2b) |
| GHI | przybliżone z usłonecznienia: GHI = (490·f + 363)·sin h | model HRT, bliźniak CRT |
| sin h w przyszłości | astronomia (znana) | prognoza CRT |

Sterownik **nie** zna prawdziwej grubości śniegu z symulatora, tylko liczy własną estymatę (§6).

---

## 3. Model szyny ogrzewanej (HRT) – model E

### 3.1 Wzór

$$
\mathrm{HRT}(t) = AT_f(t) + a + b\,\frac{GHI_f(t)}{100} \;+\; \mathbb{1}_{\text{okno}}(t)\,\big[c_0 + K\,P_f(t)\big]
$$

| Filtr I rzędu | τ |
|---|---|
| AT_f | 130 min |
| GHI_f | 10 min |
| P_f (moc w kW) | 40 min, liczony na kroku sterowania |

**Okno grzania** = moc > 0 teraz albo w ciągu ostatnich 4 h.

### 3.2 Uczenie (co blok 5 min, średnie bloku)

| | RLS pogody (a, b) | RLS grzania (c0, K) |
|---|---|---|
| kiedy | blok **poza** oknem grzania | blok **w** oknie grzania, P_f ≥ 0,3 kW, po rozbiegu 1 doby |
| regresory | [1, GHI_f/100], cel y = HRT − AT_f | [1, P_f], cel y = HRT − AT_f − (a + b·GHI_f/100) |
| λ | 0,999 | 1 |
| start | a = b = 0, P0 = 100 | c0 = 0, K = K0 = 51,12 / 7,712 = 6,63 °C/kW, P0 = 100 |

**Projekcja K** po każdej aktualizacji: K ∈ [0,5; 2]·K0. Różnica (K_stare − K_nowe)·P_f jest przenoszona do c0,
więc predykcja przy bieżącej mocy się nie zmienia.

**Rozbieg:** grzanie zaczyna się uczyć po 1 dobie uczenia pogody albo po 1 dobie od startu (furtka na klimat, w którym
grzeje się cały czas).

### 3.3 Predyktor HRT (do przeszukiwania)

- Parametry są zamrożone w chwili startu, filtry są kopiowane.
- Krok 15 min jest rozbity na 3 pod-kroki 5 min.
- Wejścia przyszłe: AT z prognozy Kalmana, GHI stałe (bieżące), moc z ocenianego planu.
- **Korekta pomiarem:** bias = HRT_zmierzone − HRT_modelu(teraz), stały na całym horyzoncie.

### 3.4 Wielkości dla regulatora

- K użyte w sterowaniu: K obcięte do [0,5; 30] °C/kW.
- κ = clip(K0 / K, 1, 2).

---

## 4. Człony zjawisk (nowe)

### 4.1 Wykrycie (z bieżącego odczytu, kolejność jak w kaskadzie funkcji ryzyka)

| Zjawisko | Warunek |
|---|---|
| `lod` | opad > 0,0001 mm/s **i** (CRT ≤ 1 °C **lub** AT ≤ 1 °C) |
| `snieg` | śnieg > 0,0001 mm/s (**padający**) |
| `deszcz` | opad > 0,0001 mm/s |
| brak | wszystko inne |

Próg 0,0001 mm/s (0,36 mm/h) jest ten sam co `is_raining` / `is_snowing` w funkcji ryzyka.

### 4.2 Wzór (gdy zjawisko z trwa)

$$
\mathrm{HRT}(t) = AT_f + a + b\,\frac{GHI_f}{100} \;+\; \mathbb{1}_{\text{okno}}\big[c_0 + (K + \Delta K_z)\,P_f(t - d_z)\big] \;+\; o_z
$$

| Człon | Znaczenie | Zakres (projekcja) |
|---|---|---|
| d_z – opóźnienie grzania | moc działa później (najpierw trzeba nagrzać / stopić warstwę) | bank {0, 15, 30, 45, 60} min |
| ΔK_z – zmiana wzmocnienia | część mocy idzie na topnienie / odparowanie | [−0,8; +0,3]·K |
| o_z – przesunięcie | dodatkowe chłodzenie przez opad, niezależne od grzania | [−10; +2] °C |

Osobny zestaw (d, ΔK, o) jest dla każdego z 3 zjawisk. Bez zjawiska obowiązuje wzór z §3.1 bez zmian.

**Opóźnienie w filtrze:** P_f(t − d) to filtr τ = 40 min liczony na kroku sterowania. Wejście to moc bieżąca
(d = 0) albo średnia moc bloku 5 min sprzed d/5 bloków.

### 4.3 Uczenie (co blok 5 min)

- **Blok zjawiska z** = co najmniej 50% kroków bloku ma flagę z.
- **W bloku zjawiska model bazowy (a, b, c0, K) się nie uczy**, uczy się tylko człon z. Cel:
  r = HRT − AT_f − (a + b·GHI_f/100) − 𝟙_okno·(c0 + K·u_d), gdzie u_d = P_f(t − d).
- Dla każdego kandydata d osobny RLS na [o, ΔK], regresory [1, 𝟙_okno·u_d].
- **Wybór d:** każdy kandydat ma wykładniczo ważony błąd a priori
  W_d ← λ_w·W_d + e_d² (λ_w = 0,98).
  - Wybór dopiero po `MIN_BLOKOW` blokach zjawiska.
  - Zmiana tylko, gdy W_nowy < histereza · W_obecny.
- **Pamięć:** po końcu zjawiska wartości zostają i są startem przy kolejnym zdarzeniu. Zapominanie (λ_z) działa tylko
  w blokach zjawiska.
- **Anti-windup:** diagonala kowariancji jest przycinana do P0.
- Człony uczą się dopiero po rozbiegu modelu bazowego (1 doba).

### 4.4 Zabezpieczenia (po teście ciężkich warunków)

1. **Udział zjawisk:** jeśli zjawiska zajmują > 90% ostatnich 48 h, uznaje się je za „nowy stan normalny”. Wtedy model
   bazowy uczy się zwyczajnie, a człony nie są ani uczone, ani używane. Wcześniej próg wynosił 50% i wyłączał poprawnie
   nauczone człony przy częstych opadach.
2. **Test przydatności:** człon z jest używany w predykcji tylko wtedy, gdy W_d(wybrany) ≤ 0,8 · W_bez, gdzie W_bez to
   ten sam ważony błąd modelu bez członów. Bez tego człon „dryfujący” mógłby psuć prognozę.

### 4.5 Nastawy uczenia (env `SZYNA_ZJ_NASTAWY`, domyślnie `domyslne`)

| Nastawa | λ_z (zapominanie) | P0 (o, ΔK) | λ_w | MIN_BLOKOW | histereza | start (o, ΔK/K0) |
|---|---|---|---|---|---|---|
| wolne | 0,999 | (4; 0,05) | 0,99 | 48 (4 h) | 0,80 | 0 |
| **domyslne** | **0,995** | **(25; 0,25)** | **0,98** | **24 (2 h)** | **0,85** | **0** |
| szybkie | 0,98 | (100; 1) | 0,95 | 12 | 0,90 | 0 |
| bardzo_szybkie | 0,95 | (400; 4) | 0,90 | 6 | 0,95 | 0 |
| pesymistyczny_start | jak domyślne | | | | | śnieg (−1,5; −0,3), lód (−1,0; −0,3), deszcz (−0,5; −0,1) |

### 4.6 Predyktor z członami

- **Blok 0 horyzontu:** zjawisko z bieżącej flagi (do niej liczony jest bias).
- **Bloki 1…8:** plan zjawiska.
  - Blok jest „ze zjawiskiem”, gdy prognoza intensywności opadu > 0; dla śniegu także wtedy, gdy rzutowana pokrywa
    > 5 mm.
  - Typ zjawiska: bieżący, a gdy go nie ma, to z AT (≤ 0 → śnieg, ≤ 1 → lód, inaczej deszcz).
- W blokach ze zjawiskiem predyktor liczy wzór z §4.2 (o ile człon przeszedł test przydatności).

---

## 5. Bliźniak szyny nieogrzewanej (CRT) i prognoza CRT

### 5.1 Model (co blok 15 min)

$$
CRT_{\text{pogoda}} = AT_f + a + b\,\frac{GHI_f}{100}, \qquad AT_f:\ \tau = 100\ \text{min},\quad GHI_f:\ \tau = 20\ \text{min}
$$

- **RLS (a, b):** λ = 0,999³ na blok 15 min, start a = b = 0, P0 = 100. Gotowy po 4 blokach.
- **Cel:** CRT_pogoda = CRT_zmierzone − ślad grzania w CRT. Dzięki temu model uczy się także przy ciągłym grzaniu.
- **Ślad grzania w CRT:** bliźniak grzanie → CRT, K = 4,717 °C przy pełnej mocy (= 0,10·K_H), T = 4 h. To założenie,
  nie pomiar.

### 5.2 Prognoza (8 × 15 min)

- **AT:** z prognozy Kalmana (poziom + trend, na buforze 9 h z bloków 15 min, odświeżana co 5 min).
- **GHI z geometrii słońca:** GHI_k = (490·f + 363)·max(sin h_k, 0), gdzie f to ułamek usłonecznienia z ostatniego
  bloku dziennego, trzymany stały.
- **Bias:** bias = CRT_pogoda(ostatni blok) − model(ostatni blok).
- **Prognoza CRT dla funkcji ryzyka** = prognoza pogodowa + zanikający ślad już wydanej mocy.

---

## 6. Estymata pokrywy śniegu D (sterownik, nie prawda symulatora)

$$
D \leftarrow \max\!\big(0,\; D + \text{śnieg}\cdot\Delta t \;-\; 0{,}001\cdot\max(CRT, 0)\cdot\Delta t\big)\quad [\text{mm}]
$$

Topnienie jest liczone od CRT (domyślne `SZYNA_SNIEG_TOPNIENIE_SYGNAL=CRT`). Pokrywa topnieje więc dopiero, gdy szyna
zimna ma powyżej 0 °C. Z tego powodu D nie jest używane do flagi zjawiska (§11, odstępstwo 1).

---

## 7. Funkcja ryzyka (bez zmian)

Wyjście: need_heat, cel T* (dla CRT według normy, uchyb liczony względem HRT), poziom ryzyka 0–4,
deficyt = max(0, T* − min(prognoza CRT)).

Pomocnicze: `warmup_soon` = któraś z 2 pierwszych wartości prognozy CRT (30 min) > 0 °C;
`forecast_min` = minimum z 8 wartości prognozy CRT.

**Kaskada (pierwszy spełniony warunek wygrywa):**

| # | Warunek | need_heat | Cel T* | Poziom |
|---|---|---|---|---|
| 1 | marznący deszcz: opad > 0,0001 mm/s i (CRT ≤ 1 lub AT ≤ 1) | tak, bezwarunkowo | 3,0 °C | 4 |
| 2 | śnieg > 0,0001 mm/s **lub** D > 5 mm | tak, chyba że wyjątek | 2,0 °C + min(0,0073·D; 0,88) | 3 |
|   | ↳ wyjątek: `warmup_soon` i D ≤ 5 mm | nie | – | – |
| 2b | (AT ≤ 2 lub CRT ≤ 2) **i** prognoza opadu pokazuje opad marznący w ciągu 30 min | tak | 2,0 °C | 3 |
| 3 | CRT ≤ −8 °C **lub** `forecast_min` ≤ −12 °C | tak | −5,0 °C | 2 |
| 4 | AT ≤ −5 °C (suchy mróz) | tak | −5,0 °C | 1 |
| – | inaczej | nie | – | 0 |

Prognoza opadu w 2b działa tylko wtedy, gdy w ostatnich 15 min spadło > 0,02 mm. Dla 8 prognozowanych wartości AT liczy
wilgotność z punktu rosy, temperaturę termometru mokrego i stopień 0–3.

**Rola funkcji ryzyka w koncepcji zjawisk:** mówi tylko, czy i do jakiej temperatury grzać teraz. To, czy można
wyłączyć wcześniej i dokończyć bezwładnością, rozstrzyga przeszukiwanie (§8) modelem z członami zjawisk.

---

## 8. Przeszukiwanie okna grzania (start, stop) – co 15 min, gdy need_heat

**Kandydaci:** wszystkie pary 0 ≤ s < e ≤ 8 („grzej w blokach s … e−1”) plus „nie grzej wcześniej niż za 2 h”,
razem 37 kandydatów.

**Symulacja każdego kandydata** kopią predyktora HRT z członami, blok po bloku k = 0…7:

$$
J(s,e) = 0{,}01\sum_k u_k^2 \;+\; 20\sum_k \max\big(0,\; T^*_k - \widehat{HRT}_k\big)^2
$$

- u_k [%] = klamra(fuzzy((T*_k − HRT̂_k)·κ) × mnożnik), gdy s ≤ k < e; w przeciwnym razie 0.
- **Domyślnie T*_k = T* stałe na całym horyzoncie.** Opcja `cel_blokowy` (obniżanie celu po prognozowanym końcu
  opadu) jest odrzucona: dawała +9% kary.
- **Decyzja:** grzej w tym bloku ⇔ najlepszy kandydat ma s = 0.
- Krótszy kandydat (e < 8) wygrywa, gdy bezwładność według modelu utrzyma HRT ≥ T* do końca horyzontu, bo jest tańszy
  energetycznie. Tak realizowane jest „wyłącz wcześniej, inercja dokończy”.

---

## 9. Moc

$$
u = \mathrm{klamra}\Big(\mathrm{fuzzy}\big((T^* - HRT)\cdot\kappa,\ HRT,\ \text{śnieg}>0,\ \text{opad}>0\big)\cdot m\Big)\in[0, 100]\%
$$

**Regulator rozmyty „najbardziej agresywny”:**
- próg chłodno 0,5 °C, mroźno 1,5 °C;
- lodowato od −6 do −3 °C;
- moc niska 80%, średnia 99%.

**Mnożnik energia/ryzyko m** (wariant MOCNY_PLUS: krok 0,3, waga maks. 6, m ∈ [0,2; 2,5]):

$$
m = 1 + \frac{w_r\cdot\min(1,\ \text{deficyt}/10) \;-\; w_e\cdot u_{\text{fuzzy}}/100}{w_r + w_e},\qquad w_e = 1
$$

- w_r rośnie o 0,3, gdy poziom ryzyka rośnie w epizodzie.
- Maleje, gdy poziom ryzyka spada albo jest 0.
- Stoi, gdy poziom jest płaski.

Wydana moc trafia do modelu HRT (P_f, uczenie w kolejnym kroku) i do śladu grzania w CRT.

---

## 10. Symulator (obiekt) – czego sterownik NIE zna

- Szyna w symulatorze to zidentyfikowane transmitancje G_W, G_S, G_H, G_HC. Sterownik ma inny model (model E +
  człony), więc nie zachodzi *inverse crime*.
- **Śnieg fizyczny** (env `SZYNA_SPRZEZENIE_SNIEGU=1`): padający śnieg odbiera 100 W/m² na każdy mm/h, przez kanał
  grzania HRT, gdy HRT > 0. W symulatorze **nie ma opóźnienia** od śniegu i **deszcz ani lód nie zmieniają szyny**.
  Dlatego w pętli zamkniętej da się sprawdzić tylko o i ΔK śniegu; opóźnienie i pozostałe zjawiska są sprawdzone
  tylko na danych syntetycznych.

---

## 11. Lista kontrolna: czy to jest „po Twojej myśli”

| Twoje założenie | Stan | Uwagi |
|---|---|---|
| 1. Wykrycie zjawiska: śnieg / deszcz / lód | ✅ | §4.1 |
| … „to, co już widzi funkcja ryzyka” | ⚠️ **odstępstwo 1** | Funkcja ryzyka w priorytecie 2 liczy też zalegającą pokrywę D > 5 mm. Flaga zjawiska bierze tylko **padający** opad, bo D topnieje dopiero przy CRT > 0 i w Suwałkach flaga była włączona 90% czasu, a człony uczyły się bzdur. |
| 2. Trzy uczone człony: opóźnienie, wzmocnienie, temperatura | ✅ | d_z, ΔK_z, o_z (§4.2) |
| … osobny zestaw na zjawisko | ✅ | 3 × 3 parametry |
| … opóźnienie z banku kandydatów | ✅ | 0–60 min; dłuższy bank (do 120 min) przetestowany, niewłączony (§12) |
| … wartości pamiętane do następnego zdarzenia | ✅ | §4.3 |
| 3. Funkcja ryzyka bez zmian | ✅ | §7, kod nietknięty |
| … „czy można wyłączyć wcześniej, żeby inercja dokończyła” | ✅ częściowo | Kandydaci (start, stop) w §8. Wariant z obniżaniem celu po końcu opadu odrzucony (+9% kary). W symulacjach nie zarejestrowano ani jednego wyłączenia przed końcem zjawiska. |
| Model w symulatorze bez zmian | ✅ | zmienia się tylko model w sterowniku |
| Parametry dobrane testami i symulacjami | ✅ | `testy/test_zjawiska_synteza.py`, `testy/test_zjawiska_ciezkie.py`, pętla zamknięta |
| Nowy wariant algorytmu na bazie `_model_crt` | ✅ | wpisany w rejestr i w Excel |
| (dodatkowo) zabezpieczenia: udział > 90%, test przydatności | ➕ | nie było w koncepcji; potrzebne, bo inaczej człony psuły prognozę (§4.4) |
| (dodatkowo) model bazowy zamrożony w czasie zjawiska | ➕ | inaczej c0 „wchłaniałby” efekt śniegu |

**Otwarte decyzje dla Ciebie:**
1. Próg opadu 0,36 mm/h (wspólny z funkcją ryzyka) pomija ok. 90% słabego śniegu (Suwałki: śnieg pada 15% czasu,
   powyżej progu 1,4%). Zmiana dotyczyłaby też funkcji ryzyka.
2. Czy włączyć bank opóźnień do 120 min.
3. Czy flaga zjawiska ma brać zalegającą pokrywę (odstępstwo 1). Wymagałoby to lepszego topnienia w estymacie D.

---

## 12. Wyniki w skrócie (szczegóły: `zjawiska_postep_2026-12-20.md`)

| Test | Bez członów | Z członami (domyślne) |
|---|---|---|
| syntetyka, błąd 2 h, typowy / silny / ekstremalny | 6,1 / 8,4 / 10,0 °C | 1,5 / 1,8 / 2,6 °C |
| syntetyka, częste zjawiska (70% czasu) | 8,0 °C | 0,96 °C |
| syntetyka, brak efektu (test fałszywego uczenia) | 0,62 °C | 0,62 °C |
| pętla 30 najzimniejszych dni, śnieg fizyczny, kara Wrocław | 28 015 | 27 547 (−1,7%) |
| pętla 14 najbardziej śnieżnych dni, śnieg fizyczny, kara Wrocław / Suwałki | 26 348 / 57 187 | 25 881 / 56 905 |

Człony uczą się fizycznego efektu tylko wtedy, gdy ten efekt istnieje. W Suwałkach o_śnieg = −1,8 °C ze śniegiem
fizycznym i −0,2 °C bez niego. Szybkie nastawy w pętli uczą się szumu, więc domyślne zostają.
