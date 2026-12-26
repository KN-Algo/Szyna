# Przetestowane rozwiązania: model w szynie, funkcja ryzyka, przeszukiwanie

Stan na 2026-12-23. Dokument zbiera, co zostało sprawdzone, w jaki sposób, z jakim wynikiem i co z tym zrobiono.
Dotyczy sterownika `fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model_crt_zjawiska_kosztcrt` (folder
`Benchmark_crt/benchmark`) i jego poprzedników. Opis działania obecnej wersji jest w
`notatki/opis_dzialania_model_ryzyko_przeszukiwanie_2026-12-22.md`.

## 1. Jak testowano

| Rodzaj testu | Na czym | Co mierzy | Skrypt |
|---|---|---|---|
| **Dane rzeczywiste** | log z urządzenia, 15.04–06.05.2026 (3 tygodnie, 2 testy grzania: 22.04 i 30.04) | błąd prognozy temperatury szyny na 2 h (RMSE, mediana, P95) | `Identyfikacja/Identyfikacja/ocena_model_wbudowany_autotest.py`, `wykresy_trening_test.py`, `uczenie_w_czasie.py`, `ocena_korekta_godzinowa_at.py` |
| **Podział uczenie/test** | ten sam log: 2 tygodnie uczenia, 3. tydzień test (parametry zamrożone albo uczone dalej) | to samo, poza próbą uczącą | `wykresy_trening_test.py` |
| **Symulacja sezonowa** | cały sezon XI–III, krok 10 s, 7 lokalizacji: Wrocław, Kraków, Suwałki, Abisko, Oslo, Puszcza Białowieska, Sapporo (czasem tylko 3: Wrocław, Suwałki, Abisko) | energia [kWh] i kara bezpieczeństwa A | `testy/porownanie_z_norma.py` przez `wyniki/zjawiska/uruchom_tylko_crt.sh`; zestawienie `wyniki/zjawiska/zestawienie_nocne.py` |
| **Krótkie okna** | 30 najzimniejszych / najbardziej śnieżnych dni albo 3 dni mrozu | szybka diagnoza przed sezonem | `testy/porownanie_z_norma.py` z `SZYNA_RLS_OKNO`, `SZYNA_RLS_DNI` |

**Kara A** (decyzja użytkownika z 2026-12-22) = marznący deszcz przy CRT < 2 °C + CRT < −10 °C + śnieg > 5 mm na
szynie grzanej. Liczona z rozkładu kary w logach symulacji.

**Kryterium przyjęcia** zmian w sterowniku (od 2026-12-23): energia w dół i kara A najwyżej +1 % w każdej z
7 lokalizacji. Wcześniej: kara i energia poniżej algorytmu z normy, przy czym kara > +10 % i energia +100 % są
nie do przyjęcia.

Uwaga do symulacji: symulator ma tę samą prostą fizykę co model w sterowniku (jedna stała czasowa grzania, ten sam
model CRT). Lepsza prognoza modelu prawie nigdy nie daje tam zysku w sterowaniu. Dlatego jakość modelu ocenia się na
danych rzeczywistych, a sterowanie w symulacji.

## 2. Model w szynie (prognoza CRT i HRT)

| Rozwiązanie | Jak testowane | Wynik | Decyzja |
|---|---|---|---|
| Stary model RLS z jednym zestawem parametrów (a, b, c) | log + symulacja w pętli zamkniętej | dobra prognoza bez grzania, ale wzmocnienie grzania 100–2000 zamiast ok. 47 °C; korekta stała na 1,0 / 2,0 | **odrzucony** (2026-12-12) |
| Model E HRT: pogoda + słońce + grzanie c0 + K·P_f (filtr 40 min, okno 4 h), dwa RLS | log + 30 najzimniejszych dni w symulacji | K = 6,16 °C/kW przy prawdzie 6,12; RMSE 2 h przy grzaniu 0,24 °C (Wrocław) / 1,9 °C (Suwałki) wobec 24 / 6,7 °C starego modelu; na logu K = 5,5–5,74 °C/kW | **przyjęty**, obecny model HRT |
| Model C HRT (stałe opóźnienie słońca 25 min) | to samo | w symulacji trochę lepszy od E, na logu bez grzania gorszy; energia i kara jak E | zostawiony jako wariant |
| Uczenie grzania tylko przy P_f ≥ 0,3 kW + ograniczenie K do 0,5–2·K0 | symulacja Suwałki/Wrocław | bez tego c0 rosło do 1e10 (Suwałki), a próg 1 kW blokował uczenie we Wrocławiu | **przyjęte** |
| Przeszukiwanie startu grzania na predyktorze modelu E | 3 lokalizacje, symulacja | prognoza dużo dokładniejsza niż FOPDT, kara −0,8…−2,8 % (Wrocław), w zimnych ok. 0, energia bez zmian | **przyjęte** |
| Bliźniak CRT: transmitancja + Kalman bez słońca (stary) | log, okna bez grzania | RMSE 2 h 4,45 °C, bias −2,4 °C | zastąpiony |
| Bliźniak CRT: model E + RLS + słońce z geometrii | log | RMSE 2 h 2,67 °C (model D z bilansem 2,97, G_W + RLS 3,05, stałe GHI 3,67) | **przyjęty**; w symulacji bez zysku (ta sama fizyka) |
| Człony zjawisk w HRT (śnieg, deszcz, lód: opóźnienie z banku, zmiana wzmocnienia, przesunięcie) | test syntetyczny + symulacja ze sprzężeniem śniegu, 3 lokalizacje + 14 najbardziej śnieżnych dni | syntetycznie odtworzone dokładnie; kara −1,7 % (Wrocław), w zimnych ok. 0, wyższa min HRT (−6,1→−5,4; −8,1→−5,9); szybkie nastawy uczenia gonią szum | **przyjęte** (nastawy domyślne) |
| Obniżanie celu po prognozowanym końcu opadu (`cel_blokowy`) | symulacja | kara +9 %, bo prognoza opadu za wcześnie widzi koniec | **odrzucone** |
| Tłumiony trend Kalmana prognozy AT (φ = 0,85) | log + sezon, 3 lokalizacje | prognoza AT lepsza na logu, w sezonie kara i energia zmieniają się o ≤ 1,7 % | **odrzucone** (2026-12-22), φ = 1 |
| Korekta godzinowa prognozy AT (uczona online, 24 h × 8 kroków) | log + sezon, 3 lokalizacje | AT 2 h −21…−51 %; CRT 2 h na logu 2,67→1,86 °C; HRT bez grzania 2,50→1,56, z grzaniem 4,63→2,91; w sezonie kara i energia ±0,5 % | **przyjęta**, domyślnie włączona |
| Model HRT ze stygnięciem w dwóch członach (szybki i wolny) + autotest online przy pierwszym grzaniu | log (test grzania 30.04) + sezon 3 i 7 lokalizacji | RMSE 2 h przy grzaniu 2,91→1,96 °C; w sezonie kara −0,4…−0,7 %, energia +2,3…+3,5 %. Przyczyna wzrostu (sprawdzona 2026-12-23): wierniej pilnuje celu HRT, który nie liczy się w karze A. Z trybem suchego mrozu `plan` i w_C 90 spełnia kryterium 7/7, ale oszczędza o 1,3–2,7 pp energii mniej | **odrzucony**, zostaje za flagą `SZYNA_HRT_STYGNIECIE=1` |
| Uczenie modelu w czasie (online / 2 dni i stop / bez uczenia) | log, 3 tygodnie, okna 2 dni i doby | RMSE 2 h w całym logu: CRT 3,41 / 2,43 / 2,22 °C, HRT 2,28 / 1,87 / 1,73 °C; przewaga uczenia rośnie z czasem; parametry pogody i słońca stabilne po ok. tygodniu; K uczy się tylko przy grzaniu | potwierdza sens uczenia (wykresy `embedded_learning_*_EN.png`) |

## 3. Funkcja ryzyka

| Rozwiązanie | Jak testowane | Wynik | Decyzja |
|---|---|---|---|
| Naprawa skali prognozy opadu (bramka czekała na mm, dostawała mm/s) | 5 dni śnieżnych, Kraków | grzanie wyprzedzające przed frontem było martwe w każdym przebiegu (bramka 0 razy na 43 201 kroków); po naprawie działa | **naprawione** (2026-09-29) |
| Licznik śniegu z bilansu ciepła pokrywy (h_k 10 W/m²K) + cel HRT ze śniegu z bilansu | 30 najzimniejszych dni, Suwałki + sezon | stary licznik widział 1,9 mm zamiast 23 mm; po zmianie wariant lepszy od normy w 4 z 6 przypadków na karze i energii | **przyjęte** |
| Bramka śniegu (nie grzej, dopóki pokrywa w 2 h ≤ 5 mm) | Wrocław | licznik zaniżał pokrywę ok. 2,7×, bramka puszczała 24 mm śniegu (30 h > 5 mm) | **odrzucona**, domyślnie wyłączona |
| Kara i koszt tylko na CRT (bez szyny grzanej) | 7 lokalizacji, sezon | kara w 90–99 % to śnieg na CRT, którego nie da się usunąć; sam koszt CRT „zakopuje” szynę grzaną (33–154 mm śniegu) | **odrzucone**; wybrana kara A |
| Tryb suchego mrozu `plan`: w suchym mrozie funkcja ryzyka nie wymusza grzania, decyduje koszt CRT; ochrona HRT przy −8 °C zostaje | 3 dni mrozu Suwałki, potem sezon 7 lokalizacji | 3 dni: energia −1,5 %, kara +0,3 %; sezon przy w_C 75: energia −3,5…−17,7 %, kara do +1,16 % (Sapporo), 6/7 | **przyjęty** razem z w_C 90 (niżej) |
| Tryb suchego mrozu `off`: bez grzania przeciw mrozowi CRT | 3 dni mrozu Suwałki | energia −42 %, kara +15 % | **odrzucony** |

## 4. Koszt w przeszukiwaniu planu (horyzont 2 h)

| Rozwiązanie | Jak testowane | Wynik | Decyzja |
|---|---|---|---|
| Koszt tylko HRT (pierwsza wersja) | symulacja | > 98 % kary pochodziło z CRT, koszt patrzył na HRT; norma miała mniejszą karę, bo grzała więcej | zastąpiony kosztem CRT |
| Koszt CRT kwadratowy, w_C 20 | sezon | plan celował dokładnie w −10 °C przy błędzie prognozy ok. 2,7 °C; kara CRT < −10 °C w Krakowie 115 tys. wobec 32 tys. normy | zastąpiony |
| Zapas Δ w wymaganiu mrozu (−10 + Δ) | sezon | przy koszcie liniowym zbędny | domyślnie Δ = 0 |
| Koszt CRT liniowy + człon HRT (w_H 20) + wyprzedzanie; przesiew w_C 30/45/50/60/75 | sezon, 7 lokalizacji | 30/45/50 gorsze od normy (próg między 50 a 60), 60 i 75 lepsze w 7/7 | przyjęte w_C 75 (2026-12-22) |
| Poziomy mocy w planie: regulator, 20 %, 50 % (100 % też sprawdzone) | sezon | 50 % przywraca karę poniżej normy przy mniejszej energii; 100 % dawał w Abisko +44 % energii | **przyjęte** fuzzy/20/50 |
| Przesiew w_C 60 / 90 przy starym trybie mrozu | sezon, 7 lokalizacji | w_C 60: energia −0,2…−4 %, ale kara do +14,8 % (Kraków), 3/7; w_C 90: kara w dół, energia w 6/7 w górę (+0,3…+4 %), 1/7 | **odrzucone** (tylko przesuwają kompromis) |
| Samoucząca się waga w_C (porównanie użytecznego ogrzania CRT: realne vs przewidziane przez plan) | 3 dni + sezon, 7 lokalizacji | energia −0,9…−10,8 %, kara do +25,6 % (Kraków), 3/7; z trybem `plan` 1/7 | **odrzucona**, zostaje za flagą `SZYNA_CRT_WC_ADAPT=1` |
| **Tryb suchego mrozu `plan` + w_C 90** | sezon, 7 lokalizacji | względem poprzedniego domyślnego: energia −3,2…−17 %, kara A −6,2…+0,31 %, 7/7; najniższa HRT −8 °C zamiast ok. −6 °C | **przyjęte**, obecne domyślne (2026-12-23) |
| To samo z w_C 80 | sezon, 7 lokalizacji | 7/7, ok. 0,5 pp więcej oszczędności, ale Sapporo +0,91 % kary | odrzucone (za blisko granicy) |

## 5. Obecne domyślne ustawienie wobec algorytmu z normy

Sezon XI–III, kara A i energia. Tryb suchego mrozu `plan`, w_C 90, w_H 20, korekta godzinowa AT włączona.

| Lokalizacja | Kara A | Energia | Energia [kWh]: sterownik / norma | Najniższa HRT: sterownik / norma |
|---|---|---|---|---|
| Wrocław | −16,4 % | −29,2 % | 68 / 96 | −7,4 / −4,9 °C |
| Kraków | −37,1 % | −21,9 % | 714 / 914 | −8,0 / −6,0 °C |
| Suwałki | −13,6 % | −6,8 % | 2275 / 2442 | −8,0 / −5,8 °C |
| Abisko | −6,3 % | +2,7 % | 5773 / 5622 | −8,0 / −5,4 °C |
| Oslo | −18,6 % | −29,2 % | 1355 / 1914 | −8,0 / −5,9 °C |
| Puszcza Białowieska | −14,7 % | −9,1 % | 1980 / 2178 | −8,0 / −6,4 °C |
| Sapporo | −14,1 % | −16,4 % | 1830 / 2190 | −8,0 / −6,7 °C |

Kara A jest niższa niż w normie we wszystkich 7 lokalizacjach, energia w 6 z 7 (Abisko +2,7 %). Szyna grzana schodzi
niżej niż w normie, ale nie poniżej progu ochrony −8 °C.

## 6. Co zostało otwarte

- **Wpływ grzania na CRT jest założony** (wzmocnienie 4,7 °C przy pełnej mocy, stała 4 h). Z dwóch krótkich testów
  grzania da się wyznaczyć tylko przyrost w 80 min (+0,73 °C, przedział ufności −1,08…+2,54); stała czasowa jest
  nieidentyfikowalna. Potrzebny dłuższy, nocny test grzania z ciągłym zapisem stanu grzałki.
- **Część modelu HRT od grzania** uczyła się na danych rzeczywistych tylko dwa razy (22.04, 30.04).
- **Prognoza temperatury powietrza** odpowiada za większość pozostałego błędu CRT (z prawdziwą AT RMSE 2 h CRT
  spada z 2,42 do 1,16 °C).
- **Próg opadu w funkcji ryzyka** (0,36 mm/h) przepuszcza ok. 90 % opadów śniegu w Suwałkach i Abisko. Nie zmieniony,
  czeka na decyzję.
- **Poprawka chmur w modelu śniegu symulatora** (`SZYNA_SNIEG_CHMURY_ZAWSZE=1`) i kara A w symulatorze
  (`SZYNA_KARA_CRT_SNIEG_HRT=1`) są w przebiegach włączane jawnie; ich wartości domyślne czekają na decyzję.
- **Symulacje sezonowe były liczone lokalnie**, nie na klastrze.
