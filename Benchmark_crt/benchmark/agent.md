# Port algorytmu "fuzzy agresywny + model adaptacyjny + przeszukiwanie" na ESP8266 (C++)

## Dla kogo jest ten dokument

Jesteś agentem kodującym bez wcześniejszego kontekstu tego projektu. Ten dokument jest
SAMOWYSTARCZALNY - zawiera wszystkie wzory, stałe i decyzje projektowe potrzebne, żeby
zaimplementować algorytm od zera w C++ (Arduino framework) na mikrokontrolerze ESP8266,
bez dostępu do oryginalnego repozytorium Python.

**Zadanie**: zaimplementuj sterownik grzania szyny kolejowej (rozjazdu) opisany poniżej,
działający w pętli co **10 sekund**, na ESP8266.

## 1. Kontrakt wejścia/wyjścia (hardware)

### Wejścia, odczytywane raz na cykl (10s):

| Sygnał | Źródło | Zakres | Uwaga |
|---|---|---|---|
| `hrt_temp` | czujnik fizyczny, szyna OGRZEWANA | °C, realistycznie -20..45 | GŁÓWNY czujnik sterowany |
| `crt_temp` | czujnik fizyczny, szyna NIEOGRZEWANA (zimna) | °C, realistycznie -20..40 | referencja "co by było bez grzania" |
| `at_temp` | zewnętrzny (czujnik lokalny lub inne źródło - nieistotne dla algorytmu) | -20..40°C | temperatura powietrza |
| `opad_pct` | zewnętrzny | 0-100% | **intensywność** opadu (0%=brak, 100%=maksymalny) - patrz §2 jak to mapować |
| `wiatr_ms` | zewnętrzny | 0-30 m/s | obecnie NIEUŻYWANY przez logikę decyzyjną (algorytm go nie konsumuje) - odczytuj i loguj, nie trzeba nic z nim robić |
| `wilgotnosc_pct` | zewnętrzny | 0-100% | obecnie NIEUŻYWANY przez logikę decyzyjną - jak wyżej |

Implementacja ACQUIZYCJI tych 6 wartości (lokalne czujniki I2C/ADC vs WiFi/HTTP do innego
modułu) jest POZA zakresem tego dokumentu - napisz funkcję `WejsciaCzujnikow odczytaj_wejscia()`
jako czarną skrzynkę zwracającą te 6 floatów; resztę algorytmu podłącz do NIEJ, nie do
konkretnego sterownika sprzętowego.

### Wyjście:

`moc_procent` (float, 0.0-100.0) - sterowanie przekaźnikiem/triakiem grzałki szyny (np. przez
PWM albo time-proportioning przekaźnika).

### Ograniczenia platformy, które MUSZĄ wpłynąć na implementację

- **Brak RTC/NTP** - algorytm NIE MA dostępu do prawdziwego czasu zegarowego (godzina dnia,
  dzień roku). Oryginalny algorytm (Python) miał term słoneczny (`proxy_slonca`, funkcja
  godziny+dnia roku) w modelu obiektu - **USUŃ GO CAŁKOWICIEM** (patrz §4.1, model RLS ma tu
  tylko 2 parametry `(a,b)`, nie 3). To jedyna świadoma redukcja dokładności - wszystko inne
  jest portowane 1:1.
- **Brak zegara = brak PROGNOZY opadu w przód.** Oryginał miał statystyczny klasyfikator
  przewidujący przyszłą intensywność opadu z prognozy temperatury. Na tym sprzęcie NIE MA
  skąd wziąć prognozy przyszłości - **ZAŁOŻENIE: intensywność opadu w horyzoncie 2h = ostatni
  odczyt `opad_pct`, powtórzony na każdy z 8 przyszłych bloków** (persystencja). To jest
  świadome uproszczenie, zgodne z tym, jak oryginał i tak zachowywał się przy najprostszej
  konfiguracji (`persistence_steps=1`).
- Cykl czasu liczony przez `millis()`/licznik iteracji, NIE przez wall-clock - wszystkie
  bufory historii poniżej indeksowane są numerem cyklu (uint32_t), nie znacznikiem czasu.
- Preferuj `float` (jednoprecyzyjny) - ESP8266 nie ma FPU dla `double`, `double` jest
  programowo emulowany i WOLNY. Wszystkie wzory niżej działają dobrze na `float`.
- Unikaj alokacji na stercie w pętli głównej (`String`, `new`, `std::vector::push_back` w
  gorącej ścieżce) - użyj tablic o STAŁYM rozmiarze (patrz §6, budżet pamięci).
- Brak numpy/scipy - WSZYSTKIE wzory niżej są rozpisane jawnie, skalarnie (bez bibliotek
  macierzowych) - stan Kalmana/RLS/modeli blokowych jest tu co najwyżej 2-3 skalary, nie
  potrzeba `Eigen` ani podobnych.

## 2. Mapowanie `opad_pct` (0-100%) na wewnętrzne pojęcia algorytmu

Algorytm wewnętrznie rozróżnia tylko: **czy pada** (bool) i, w module przeszukiwania,
"intensywność" 0-3 (int). Mapowanie:

```cpp
bool jest_opad(float opad_pct) {
    return opad_pct > 5.0f;   // próg szumu czujnika - dostrój empirycznie na realnym sprzęcie
}

int intensywnosc_opadu_0_3(float opad_pct) {
    if (opad_pct <= 5.0f)  return 0;
    if (opad_pct <= 35.0f) return 1;
    if (opad_pct <= 70.0f) return 2;
    return 3;
}
```

Algorytm NIE rozróżnia deszczu od śniegu przez osobny czujnik - rozróżnienie "marznący
deszcz vs śnieg" robione jest WYŁĄCZNIE przez temperaturę (patrz §4.3, priorytet 1 vs 2):
jeśli `jest_opad() && (crt_temp <= 1.0 || at_temp <= 1.0)` → traktuj jako marznący
deszcz/oblodzenie (priorytet 1, najpoważniejszy); jeśli `jest_opad()` i chłodniej/bez tego
warunku → traktuj jako śnieg (priorytet 2).

## 3. Przegląd architektury (pipeline na każdy cykl 10s)

```
odczytaj_wejscia()
  │
  ├─► [A] RLS: aktualizuj (a,b) z ostatniej obserwacji, zwróć bieżące (a,b)
  │
  ├─► [B] Bufory historii AT/CRT (co 15 min = bin 90 cykli) → Kalman AT (poziom+trend)
  │        → prognoza AT (8×15min) → fizyczny Kalman CRT (model wiatru/pogody) → forecast_crt[8]
  │
  ├─► [C] Kaskada decyzji (_evaluate_risk_setpoint): priorytety 1-4 → target_temp, need_heat
  │
  ├─► [D] Jeśli need_heat i NOWY blok 15-min: PRZESZUKIWANIE momentu załączenia
  │        (9 kandydatów, model blokowy FOPDT z (a,b)) → dozwolone_w_bloku (bool)
  │
  ├─► [E] Jeśli need_heat && dozwolone_w_bloku:
  │        blad_T = target_temp - hrt_temp
  │        korekta = RLS-owa amplifikacja błędu (z `a`)
  │        wynik_fuzzy = silnik_FL1(blad_T * korekta, hrt_temp, jest_opad)
  │        mnoznik = ocena_energia_ryzyko(...)   (narastająca/zanikająca waga)
  │        moc = klamra(wynik_fuzzy * mnoznik)
  │     inaczej: moc = 0
  │
  └─► [F] zapamiętaj regresor RLS na następny cykl; wystaw moc_procent
```

Fuzzy (E) ZAWSZE decyduje ILE grzać. Przeszukiwanie (D) decyduje TYLKO, czy w TYM bloku
15-minutowym wolno w ogóle grzać, czy lepiej odłożyć decyzję o maksymalnie 7 bloków (105 min)
w przód albo wcale nie grzać w tym horyzoncie.

## 4. Szczegóły matematyczne

### 4.1 Model obiektu RLS (2 parametry, bez termu słonecznego)

Model (jeden krok, 10s):
```
(HRT[k] - HRT[k-1]) / dt = a * moc_frac[k-1] + b * (AT[k-1] - HRT[k-1])
  a = wzmocnienie grzałki [°C/s na jednostkę mocy 0..1]
  b = współczynnik relaksacji do pogody [1/s]
```

Stan: `theta = [a, b]` (wektor 2), `P` (macierz 2x2 kowariancji).

Priory startowe: `a0 = 0.04560237773280743`, `b0 = 0.0008921286974724391`
(`K=a0/b0≈51.1°C`, `T1=1/b0≈1121s` - to są WARTOŚCI DOMYŚLNE Z SYMULACJI, podstaw je jako
priory startowe, ale oczekuj, że na REALNYM sprzęcie będą inne - RLS i tak je szybko
doadaptuje, byleby `lam` (patrz niżej) było <1).

Stałe:
```cpp
const float A0_DOMYSLNE = 0.04560237773280743f;
const float B0_DOMYSLNE = 0.0008921286974724391f;
const float A_MIN = 1e-4f;
const float LAMBDA_ZAPOMINANIA = 0.999f;   // <1: model "zapomina" stare dane
float P[2][2] = {{10.0f, 0.0f}, {0.0f, 1e-3f}};  // P0_diag startowe
const float P_RESET_MNOZNIK = 100.0f;      // covariance resetting (patrz niżej)
```

Co krok (PRZED obliczeniem decyzji tego kroku, z regresora ZAPAMIĘTANEGO na końcu
poprzedniego kroku):

```cpp
// Wejście: poprzedni regresor phi=[moc_frac_poprz, at_poprz-hrt_poprz], poprzednie hrt, dt (sekundy, = 10.0 zwykle)
float y = (hrt_teraz - hrt_poprzednie) / dt;
float Pphi0 = P[0][0]*phi[0] + P[0][1]*phi[1];
float Pphi1 = P[1][0]*phi[0] + P[1][1]*phi[1];
float mianownik = LAMBDA_ZAPOMINANIA + phi[0]*Pphi0 + phi[1]*Pphi1;
float K0 = Pphi0 / mianownik;
float K1 = Pphi1 / mianownik;
float blad_predykcji = y - (theta[0]*phi[0] + theta[1]*phi[1]);
theta[0] += K0 * blad_predykcji;
theta[1] += K1 * blad_predykcji;

// P = (P - outer(K,Pphi)) / lambda, potem symetryzacja
float P00n = (P[0][0] - K0*Pphi0) / LAMBDA_ZAPOMINANIA;
float P01n = (P[0][1] - K0*Pphi1) / LAMBDA_ZAPOMINANIA;
float P10n = (P[1][0] - K1*Pphi0) / LAMBDA_ZAPOMINANIA;
float P11n = (P[1][1] - K1*Pphi1) / LAMBDA_ZAPOMINANIA;
P[0][0] = P00n; P[1][1] = P11n;
P[0][1] = P[1][0] = (P01n + P10n) / 2.0f;  // symetryzacja

// covariance resetting (zapobiega rozjazdowi wariancji przy braku wzbudzenia)
if (P[0][0] > 10.0f*P_RESET_MNOZNIK || P[1][1] > 1e-3f*P_RESET_MNOZNIK) {
    P[0][0] = 10.0f; P[0][1] = P[1][0] = 0.0f; P[1][1] = 1e-3f;
}

theta[0] = max(theta[0], A_MIN);
theta[1] = max(theta[1], 0.0f);
```

**WAŻNE**: pomiń ten update na SAMYM PIERWSZYM cyklu (nie ma jeszcze poprzedniego regresora) -
i pomiń go też, gdy `phi[0]^2+phi[1]^2 < 1e-6` (regresor "martwy", bez tego sprawdzenia P
może wybuchnąć numerycznie przy braku wzbudzenia).

Na KOŃCU każdego cyklu zapamiętaj regresor na następny:
```cpp
phi_nastepny[0] = moc_procent / 100.0f;
phi_nastepny[1] = at_temp - hrt_temp;
hrt_poprzednie = hrt_temp;
```

### 4.2 Prognoza pogody (Kalman poziom+trend, dla AT)

Bufor kroczący: 36 ostatnich średnich 15-minutowych odczytów AT (bin = 90 cykli po 10s).
Trzymaj `float historia_at[36]` jako bufor kołowy + licznik ile wypełnione.

Filtr (zasilany CAŁĄ dostępną historią - do 36 punktów - od zera przy KAŻDYM odświeżeniu;
odświeżaj NIE częściej niż co 5 minut, żeby nie przeliczać tego co cykl):

```cpp
// Wejście: values[] (do 36 punktów), n = ich liczba
float level, trend;
if (n == 1) { level = values[0]; trend = 0.0f; }
else        { level = values[n-1]; trend = values[n-1] - values[n-2]; }
float p00 = 1.0f, p01 = 0.0f, p11 = 1.0f;
const float Q = 0.05f, R = 0.25f;  // PROCESS_VARIANCE, MEASUREMENT_VARIANCE

for (int i = 0; i < n; i++) {
    float level_pred = level + trend;
    float trend_pred = trend;
    float p00_pred = p00 + 2.0f*p01 + p11 + Q;
    float p01_pred = p01 + p11;
    float p11_pred = p11 + Q;

    float innovation = values[i] - level_pred;
    float s = p00_pred + R;
    float k0 = p00_pred / s;
    float k1 = p01_pred / s;

    level = level_pred + k0*innovation;
    trend = trend_pred + k1*innovation;
    p00 = (1.0f-k0)*p00_pred;
    p01 = (1.0f-k0)*p01_pred;
    p11 = p11_pred - k1*p01_pred;
}

// Prognoza 8 krokow (2h, po 15 min)
float forecast_at[8];
for (int j = 0; j < 8; j++) {
    level = level + trend;
    forecast_at[j] = level;
    p00 = p00 + 2.0f*p01 + p11 + Q;
    p01 = p01 + p11;
    p11 = p11 + Q;
}
```

### 4.3 Prognoza CRT (fizyczny Kalman, 1-stanowy)

Transmitancja pogodowa AT→CRT (ZAŁOŻONA, zmierzona na realnych danych w oryginalnym
projekcie - użyj jako punkt startowy, dostrój na docelowym torze jeśli masz możliwość
pomiaru): `K_W_CRT=0.9866`, `T1_W_CRT=5145.5s`, `TZ_W_CRT=1321.4s` (forma
`G(s)=K(Tz*s+1)/(T1*s+1)`).

Dyskretny model (ZOH, dt=900s=15min, bo ten blok jest liczony w rozdzielczości bloku, NIE co
10s - buduj go RAZ, stałe):
```cpp
const float K_W_CRT = 0.9866f, T1_W_CRT = 5145.5f, TZ_W_CRT = 1321.4f;
const float D_ff = K_W_CRT * TZ_W_CRT / T1_W_CRT;
const float c1  = K_W_CRT * (T1_W_CRT - TZ_W_CRT) / T1_W_CRT;
const float Ac = -1.0f / T1_W_CRT, Bc = 1.0f / T1_W_CRT;
const float Ad_crt = expf(Ac * 900.0f);
const float Bd_crt = (Ad_crt - 1.0f) / Ac * Bc;
// C = c1, D = D_ff (skalary, stan 1D)
```

Przebieg Kalmana (1-stanowy, skalarny - P, K, S to floaty, nie macierze) PO CAŁEJ dostępnej
historii (AT,CRT) binów 15-minutowych (ta sama historia co §4.2, plus analogiczny bufor na CRT):
```cpp
float x = 0.0f, P_crt = 1.0f;
const float Q_crt = 1e-2f, R_crt = 1e-2f;
for (int i = 0; i < n; i++) {
    // predykcja
    x = Ad_crt * x + Bd_crt * historia_at[i];
    P_crt = Ad_crt*Ad_crt*P_crt + Q_crt;
    // korekta (pomiar: prawdziwy CRT)
    float y_pred = c1*x + D_ff*historia_at[i];
    float innow = historia_crt[i] - y_pred;
    float S = c1*c1*P_crt + R_crt;
    float Kk = c1*P_crt / S;
    x = x + Kk*innow;
    P_crt = (1.0f - Kk*c1) * P_crt;
}
// Prognoza w przód, napędzana prognozą AT z §4.2 (NIE prawdziwym AT - nie znamy przyszłości)
float forecast_crt_pogoda[8];
for (int j = 0; j < 8; j++) {
    forecast_crt_pogoda[j] = c1*x + D_ff*forecast_at[j];
    x = Ad_crt*x + Bd_crt*forecast_at[j];
}
```

Jeśli historii jest mniej niż 2 punkty - zwróć `forecast_at[]` jako przybliżenie
(`forecast_crt_pogoda[j] = forecast_at[j]`) i NIE wykonuj przeszukiwania (§4.6) w tym cyklu
(brak gotowej prognozy = bezpieczny fallback, grzej normalnie wg samej kaskady decyzji).

**UWAGA**: oryginał dodawał do tego jeszcze wkład "cyfrowego bliźniaka grzania→CRT" (osobny,
bardzo słaby/wolny kanał - założone stałe, nie identyfikowane). **DLA TEGO PORTU POMIJAMY TO**
- wpływ jest minimalny (kanał z definicji "bardzo słaby i wolny") i niewarte dodatkowej
złożoności na mikrokontrolerze. `forecast_crt[] = forecast_crt_pogoda[]` wystarczy.

### 4.4 Kaskada decyzji (target temperature + need_heat)

Oblicz `snow_mm` (estymowana zalegająca pokrywa, bilans masy - TY, nie prawdziwy czujnik):
```cpp
// Stan instancji: snieg_estymowany_mm (float, start 0.0)
const float SNIEG_TOPNIENIE_MM_S_NA_C = 0.001f;
float snow_rate_mm_s = jest_opad(opad_pct) && at_temp <= 1.0f ? /* przelicz opad_pct na mm/s - patrz uwaga niżej */ 0.0f : 0.0f;
float przyrost = snow_rate_mm_s * dt;              // dt = 10.0 (sekundy)
float ubytek = SNIEG_TOPNIENIE_MM_S_NA_C * fmaxf(crt_temp, 0.0f) * dt;  // topnienie liczone z CRT
snieg_estymowany_mm = fmaxf(0.0f, snieg_estymowany_mm + przyrost - ubytek);
```
**UWAGA WAŻNA**: oryginał miał osobny czujnik intensywności opadu w mm/s - Ty masz tylko
`opad_pct` (0-100%). Na starcie implementacji przyjmij liniowe przeliczenie
`snow_rate_mm_s = (opad_pct/100.0f) * MAX_SNOW_RATE_MM_S` z `MAX_SNOW_RATE_MM_S` jako
hiperparametr do skalibrowania na realnym czujniku (np. 0.001-0.005 mm/s dla intensywnego
opadu - dostrój empirycznie, to nie jest wartość z oryginalnego projektu, bo oryginał nie
miał czujnika procentowego).

Stałe kaskady:
```cpp
const float RISK_FREEZING_RAIN_TARGET_C = 3.0f;
const float RISK_HRT_FLOOR_TRIGGER_C = -8.0f;
const float RISK_HRT_FLOOR_TARGET_C = -5.0f;
const float RISK_FORECAST_COLD_TRIGGER_C = -12.0f;
const float HRT_ON_PRECIP = 2.0f;
const float HRT_ON_DRY = -5.0f;
const float AT_LOW_FREEZE = -5.0f;
const float RISK_SNOW_LINGER_THRESHOLD_MM = 5.0f;
const float RISK_SNOW_PENALTY_PER_MM_C = 0.0073f;   // 0.05*0.146 (R_CRT_HRT)
const float RISK_SNOW_PENALTY_MAX_C = 0.88f;        // 6.0*0.146
```

Priorytety (sprawdzane W TEJ KOLEJNOŚCI, pierwszy spełniony wygrywa):

1. **Marznący deszcz**: `jest_opad(opad_pct) && (crt_temp <= 1.0f || at_temp <= 1.0f)` →
   `need_heat=true`, `target = RISK_FREEZING_RAIN_TARGET_C` (3.0°C).
2. **Śnieg / zalegająca pokrywa**: `jest_opad(opad_pct) || snieg_estymowany_mm > RISK_SNOW_LINGER_THRESHOLD_MM`
   → jeśli `forecast_crt[0] > 0.0f && forecast_crt[1] > 0.0f` (prognoza pokazuje naturalne
   ocieplenie CRT w ~30 min) **i** `snieg_estymowany_mm <= RISK_SNOW_LINGER_THRESHOLD_MM` →
   `need_heat=false`, `target=crt_temp` (poczekaj na naturalny zanik). Inaczej:
   `need_heat=true`, `penalty = min(snieg_estymowany_mm * RISK_SNOW_PENALTY_PER_MM_C, RISK_SNOW_PENALTY_MAX_C)`,
   `target = HRT_ON_PRECIP + penalty`.
3. **Ochrona przed floor**: `crt_temp <= RISK_HRT_FLOOR_TRIGGER_C || min(forecast_crt[0..7]) <= RISK_FORECAST_COLD_TRIGGER_C`
   → `need_heat=true`, `target = RISK_HRT_FLOOR_TARGET_C` (-5.0°C).
4. **Suchy mróz**: `at_temp <= AT_LOW_FREEZE` → `need_heat=true`, `target = HRT_ON_DRY` (-5.0°C).
5. **Inaczej**: `need_heat=false`, `target=crt_temp`.

Zapisz również `poziom_ryzyka` (int 0-4, do §4.6/§4.7): 4=priorytet1, 3=priorytet2, 2=priorytet3,
1=priorytet4, 0=brak (priorytet 5).

**Pominięty w tym porcie priorytet "2b" (wyprzedzające grzanie na prognozę nadchodzącego
frontu)** - wymagał osobnego statystycznego klasyfikatora opadu, którego nie masz bez
prognozy. Jeśli chcesz go dodać później: `jest_opad()` dawałby wtedy wyzwolenie z
wyprzedzeniem - ale bez prognozy przyszłości i tak nie masz z czego go zbudować sensownie na
tym sprzęcie. Priorytety 1-4 wyżej są kompletne i samodzielne.

### 4.5 Silnik fuzzy (FL1, próg "agresywny")

Stałe tieru AGRESYWNY (POPRAWIONE - użyj TYCH wartości, nie oryginalnych nieskorygowanych):
```cpp
const float PROG_CHLODNO = 1.5f;
const float PROG_MROZNO = 3.5f;
const float PROG_LODOWATO_DOLNY = -9.0f;   // POPRAWIONY (oryginalny -12.0 miał błędny kierunek)
const float PROG_LODOWATO_GORNY = -6.0f;   // POPRAWIONY (oryginalny -8.0)
const float MOC_LOW = 50.0f;
const float MOC_MED = 85.0f;
const float MOC_OFF = 0.0f;
const float MOC_HIGH = 100.0f;
```

Funkcje przynależności:
```cpp
float rampa_rosnaca(float x, float x0, float x1) {
    if (x <= x0) return 0.0f;
    if (x >= x1) return 1.0f;
    return (x - x0) / (x1 - x0);
}
float rampa_malejaca(float x, float x0, float x1) {
    if (x <= x0) return 1.0f;
    if (x >= x1) return 0.0f;
    return 1.0f - (x - x0) / (x1 - x0);
}
float trojkat(float x, float x0, float xs, float x1) {
    if (x <= x0 || x >= x1) return 0.0f;
    if (x == xs) return 1.0f;
    if (x < xs) return (x - x0) / (xs - x0);
    return 1.0f - (x - xs) / (x1 - xs);
}
```

Wnioskowanie (Sugeno, 7 reguł; `blad_T = target - hrt_temp`, już przeskalowany korektą - §4.5b):
```cpp
float wnioskowanie_fl1(float blad_T, float hrt, bool jest_opad) {
    if (hrt >= 15.0f) return 0.0f;   // bezwzględne odcięcie - za ciepło, by grzać

    float t_ok      = rampa_malejaca(blad_T, 0.0f, PROG_CHLODNO);
    float t_chlodno = trojkat(blad_T, 0.0f, PROG_CHLODNO, PROG_MROZNO);
    float t_mrozno  = rampa_rosnaca(blad_T, PROG_CHLODNO, PROG_MROZNO);
    float t_lodowato = rampa_malejaca(hrt, PROG_LODOWATO_DOLNY, PROG_LODOWATO_GORNY);
    float t_goraco   = rampa_rosnaca(hrt, 15.0f, 20.0f);
    float opad_a = jest_opad ? 1.0f : 0.0f;
    float opad_b = jest_opad ? 0.0f : 1.0f;

    float r1 = t_ok;
    float r2 = fminf(t_chlodno, opad_b);
    float r3 = fminf(t_chlodno, opad_a);
    float r4 = fminf(t_mrozno, opad_b);
    float r5 = fminf(t_mrozno, opad_a);
    float r6 = t_lodowato;
    float r_goraco = t_goraco;

    float licznik = r1*MOC_OFF + r2*MOC_OFF + r3*MOC_MED + r4*MOC_LOW + r5*MOC_HIGH + r6*MOC_HIGH + r_goraco*MOC_OFF;
    float mianownik = r1+r2+r3+r4+r5+r6+r_goraco;
    if (mianownik < 1e-9f) return 0.0f;
    return licznik / mianownik;
}

float klamra_fl1(float wynik) {
    if (wynik < 10.0f) return 0.0f;
    if (wynik > 90.0f) return 100.0f;
    return wynik;
}
```

(Legenda reguł: r1=OK→OFF, r2=chłodno+susza→OFF, r3=chłodno+opad→MED, r4=mróz+susza→LOW,
r5=mróz+opad→HIGH, r6=lodowato (podłoga bezpieczeństwa niezależna od opadu)→HIGH,
r_goraco=zbyt ciepło→OFF.)

### 4.5b Korekta RLS błędu wejściowego

```cpp
const float KOREKTA_MIN = 1.0f, KOREKTA_MAX = 2.0f;
float korekta = fminf(KOREKTA_MAX, fmaxf(KOREKTA_MIN, A0_DOMYSLNE / fmaxf(theta[0], A_MIN)));
float blad_T_efektywny = (target - hrt_temp) * korekta;
float wynik = wnioskowanie_fl1(blad_T_efektywny, hrt_temp, jest_opad(opad_pct));
```
Korekta jest JEDNOSTRONNA (tylko wzmacnia błąd, nigdy go nie rozluźnia) - jeśli `theta[0]`
(estymowane `a`, wzmocnienie grzałki) wychodzi SŁABSZE niż założone `A0_DOMYSLNE`, błąd
wygląda bardziej urgentny (silniejsza reakcja); jeśli silniejsze - korekta=1.0 (bez zmiany,
NIE rozluźniamy reakcji nigdy, to jest świadome, zweryfikowane empirycznie zabezpieczenie).

### 4.6 Mnożnik energia/ryzyko (anti-plateau)

Stan instancji: `waga_ryzyka` (float, start 1.0), `poziom_min_epizodu` (int, start 0).

Stałe wariantu "MOCNY_PLUS" (wybranego jako produkcyjny po pełnej walidacji 30-dniowej):
```cpp
const float KROK = 0.30f;
const float LIMIT_WAGI = 6.0f;
const float MNOZNIK_MIN = 0.2f;
const float MNOZNIK_MAX = 2.5f;
const float RYZYKO_SKALA_C = 10.0f;
const float WAGA_START = 1.0f;
const float WAGA_ENERGII = 1.0f;  // kotwica, NIE narasta
```

```cpp
float ocena_energia_ryzyko(int poziom_ryzyka, float deficyt_prognozy_c, float wynik_fuzzy_pct) {
    if (poziom_ryzyka == 0) {
        waga_ryzyka = fmaxf(WAGA_START, waga_ryzyka - KROK);
        poziom_min_epizodu = 0;
    } else if (poziom_ryzyka > poziom_min_epizodu) {
        waga_ryzyka = fminf(LIMIT_WAGI, waga_ryzyka + KROK);
        poziom_min_epizodu = poziom_ryzyka;
    } else if (poziom_ryzyka < poziom_min_epizodu) {
        waga_ryzyka = fmaxf(WAGA_START, waga_ryzyka - KROK);
        poziom_min_epizodu = poziom_ryzyka;
    }
    // else: płasko w trakcie epizodu -> waga bez zmian (to jest POPRAWKA przeciw "zapłotowaniu" -
    // bez tego, trwały (ale nie narastający) stan ryzyka pompowałby wagę do limitu w ~2 minuty)

    float ryzyko_norm = fminf(1.0f, fmaxf(0.0f, deficyt_prognozy_c / RYZYKO_SKALA_C));
    float energia_norm = fminf(1.0f, fmaxf(0.0f, wynik_fuzzy_pct / 100.0f));
    float suma_wag = waga_ryzyka + WAGA_ENERGII;
    float wplyw = (waga_ryzyka*ryzyko_norm - WAGA_ENERGII*energia_norm) / suma_wag;
    float mnoznik = 1.0f + wplyw;
    return fminf(MNOZNIK_MAX, fmaxf(MNOZNIK_MIN, mnoznik));
}
```
Wołaj to NA KAŻDYM cyklu (nawet gdy `need_heat=false` lub przeszukiwanie zablokowało grzanie w
tym bloku - wtedy z `wynik_fuzzy_pct=0.0f`) - waga musi ewoluować niezależnie od tego, czy
faktycznie grzejemy, żeby łagodny zanik działał poprawnie.

`deficyt_prognozy_c = fmaxf(0.0f, target - fminf(forecast_crt[0..7]))` (deficyt najgorszego
punktu prognozy 2h względem celu).

Finalna moc: `moc_procent = klamra_fl1(wynik * mnoznik)`.

### 4.7 Przeszukiwanie momentu załączenia (raz na blok 15-min)

Uruchamiaj TYLKO gdy `need_heat==true` I wejdziemy w NOWY blok 15-minutowy (licznik cykli
`cykl / 90 != ostatni_zapamietany_blok`).

**Model blokowy FOPDT z żywego (a,b)** (dyskretyzacja ZOH w ZAMKNIĘTEJ FORMIE - NIE potrzeba
scipy, to jest analityczny wzór dla pierwszego rzędu):
```cpp
float b_bezp = fmaxf(theta[1], 1e-6f);
float K = theta[0] / b_bezp;
float T1 = 1.0f / b_bezp;
float A_blok = expf(-900.0f / T1);           // dt=900s (15 min)
float B_blok = K * (1.0f - A_blok);
// C_blok = 1.0, D_blok = 0.0 (wyjście = stan bezpośrednio)
```

**Stan startowy** (analityczny, z REALNYCH bieżących odczytów - bez pamiętanego stanu
między wywołaniami):
```cpp
float y0 = hrt_temp - crt_temp;   // realny "nadmiar" HRT nad nieogrzewaną szyną TERAZ
float x0 = y0;                     // C_blok=1.0, D_blok=0.0 -> x0 = y0 bezpośrednio
```

**9 kandydatów** (`blok_startowy` = 0..8; 8 oznacza "wcale w tym horyzoncie"):
```cpp
float najlepszy_koszt = INFINITY;
int najlepszy_blok = 0;
for (int blok_startowy = 0; blok_startowy <= 8; blok_startowy++) {
    float x = x0;
    float moc_blokow[8];
    float hrt_pred_blokow[8];
    // KOPIA stanu oceny energia/ryzyko - próbna symulacja NIE MOŻE zmieniać prawdziwego stanu!
    float waga_klon = waga_ryzyka;
    int poziom_min_klon = poziom_min_epizodu;

    for (int k = 0; k < 8; k++) {
        float hrt_est = forecast_crt[k] + x;   // y na POCZĄTEK bloku k (stan SPRZED przesunięcia)
        float moc_pct;
        if (k < blok_startowy) {
            moc_pct = 0.0f;
        } else {
            bool opad_blok = intensywnosc_opadu[k] > 0;  // persystencja biezacego odczytu, patrz §1
            float blad_T = (target - hrt_est) * korekta;
            float wynik = wnioskowanie_fl1(blad_T, hrt_est, opad_blok);
            // mnoznik energia/ryzyko na KLONIE wagi (NIE self.waga_ryzyka) - uzyj tej samej
            // logiki co w §4.6, ale operujac na waga_klon/poziom_min_klon lokalnie
            float deficyt = fmaxf(0.0f, target - hrt_est);
            float mnoznik = ocena_energia_ryzyko_na_klonie(&waga_klon, &poziom_min_klon, poziom_ryzyka, deficyt, wynik);
            moc_pct = klamra_fl1(wynik * mnoznik);
        }
        moc_blokow[k] = moc_pct;
        hrt_pred_blokow[k] = hrt_est;
        x = A_blok * x + B_blok * (moc_pct / 100.0f);
    }

    float energia = 0.0f, kara = 0.0f;
    for (int k = 0; k < 8; k++) {
        energia += moc_blokow[k] * moc_blokow[k];
        float deficyt = fmaxf(0.0f, target - hrt_pred_blokow[k]);
        kara += deficyt * deficyt;
    }
    float koszt = 0.01f * energia + 20.0f * kara;   // MPC_WAGA_ENERGIA=0.01, MPC_WAGA_BEZPIECZENSTWO=20.0

    if (koszt < najlepszy_koszt) { najlepszy_koszt = koszt; najlepszy_blok = blok_startowy; }
}
dozwolone_grzanie_w_bloku = (najlepszy_blok == 0);
```

`ocena_energia_ryzyko_na_klonie` = DOKŁADNIE ta sama logika jak §4.6, ale operuje na
WSKAŹNIKACH do lokalnych kopii (`waga_klon`, `poziom_min_klon`), nie na stanie instancji -
napisz ją jako wariant przyjmujący `float* waga`, `int* poziom_min` jako parametry, wywoływany
z obu miejsc (prawdziwy krok §4.6 przez wskaźniki na pola instancji, przeszukiwanie §4.7 przez
wskaźniki na lokalne zmienne tymczasowe).

**BEZPIECZEŃSTWO**: brak specjalnej reguły omijającej przeszukiwanie dla priorytetu 1
(marznący deszcz) - severity wchodzi do kosztu przez WYŻSZY `target` (3.0°C vs -5.0°C dla
suchego mrozu) i przez `intensywnosc_opadu[]`, więc scenariusze "czekaj" dla poważnych
zagrożeń same wychodzą kosztowo gorsze. NIE dodawaj hardkodowanego wyjątku - to świadoma
decyzja projektowa, zweryfikowana w symulacji.

Jeśli prognoza (§4.3) nie jest jeszcze gotowa (mniej niż 2 punkty historii) - POMIJAJ
przeszukiwanie całkowicie, `dozwolone_grzanie_w_bloku = true` (bezpieczny fallback, grzej
normalnie wg kaskady z §4.4).

## 5. Rozgrzewka startowa (ZAMIAST oryginalnego autotestu SOPDT)

Oryginał (Python/symulacja) robił pełny nieliniowy fit modelu SOPDT (K,T1,T2,L) z odpowiedzi
skokowej - **to jest NIEPOTRZEBNE na tym porcie i POMIJAMY TO CAŁKOWICIE**: zweryfikowano, że
ten algorytm (fuzzy + model_adaptacyjny) i tak NIE konsumuje wyniku tej identyfikacji w swojej
logice decyzyjnej - jedyny model, który faktycznie wpływa na decyzje, to RLS (§4.1), który i
tak się uczy żywo od pierwszego cyklu.

Zamiast tego, na starcie:
```cpp
// Pierwsze N cykli (np. 60 cykli = 10 minut) - wymuszaj 100% moc, żeby dać RLS
// pierwsze, informatywne punkty danych (regresor z prawdziwym sygnałem grzania, nie szumem).
if (cykl_numer < 60) {
    moc_procent = 100.0f;
    // ALE wciąż aktualizuj RLS (§4.1) normalnie z tej obserwacji - to daje mu "za darmo"
    // szybki start identyfikacji, bez żadnego osobnego fitu.
} else {
    // normalna logika decyzyjna (§4.3-4.7)
}
```
To jest znacznie prostsze niż oryginał i - jak wyżej uzasadnione - nie traci niczego, czego
ten konkretny algorytm faktycznie używa.

## 6. Budżet pamięci (orientacyjny, ESP8266 ~50KB wolnego RAM typowo)

| Struktura | Rozmiar |
|---|---|
| Bufor historii AT (36 × float) | 144 B |
| Bufor historii CRT (36 × float) | 144 B |
| RLS: theta(2) + P(2×2) | 24 B |
| Stan modelu CRT Kalman (x, P - 2 floaty) | 8 B |
| Stan oceny energia/ryzyko (waga, poziom_min) | 8 B |
| Przeszukiwanie: tablice tymczasowe (8×float ×2, na stosie, per iteracja kandydata) | ~64 B (stos, nie trwałe) |
| **SUMA trwałych danych algorytmu** | **~350 B** |

Zostaje mnóstwo zapasu na stos WiFi/TCP itp. - ten algorytm NIE jest ograniczeniem pamięciowym
na ESP8266, nawet w najbogatszej wersji (z przeszukiwaniem).

## 7. Sugerowana struktura plików C++

```
sterowanie.h/.cpp     - główna pętla (odczytaj_wejscia -> cykl_sterowania -> wystaw moc)
model_rls.h/.cpp       - §4.1
prognoza_kalman.h/.cpp - §4.2, §4.3
kaskada_decyzji.h/.cpp - §4.4
silnik_fuzzy.h/.cpp    - §4.5, §4.5b
energia_ryzyko.h/.cpp  - §4.6 (+ wariant "na klonie" używany przez przeszukiwanie)
przeszukiwanie.h/.cpp  - §4.7
```

## 8. Lista kontrolna walidacji (zanim wgrasz na prawdziwy sprzęt)

1. **Test jednostkowy silnika fuzzy** (§4.5): sprawdź tabelę wejście→wyjście dla kilku
   punktów (`blad_T=0, hrt=0, opad=false` → powinno dać 0; `blad_T=5, hrt=-5, opad=true` →
   powinno dać coś bliskiego HIGH=100; itp.) - porównaj z regułami w opisie.
2. **Test RLS na syntetycznych danych**: wygeneruj sztuczny ciąg (moc, AT, HRT) z ZNANYM
   `(a,b)` (symuluj `HRT[k]=HRT[k-1]+dt*(a*moc+b*(AT-HRT))`) i sprawdź, że RLS zbiega do tych
   samych `(a,b)` po kilkudziesięciu krokach.
3. **Test "anti-plateau"** (§4.6): podaj stały `poziom_ryzyka=2` na 100 kolejnych wywołań -
   `waga_ryzyka` powinna wzrosnąć RAZ (na przejściu 0→2) i dalej STAĆ, nie rosnąć do limitu.
4. **Test przeszukiwania** (§4.7): dla scenariusza "poważne narastające zagrożenie"
   (`forecast_crt` szybko spada poniżej `target`) `najlepszy_blok` powinien wyjść 0 (grzej
   teraz); dla "brak zagrożenia" (forecast daleko powyżej target) - wszystkie koszty powinny
   wyjść ~0 (remis, nieważne które `blok_startowy`).
5. Na sprzęcie: zweryfikuj najpierw SAMĄ akwizycję 6 wejść (zaloguj je przez Serial/WiFi przez
   kilka minut) PRZED podłączeniem wyjścia mocy do prawdziwego przekaźnika grzałki.
