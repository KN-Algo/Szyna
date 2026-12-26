# Jak to działa razem: model wewnątrz szyny, funkcja ryzyka, przeszukiwanie na bliźniakach, funkcje kary

Stan na 2026-12-22. Opisywany wariant:
`fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model_crt_zjawiska_kosztcrt`
(dalej: **sterownik**), z ustawieniami domyślnymi z 2026-12-22.

Notatka robocza do pisania rozdziału. Opis odpowiada kodowi w:
- `Algorytmy/funkcja_fuzzy_ryzyko_..._zjawiska_kosztcrt.py`,
- `Algorytmy/przeszukiwanie_momentu_zalaczenia.py` (`wybierz_plan_crt`),
- `Algorytmy/funkcja_ryzyka_wspolne.py` (`_evaluate_risk_setpoint`),
- `Algorytmy/model_obiektu_rls_e_zjawiska.py` i `Algorytmy/model_obiektu_crt_e.py`.

Uzasadnienie wyboru modeli (dlaczego nie model zidentyfikowany) jest w
[rozdzial_funkcja_ryzyka_modele.md](rozdzial_funkcja_ryzyka_modele.md), §2. Tu tego nie powtarzam.

---

## 0. Podział ról w jednym zdaniu na element

| Element | Pytanie, na które odpowiada | Wyjście |
|---|---|---|
| **Modele wewnątrz szyny** (bliźniaki) | Jaka będzie temperatura szyny za 15…120 min, jeśli zrobię X? | prognoza CRT (bez grzania), predyktor HRT (dla dowolnego planu mocy), szacunek śniegu na szynie |
| **Funkcja ryzyka** | Czy teraz jest zagrożenie i do jakiej temperatury trzeba grzać? | `need_heat`, cel T*, poziom ryzyka 0–4 |
| **Przeszukiwanie** | Kiedy zacząć, kiedy skończyć i jaką mocą grzać w najbliższych 2 h? | decyzja na bieżący blok 15 min: grzać / nie, poziom mocy |
| **Funkcja kosztu J** (w sterowniku) | Który plan jest najlepszy? | liczba dla każdego planu |
| **Kara bezpieczeństwa** (w symulatorze) | Jak bezpieczny był wynik naprawdę? | ocena po fakcie, °C·s |

Najważniejsze rozróżnienie: **J** jest *wewnątrz sterownika* i liczy się na prognozie. **Kara bezpieczeństwa** jest
*poza sterownikiem*, w symulatorze, i liczy się na „prawdziwej” szynie. Kształt J jest celowo zbliżony do kary
(te same progi, liniowo), ale sterownik nie widzi kary ani prawdziwego stanu.

---

## 1. Schemat przepływu (jeden krok sterowania, 10 s)

```mermaid
flowchart TD
    S[Czujniki: AT, CRT, HRT, opad, śnieg, punkt rosy<br/>+ zegar i współrzędne → wysokość słońca] --> M1
    S --> FR
    M1[Modele wewnątrz szyny<br/>1. bliźniak CRT: model E + RLS<br/>2. bliźniak HRT: model E + RLS + człony zjawisk<br/>3. licznik śniegu: bilans ciepła] --> P[Prognozy na 8 × 15 min<br/>AT z Kalmana, CRT bez grzania, opad 0–3]
    P --> FR[Funkcja ryzyka<br/>kaskada priorytetów 1–4]
    FR -->|need_heat, T*, poziom ryzyka| Q{Nowy blok 15 min<br/>albo need_heat właśnie się włączyło?}
    P --> Q
    Q -->|tak, i need_heat albo zagrożenie CRT w 2 h| PS[Przeszukiwanie: 109 planów<br/>start × stop × poziom mocy<br/>każdy symulowany na kopii bliźniaków]
    PS -->|plan o najmniejszym J| D[Decyzja na blok:<br/>grzać? jaką mocą?]
    Q -->|nie| D
    D --> F[Moc: regulator rozmyty fuzzy · mnożnik energia/ryzyko<br/>albo stały poziom 20 / 50 %]
    F --> M1
    F --> SIM[(Symulator: prawdziwa szyna<br/>G_W, G_S, G_H, G_HC + SnowClim)]
    SIM --> K[Kara bezpieczeństwa i energia<br/>ocena po fakcie]
```

---

## 2. Modele wewnątrz szyny

Sterownik ma trzy modele. Wszystkie są tanie (RLS, kilkanaście operacji na blok) i startują od zmierzonej
temperatury (poprawka offsetu), więc prognoza nie dryfuje od pomiaru.

### 2.1 Bliźniak szyny zimnej (CRT)

$$\mathrm{CRT}_{pogoda} = AT_f + a + b\cdot \mathrm{GHI}_f/100$$

- $AT_f$ i $\mathrm{GHI}_f$ to wejścia przez filtry I rzędu (τ = 100 min i 20 min, stałe z dopasowania offline).
- $a$ i $b$ są uczone RLS-em co 15 min (λ = 0,997 na blok).
- Uczy się na CRT zmierzonym **minus ślad grzania**, więc działa też przy ciągłym grzaniu.

Prognoza 2 h (8 × 15 min) dostaje:
- AT z prognozy Kalmana;
- GHI z geometrii słońca: 490·f·sin h + 363·sin h. Wysokość h jest znana z astronomii, a f to ułamek usłonecznienia
  z ostatniej godziny dziennej, trzymany stały;
- dodatek: zanikanie ciepła z już wydanej mocy, przez bliźniak grzanie→CRT (K_HC = 4,717 °C przy 100 %,
  T_HC = 4 h). To jest **założenie**, nie pomiar.

Wynik to `crt_bez_grzania[k]`: CRT na końcu bloku k, jeśli od teraz nie grzejemy.

### 2.2 Bliźniak szyny grzanej (HRT) z członami zjawisk

$$\mathrm{HRT} = AT_f + a + b\cdot \mathrm{GHI}_f/100 + \underbrace{[c_0 + (K + dK_z)\,P_f(t-d_z)]}_{\text{okno grzania}} + o_z$$

- Filtry mają τ = 130 / 10 / 40 min (AT / GHI / moc).
- Model ma dwa osobne RLS-y:
  - pogody ($a, b$), który uczy się poza oknem grzania;
  - grzania ($c_0, K$), który uczy się w oknie grzania, tylko przy wygładzonej mocy ≥ 0,3 kW. Po każdej aktualizacji
    K jest rzutowane do przedziału [0,5; 2]·K₀.
- **Człony zjawisk** z ∈ {śnieg, deszcz, marznący deszcz} są włączane, gdy sterownik widzi dane zjawisko (te same flagi
  co funkcja ryzyka):
  - opóźnienie grzania $d_z$ (bank kandydatów 0–60 min),
  - zmiana wzmocnienia $dK_z$ (część mocy idzie na topnienie),
  - przesunięcie $o_z$ (dodatkowe chłodzenie przez opad).

  W czasie zjawiska uczą się tylko człony, a model bazowy jest zamrożony. Człon jest używany w prognozie tylko wtedy,
  gdy rzeczywiście zmniejsza błąd (próg przydatności 0,8).
- Wystawia **predyktor**: kopię stanu, którą można przesuwać blok po bloku dla dowolnego planu mocy. Tego używa
  przeszukiwanie.
- Wystawia też **korektę uchybu** κ = clip(K₀/K, 1, 2) dla regulatora rozmytego.

### 2.3 Licznik śniegu na szynie (bilans ciepła)

Sterownik nie mierzy śniegu na szynie. Szacuje go z bilansu ciepła warstwy, na m² szyny:

$$q = h_k\cdot\max(\mathrm{HRT},0) + q_{opad}\cdot s\cdot[\mathrm{HRT}>0] + a_{ot}\cdot AT + (1-\alpha)\cdot \mathrm{GHI}$$

- h_k = 10 W/m²K (kontakt szyna–śnieg; założenie z literatury);
- q_opad = 100 W/m² na mm/h (ciepło na stopienie padającego śniegu);
- a_ot = 5 W/m²K (wymiana z powietrzem);
- albedo α = 0,8.

Ekwiwalent wodny rośnie o $s\cdot dt$ i maleje o $\max(0,q)\,dt/L_f$. Grubość = SWE / gęstość świeżego śniegu
(Anderson 1976).

Ten licznik daje dwie rzeczy:
- **cel HRT przy śniegu**: najniższą HRT, przy której bilans topi opad i to, co już leży (w 1 h), plus 1 °C zapasu.
  Obcięty do przedziału [cel funkcji ryzyka, 10 °C]. Patrz §3, priorytet 2;
- **prognozę pokrywy** w horyzoncie 2 h dla przeszukiwania i dla wyjątku „ocieplenie w 30 min”.

Znane ograniczenie: przy bezchmurnej nocy bilans zaniża straty (ok. 65 zamiast ok. 105 W/m²).

---

## 3. Funkcja ryzyka

Funkcja ryzyka jest wspólna dla całej rodziny. Ten wariant dodaje tylko korekty śniegowe. Liczy się co krok
z bieżących pomiarów i prognoz z §2. Kaskada priorytetów: pierwszy spełniony warunek wygrywa. Progi temperatury są
z kolumny CRT normy.

| Priorytet | Warunek | Cel T* | Poziom ryzyka |
|---|---|---|---|
| 1. marznący deszcz | opad i (CRT ≤ 1 °C lub AT ≤ 1 °C) | 3 °C | 4 |
| 2. śnieg | pada śnieg lub szacowana pokrywa > 5 mm | **z bilansu ciepła** (§2.3), co najmniej 2 °C, maks. 10 °C | 3 |
| 2b. nadchodzący front | AT lub CRT ≤ 2 °C i prognoza opadu w ciągu 30 min | 2 °C | 3 |
| 3. ochrona przed mrozem | CRT ≤ −8 °C lub min. prognozy CRT ≤ −12 °C | −5 °C | 2 |
| 4. suchy mróz | AT ≤ −5 °C | −5 °C | 1 |
| — | żaden | brak grzania | 0 |

Korekty śniegowe tego wariantu:
- **Wyjątek „ocieplenie w ~30 min”.** Gdy pada, pokrywa ≤ 5 mm, a prognoza CRT w 30 min > 0 °C, funkcja ryzyka mówi
  „nie grzej”. Sterownik sprawdza to bilansem: szyna = prognoza CRT − 1 °C. Jeśli pokrywa w 2 h przekroczyłaby 1 mm,
  wyjątek jest odrzucany i sterownik grzeje.
- **Potwierdzenie początku opadu.** Gdy szyna jest pusta (< 0,5 mm), opad trwa krócej niż 15 min, a prognoza opadu
  nie widzi go w następnym bloku, sterownik czeka. Ochrona przed mrozem (priorytety 3–4) działa dalej.

**Wyjście:** `need_heat`, cel T*, poziom ryzyka 0–4 i deficyt prognozy max(0, T* − min prognozy CRT). Funkcja ryzyka
mówi *czy* i *do ilu*. Nie mówi *kiedy* ani *jak mocno*: to robi przeszukiwanie.

---

## 4. Przeszukiwanie na bliźniakach

### 4.1 Kiedy

Przeszukiwanie uruchamia się na początku każdego bloku 15 min. Uruchamia się też w trakcie bloku, gdy `need_heat`
właśnie się włączyło (bez tego nagły marznący deszcz czekałby do 15 min). Warunki:
- `need_heat` = prawda, **albo**
- **wyprzedzanie** (domyślnie włączone): funkcja ryzyka nie każe grzać, ale w prognozie 2 h jest marznący deszcz albo
  CRT < −10 °C. Wtedy cel HRT = 3 °C (marznący deszcz) albo −5 °C (mróz).

Jeśli żaden warunek nie zachodzi, sterownik w tym bloku nie grzeje.

### 4.2 Kandydaci

Plan = (start s, stop e, poziom mocy), gdzie 0 ≤ s < e ≤ 8, plus plan „wcale”:
- 36 okien × 3 poziomy (`fuzzy`, 20 %, 50 %) + 1 = **109 planów**;
- `fuzzy` oznacza, że moc w bloku liczy regulator rozmyty z uchybu (T* − HRT_prognoza)·κ, z mnożnikiem
  energia/ryzyko. To ta sama ścieżka co w prawdziwym kroku, tylko na prognozowanym stanie;
- 20 % i 50 % to stała moc.

Plany z e < 8 pozwalają wyłączyć grzanie wcześniej, gdy bezwładność szyny wystarczy do końca zagrożenia.

### 4.3 Symulacja jednego planu (8 bloków × 15 min)

Dla każdego bloku k:
1. Predyktor HRT (kopia bliźniaka z §2.2) przesuwa się o blok. Dostaje AT z prognozy, bieżące GHI, moc z planu i plan
   zjawiska (w których blokach pada wg prognozy opadu).
2. Wpływ planu na CRT: $\Delta_{k+1} = a\,\Delta_k + (1-a)\,K_{HC}\,u_k/100$, gdzie $a = e^{-15\,\text{min}/T_{HC}}$.
3. $\mathrm{CRT}_k(\text{plan}) = \mathrm{crt\_bez\_grzania}_k + \Delta_k$.
4. Wymaganie na CRT w bloku k:
   - **wym_k = 2 °C**, gdy w bloku jest marznący deszcz. W bloku 0 decyduje pomiar. Dalej: prognoza opadu > 0
     i AT_prog > 0 i (AT_prog ≤ 1 °C lub CRT_prog ≤ 1 °C). To ta sama definicja co w karze symulatora;
   - inaczej **wym_k = −10 °C** (zapas Δ = 0 domyślnie, env `SZYNA_CRT_ZAPAS_MROZU`).

Decyzja: grzać w bieżącym bloku, gdy najlepszy plan ma s = 0. Poziom mocy w bloku = poziom z tego planu. Plan jest
przeliczany od nowa w następnym bloku (zasada horyzontu przesuwnego).

---

## 5. Funkcja kosztu J (wewnątrz sterownika)

$$J = w_E\sum_k u_k^2 \;+\; w_C\sum_k \max\big(0,\ \mathrm{wym}_k - \mathrm{CRT}_k(\text{plan})\big) \;+\; w_H\sum_k \max\big(0,\ T^* - \mathrm{HRT}_k(\text{plan})\big)^2$$

| Człon | Waga (domyślnie) | Co mierzy | Kształt |
|---|---|---|---|
| energia | w_E = 0,01 | moc planu [%] | kwadrat (preferuje równomierne, niższe moce) |
| **CRT** | **w_C = 90** (do 2026-12-22: 75) | niedobór CRT względem progów kary (2 °C przy marznącym deszczu, −10 °C zawsze) | **liniowy**, jak całka w karze symulatora |
| HRT | w_H = 20 (tylko gdy `need_heat`) | niedobór HRT względem celu funkcji ryzyka | kwadrat |
| śnieg | w_S = 0 (wyłączony) | nadmiar pokrywy ponad 5 mm wg licznika | liniowy |

Dlaczego dwa człony temperatury:
- **CRT** pilnuje tego, za co jest kara. Ponad 98 % starej kary pochodziło z CRT: marznący deszcz przy CRT < 2 °C
  i CRT < −10 °C.
- **HRT** pilnuje, żeby nie „zakopać” szyny grzanej. Sam koszt CRT (próba „tylko CRT”, w_H = 0) wybierał „nie grzej”
  i śnieg na szynie grzanej rósł do 33–154 mm.

Dlaczego liniowo i w_C = 75:
- Przy kwadracie mały niedobór CRT (np. −10,5 °C) kosztował prawie nic w porównaniu z energią. Plan celował dokładnie
  w −10 °C, a błąd prognozy CRT 2 h wynosi ok. 2,7 °C, więc kara rosła.
- Liniowo każdy niedobór coś kosztuje, tak jak w karze.
- Sprawdzone wagi (7 lokalizacji, cały sezon): w_C 30, 45 i 50 dawały wynik gorszy od normy, a 60 i 75 lepszy we
  wszystkich 7. Między 50 a 60 jest próg. 75 wybrano z zapasem od progu; 60 zużywa o 1–2 pp mniej energii.

Zmiana 2026-12-23 (decyzja użytkownika): w_C = 90 razem z trybem suchego mrozu `plan` (`SZYNA_CRT_MROZ_TRYB`).
W suchym mrozie bez opadu funkcja ryzyka nie wymusza już grzania (cel HRT −5 °C); o grzaniu decyduje sam koszt CRT.
Ochrona szyny grzanej przy HRT ≤ −8 °C zostaje. Sezon, 7 lokalizacji, względem w_C 75 bez tego trybu: energia
−3,2…−17 %, kara A −6,2…+0,31 %; najniższa HRT −8 °C zamiast ok. −6 °C. Sam tryb przy w_C 75 dawał w Sapporo
+1,16 % kary, stąd w_C 90.

Stare ustawienie (kwadrat, w_C 20, bez wyprzedzania):
`SZYNA_CRT_LINIOWO=0 SZYNA_CRT_WC=20 SZYNA_CRT_WYPRZEDZANIE=0`.

---

## 6. Zamiana decyzji na moc (w trakcie bloku, co 10 s)

- Najlepszy plan nie zaczyna się teraz (s > 0) albo przeszukiwanie się nie uruchomiło: **0 %**.
- Plan ze stałym poziomem: **20 % albo 50 %** przez cały blok.
- Plan `fuzzy`: regulator rozmyty liczy moc na żywym pomiarze, z uchybu (T* − HRT)·κ. Moc jest mnożona przez mnożnik
  energia/ryzyko (0,5–1,5; rośnie, gdy ryzyko się pogarsza) i obcinana do 0–100 %.

Wydana moc wraca do modeli z §2: do śladu grzania w CRT i do RLS grzania HRT.

---

## 7. Kara bezpieczeństwa (w symulatorze, ocena po fakcie)

Symulator jest „prawdziwą szyną”:
- transmitancje zidentyfikowane z danych: $G_W$ (AT→szyna), $G_S$ (słońce), $G_H$ (grzanie→HRT), $G_{HC}$ (grzanie→CRT);
- fizyczny model śniegu SnowClim na szynie grzanej.

Sterownik nie zna tych modeli (patrz rozdzial_funkcja_ryzyka_modele.md, §2.2).

Kara jest sumowana co krok dt = 10 s, liniowo, w °C·s:

$$\text{kara} = \sum dt\cdot\Big[w_{\acute s}\max(0, D_{HRT}-5) + MD\cdot\max(0, 2-\mathrm{CRT}) + \max(0, -10-\mathrm{CRT})\Big]$$

- $D_{HRT}$ to śnieg na szynie grzanej [mm] z SnowClim. Na niej śnieg ma być usunięty;
- MD = marznący deszcz: deszcz przy AT > 0 i (CRT ≤ 1 °C lub AT ≤ 1 °C);
- w_ś = 1,0 w porównaniach (env `SZYNA_KARA_WAGA_SNIEG`).

To jest **kara A**: CRT (marznący deszcz i mróz) plus śnieg na HRT, flaga `SZYNA_KARA_CRT_SNIEG_HRT=1`. Domyślna kara
symulatora liczy dodatkowo te same dwa człony temperatury na HRT. Wybrano wariant A, bo:
- śnieg na CRT (wariant „tylko CRT”) stanowił 90–99 % kary u wszystkich algorytmów, a nie da się na niego wpłynąć, bo
  CRT nie jest grzana;
- człony HRT dublują człony CRT: jeśli CRT jest bezpieczna, HRT też.

Energia = Σ moc/100 · 7,712 kW · dt.

**Związek J ↔ kara:**

| | J (sterownik) | Kara A (symulator) |
|---|---|---|
| marznący deszcz | w_C · niedobór CRT pod 2 °C, liniowo | niedobór CRT pod 2 °C · dt |
| mróz | w_C · niedobór CRT pod −10 °C, liniowo | niedobór CRT pod −10 °C · dt |
| śnieg | pośrednio: cel HRT z bilansu (§2.3) + człon HRT | śnieg na HRT ponad 5 mm · dt |
| na czym liczone | prognoza 2 h na bliźniakach | prawdziwa szyna, cały sezon |

---

## 8. Wynik (7 lokalizacji, cały sezon, kara A, względem normy LET-1)

Poprawka zachmurzenia w SnowClim włączona (`SZYNA_SNIEG_CHMURY_ZAWSZE=1`). Bez niej nocne zachmurzenie zależało od
historii grzania (artefakt).

| Lokalizacja | Δ kara A | Δ energia |
|---|---|---|
| płd.-zach. Polska | −14 % | −27 % |
| Kraków | −39 % | −9 % |
| Suwałki | −14 % | +0,9 % |
| Abisko | −6 % | +6,3 % |
| Oslo | −20 % | −14,5 % |
| Puszcza Białowieska | −15 % | −1,4 % |
| Sapporo | −14,5 % | −5,8 % |

- Kara jest niższa od normy we wszystkich 7 lokalizacjach.
- Energia jest niższa w 5 z 7: wyższa w Abisko (+6,3 %) i Suwałkach (+0,9 %).
- Kraków, Oslo, Puszcza Białowieska i Sapporo nie były używane do strojenia, a wypadają podobnie.

**Ograniczenia do wpisania w tekst:**
1. Wagi stroiliśmy i ocenialiśmy na tych samych sezonach. Pomaga to, że lokalizacje spoza strojenia wypadają podobnie.
2. Sapporo: śnieg na HRT do 10,6 mm, przez 1,4 h powyżej 5 mm, we wszystkich sprawdzonych wariantach wag.
3. Bliźniak grzanie→CRT (K_HC, T_HC) jest założeniem. Z danych identyfikowalny był tylko przyrost CRT w 80 min grzania.
4. W symulatorze CRT to dokładnie $G_W$, więc prognoza CRT jest tam lepsza niż na danych (0,6–0,9 vs 2,7 °C).
   Przewaga sterownika na prawdziwej szynie może być inna.
5. Licznik śniegu w sterowniku zaniża straty przy bezchmurnej nocy.

---

## 9. Propozycja kolejności w rozdziale

1. Modele wewnątrz szyny (§2), skrótem, z odesłaniem do uzasadnienia.
2. Funkcja ryzyka (§3): kaskada jako tabela.
3. Przeszukiwanie (§4) i funkcja kosztu J (§5), z wyjaśnieniem dwóch członów temperatury.
4. Ocena: kara bezpieczeństwa (§7), z tabelą związku J ↔ kara.
5. Wyniki (§8) i ograniczenia.
