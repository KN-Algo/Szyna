# Wymiana ciepła szyna–śnieg: uzasadnienie scenariusza pesymistycznego

Dokument uzasadnia, na podstawie literatury przedmiotu, wartość współczynnika
przewodności kontaktu szyna–śnieg `h` (w kodzie `h_rail_contact`,
`SNIEG_H_KONTAKTU` w `symulacja_fizyczna.py`) przyjętą w scenariuszu
pesymistycznym. Powstał 2026-11-29 na prośbę użytkownika: „zachować
pesymistyczny scenariusz dla szyny i oddawania ciepła przez śnieg”.

Każde źródło poniżej zostało przeczytane (pełny tekst albo jego fragment —
zaznaczono, gdzie tylko fragment). Liczby są przepisane ze źródeł; wszystko,
co jest moim wyprowadzeniem, a nie cytatem, jest wprost tak oznaczone.

---

## 1. Co dokładnie jest modelowane

W modelu śniegu (`Model_sniegu_SnowClim/snowclim_physical_model.py`, pochodna
SnowClim [4]) ciepło przewodzone z ogrzewanej szyny do leżącego na niej śniegu
to:

```
g_rail = h · max(0, HRT) · dt          [kJ/m²]    (tylko gdy SWE > 0,1 mm w.e.)
```

Przy włączonym sprzężeniu (`SZYNA_SPRZEZENIE_SNIEGU=1`) to samo ciepło jest
odejmowane od toru grzania szyny jako zakłócenie:

```
d = −g_rail · A / dt · 1000            [W],   A = 0,8 m²
```

`h` jest więc jedynym parametrem, który decyduje, **jak mocno śnieg chłodzi
szynę**. Większe `h` oznacza, że śnieg szybciej odbiera ciepło: szyna jest
chłodniejsza, a algorytm musi grzać więcej. To jest kierunek pesymistyczny
dla szyny.

| Scenariusz | `h` [kJ/m²/s/°C] | `h` [W/m²K] | Kiedy używany |
|---|---|---|---|
| nominalny | 0,01 | 10 | sprzężenie wyłączone (stare wyniki bit-identyczne) |
| **pesymistyczny** | **0,4** | **400** | **sprzężenie włączone (domyślnie)** |

Nadpisanie obu: zmienna środowiskowa `SZYNA_SNIEG_H_KONTAKTU`.

---

## 2. Dlaczego wartość nominalna nie jest pesymistyczna

Wartość 0,01 kJ/m²/s/°C była w kodzie od początku jako domyślna, z komentarzem
„do kalibracji w terenie”. Nigdy jej nie zmierzono.

- Przy HRT = 5°C daje 50 W/m², czyli d ≈ 40 W na całą strefę. To jest
  0,5% mocy grzałki (7712 W).
- Dla porównania, oryginalny SnowClim [4] traktuje ciepło od podłoża jako
  stałą `G = 2 W/m²`. Nasz człon szynowy jest więc już 25× większy od
  przyrodniczego strumienia z gruntu. Mimo to jest o rząd wielkości mniejszy
  niż strumienie, jakie literatura inżynierska podaje dla powierzchni
  ogrzewanych, na które pada śnieg (sekcja 3.1).
- Skutek widoczny w wynikach punktów 5–6 (`RAPORT_snieg_zaklocenie.md`):
  min HRT jest identyczne ze sprzężeniem i bez. Model mówi więc „śnieg
  praktycznie nie chłodzi szyny”. To założenie jest optymistyczne.

---

## 3. Źródła i co każde uzasadnia

### 3.1 Williams (1974), NRC Canada, CBD-160 — główne źródło wartości pesymistycznej

**Co zawiera** (przeczytany pełny tekst):

- Tabela I, ciepło potrzebne do stopienia śniegu przy maksymalnej
  intensywności godzinowej burzy:

  | Średnia burza | Maks. intensywność | Ciepło [W/ft²] | Ciepło [W/m²] (przeliczone, 1 W/ft² = 10,764 W/m²) |
  |---|---|---|---|
  | 0,25 in/h | 0,5–0,9 in/h | 12–20 | 129–215 |
  | 0,5 in/h | 1,1–1,8 in/h | 24–40 | 258–431 |
  | 1,0 in/h | 2,2–3,6 in/h | 48–80 | 517–861 |

- Krzywe strat są podane dla nawierzchni ogrzewanej utrzymywanej w
  temperaturze **34°F (1,1°C)**.
- Cytat, kluczowy dla tego dokumentu: przy gęstszym śniegu, niskiej mocy
  instalacji i niskiej temperaturze powietrza „the heat transferred through
  the denser snow may exceed the rate at which heat is supplied to the
  pavement surface by the embedded heating coils”. Wtedy nawierzchnia
  schładza się poniżej zera i tworzy się lód.
- Straty do gruntu: „as high as 30 to 50 per cent of the surface heat loss”.

**Co uzasadnia:**

1. Śnieg nie jest wąskim gardłem wymiany ciepła. Potrafi przyjąć więcej, niż
   grzałka dostarcza, i wtedy schładza powierzchnię. To jest dokładnie
   pesymistyczny przypadek dla szyny, który chcemy zachować.
2. Powierzchnia ogrzewana o temperaturze zaledwie ~1,1°C oddaje topniejącemu
   śniegowi setki W/m². Wynika z tego dolne oszacowanie efektywnej
   przewodności kontaktu (sekcja 4).

**Ograniczenie:** źródło dotyczy płyt nawierzchni, nie szyn. Wartości to
obliczenia projektowe (5 najgorszych burz z 10 lat, Kanada), nie pomiary.

### 3.2 Flis (2020), Archives of Electrical Engineering — polski kontekst PKP

**Co zawiera** (przeczytany pełny tekst):

- Klasyczna grzałka rozjazdu: płasko-owalna grzałka oporowa, **330 W/m**,
  montowana bezpośrednio na stopce szyny.
- Skala w Polsce: ogrzewanie elektryczne na ~30% rozjazdów, ponad 100 000
  grzałek, średnio ~300 h pracy na zimę na urządzenie, łączna moc ~120 MW.
  Autor pisze, że to „the most energy consuming element of the PKP SA
  infrastructure”.
- Badania Instytutu Kolejnictwa (2010–12) na rozjeździe z szynami **49E1**.
  W stanie ustalonym, przy grzałce klasycznej: szyna ~45°C, grzałka
  80–160°C. Przy grzałce bezstykowej: stopka szyny ~20°C.
- Przy grzałce klasycznej śnieg w strefie roboczej bywa stopiony tylko
  częściowo. Autor dzieli ciepło na „usable heat” (to, które trafia do strefy
  roboczej i topi śnieg) oraz „lost heat”.
- Właściwości śniegu przyjęte w symulacji (Tabela 1): ρ = 90 kg/m³,
  c_p = 2100 J/(kg·K), **k = 2,2 W/(m·K)**.

**Co uzasadnia:**

1. Rząd wielkości mocy dostępnej na metr szyny (330 W/m). Służy do sprawdzenia,
   czy scenariusz pesymistyczny jest fizycznie sensowny (sekcja 5).
2. W praktyce PKP śnieg bywa niedotopiony, mimo że szyna ma dziesiątki °C.
   Zapotrzebowanie śniegu na ciepło jest więc realnie duże w porównaniu z
   dostarczaną mocą, a nie zaniedbywalne, jak w scenariuszu nominalnym.
3. k = 2,2 W/(m·K) to wartość rzędu przewodności lodu, nie sypkiego śniegu
   o gęstości 90 kg/m³ (patrz Sturm i in. [5]). W efekcie — czy to celowo,
   czy nie, praca tego nie komentuje — przyjęto dla śniegu górną granicę
   przewodności, czyli wariant, w którym śnieg odbiera ciepło najłatwiej.

### 3.3 Flis (2019), Archives of Electrical Engineering — zachowanie wody roztopowej

**Co zawiera** (przeczytany pełny tekst):

- Model rozjazdu z szyną **49E1**, metoda entalpowa (ANSYS Fluent), ciepło
  przemiany fazowej **Q_L = 335 kJ/kg**, topnienie w przedziale
  272,5–273,5 K.
- Woda roztopowa spływająca na stopkę szyny „freezes again, because of the
  rail foot temperature [which] is well below the solidus temperature”.
- Z grzałką klasyczną topnienie zaczyna się dwukrotnie później niż z
  bezstykową. Pomiar: trzykrotnie później.

**Co uzasadnia:**

1. Wartość ciepła topnienia (335 kJ/kg) zgodna z tą w SnowClim.
2. Między szyną a śniegiem tworzy się warstwa wody roztopowej i to ona
   przewodzi ciepło. Na tym opiera się drugie, niezależne oszacowanie `h`
   (sekcja 4.2).

### 3.4 Lute, Abatzoglou, Link (2022), SnowClim v1.0 — pochodzenie modelu

**Co zawiera** (przeczytany fragment: rozdziały 1–2.2 i Tabela 2 dosłownie,
dalsza część w streszczeniu):

- Sekcja 2.2.5: „we use a constant G of 2 W m−2 (Walter et al., 2005)”.
  To strumień ciepła od podłoża, ostatni człon bilansu w równ. (1).
- Topnienie z bilansu energii; najpierw musi zostać pokryta „cold content”
  pokrywy.

**Co uzasadnia:** to źródło modelu, który rozszerzamy. Pokazuje, że oryginalny
człon gruntowy jest mały i stały. W naszej wersji zastąpiono go członem
`h · HRT`, bo pod śniegiem jest ogrzewana szyna, a nie grunt. Wartość `h`
trzeba więc oprzeć na literaturze o ogrzewanych powierzchniach (3.1–3.3),
a nie o glebie.

### 3.5 Sturm, Holmgren, König, Morris (1997) — przewodność samego śniegu

**Co zawiera** (przeczytany abstrakt i część tekstu; tabele i równania
w postaci obrazów nie były czytelne):

- Kompilacja 354 wartości przewodności efektywnej k_eff z 27 badań od 1886 r.
  oraz nowe pomiary.
- Regresja kwadratowa k_eff od gęstości (ρ w g/cm³, k_eff w W/(m·K)),
  R² = 0,79.
- Gęstość nie jest podstawową zmienną sterującą przewodnością. Decydują
  rozmiar ziaren, ich wiązania i temperatura.

**Co uzasadnia:** suchy śnieg sam w sobie słabo przewodzi i jego przewodność
silnie się waha. Dla **suchego** kontaktu bez wody roztopowej `h` jest więc
małe, rzędu wartości nominalnej. Scenariusz nominalny odpowiada zatem śniegowi
suchemu, a pesymistyczny — topniejącemu, z filmem wody (3.3). Na szynie
grzanej powyżej 0°C realny jest ten drugi przypadek.

---

## 4. Wyprowadzenie wartości pesymistycznej (moje obliczenia, nie cytat)

### 4.1 Z założeń projektowych Williamsa (główne)

Jeśli powierzchnia ma ~1,1°C (ΔT ≈ 1,1 K względem topniejącego śniegu w 0°C)
i oddaje strumień q, to efektywna przewodność kontaktu musi wynosić co
najmniej:

```
h_eff ≥ q / ΔT
```

Dla klasy „średnia burza 0,5 in/h” (Tabela I Williamsa, 258–431 W/m²):

```
h_eff ≥ 258 / 1,11 ≈ 230 W/m²K   …   431 / 1,11 ≈ 390 W/m²K
```

Przyjęto górny kraniec, zaokrąglony w górę (strona pesymistyczna):
**h = 400 W/m²K = 0,4 kJ/m²/s/°C**, czyli 40× wartość nominalna.

Klasa 1,0 in/h dałaby 465–775 W/m²K. Nie została przyjęta jako domyślna,
bo opisuje burze skrajne. Jest dostępna jako dodatkowy test wrażliwości:
`SZYNA_SNIEG_H_KONTAKTU=0.8`.

### 4.2 Z przewodzenia przez film wody roztopowej (sprawdzenie niezależne)

Przewodność wody w 0°C wynosi ok. 0,57 W/(m·K) [6]. Dla filmu o grubości δ:

```
h ≈ k_woda / δ   →   400 W/m²K odpowiada δ ≈ 0,57 / 400 ≈ 1,4 mm
```

Film wody roztopowej grubości ~1–2 mm na stopce i w strefie roboczej jest
fizycznie wiarygodny, bo woda spływa i zbiera się w tych miejscach (Flis 2019,
sekcja 3.3). Dwie niezależne drogi dają ten sam rząd wielkości.

---

## 5. Sprawdzenie sensowności w skali tej szyny

Zakłócenie d = h · HRT · A przy A = 0,8 m² (4 m × 0,2 m):

| HRT pod śniegiem | d nominalne (h = 10) | d pesymistyczne (h = 400) |
|---|---|---|
| 1°C | 8 W | 320 W |
| 5°C | 40 W | 1 600 W |
| 10°C | 80 W | 3 200 W |
| 20°C | 160 W | 6 400 W |

- Na metr szyny (0,2 m² szerokości strefy): przy 5°C to 400 W/m. To więcej
  niż typowa grzałka klasyczna, 330 W/m (Flis 2020). Śnieg może więc odbierać
  ciepło szybciej, niż grzałka je dostarcza. To jest ten sam mechanizm, który
  opisuje Williams (3.1). Scenariusz jest pesymistyczny, ale nie sprzeczny
  z literaturą.
- Odebrana energia jest ograniczona masą śniegu: nie można odebrać więcej,
  niż wynosi ciepło potrzebne do stopienia leżącej pokrywy. W kodzie pilnuje
  tego korekta bilansu z 2026-11-29: gdy pokrywa zniknie w trakcie kroku,
  szynie liczy się tylko ciepło faktycznie przyjęte przez śnieg (test
  `test_cieplo_odebrane_nie_przekracza_energii_gdy_pokrywa_znika_w_kroku`).
  Bez tej korekty duże `h` „zabierałoby” szynie ciepło, którego nie ma czego
  topić.

---

## 6. Czego literatura NIE daje (ograniczenia)

1. Żadne z przeczytanych źródeł nie podaje **zmierzonego** współczynnika
   kontaktu szyna–śnieg dla szyny 49E1. Wartość 400 W/m²K jest wyprowadzona,
   nie zmierzona.
2. Williams dotyczy płyt nawierzchni, nie profilu szyny. Rozkład śniegu
   wokół szyny (stopka, iglica, opornica) jest inny.
3. ΔT = 1,1 K to założenie projektowe Williamsa, nie pomiar na szynie.
4. `A = 0,8 m²` to założenie geometryczne uzgodnione z użytkownikiem, nie
   pomiar strefy ZNOR3. `d` skaluje się z `A` liniowo.
5. `h` jest współczynnikiem efektywnym. Łączy przewodzenie przez film wody,
   kontakt z kryształami i spływ wody roztopowej. Rzeczywista wymiana nie
   jest liniowa względem HRT.
6. Straty konwekcyjne i radiacyjne szyny do powietrza są osobno w
   transmitancjach G_W/G_S, nie w `d`.

**Co by to rozstrzygnęło:** pomiar w terenie — termopara na stopce szyny pod
śniegiem plus zarejestrowana moc grzałki w trakcie opadu. Z bilansu wyszłoby
rzeczywiste `h` i zastąpiłoby oba scenariusze.

---

## 7. Wyniki scenariusza pesymistycznego (2026-11-29)

`algorytm_z_normy`, sprzężenie włączone, krok 10 s. Wrocław: listopad
2024–marzec 2025 (151 dni). Suwałki: cały 2025 rok.

| Metryka | Wrocław h=10 | Wrocław **h=400** | Suwałki h=10 | Suwałki **h=400** |
|---|---|---|---|---|
| Energia grzania | 155,3 kWh | 156,1 kWh (+0,5%) | 4367,5 kWh | 4369,4 kWh (+0,04%) |
| Ciepło odebrane szynie przez śnieg | 2,87 kWh | 3,97 kWh | 6,29 kWh | 7,05 kWh |
| Godziny ze śniegiem na szynie | 1385,2 h | 1321,0 h | 1340,2 h | 1190,2 h |
| Max grubość śniegu | 28,3 mm | **1,1 mm** | 59,4 mm | **1,9 mm** |
| Min HRT | -4,9°C | -4,9°C | -5,8°C | -5,8°C |
| Czas HRT < -10°C | 0 h | 0 h | 0 h | 0 h |
| Recall detektora (Kalman) | 0,013 | 0,015 | — | — |

### Trzy wnioski, z których pierwszy jest zaskakujący

**1. 40× większe `h` daje tylko ~10–40% więcej odebranego ciepła.** Całkowite
ciepło, jakie śnieg może odebrać szynie, jest ograniczone ciepłem potrzebnym
do stopienia śniegu, który spadł na strefę grzaną. Nie zależy od `h`.
Sprawdzenie rzędu wielkości (moje obliczenie): 3,97 kWh / 0,8 m² ≈ 17,9 MJ/m²,
co przy 334 kJ/kg odpowiada ~54 mm wody stopionej przez szynę. Cały opad w
pliku Wrocławia to ~123 mm, z czego część spadła jako deszcz. To się zgadza.
`h` zmienia tylko **tempo**: przy dużym `h` śnieg topi się od razu po
spadnięciu, krótkimi impulsami d rzędu kW. Przy małym `h` topi się powoli
i dłużej leży.

**2. Najniższa temperatura szyny nie zależy od `h` — z konstrukcji modelu.**
Strumień `g_rail = h · max(0, HRT)` znika, gdy HRT ≤ 0°C. Śnieg nie może
więc ochłodzić szyny poniżej zera. Minimum HRT występuje w mroźne, bezopadowe
okresy, w których kanał śniegowy jest nieaktywny. Dla bezpieczeństwa
(próg -10°C normy) wpływ jest zerowy w obu scenariuszach.

**3. Pesymistyczny dla szyny = optymistyczny dla zalegania śniegu.** Przy
`h = 400` śnieg prawie nie zalega (max 1–2 mm zamiast 28–59 mm), bo ciepła
szyna topi go natychmiast. Nie istnieje jedna wartość `h` pesymistyczna w
obu wymiarach naraz:

| Co ma być najgorsze | Która wartość `h` |
|---|---|
| bilans cieplny szyny (najwięcej ciepła odebranego, najwyższe zużycie energii) | **duże** (400 W/m²K) |
| zaleganie śniegu na rozjeździe (to, co mierzy norma i kara bezpieczeństwa) | **małe** (10 W/m²K) |

Dla oceny bezpieczeństwa algorytmów (śnieg w strefie roboczej) pesymistyczny
jest więc scenariusz z **małym** `h`. Dla oceny zużycia energii i obciążenia
grzałki — z **dużym**.

---

## Bibliografia

[1] Williams, G.P. (1974). *Design Heat Requirements for Snow Melting
Systems*. Canadian Building Digest CBD-160, National Research Council of
Canada, Division of Building Research. Kopia:
https://web.mit.edu/parmstr/Public/NRCan/CanBldgDigests/cbd160_e.html

[2] Flis, M. (2020). Contactless turnouts' heating for energy consumption
optimization. *Archives of Electrical Engineering*, 69(1), 133–145.
DOI: 10.24425/aee.2020.131763

[3] Flis, M. (2019). Energy efficiency analysis of railway turnout heating
system with a melting snow model heated by classic and contactless heating
method. *Archives of Electrical Engineering*, 68(3), 511–520.
DOI: 10.24425/aee.2019.129338

[4] Lute, A.C., Abatzoglou, J., Link, T. (2022). SnowClim v1.0:
high-resolution snow model and data for the western United States.
*Geoscientific Model Development*, 15(13), 5045–5071.
DOI: 10.5194/gmd-15-5045-2022

[5] Sturm, M., Holmgren, J., König, M., Morris, K. (1997). The thermal
conductivity of seasonal snow. *Journal of Glaciology*, 43(143), 26–41.
DOI: 10.1017/S0022143000002781

[6] Incropera, F.P., DeWitt, D.P., Bergman, T.L., Lavine, A.S.
*Fundamentals of Heat and Mass Transfer*. Wiley. Tabela A.6 (woda nasycona,
273,15 K: k ≈ 0,569 W/(m·K)). — Wartość podręcznikowa, nie sprawdzona w tej
sesji w samym podręczniku.

Źródła wspomniane, ale nieczytane w pełni: Walter i in. (2005), cytowane
przez [4] jako źródło G = 2 W/m²; Brodowski (2012), raport Instytutu
Kolejnictwa cytowany przez [2] jako źródło badań terenowych na 49E1.
