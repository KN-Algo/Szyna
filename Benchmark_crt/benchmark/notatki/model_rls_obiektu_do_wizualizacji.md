# Model obiektu identyfikowany na żywo (RLS) - opis do wizualizacji

Ten dokument opisuje **mechanizm adaptacyjnej identyfikacji obiektu** (`Algorytmy/model_obiektu_rls.py`)
używany przez rodzinę algorytmów "model adaptacyjny" - to JEST "model, który obecnie jest stosowany"
dla wszystkich nowych/rozszerzonych regulatorów adaptacyjnych w projekcie (patrz sekcja 5). Jest
samodzielny - nie wymaga dostępu do repozytorium, żeby na jego podstawie narysować schemat. Stan na
**2026-10-06**.

## 0. Zadanie dla tego, kto rysuje

Zrób czytelną wizualizację (propozycje widoków w sekcji 7):
1. **Schemat jednej iteracji RLS** (sekcja 3) - najważniejszy rysunek: regresor → aktualizacja →
   (a,b,c) → prawo sterowania → zapamiętanie nowego regresora → powrót na początek.
2. **Wykres zbiegania (a,b,c) w czasie** na przykładowym przebiegu (sekcja 4) - jak estymaty
   startują z wartości założonej i zmieniają się pod wpływem danych.
3. **Mechanizm "covariance resetting"** (sekcja 3.3) - dlaczego i kiedy macierz niepewności `P`
   jest zerowana do stanu startowego.
4. **Drzewo 4 konsumentów** (sekcja 5) - jak TEN SAM model zasila 4 różne prawa sterowania.

Konwencje graficzne:
- **Ciągła ramka** = wartość ZMIERZONA/zidentyfikowana wcześniej (`A0_DOMYŚLNE`, `B0_DOMYŚLNE` - punkt
  startowy z autotestu ADRC); **przerywana ramka** = wartość ZAŁOŻONA (`C0_DOMYŚLNE=0`, macierz `P0`);
  **pogrubiona/kolorowa ramka** = wartość WYLICZANA na żywo w każdym kroku (`a,b,c`, `P`, `theta`).
- **Zielony** = ścieżka "dane wchodzą do modelu" (regresor, aktualizacja RLS); **niebieski** = ścieżka
  "model wychodzi do regulatora" (a,b,c → prawo sterowania → moc).
- Pętla czasowa: zaznacz wyraźnie, że `aktualizuj_i_pobierz()` (początek kroku) i
  `zapamietaj_regresor()` (koniec kroku) są W INNYCH momentach tego samego kroku symulacji - model
  rozlicza regresor z kroku `k-1` na początku kroku `k`, nie w tym samym miejscu.

## 1. Po co jest ten model

Starsze algorytmy adaptacyjne w projekcie (`risk_function_pid`, ADRC, MPC bez przyrostka
`_model_adaptacyjny`) identyfikują obiekt **RAZ, na starcie** - autotest wymusza skok mocy 0→100%,
dopasowuje model drugiego rzędu z opóźnieniem (SOPDT: K, T1, T2, L), i ten model **zamraża się** na
resztę przebiegu (wielogodzinnego/sezonowego). Pomysł użytkownika (2026-10-01): **sam model obiektu
powinien też się uczyć** w trakcie - jak grzałka naprawdę reaguje, jak pogoda i słońce wpływają na
szynę - bo te zależności mogą się zmieniać (np. zanieczyszczenie grzałki, zmiana emisyjności szyny,
błąd w jednorazowym autoteście).

`ModelObiektuRLS` zastępuje "zamrożony" model autotestu **żywym, ciągle aktualizowanym** modelem
liniowym pierwszego rzędu, metodą **RLS (Rekurencyjne Najmniejsze Kwadraty) z zapominaniem** - ta sama
matematyka co klasyczny filtr Kalmana dla parametrów statycznych, ale bez jawnego szumu procesowego;
"zapominanie" (λ<1) gra podobną rolę: pozwala estymatom dalej się zmieniać, zamiast zbiegać i zamrażać
się na zawsze przy jednej wartości.

## 2. Model obiektu - równanie

Jeden krok dyskretny, **pierwszego rzędu, liniowy w parametrach** (żeby RLS dał się zastosować
bezpośrednio, bez linearyzacji):

```
(HRT[k] - HRT[k-1]) / dt  =  a · moc_frac[k-1]  +  b · (AT[k-1] - HRT[k-1])  +  c · proxy_słońca[k-1]
```

| Parametr | Znaczenie | Jednostka | Start (`theta0`) | Status |
|---|---|---|---|---|
| **a** | wzmocnienie grzałki ("jak moc grzeje HRT") | °C/s na jednostkę mocy (0..1) | `A0_DOMYŚLNE = K_ADRC/T1_ADRC = 51,1164/1120,91 ≈ 0,04560` | ZMIERZONA (z autotestu ADRC, inny przebieg - tu tylko punkt startowy) |
| **b** | współczynnik relaksacji do pogody ("Newtonowskie stygnięcie" do AT) | 1/s | `B0_DOMYŚLNE = 1/T1_ADRC ≈ 0,0008921` | ZMIERZONA (jak wyżej) |
| **c** | wzmocnienie słoneczne ("jak nasłonecznienie wpływa") | °C/s na jednostkę proxy (0..~1) | `C0_DOMYŚLNE = 0,0` | ZAŁOŻONA (brak wcześniejszej oceny - RLS uczy się od zera) |

**`proxy_słońca(timestamp)`** - PRZYBLIŻENIE geometrii słońca z samego znacznika czasu (kontroler nie
dostaje surowego sygnału nasłonecznienia w danych czujnika):
```
wysokość = cos(2π · (godzina_dnia − 12) / 24)       # szczyt w południe, dno o północy, ujęte do max(0, ·)
sezon    = 0,5 + 0,5 · cos(2π · (dzień_roku − 172) / 365)   # szczyt ok. 21 czerwca
proxy = max(0, wysokość) · sezon                    # zakres 0 (noc/zima) .. ~1 (południe, okolice przesilenia)
```
To przybliżenie GEOMETRYCZNE tylko z czasu - BEZ współrzędnych lokalizacji i BEZ zachmurzenia
(w odróżnieniu od prawdziwego kanału słonecznego P11 w modelu fizycznym, patrz
[model_do_wizualizacji.md](model_do_wizualizacji.md) - tam proxy wynika z realnych danych pogodowych).

## 3. Jedna iteracja RLS (co się dzieje co krok)

### 3.1 Wektor stanu i regresor
```
theta = [a, b, c]ᵀ                                    - estymowane parametry (3x1)
phi   = [moc_frac, AT − HRT, proxy_słońca]ᵀ          - regresor Z POPRZEDNIEGO kroku (3x1)
P     = macierz kowariancji niepewności theta (3x3), startowo diag([10,0  1e-3  10,0])
```

### 3.2 Aktualizacja (wywoływana na początku kroku, `aktualizuj_i_pobierz`)
```
y              = (HRT_teraz − HRT_poprzednie) / dt        # obserwacja: faktyczna szybkość zmiany HRT
Pphi           = P · phi
mianownik      = λ + phiᵀ · Pphi
K              = Pphi / mianownik                          # wzmocnienie Kalmana (3x1)
błąd_predykcji = y − phiᵀ · theta                           # ile model się pomylił
theta          = theta + K · błąd_predykcji                 # korekta estymat
P              = (P − K · Pphiᵀ) / λ                        # aktualizacja niepewności
P              = (P + Pᵀ) / 2                               # symetryzacja (błędy zmiennoprzecinkowe)
```
Jeśli regresor jest "martwy" (‖phi‖² < 1e-6, np. moc=0 i AT≈HRT i noc) - aktualizacja P jest
PRZESKAKIWANA (zabezpieczenie przed wybuchem numerycznym przy dzieleniu bliskim zeru).

### 3.3 "Covariance resetting" (naprawiony błąd, 2026-10-02)
Gdy jakiś kierunek regresora długo nie jest "wzbudzany" (np. `c`/słońce przez całą noc), `P` w tym
kierunku rośnie **bez ograniczenia** przez samo dzielenie przez λ<1, bez korekty danymi - to CZYSTO
MATEMATYCZNY efekt zapominania, nie błąd fizyki, ale bez zabezpieczenia prowadzi do przepełnienia
(theta "wystrzeliwuje" do ~10²⁹ na pierwszym pełnym teście - **zaobserwowane i naprawione**). Zabezpieczenie:
```
jeśli jakikolwiek diag(P) > 100 × diag(P0):  P ← diag(P0)      # theta ZOSTAJE (nie gubimy nauki)
```

### 3.4 Przycinanie (po aktualizacji)
```
a ← max(a, A_MIN=1e-4)     # grzałka nie może "chłodzić" / dzielenie przez a musi być bezpieczne
b ← max(b, 0,0)            # pogoda nie "chłodzi w stronę AT ujemnie" - znak fizycznie sensowny
c ← BEZ przycinania        # rzadko używane jako dzielnik, mniej krytyczne
```

### 3.5 Zapamiętanie (na końcu kroku, `zapamietaj_regresor`)
Nowy regresor `[moc_frac_teraz, AT_teraz − HRT_teraz, proxy_teraz]` jest zapisywany, żeby w NASTĘPNYM
kroku (gdy znana już będzie nowa wartość HRT) rozliczyć go jako `phi` w sekcji 3.2. **To jest źródło
jednokrokowego przesunięcia** - aktualizacja w kroku k używa danych z kroku k-1.

## 4. Schemat przepływu (jedna pętla)

```
                     ┌─────────────────────────────────────────────┐
                     │   theta=(a,b,c), P  -- stan modelu (3x1,3x3) │
                     └───────────────┬───────────────────┬─────────┘
                                     │ używane do          │ aktualizowane przez
                                     ▼                      ▲
   phi[k-1] (zapamiętany) ──────────┴── RLS update (3.2) ───┘
   (moc, AT-HRT, proxy z kroku k-1)      + covariance reset (3.3)
                                     │
                                     ▼
                     a, b, c, proxy_słońca[k] ──► PRAWO STEROWANIA
                                                   (inne dla każdego konsumenta - sekcja 5)
                                                         │
                                                         ▼
                                                   power_percent[k]
                                                         │
                                                         ▼
                             zapamietaj_regresor(phi[k] = moc[k], AT[k]-HRT[k], proxy[k])
                                                         │
                                                         ▼
                                            (czeka na krok k+1, wraca na start pętli)
```

## 5. Czterej konsumenci (TA SAMA maszyneria, 4 różne prawa sterowania)

Jeden wspólny moduł (`model_obiektu_rls.ModelObiektuRLS`), cztery OSOBNE pliki algorytmów - każdy
inaczej konsumuje `(a,b,c)`:

| Algorytm | Co robi z (a,b,c) |
|---|---|
| `risk_function_model_adaptacyjny` | **Feedforward odwrócony**: `moc = (tempo_docelowe − b·(AT−HRT) − c·proxy) / max(a, A_MIN)` + mała korekta PI na wierzchu - używa WSZYSTKICH trzech parametrów jawnie we wzorze. |
| `risk_function_adrc_model_adaptacyjny` | Tylko **`a`** → `b0 = max(a, A_MIN)` jako wzmocnienie sterowania dla obserwatora stanu rozszerzonego (ESO); `b`/`c` liczone, ale nieużywane w prawie regulacji. |
| `mpc_model_adaptacyjny` | **`a` i `b`** (nie `c`) → przebudowują model blokowy (transmitancja K=a/b, T1=1/b) raz na blok 900 s (NIE co krok - przebudowa co 10 s dawała spowolnienie i zalew ostrzeżeń `BadCoefficients`, naprawione 2026-10-02). |
| `fuzzy_ryzyko_{agresywny,bardziej_agresywny,najbardziej_agresywny}_model_adaptacyjny` (NOWE, 2026-10-05) | Tylko **`a`** → `korekta = clamp(A0_DOMYŚLNE / max(a,A_MIN), 1.0, 2.0)` przeskalowuje błąd `blad_T` PRZED silnikiem rozmytym FL1 (słabsza niż założona grzałka → błąd wygląda bardziej urgentnie). Silnik FL1 nie ma prawa regulacji opartego na modelu - to zastępcze, jednostronne użycie (korekta tylko wzmacnia, nigdy nie rozluźnia - patrz [fuzzy_agresywny_adaptacyjny_do_wizualizacji.md](fuzzy_agresywny_adaptacyjny_do_wizualizacji.md)). |

## 6. Typowe zachowanie w czasie (orientacyjne, nie zmierzone na tym dokumencie)

- Pierwsze kroki: `theta ≈ theta0` (model jeszcze "nie widział" żadnego regresora do rozliczenia).
- W oknach z grzaniem WŁĄCZONYM i zmienną pogodą: `a`/`b` zbiegają w stronę wartości zgodnych z
  realną dynamiką HRT w danej lokalizacji - mogą odjechać od `A0_DOMYŚLNE`/`B0_DOMYŚLNE` (te są z
  INNEGO obiektu/przebiegu, tylko punkt startowy).
- W długich oknach bez grzania i bez słońca (noc, moc=0): regresor "zamiera" w kierunku `a` i `c` -
  `P` w tych kierunkach rośnie aż do resetu (sekcja 3.3), theta w tym czasie się NIE zmienia (brak
  aktualizacji = brak nowej informacji, nie błąd).

## 7. Propozycje widoków

1. **Schemat jednej iteracji** (sekcja 3-4) - z wyraźnym zaznaczeniem przesunięcia o jeden krok
   między `aktualizuj_i_pobierz` i `zapamietaj_regresor`.
2. **(a,b,c) w czasie** na jednym przebiegu (np. 5-dniowe okno jednej lokalizacji) - 3 panele,
   zaznaczyć moment startu (theta0) i ewentualne resety P (linia przerywana w momencie resetu).
3. **Covariance resetting** - wykres `diag(P)` w czasie z poziomą linią `100×diag(P0)` i
   zaznaczonymi momentami resetu.
4. **Drzewo 4 konsumentów** (sekcja 5) - jeden wspólny blok `ModelObiektuRLS`, cztery strzałki do
   czterech różnych "praw sterowania", z jedną linią adnotacji przy każdej strzałce (co dokładnie
   bierze: a+b+c / tylko a / a+b / tylko a z klamrą jednostronną).

## 8. Ograniczenia i zastrzeżenia (proszę ująć w legendzie/opisie rysunku)

- `A0_DOMYŚLNE`/`B0_DOMYŚLNE` pochodzą z **innego** obiektu/przebiegu (autotest ADRC) - to tylko
  punkt startowy, nie "prawda" dla danej lokalizacji; RLS ma je skorygować w trakcie.
- `C0_DOMYŚLNE=0` jest czystym założeniem (brak wcześniejszej oceny wpływu słońca) - model startuje
  "ślepy" na słońce i musi się tego nauczyć z danych.
- `proxy_słońca` jest przybliżeniem GEOMETRYCZNYM z samego czasu - nie uwzględnia zachmurzenia ani
  współrzędnych lokalizacji (w przeciwieństwie do prawdziwego kanału słonecznego P11 w modelu
  fizycznym).
- Covariance resetting jest zabezpieczeniem NUMERYCZNYM (przeciw przepełnieniu), nie mechanizmem
  fizycznym - nie należy go interpretować jako "model zapomniał czegoś ważnego o obiekcie".
- Model identyfikuje tylko kanał **moc→HRT** (+ pogoda/słońce→HRT) - NIE identyfikuje kanału
  moc→CRT (ten w całym projekcie jest i zostaje ZAŁOŻeniem, patrz
  [model_do_wizualizacji.md](model_do_wizualizacji.md), blok P4).
- `fuzzy_ryzyko_*_model_adaptacyjny` to NAJMŁODSZY, najmniej "naturalny" konsument (silnik fuzzy nie
  jest zbudowany na modelu) - potraktować jako eksperyment, nie wzorcowe użycie tej maszynerii.
