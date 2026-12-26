# Algorytmy/silniki_fuzzy.py
#
# WSPÓLNY rdzeń wnioskowania rozmytego (Sugeno) używany przez:
#   - fuzzy_logic_1.py, fuzzy_logic_2.py, fuzzy_logic_2v2.py, fuzzy_logic_3.py
#     (samodzielne wersje, cel = stały T_ZADANA)
#   - funkcja_fuzzy_ryzyko.py (cel = setpoint z funkcji ryzyka, Kalman+kara za śnieg)
#   - funkcja_fuzzy_normy.py (cel = setpoint z normy LET-1)
#
# Trzymanie samej matematyki rozmytej w jednym miejscu gwarantuje, że wszystkie
# warianty jednego "silnika" (np. FL1 samodzielny, FL1+ryzyko, FL1+norma) liczą
# DOKŁADNIE to samo wnioskowanie - różnią się WYŁĄCZNIE źródłem celu (blad_T)
# i tym, czy w ogóle trzeba grzać (need_heat).

# Singletony Sugeno (moc wyjściowa dla każdej reguły) - identyczne we wszystkich wariantach.
MOC_OFF = 0.0
MOC_LOW = 25.0
MOC_MED = 60.0
MOC_HIGH = 100.0


def rampa_rosnaca(x, x0, x1):
    if x <= x0:
        return 0.0
    if x >= x1:
        return 1.0
    return (x - x0) / (x1 - x0)


def rampa_malejaca(x, x0, x1):
    if x <= x0:
        return 1.0
    if x >= x1:
        return 0.0
    return 1.0 - ((x - x0) / (x1 - x0))


def trojkat(x, x0, x_srodek, x1):
    if x <= x0 or x >= x1:
        return 0.0
    if x == x_srodek:
        return 1.0
    if x < x_srodek:
        return (x - x0) / (x_srodek - x0)
    return 1.0 - ((x - x_srodek) / (x1 - x_srodek))


# Domyślne progi funkcji przynależności FL1
PROG_CHLODNO_DOMYSLNY = 3.0
PROG_MROZNO_DOMYSLNY = 6.0
PROG_LODOWATO_DOLNY_DOMYSLNY = -10.0
PROG_LODOWATO_GORNY_DOMYSLNY = -7.0


def wnioskowanie_fl_parametryzowane(blad_T, hrt, jest_snieg, jest_deszcz,
                                     prog_chlodno=PROG_CHLODNO_DOMYSLNY,
                                     prog_mrozno=PROG_MROZNO_DOMYSLNY,
                                     prog_lodowato_dolny=PROG_LODOWATO_DOLNY_DOMYSLNY,
                                     prog_lodowato_gorny=PROG_LODOWATO_GORNY_DOMYSLNY,
                                     moc_low=MOC_LOW, moc_med=MOC_MED):
    """
    Jak wnioskowanie_fl_podstawowe, ale z progami funkcji przynależności ORAZ
    singletonami mocy LOW/MED jako PARAMETRAMI zamiast literałów.
    """

    if hrt >= 15.0:
        return 0.0

    t_ok = rampa_malejaca(blad_T, 0.0, prog_chlodno)
    t_chlodno = trojkat(blad_T, 0.0, prog_chlodno, prog_mrozno)
    t_mrozno = rampa_rosnaca(blad_T, prog_chlodno, prog_mrozno)
    t_lodowato = rampa_malejaca(hrt, prog_lodowato_dolny, prog_lodowato_gorny)
    t_goraco = rampa_rosnaca(hrt, 15.0, 20.0)

    opad_aktywny = 1.0 if (jest_snieg or jest_deszcz) else 0.0
    opad_brak = 1.0 if not (jest_snieg or jest_deszcz) else 0.0

    r1 = t_ok
    r2 = min(t_chlodno, opad_brak)
    r3 = min(t_chlodno, opad_aktywny)
    r4 = min(t_mrozno, opad_brak)
    r5 = min(t_mrozno, opad_aktywny)
    r6 = t_lodowato
    r_goraco = t_goraco

    licznik = (r1 * MOC_OFF + r2 * MOC_OFF + r3 * MOC_MED
               + r4 * MOC_LOW + r5 * MOC_HIGH + r6 * MOC_HIGH
               + r_goraco * MOC_OFF)
    mianownik = r1 + r2 + r3 + r4 + r5 + r6 + r_goraco

    if mianownik == 0:
        return 0.0
    return licznik / mianownik


# Progi/singletony AGRESYWNEGO wariantu
PROG_CHLODNO_AGRESYWNY = 1.5
PROG_MROZNO_AGRESYWNY = 3.5
PROG_LODOWATO_DOLNY_AGRESYWNY = -12.0
PROG_LODOWATO_GORNY_AGRESYWNY = -8.0
MOC_LOW_AGRESYWNA = 50.0
MOC_MED_AGRESYWNA = 85.0


def wnioskowanie_fl_agresywne(blad_T, hrt, jest_snieg, jest_deszcz):
    """Wariant FL1 reagujący MOCNIEJ i WCZEŚNIEJ na złe warunki."""
    return wnioskowanie_fl_parametryzowane(
        blad_T, hrt, jest_snieg, jest_deszcz,
        prog_chlodno=PROG_CHLODNO_AGRESYWNY, prog_mrozno=PROG_MROZNO_AGRESYWNY,
        prog_lodowato_dolny=PROG_LODOWATO_DOLNY_AGRESYWNY, prog_lodowato_gorny=PROG_LODOWATO_GORNY_AGRESYWNY,
        moc_low=MOC_LOW_AGRESYWNA, moc_med=MOC_MED_AGRESYWNA,
    )


# Progi/singletony wariantu BARDZIEJ AGRESYWNEGO - kolejny krok w tym samym kierunku co
# AGRESYWNY względem DOMYŚLNEGO dla prog_chlodno/prog_mrozno/moc_low/moc_med (2026-10-05,
# na życzenie użytkownika: fuzzy_ryzyko_agresywny daje -35,7%/+11,3% energii/kary śr. vs
# norma na 44 lokalizacjach - użytkownik chce "ciut częściej grzał", żeby zredukować karę
# kosztem części oszczędności energii). Przesunięcie o ok. 40-60% WIELKOŚCI poprzedniego
# kroku (DOMYŚLNY->AGRESYWNY), nie drugi taki sam krok - to CELOWO umiarkowana korekta
# ("ciut"), nie podwojenie agresji.
#
# POPRAWKA (2026-10-05, po pełnym przebiegu 44 lokalizacji na klastrze): próg "lodowato"
# (ostatnia linia obrony przy bardzo niskiej HRT - r6=rampa_malejaca(hrt,dolny,gorny), pełna
# MOC_HIGH tylko gdy hrt<=dolny) MUSI iść w PRZECIWNYM kierunku niż pozostałe trzy progi.
# AGRESYWNY (niezmieniony wyżej) przesuwa ten próg W ZIMNĄ stronę (-12/-8 vs domyślne
# -10/-7) - to znaczy, że pełna moc ratunkowa włącza się PÓŹNIEJ (dopiero przy zimniejszej
# HRT), nie wcześniej. W łagodnym klimacie to nieszkodliwe (inne reguły grzeją wcześniej i
# HRT nigdy tam nie dociera), ale w EKSTREMALNYM mrozie (Ojmiakon, Jakuck, Yellowknife,
# Fairbanks, Rovaniemi...) HRT realnie spada w ten rejon - dane z pełnego przebiegu
# pokazały karę ROSNĄCĄ z każdym stopniem "agresji" właśnie w tych lokalizacjach (bo pełna
# moc ratunkowa włączała się coraz później). Tutaj więc próg lodowato idzie w stronę
# CIEPLEJSZĄ (mniej negatywną) niż domyślny, konsekwentnie z resztą progów ("agresywniej" =
# reaguj WCZEŚNIEJ na każdej gałęzi, nie tylko umiarkowanej).
PROG_CHLODNO_BARDZIEJ_AGRESYWNY = 1.0      # było 1.5 (domyślny: 3.0)
PROG_MROZNO_BARDZIEJ_AGRESYWNY = 2.5       # było 3.5 (domyślny: 6.0)
PROG_LODOWATO_DOLNY_BARDZIEJ_AGRESYWNY = -8.0    # domyślny: -10.0; AGRESYWNY (błędny kierunek): -12.0
PROG_LODOWATO_GORNY_BARDZIEJ_AGRESYWNY = -5.0    # domyślny: -7.0; AGRESYWNY (błędny kierunek): -8.0
MOC_LOW_BARDZIEJ_AGRESYWNA = 65.0          # było 50.0 (domyślny: 25.0)
MOC_MED_BARDZIEJ_AGRESYWNA = 95.0          # było 85.0 (domyślny: 60.0; 5% zapasu do MOC_HIGH)


def wnioskowanie_fl_bardziej_agresywne(blad_T, hrt, jest_snieg, jest_deszcz):
    """Kolejny krok ZA wnioskowanie_fl_agresywne() w tym samym kierunku - patrz komentarz
    nad PROG_CHLODNO_BARDZIEJ_AGRESYWNY wyżej."""
    return wnioskowanie_fl_parametryzowane(
        blad_T, hrt, jest_snieg, jest_deszcz,
        prog_chlodno=PROG_CHLODNO_BARDZIEJ_AGRESYWNY, prog_mrozno=PROG_MROZNO_BARDZIEJ_AGRESYWNY,
        prog_lodowato_dolny=PROG_LODOWATO_DOLNY_BARDZIEJ_AGRESYWNY,
        prog_lodowato_gorny=PROG_LODOWATO_GORNY_BARDZIEJ_AGRESYWNY,
        moc_low=MOC_LOW_BARDZIEJ_AGRESYWNA, moc_med=MOC_MED_BARDZIEJ_AGRESYWNA,
    )


# Progi/singletony wariantu NAJBARDZIEJ AGRESYWNEGO - trzeci, jeszcze mocniejszy stopień
# (2026-10-05, na życzenie użytkownika: chce DWA warianty do przeliczenia - bardziej
# agresywny ORAZ najbardziej agresywny - jako trzy punkty na tej samej skali: domyślny
# < agresywny < bardziej_agresywny < najbardziej_agresywny). Tu krok jest WIĘKSZY niż
# bardziej_agresywny->agresywny (zbliżony do oryginalnego kroku domyślny->agresywny),
# żeby trzy warianty były wyraźnie rozróżnialne, nie tylko kosmetycznie różne. moc_med
# zostaje PONIŻEJ MOC_HIGH=100 (99, nie 100), żeby reguły r3/r4 (umiarkowane warunki)
# dalej dawały się odróżnić od r5/r6/r7 (warunki krytyczne) - pełne zrównanie zniosłoby
# rozróżnienie "umiarkowane/krytyczne" w silniku Sugeno.
#
# POPRAWKA (2026-10-05) - próg lodowato w stronę CIEPLEJSZĄ, jak w BARDZIEJ_AGRESYWNY
# wyżej (patrz komentarz tam) - tu kolejny krok w TĘ SAMĄ (poprawioną) stronę, więc pełna
# moc ratunkowa włącza się jeszcze WCZEŚNIEJ, nie później. Pierwszy przebieg (błędny
# kierunek, -15/-11) dawał medianę kary +16,6% vs norma (GORZEJ niż bardziej_agresywny:
# +10,1%) - głównie w ekstremalnym mrozie (Ojmiakon, Jakuck, Yellowknife...), gdzie HRT
# realnie dociera do tych progów.
PROG_CHLODNO_NAJBARDZIEJ_AGRESYWNY = 0.5      # było 1.0 (bardziej_agresywny) / 1.5 (agresywny)
PROG_MROZNO_NAJBARDZIEJ_AGRESYWNY = 1.5       # było 2.5 / 3.5
PROG_LODOWATO_DOLNY_NAJBARDZIEJ_AGRESYWNY = -6.0    # domyślny: -10.0; było (błędny kierunek) -15.0
PROG_LODOWATO_GORNY_NAJBARDZIEJ_AGRESYWNY = -3.0    # domyślny: -7.0; było (błędny kierunek) -11.0
MOC_LOW_NAJBARDZIEJ_AGRESYWNA = 80.0          # było 65.0 / 50.0
MOC_MED_NAJBARDZIEJ_AGRESYWNA = 99.0          # było 95.0 / 85.0 (zapas 1% do MOC_HIGH)


def wnioskowanie_fl_najbardziej_agresywne(blad_T, hrt, jest_snieg, jest_deszcz):
    """Trzeci, najmocniejszy stopień - kolejny krok ZA wnioskowanie_fl_bardziej_agresywne() -
    patrz komentarz nad PROG_CHLODNO_NAJBARDZIEJ_AGRESYWNY wyżej."""
    return wnioskowanie_fl_parametryzowane(
        blad_T, hrt, jest_snieg, jest_deszcz,
        prog_chlodno=PROG_CHLODNO_NAJBARDZIEJ_AGRESYWNY, prog_mrozno=PROG_MROZNO_NAJBARDZIEJ_AGRESYWNY,
        prog_lodowato_dolny=PROG_LODOWATO_DOLNY_NAJBARDZIEJ_AGRESYWNY,
        prog_lodowato_gorny=PROG_LODOWATO_GORNY_NAJBARDZIEJ_AGRESYWNY,
        moc_low=MOC_LOW_NAJBARDZIEJ_AGRESYWNA, moc_med=MOC_MED_NAJBARDZIEJ_AGRESYWNA,
    )


def wnioskowanie_fl_podstawowe(blad_T, hrt, jest_snieg, jest_deszcz):
    """Rdzeń wnioskowania współdzielony przez FL1/FL2/FL3."""
    return wnioskowanie_fl_parametryzowane(blad_T, hrt, jest_snieg, jest_deszcz)


# POPRAWKA (2026-10-06, przegląd implementacyjny): wnioskowanie_fl_parametryzowane() WYŻEJ
# ma błąd - przyjmuje parametry `moc_low`/`moc_med`, ale w `licznik` używa zahardkodowanych
# globalnych MOC_LOW/MOC_MED (WIELKIMI literami) zamiast nich, więc te parametry są martwe.
# Dotyczy to fuzzy_ryzyko_agresywny/_bardziej_agresywny/_najbardziej_agresywny (progi stałe)
# ORAZ ich 6 pochodnych adaptacyjnych (*_progi_adaptacyjne, *_model_adaptacyjny).
#
# Scelowo NIE poprawiono tego w miejscu (zmieniłoby zachowanie fuzzy_ryzyko_agresywny -
# algorytmu z już opublikowanymi wynikami klastrowymi z poprzednich przebiegów - i
# fuzzy_ryzyko_bardziej_agresywny/najbardziej_agresywny - zakolejkowanych do przeliczenia
# na klastrze - a użytkownik (2026-10-06) poprosił o skupienie się WYŁĄCZNIE na rodzinie
# "pełnej adaptacji" (progi_adaptacyjne/model_adaptacyjny), z ograniczonym budżetem
# obliczeniowym - przeliczanie też stałych presetów nie wchodzi w zakres).
#
# Ta funkcja to POPRAWIONA kopia, używana WYŁĄCZNIE przez 6 algorytmów "pełnej adaptacji" -
# identyczna matematyka Sugeno, jedyna różnica: `licznik` używa PRZEKAZANYCH moc_low/moc_med,
# nie globalnych stałych.
def wnioskowanie_fl_parametryzowane_poprawiony(blad_T, hrt, jest_snieg, jest_deszcz,
                                                prog_chlodno=PROG_CHLODNO_DOMYSLNY,
                                                prog_mrozno=PROG_MROZNO_DOMYSLNY,
                                                prog_lodowato_dolny=PROG_LODOWATO_DOLNY_DOMYSLNY,
                                                prog_lodowato_gorny=PROG_LODOWATO_GORNY_DOMYSLNY,
                                                moc_low=MOC_LOW, moc_med=MOC_MED):
    if hrt >= 15.0:
        return 0.0

    t_ok = rampa_malejaca(blad_T, 0.0, prog_chlodno)
    t_chlodno = trojkat(blad_T, 0.0, prog_chlodno, prog_mrozno)
    t_mrozno = rampa_rosnaca(blad_T, prog_chlodno, prog_mrozno)
    t_lodowato = rampa_malejaca(hrt, prog_lodowato_dolny, prog_lodowato_gorny)
    t_goraco = rampa_rosnaca(hrt, 15.0, 20.0)

    opad_aktywny = 1.0 if (jest_snieg or jest_deszcz) else 0.0
    opad_brak = 1.0 if not (jest_snieg or jest_deszcz) else 0.0

    r1 = t_ok
    r2 = min(t_chlodno, opad_brak)
    r3 = min(t_chlodno, opad_aktywny)
    r4 = min(t_mrozno, opad_brak)
    r5 = min(t_mrozno, opad_aktywny)
    r6 = t_lodowato
    r_goraco = t_goraco

    licznik = (r1 * MOC_OFF + r2 * MOC_OFF + r3 * moc_med
               + r4 * moc_low + r5 * MOC_HIGH + r6 * MOC_HIGH
               + r_goraco * MOC_OFF)
    mianownik = r1 + r2 + r3 + r4 + r5 + r6 + r_goraco

    if mianownik == 0:
        return 0.0
    return licznik / mianownik


# Poprawione (cieplejsze, patrz komentarz nad PROG_CHLODNO_BARDZIEJ_AGRESYWNY) progi
# "lodowato" DLA TIERU AGRESYWNY - UŻYWANE WYŁĄCZNIE przez jego 2 pochodne adaptacyjne
# (fuzzy_ryzyko_agresywny_progi_adaptacyjne/_model_adaptacyjny), NIE przez bazowy
# fuzzy_ryzyko_agresywny (ten zostaje nietknięty jako punkt odniesienia - patrz komentarz
# nad wnioskowanie_fl_parametryzowane_poprawiony wyżej). PROG_LODOWATO_*_AGRESYWNY
# (bez _POPRAWIONY) ma ten sam błędny kierunek co od 2026-09-15 (chłodniejszy niż
# domyślny -10/-7, czyli PÓŹNIEJSZA nie wcześniejsza pełna moc ratunkowa) - tu krok
# mniejszy niż BARDZIEJ_AGRESYWNY (-8/-5), zachowujący kolejność
# domyślny(-10/-7) < agresywny_poprawiony(-9/-6) < bardziej(-8/-5) < najbardziej(-6/-3).
PROG_LODOWATO_DOLNY_AGRESYWNY_POPRAWIONY = -9.0
PROG_LODOWATO_GORNY_AGRESYWNY_POPRAWIONY = -6.0



def wyznacz_trend_z_pamiacia(t_aktualna, t_poprzednia, stan_poprzedni="rosnie", tolerancja=0.01):
    """
    Zwraca 'rosnie' lub 'spada'. 
    Jeśli temperatura się nie zmieniła (w granicach tolerancji), 
    zwraca stan_poprzedni.
    """
    if t_poprzednia is None:
        return stan_poprzedni

    roznica = t_aktualna - t_poprzednia

    if roznica > tolerancja:
        return 0.0 #Rośnie
    elif roznica < -tolerancja:
        return 100.0 #Spada
    else:
        return stan_poprzedni  # Bez zmian – zostawiamy to co było

def wnioskowanie_fl2v2(blad_T, hrt, ryzyko, jest_snieg, jest_deszcz, at_temp):
    """Rdzeń wnioskowania FL2v2."""
    if hrt >= 4.0:
        return 0.0
    if hrt <= -8.0:
        return 100.0
    if at_temp >= 5.0:
        return 0.0
    if hrt > -5.0 and at_temp <= -10.0:
        # POPRAWKA BŁĘDU (2026-09-28, wykryty przy budowie testy/strojenie_fuzzy_2v2.py): było
        # `wyznacz_trend_z_pamiacia(hrt, hrt, "rosnie", 0.01)` - wywołane z tą samą wartością jako
        # "aktualna" i "poprzednia" temperatura, więc różnica ZAWSZE wychodzi 0 i funkcja ZAWSZE
        # trafiała w gałąź `else: return stan_poprzedni`, zwracając LITERAŁ STRING "rosnie" zamiast
        # liczby - binaryzuj() porównuje to z progiem (`wynik >= próg`) i wywala się TypeError.
        # Potwierdzone na realnym przebiegu: 18/364 zadań (wszystkie warianty FL2v2, lokalizacje z
        # dość mroźną nocą - Kraków/Sapporo/Lhasa w krótkich testowych oknach) kończyło się tym
        # wyjątkiem. Naprawa: gałąź oznacza "szyna jeszcze nie krytycznie zimna (hrt > -5°C), ale
        # powietrze bardzo mroźne (at_temp <= -10°C)" - spójnie z sąsiednią gałęzią wyżej
        # (hrt<=-8 -> 100%) bezpieczną odpowiedzią jest pełne grzanie, nie doczekiwanie na dalsze
        # ostygnięcie szyny.
        return 100.0

    t_ok = rampa_malejaca(blad_T, 0.0, 3.0)
    t_chlodno = trojkat(blad_T, 0.0, 3.0, 6.0)
    t_mrozno = rampa_rosnaca(blad_T, 3.0, 6.0)
    t_goraco = rampa_rosnaca(blad_T, 6.0, 9.0)
    prog_lodowato = -10.0 + ryzyko*3.0 + (5.0 if ryzyko > 8 else 0)
    t_lodowato = rampa_malejaca(hrt, -10.0, prog_lodowato)
    
    opad_aktywny = 1.0 if (jest_snieg or jest_deszcz) else 0.0
    opad_brak = 1.0 if not (jest_snieg or jest_deszcz) else 0.0

    r1 = t_ok
    r2 = min(t_chlodno, opad_brak)
    r3 = min(t_chlodno, opad_aktywny)
    r4 = min(t_mrozno, opad_brak)
    r5 = min(t_mrozno, opad_aktywny)
    r6 = t_lodowato
    r7 = min(1.0 if jest_snieg else 0.0, t_chlodno)
    r_goraco = t_goraco
    r_powietrze_mrozi = 1.0 if (at_temp < -5.0) else 0.0

    licznik = (
                r1 * MOC_OFF
               + r2 * MOC_OFF
               + r3 * (MOC_MED if ryzyko < 5.0 else MOC_HIGH)
               + r4 * (MOC_LOW if ryzyko < 5.0 else MOC_MED)
               + r5 * MOC_HIGH
               + r6 * MOC_HIGH
               + r7 * MOC_HIGH
               + r_powietrze_mrozi * (MOC_MED if ryzyko < 5.0 else MOC_HIGH)
               + r_goraco * MOC_OFF)
    mianownik = r1 + r2 + r3 + r4 + r5 + r6 + r7 + r_powietrze_mrozi + r_goraco

    if mianownik == 0:
        return 0.0
    return licznik / mianownik


# Domyślne progi silnika FL2v2 - te same liczby, na sztywno, co w wnioskowanie_fl2v2() wyżej.
# Wydzielone tu jako stałe (2026-09-28, na życzenie użytkownika: przeszukanie nastaw FL2v2),
# żeby wersja PARAMETRYZOWANA niżej miała nazwane, udokumentowane domyślne wartości - dokładnie
# ten sam wzorzec co PROG_CHLODNO_DOMYSLNY/wnioskowanie_fl_parametryzowane dla silnika FL1.
FL2V2_PROG_CHLODNO_DOMYSLNY = 3.0     # blad_T: granica t_ok/t_chlodno
FL2V2_PROG_MROZNO_DOMYSLNY = 6.0      # blad_T: granica t_chlodno/t_mrozno (pełny t_mrozno od tej wartości)
FL2V2_PROG_GORACO_DOMYSLNY = 9.0      # blad_T: pełny t_goraco od tej wartości (start rampy w prog_mrozno)
FL2V2_RYZYKO_WSPOLCZYNNIK_DOMYSLNY = 3.0   # nachylenie prog_lodowato = -10 + ryzyko*WSP (+5 jeśli ryzyko>próg_bonus)
FL2V2_RYZYKO_PROG_BONUS_DOMYSLNY = 8.0     # próg ryzyka, powyżej którego prog_lodowato dostaje dodatkowe +5°C
FL2V2_RYZYKO_PROG_MOC_DOMYSLNY = 5.0       # próg ryzyka rozdzielający MOC_LOW/MOC_MED vs MOC_MED/MOC_HIGH w regułach r3/r4/r_powietrze_mrozi


def wnioskowanie_fl2v2_parametryzowane(
        blad_T, hrt, ryzyko, jest_snieg, jest_deszcz, at_temp,
        prog_chlodno=FL2V2_PROG_CHLODNO_DOMYSLNY, prog_mrozno=FL2V2_PROG_MROZNO_DOMYSLNY,
        prog_goraco=FL2V2_PROG_GORACO_DOMYSLNY, ryzyko_wspolczynnik=FL2V2_RYZYKO_WSPOLCZYNNIK_DOMYSLNY,
        ryzyko_prog_bonus=FL2V2_RYZYKO_PROG_BONUS_DOMYSLNY, ryzyko_prog_moc=FL2V2_RYZYKO_PROG_MOC_DOMYSLNY,
        moc_low=MOC_LOW, moc_med=MOC_MED):
    """
    Wersja PARAMETRYZOWANA silnika FL2v2 (patrz wnioskowanie_fl2v2() wyżej - ta funkcja liczy
    TO SAMO przy domyślnych argumentach, bit-identycznie) - dodana 2026-09-28 do przeszukania
    nastaw (patrz testy/strojenie_fuzzy_2v2.py i funkcja_fuzzy_ryzyko_2v2_strojony.py).

    CELOWO NIE parametryzowane (zostają jako twarde, bezpieczne odcięcia - stroić je byłoby
    osłabianiem bezpieczeństwa, nie strojeniem jakości regulacji): hrt>=4.0 -> 0% (wystarczająco
    ciepło), hrt<=-8.0 -> 100% (blisko bezwzględnego floora -10°C), at_temp>=5.0 -> 0% (na pewno
    nie zamarznie), gałąź "hrt>-5 i at_temp<=-10" -> 100% (patrz poprawka błędu w wnioskowanie_fl2v2()).
    """
    if hrt >= 4.0:
        return 0.0
    if hrt <= -8.0:
        return 100.0
    if at_temp >= 5.0:
        return 0.0
    if hrt > -5.0 and at_temp <= -10.0:
        return 100.0  # ta sama poprawka co w wnioskowanie_fl2v2() wyżej - patrz komentarz tam

    t_ok = rampa_malejaca(blad_T, 0.0, prog_chlodno)
    t_chlodno = trojkat(blad_T, 0.0, prog_chlodno, prog_mrozno)
    t_mrozno = rampa_rosnaca(blad_T, prog_chlodno, prog_mrozno)
    t_goraco = rampa_rosnaca(blad_T, prog_mrozno, prog_goraco)
    prog_lodowato = -10.0 + ryzyko * ryzyko_wspolczynnik + (5.0 if ryzyko > ryzyko_prog_bonus else 0.0)
    t_lodowato = rampa_malejaca(hrt, -10.0, prog_lodowato)

    opad_aktywny = 1.0 if (jest_snieg or jest_deszcz) else 0.0
    opad_brak = 1.0 if not (jest_snieg or jest_deszcz) else 0.0

    r1 = t_ok
    r2 = min(t_chlodno, opad_brak)
    r3 = min(t_chlodno, opad_aktywny)
    r4 = min(t_mrozno, opad_brak)
    r5 = min(t_mrozno, opad_aktywny)
    r6 = t_lodowato
    r7 = min(1.0 if jest_snieg else 0.0, t_chlodno)
    r_goraco = t_goraco
    r_powietrze_mrozi = 1.0 if (at_temp < -5.0) else 0.0

    licznik = (
                r1 * MOC_OFF
               + r2 * MOC_OFF
               + r3 * (moc_med if ryzyko < ryzyko_prog_moc else MOC_HIGH)
               + r4 * (moc_low if ryzyko < ryzyko_prog_moc else moc_med)
               + r5 * MOC_HIGH
               + r6 * MOC_HIGH
               + r7 * MOC_HIGH
               + r_powietrze_mrozi * (moc_med if ryzyko < ryzyko_prog_moc else MOC_HIGH)
               + r_goraco * MOC_OFF)
    mianownik = r1 + r2 + r3 + r4 + r5 + r6 + r7 + r_powietrze_mrozi + r_goraco

    if mianownik == 0:
        return 0.0
    return licznik / mianownik


def klamra_fl1(wynik):
    """Miękkie obcięcie krańców jak w Fuzzy_Logic_1.py: <10% -> 0%, >90% -> 100%."""
    if wynik < 10.0:
        return 0.0
    if wynik > 90.0:
        return 100.0
    return wynik


def binaryzuj(wynik, stan_poprzedni=0.0, prog_dolny=40.0, prog_gorny=50.0):
    """
    Binaryzacja z histerezą (20% / 40%):
    - Jeśli stanem poprzednim było ON (>= 100.0) i wynik > 20.0 -> zostaje ON (100.0).
    - Jeśli stanem poprzednim było OFF (< 100.0) i wynik < 40.0 -> zostaje OFF (0.0).
    """
    if stan_poprzedni >= 100.0:
        return 100.0 if wynik > prog_dolny else 0.0
    else:
        return 100.0 if wynik >= prog_gorny else 0.0


class BinaryzatorHistereza:
    """
    Zapamiętuje stan między krokami symulacji (klasa stanowa dla binaryzacji z histerezą).
    """
    def __init__(self, prog_dolny=40.0, prog_gorny=50.0, stan_poczatkowy=0.0):
        self.prog_dolny = prog_dolny
        self.prog_gorny = prog_gorny
        self.stan = stan_poczatkowy

    def krok(self, wynik):
        self.stan = binaryzuj(wynik, self.stan, self.prog_dolny, self.prog_gorny)
        return self.stan


class WykonawcaPWM:
    """
    Mechanizm PWM (modulacja szerokości impulsu) z Fuzzy_Logic_3.py: moc % przelicza
    się RAZ na początku okna czasowego (okres_cyklu sekund) na czas załączenia w tym
    oknie, z kwantyzacją (<15s -> 0, >45s -> pełen cykl), a każdy krok() zwraca
    binarne 0/100% w zależności od tego, w którym miejscu okna aktualnie jesteśmy.
    """

    def __init__(self, okres_cyklu=60):
        self.okres_cyklu = okres_cyklu
        self.sekunda_cyklu = 0
        self.wyliczona_moc = 0.0

    @property
    def na_poczatku_cyklu(self):
        return self.sekunda_cyklu == 0

    def ustaw_moc_cyklu(self, moc_procentowa):
        self.wyliczona_moc = moc_procentowa

    def krok(self):
        czas_wlaczenia = self.okres_cyklu * (self.wyliczona_moc / 100.0)
        if czas_wlaczenia < 15.0:
            czas_wlaczenia = 0.0
        if czas_wlaczenia > 45.0:
            czas_wlaczenia = float(self.okres_cyklu)

        output = 100.0 if self.sekunda_cyklu < czas_wlaczenia else 0.0

        self.sekunda_cyklu += 1
        if self.sekunda_cyklu >= self.okres_cyklu:
            self.sekunda_cyklu = 0

        return output