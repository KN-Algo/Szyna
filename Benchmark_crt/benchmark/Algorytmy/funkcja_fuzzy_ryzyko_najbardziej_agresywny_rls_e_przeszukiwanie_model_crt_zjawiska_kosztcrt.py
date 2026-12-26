# Algorytmy/funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model_crt_zjawiska_kosztcrt.py
#
# (2026-12-20, decyzja użytkownika) Jak ..._model_crt_zjawiska, ale przeszukiwanie ocenia plany WYŁĄCZNIE na szynie
# zimnej (CRT): "jeżeli na CRT nie będzie zagrożenia, to na HRT też nie" (HRT reaguje szybciej i mocniej).
# Powód: rozkład kary bezpieczeństwa (testy/porownanie_z_norma.py) - >98 % kary to CRT (marznący deszcz przy CRT < 2 °C,
# CRT < -10 °C), a dotychczasowy koszt patrzył tylko na HRT; norma miała mniejszą karę, bo grzała więcej.
# Funkcja ryzyka BEZ zmian (czy grzać, cel T*); model HRT z członami zjawisk bez zmian (liczy moc 'fuzzy' w planach).
#
# Koszt (przeszukiwanie_momentu_zalaczenia.wybierz_plan_crt), horyzont 2 h:
#   J = w_E·Σ u_k² + w_C·Σ max(0, wym_k - CRT_k(plan))²
#   CRT_k(plan) = prognoza CRT funkcji ryzyka (bliźniak CRT + ślad wydanej mocy) + wpływ planowanej mocy przez bliźniak
#                 grzanie->CRT (K_H_CRT_KONTROLER, T1_H_CRT_KONTROLER - te same założenia co w prognozie).
#   wym_k ('kara', domyślnie) = -10 °C zawsze; 2 °C w blokach marznącego deszczu (blok 0: bieżący pomiar; dalej:
#         prognoza opadu > 0 i AT_prog > 0 i (AT_prog <= 1 lub CRT_prog <= 1) - ta sama definicja co w karze);
#   wym_k ('cel') = max(T*, -10) - cel funkcji ryzyka traktowany jako cel dla CRT.
# Kandydaci: (start, stop) x poziom mocy ('fuzzy' = regulator jak dotąd; liczba = stała moc [%]).
# Opcja wyprzedzania: przeszukiwanie także, gdy funkcja ryzyka nie każe grzać, ale w horyzoncie jest prognozowany
# marznący deszcz albo CRT < -10 °C.
# Nastawy przez env (do przesiewu): SZYNA_CRT_WE, SZYNA_CRT_WC, SZYNA_CRT_POZIOMY ('fuzzy' / 'fuzzy,100' / ...),
# SZYNA_CRT_WYM ('kara' / 'cel'), SZYNA_CRT_WYPRZEDZANIE (0/1).

import math
import os

import numpy as np

from funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model_crt_zjawiska import \
    KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSEPrzeszukiwanieModelCRTZjawiska, PROG_MARZNIECIA_C, PROG_OPADU
from funkcja_fuzzy_ryzyko_najbardziej_agresywny_model_adaptacyjny_przeszukiwanie import _fuzzy_najbardziej_agresywny
from funkcja_ryzyka_wspolne import RISK_HRT_ABSOLUTE_FLOOR_C, RISK_FREEZING_RAIN_TARGET_C, RISK_HRT_FLOOR_TARGET_C
from rdzen_kontrolera import (NANOS_PER_BIN, HORIZON_STEPS, STEP_SECONDS, K_H_CRT_KONTROLER, T1_H_CRT_KONTROLER,
                              SNIEG_TOPNIENIE_MM_S_NA_C, SNIEG_TOPNIENIE_SYGNAL)
from funkcja_ryzyka_wspolne import (RISK_SNOW_LINGER_THRESHOLD_MM, RISK_HRT_FLOOR_TRIGGER_C,
                                    RISK_FORECAST_COLD_TRIGGER_C)
from przeszukiwanie_momentu_zalaczenia import wybierz_plan_crt
from silniki_fuzzy import klamra_fl1

# Domyślne = ustawienie wybrane w przesiewie 2026-12-20 (etapy 3-4): koszt HRT (w_H 20) + CRT < 2 °C przy marznącym
# deszczu (w_C 20); poziomy mocy 'fuzzy', 20 %, 50 % (50 % dodane po naprawie śniegu: po usunięciu zbędnego grzania
# z zawieszonego licznika kara CRT < -10 °C wzrosła; poziom 50 % przywraca ją poniżej normy przy mniejszej energii;
# poziom 100 % dawał w Abisko +44 % energii).
W_E = float(os.environ.get('SZYNA_CRT_WE', '0.01'))
# 2026-12-22 (decyzja użytkownika, przesiew 7 lokalizacji x cały sezon, ocena karą A = CRT + śnieg HRT): DOMYŚLNIE
# hybryda - koszt CRT LINIOWY z w_C = 75 + człon HRT w_H = 20 + wyprzedzanie, bez zapasu Δ. w_C: 30/45/50 gorsze od
# normy (próg między 50 a 60), 60 i 75 lepsze w 7/7 (75 wybrane z zapasem od progu; 60 ma ~1-2 pp mniej energii).
# Stare ustawienie (kwadrat, w_C 20, bez wyprzedzania): SZYNA_CRT_LINIOWO=0 SZYNA_CRT_WC=20 SZYNA_CRT_WYPRZEDZANIE=0.
# 2026-12-23 (decyzja użytkownika po teście nocnym, wariant 'm1wc90'): DOMYŚLNIE w_C = 90 RAZEM z MROZ_TRYB='plan'
# (niżej). Sam tryb 'plan' przy w_C 75 spełniał kryterium (energia w dół, kara A <= +1 %) w 6/7 (Sapporo +1,16 %);
# w_C 90 domyka 7/7: energia -3,2..-17 %, kara A -6,2..+0,31 % względem poprzedniego domyślnego ('godz', w_C 75).
# Samo w_C 90 bez trybu 'plan' podnosi energię (+0,3..+4 %). Poprzednie domyślne: SZYNA_CRT_WC=75 SZYNA_CRT_MROZ_TRYB=norma.
W_C = float(os.environ.get('SZYNA_CRT_WC', '90'))
POZIOMY = tuple(p if p == 'fuzzy' else float(p)
                for p in os.environ.get('SZYNA_CRT_POZIOMY', 'fuzzy,20,50').split(',') if p)
# ŚNIEG (2026-12-20, decyzje użytkownika): licznik śniegu (spadło / stopiło się, topnienie z CRT jak w estymatorze
# bazowym); NIE grzej przy śniegu, dopóki przewidywana pokrywa w horyzoncie 2 h <= 5 mm (SZYNA_SNIEG_BRAMKA=1);
# w koszcie przeszukiwania kara w_S·Σ max(0, D_k - 5)² (SZYNA_CRT_WS, 0 = wyłączona).
# 2026-12-20: bramka DOMYŚLNIE WYŁĄCZONA po teście - licznik sterownika (mm opadu) zaniża prawdziwą pokrywę na szynie
# ~2,7x (Wrocław: licznik 8,8 mm, prawda 24 mm), więc bramka puszczała 24 mm śniegu (30 h > 5 mm). Patrz notatka zjawisk.
BRAMKA_SNIEGU = os.environ.get('SZYNA_SNIEG_BRAMKA', '0') == '1'
W_S = float(os.environ.get('SZYNA_CRT_WS', '0'))
# 1a (2026-12-21, decyzja użytkownika): zapas Δ w wymaganiu mrozowym kosztu CRT - wym_k = -10 + Δ (suchy mróz;
# marznący deszcz bez zmian). Powód (Kraków, cały sezon: kara CRT < -10 °C 115 tys. vs norma 32 tys.): plan celował
# dokładnie w -10 °C przy błędzie prognozy CRT 2 h ~2,7 °C, a kwadrat małego niedoboru był tańszy niż energia.
ZAPAS_MROZU_C = float(os.environ.get('SZYNA_CRT_ZAPAS_MROZU', '0'))
# Koszt liniowy (2026-12-21, decyzja użytkownika "działać tylko na CRT"): niedobory CRT i nadmiar śniegu liczone
# liniowo, jak w karze bezpieczeństwa symulatora. Razem z SZYNA_CRT_WH=0 (bez członu HRT) i SZYNA_CRT_WS > 0
# (śnieg na CRT wg licznika 'bilans_crt') = wariant "tylko CRT". Domyślnie 1 od 2026-12-22 (hybryda, patrz W_C); 0 = stary koszt kwadratowy.
LINIOWO = os.environ.get('SZYNA_CRT_LINIOWO', '1') == '1'
# POMYSŁ 1 (2026-12-23, test nocny; od 2026-12-23 DOMYŚLNIE 'plan' razem z w_C 90 - decyzja użytkownika): grzanie przeciw suchemu mrozowi CRT (powód 'ochrona CRT < -10'
# / 'suchy mróz', bez opadu). 'norma' = jak dotąd; 'plan' = funkcja ryzyka nie wymusza grzania, decyduje sam koszt CRT
# (bez członu HRT); 'off' = w suchym mrozie nie grzejemy wcale (wymaganie -10 °C zdjęte z kosztu). W obu trybach
# zostaje ochrona szyny GRZANEJ: HRT <= RISK_HRT_FLOOR_TRIGGER_C (-8 °C) -> grzanie jak dotąd. Skutek uboczny trybu
# 'plan': min HRT w sezonie spada z ok. -6 °C do -8 °C (próg ochrony), nadal powyżej -10 °C. 'off': kara +15 % (3 dni
# mrozu Suwałki) - odrzucony.
# POMYSŁ 2b (2026-12-23, test nocny, domyślnie WYŁĄCZONY): samouczące się w_C. Sterownik porównuje SKUTECZNOŚĆ grzania
# przewidzianą przez plan (Σ uniknięty niedobór CRT / Σ moc w horyzoncie 2 h, plan wybrany vs bez grzania) z
# ZREALIZOWANĄ, jako bezwymiarowy UŻYTECZNY UDZIAŁ ogrzania CRT: Σ unikniętego niedoboru / Σ ΔCRT od grzania
# (real: ślad grzania z ostatnich 2 h z bliźniaka grzanie->CRT, niedobór bez śladu minus zmierzony; plan: to samo
# w horyzoncie planu) - bez tego porównania 'na kWh' wychodzi systematycznie ~1,6-1,8x za sprawą kształtu narastania
# śladu (sprawdzone 2026-12-23). Obie sumy z zapominaniem ~3 doby. w_C_eff = w_C · clip(η_real / η_plan, 0,5..1,5): gdzie grzanie realnie usuwa
# mniej kary niż obiecuje plan (np. CRT i tak wychodzi nad próg), waga spada i sterownik grzeje mniej.
WC_ADAPT = os.environ.get('SZYNA_CRT_WC_ADAPT', '0') == '1'
WC_ADAPT_TAU_S = 3 * 86400.0
WC_ADAPT_ZAKRES = (0.5, 1.5)
WC_ADAPT_MIN_MASA = 4.0                # Σ ΔCRT [°C·blok 15 min], zanim adaptacja ruszy
MROZ_TRYB = os.environ.get('SZYNA_CRT_MROZ_TRYB', 'plan').strip().lower()
# KOŃCZENIE GRZANIA PRZED OCIEPLENIEM (2026-12-24, analiza przebiegów norma vs obecny; domyślnie WYŁĄCZONE).
# Ciepło wydane przeciw suchemu mrozowi dociera do CRT ze stałą czasową 4 h, a plan patrzy tylko 2 h naprzód: pod koniec
# mrozu płacimy za ciepło, które szyna oddaje już powyżej -10 °C (ok. 5 % energii sezonu).
#   użyteczność η = Σ w_j · P(CRT(t+j) < -10 °C), 12 h naprzód, w_j ~ zanikanie śladu grzania; CRT(t+j) = CRT teraz bez
#   śladu + 0,7·(profil godziny doby uczony na bieżąco) + zanikający ślad; niepewność σ = 0,45·√(godziny) °C.
# Rezygnacja z grzania w bloku 15 min, gdy η < OGON_PROG i mieści się w BUDŻECIE: sterownik prowadzi ślad ciepła,
# z którego zrezygnował, i z mierzonego CRT liczy, ile kary ono by oszczędziło; ta strata nie może przekroczyć
# OGON_BUDZET · (kara CRT zebrana dotąd). Dotyczy tylko grzania z wyprzedzeniem przeciw suchemu mrozowi: opad, marznący
# deszcz i ochrona HRT (-8 °C) bez zmian.
OGON_BUDZET = float(os.environ.get('SZYNA_CRT_OGON_BUDZET', '0'))      # 0 = wyłączone; 0.01 = najwyżej 1 % kary CRT
OGON_PROG = float(os.environ.get('SZYNA_CRT_OGON_PROG', '0.6'))
OGON_BLOKOW = 48                       # 12 h
OGON_A = math.exp(-STEP_SECONDS / T1_H_CRT_KONTROLER)
OGON_ZANIK = OGON_A ** np.arange(1, OGON_BLOKOW + 1)
OGON_WAGI = OGON_ZANIK / OGON_ZANIK.sum()
OGON_SIGMA_C = 0.45 * np.sqrt(np.arange(1, OGON_BLOKOW + 1) * STEP_SECONDS / 3600.0)

# ---------------------------------------------------------------------------------------------------------------
# ŚNIEG NA SZYNIE GRZANEJ (2026-12-20, punkt 1/2 użytkownika). Diagnoza (Suwałki, 30 najzimniejszych dni): przy
# słabym opadzie w mrozie (AT -9 °C) funkcja ryzyka daje cel 2 °C (wartość z tabeli normy dla CRT), a ciepło z szyny o
# HRT ~4 °C nie nadąża z topieniem: śnieg rośnie do 25 mm, norma (HRT 4-7 °C) trzyma < 2 mm. Licznik sterownika liczył
# mm opadu (w.e.) i topił z CRT, więc widział 1,9 mm zamiast 23 mm.
#
# Bilans ciepła warstwy śniegu na szynie (na m² powierzchni szyny pod śniegiem), sterownik zna tylko AT, HRT, GHI
# (geometria słońca) i intensywność opadu śniegu s [mm w.e./s]:
#   q_netto = h_k·max(HRT, 0) + q_opad·s·[HRT > 0] + a_ot·AT + (1 - albedo)·GHI      [W/m²]
#     h_k   = 10 W/m²K   - kontakt szyna-śnieg (ta sama wartość nominalna co w symulatorze, literatura: notatka
#                          literatura_wymiana_ciepla_szyna_snieg.md; ZAŁOŻENIE, nie pomiar)
#     q_opad = 100 W/m² na mm/h - ciepło potrzebne do stopienia spadającego śniegu (334 kJ/kg + ~8 %); oddaje go
#                          szyna, gdy HRT > 0
#     a_ot  = 5 W/m²K    - wymiana z powietrzem (konwekcja + promieniowanie, typowe 5-10 W/m²K dla spokojnego powietrza)
#     albedo = 0,8       - świeży śnieg
#   SWE (w.e.) rośnie o s·dt i maleje o max(0, q_netto)·dt / L_f (L_f = 334 kJ/kg).
# Grubość pokrywy (te same jednostki co kara w symulatorze): SWE / gęstość; gęstość świeżego śniegu Anderson (1976):
#   ρ = 50 + 1,7·(max(AT, -15) + 15)^1,5 kg/m³  (≈ 75 przy -9 °C, ≈ 150 przy 0 °C), mieszana wagowo z pokrywą.
#
# Cel HRT przy śniegu (dźwignie 1 i 3 użytkownika - pomoc powietrza i słońca obniża cel): najniższa HRT, przy której
# q_netto pokrywa opad (i stopi to, co już leży w ciągu CZAS_WYTOPIENIA), plus zapas:
#   HRT* = [L_f·s - q_opad·s - a_ot·AT - (1-albedo)·GHI + L_f·SWE/CZAS_WYTOPIENIA] / h_k + ZAPAS,
#   obcięte do [cel funkcji ryzyka (2 °C), CEL_MAKS].
# Dźwignia 2 (początek opadu): gdy na szynie nie ma śniegu (licznik < PROG_PUSTO) i opad dopiero się zaczął (< 15 min),
# a prognoza opadu nie widzi go w najbliższym bloku 15 min - nie grzejemy jeszcze; jeśli w następnym bloku dalej pada,
# grzejemy.
SNIEG_LICZNIK = os.environ.get('SZYNA_SNIEG_LICZNIK', 'bilans').strip().lower()      # 'bilans' / 'bilans_crt' / 'crt' (stary)
# 'bilans_crt' (2026-12-21, decyzja użytkownika: "model wewnątrz szyny" liczy na szynie zimnej): ten sam bilans ciepła,
# ale pokrywę topi temperatura CRT zamiast HRT - licznik szacuje śnieg na CRT (to, co liczy kara przy
# SZYNA_KARA_TYLKO_CRT=1 w symulatorze).
SNIEG_BILANS = SNIEG_LICZNIK in ('bilans', 'bilans_crt')
# WYMIANA Z OTOCZENIEM (2026-12-24, analiza przebiegów norma vs obecny). 'stary' = a_ot·AT + (1-albedo)·GHI: zakłada
# powierzchnię śniegu w 0 °C, więc w silnym mrozie traci do 100 W/m² i nic nie topi - licznik widział śnieg-widmo
# (Rovaniemi do 37 mm i 371 h > 1 mm, w symulatorze najwyżej 3,3 mm) i kazał go 'wytapiać' godzinami po opadzie.
# 'rosa' = powierzchnia śniegu min(punkt rosy + 2, 0) °C (parametryzacja pySnowClim; punkt rosy MIERZY urządzenie),
# promieniowanie długofalowe netto z zachmurzeniem (opad = pełne; dzień = 1 - ułamek słońca; noc = ostatnie znane),
# wymiana turbulentna i parowanie ze stałym h_c (wiatru urządzenie NIE mierzy; 3,1 W/m²K = wiatr ~3 m/s).
# UWAGA: ta sama parametryzacja temperatury powierzchni co w symulatorze - do potwierdzenia na prawdziwym śniegu.
SNIEG_OTOCZENIE = os.environ.get('SZYNA_SNIEG_OTOCZENIE', 'stary').strip().lower()      # 'stary' / 'rosa'
SNIEG_H_C_W_M2K = 3.1
SNIEG_CEL = os.environ.get('SZYNA_SNIEG_CEL', 'bilans').strip().lower()              # 'bilans' / 'stary'
SNIEG_POTWIERDZENIE = os.environ.get('SZYNA_SNIEG_POTWIERDZENIE', '1') == '1'
SNIEG_H_K_W_M2K = float(os.environ.get('SZYNA_SNIEG_HK', '10.0'))
SNIEG_A_OT_W_M2K = float(os.environ.get('SZYNA_SNIEG_AOT', '5.0'))
SNIEG_Q_OPAD_W_M2_NA_MM_H = 100.0
SNIEG_ALBEDO = 0.8
SNIEG_LF_J_NA_MM = 334000.0          # J/m² na mm w.e. (1 mm w.e. = 1 kg/m²)
SNIEG_ZAPAS_C = float(os.environ.get('SZYNA_SNIEG_ZAPAS', '1.0'))
SNIEG_CEL_MAKS_C = float(os.environ.get('SZYNA_SNIEG_CEL_MAKS', '10.0'))
SNIEG_CZAS_WYTOPIENIA_S = 3600.0
SNIEG_PROG_PUSTO_MM = 0.5
SNIEG_CZAS_POTWIERDZENIA_S = 900.0
SNIEG_OPAD_TRWA_KROKOW = 2            # rzutowanie: bieżący opad trwa >= 30 min
SNIEG_MARGINES_OCIEPLENIA_C = 1.0     # rzutowanie przy 'ocieplenie w ~30 min': szyna o tyle zimniejsza niż prognoza CRT
SNIEG_PROG_OCIEPLENIA_MM = 1.0        # ... i pokrywa w 2 h nie może przekroczyć tylu mm, inaczej grzejemy
SNIEG_POWODY = ('opad śniegu do wytopienia', 'zalegający śnieg', 'prognoza opadu pokazuje nadchodzący front')


def _klasa_powodu(reason, need_heat):
    """Diagnostyka (2026-12-23): klasa powodu grzania do rozkładu energii."""
    if not need_heat:
        return 'wyprzedzanie (plan CRT, bez need_heat)'
    r = reason.lower()
    if 'marzn' in r:
        return 'marznacy deszcz'
    if 'front' in r:
        return 'front opadu'
    if 'śnieg' in r or 'snieg' in r:
        return 'snieg'
    if 'ochrona' in r:
        return 'ochrona CRT < -10 (mroz)'
    if 'suchy' in r:
        return 'suchy mroz'
    return 'inne: ' + reason[:40]


def gestosc_swiezego_sniegu(at):
    """Anderson (1976), jak w SnowClim [kg/m³]."""
    return 50.0 + 1.7 * (max(at, -15.0) + 15.0) ** 1.5


def strumien_otoczenia(at, ghi, rosa=None, chmury=1.0):
    """Ciepło z otoczenia do pokrywy śniegu [W/m²] (ujemne = pokrywa stygnie), patrz SNIEG_OTOCZENIE."""
    slonce = (1.0 - SNIEG_ALBEDO) * max(ghi, 0.0)
    if SNIEG_OTOCZENIE != 'rosa' or rosa is None:
        return SNIEG_A_OT_W_M2K * at + slonce
    t_s = min(rosa + 2.0, 0.0)
    ta_k, ts_k = at + 273.15, t_s + 273.15
    e_a = 6.112 * math.exp(17.67 * rosa / (rosa + 243.5))
    e_s = 6.112 * math.exp(17.67 * t_s / (t_s + 243.5))
    eps = chmury + (1.0 - chmury) * 1.24 * (e_a / ta_k) ** (1.0 / 7.0)      # Brutsaert 1975, zachmurzenie liniowo
    # 1,74 K/hPa = L_s/c_p · 0,622/p (parowanie/szron przy tym samym współczynniku wymiany co ciepło jawne)
    return (0.98 * 5.67e-8 * (eps * ta_k ** 4 - ts_k ** 4)
            + SNIEG_H_C_W_M2K * ((at - t_s) + 1.74 * (e_a - e_s)) + slonce)


def bilans_sniegu(swe_mm, rho, s_mm_s, hrt, at, ghi, dt, rosa=None, chmury=1.0):
    """Jeden krok bilansu śniegu na szynie (patrz nagłówek). Zwraca (swe_mm, rho, stopione_mm)."""
    przyrost = max(s_mm_s, 0.0) * dt
    if przyrost > 0.0:
        rho_n = gestosc_swiezego_sniegu(at)
        rho = (swe_mm + przyrost) / (swe_mm / rho + przyrost / rho_n) if swe_mm > 0.0 else rho_n
    q = (SNIEG_H_K_W_M2K * max(hrt, 0.0)
         + (SNIEG_Q_OPAD_W_M2_NA_MM_H * s_mm_s * 3600.0 if hrt > 0.0 else 0.0)
         + strumien_otoczenia(at, ghi, rosa, chmury))
    stopione = min(swe_mm + przyrost, max(q, 0.0) * dt / SNIEG_LF_J_NA_MM)
    return max(0.0, swe_mm + przyrost - stopione), rho, stopione


def cel_hrt_sniegu(s_mm_s, at, ghi, swe_mm, rosa=None, chmury=1.0):
    """Najniższa HRT, przy której bilans topi opad + to, co leży, w CZAS_WYTOPIENIA (bez obcięcia, bez zapasu)."""
    s_h = max(s_mm_s, 0.0) * 3600.0
    potrzeba = (SNIEG_LF_J_NA_MM / 3600.0 * s_h - SNIEG_Q_OPAD_W_M2_NA_MM_H * s_h
                - strumien_otoczenia(at, ghi, rosa, chmury)
                + SNIEG_LF_J_NA_MM * swe_mm / SNIEG_CZAS_WYTOPIENIA_S)
    return potrzeba / SNIEG_H_K_W_M2K
WYMAGANIA = os.environ.get('SZYNA_CRT_WYM', 'kara').strip().lower()
# Wariant łączony (2026-12-20, po przesiewie: sam koszt CRT usuwał ochronę HRT - przy małym w_C przeszukiwanie wybierało
# "nie grzej", kara rosła kilkukrotnie): dotychczasowy koszt HRT (w_H = 20 jak MPC_WAGA_BEZPIECZENSTWO) + człon CRT.
W_H = float(os.environ.get('SZYNA_CRT_WH', '20'))
WYPRZEDZANIE = os.environ.get('SZYNA_CRT_WYPRZEDZANIE', '1') == '1'
WYM_MARZNACY_DESZCZ_C = 2.0          # próg kary bezpieczeństwa (symulacja_fizyczna: marznący deszcz, szyna < 2 °C)


# 2026-12-22 (prośba użytkownika): model HRT ze stygnięciem w dwóch członach (szybki + wolny, autotest przy pierwszym
# załączeniu, adaptacja wzmocnienia) - model_obiektu_rls_e_zjawiska_stygniecie.py. Na logu: RMSE 2 h przy grzaniu
# 2,91 -> 1,96 °C (Identyfikacja/Identyfikacja/ocena_stygniecie_hrt.py). Env SZYNA_HRT_STYGNIECIE=1 (domyślnie 0 =
# dotychczasowy model E z członami zjawisk).
HRT_STYGNIECIE = os.environ.get('SZYNA_HRT_STYGNIECIE', '0') == '1'


class KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSEPrzeszukiwanieModelCRTZjawiskaKosztCRT(
        KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSEPrzeszukiwanieModelCRTZjawiska):
    if HRT_STYGNIECIE:
        from model_obiektu_rls_e_zjawiska_stygniecie import ModelObiektuRLS_EZjawiskaStygniecie as MODEL_KLASA

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._poziom_w_bloku = 'fuzzy'
        self._need_w_przeszukaniu = False
        self._przeszukan_wyprzedzajacych = 0
        self._grzan_wyprzedzajacych = 0
        self._snieg_spadlo_mm = 0.0           # licznik śniegu: suma opadu śniegu
        self._snieg_stopilo_mm = 0.0          #                 suma stopionego (z CRT > 0, jak estymator bazowy)
        self._krokow_bramki_sniegu = 0        # kroki, w których bramka śniegu zdjęła need_heat
        self._snieg_swe_mm = 0.0              # licznik 'bilans': w.e. [mm] i gęstość pokrywy [kg/m³]
        self._snieg_rho = 100.0
        self._snieg_chmury = 1.0              # 'rosa': ostatnie znane zachmurzenie (0..1)
        self._snieg_od = None                 # chwila początku bieżącego opadu śniegu (dźwignia 2)
        self._krokow_potwierdzenia = 0        # kroki wstrzymane przez dźwignię 2
        self._krokow_bez_ocieplenia = 0       # kroki, w których bilans odrzucił wyjątek 'ocieplenie w ~30 min'
        self._cel_sniegu_c = float('nan')
        self._wc_akum = [0.0, 0.0, 0.0, 0.0]   # 2b: [uniknięty real, ΔCRT real, uniknięty plan, ΔCRT plan]
        self._wc_mnoznik_hist = []
        self._ogon_profil = np.zeros(96)      # kończenie grzania: profil godziny doby CRT bez śladu grzania [°C]
        self._ogon_srednia = None
        self._ogon_slad_c = 0.0               # ślad ciepła, z którego zrezygnowano [°C CRT]
        self._ogon_moc = 0.0                  # moc, z której zrezygnowano w bieżącym bloku [%]
        self._ogon_strata = 0.0               # kara, którą to ciepło by oszczędziło [°C·s]
        self._ogon_kara = 0.0                 # kara CRT zebrana dotąd [°C·s]
        self._ogon_blokow = 0
        self._energia_wg_powodu = {}          # diagnostyka 2026-12-23: suma mocy [%·krok] wg powodu grzania

    # ---------- licznik śniegu ----------
    @staticmethod
    def _rosa(row_data):
        v = row_data.get('PUNKT_ROSY_C')
        return None if v is None else float(v)

    def _estymuj_grubosc_sniegu_mm(self, row_data):
        """'bilans' (domyślnie): grubość pokrywy [mm] z bilansu ciepła (patrz nagłówek); 'crt': stary wzór bazowy
        (mm opadu w.e., topnienie z CRT). Oba liczą sumy 'spadło' / 'stopiło się' (w jednostkach licznika)."""
        dt = self._dt_sterowania
        if SNIEG_BILANS:
            s = float(row_data.get('SNOW_snieg', 0.0))
            if s > 0.0 or float(row_data.get('PRECIP_opad', 0.0)) > 0.0:
                self._snieg_chmury = 1.0
            elif float(row_data.get('GHI_PRZYBLIZONE_W_M2', 0.0)) > 5.0:
                self._snieg_chmury = min(max(1.0 - float(row_data.get('SLONCE_FRAKCJA', 0.0)), 0.0), 1.0)
            swe_przed = self._snieg_swe_mm
            self._snieg_swe_mm, self._snieg_rho, stopione = bilans_sniegu(
                swe_przed, self._snieg_rho, s,
                float(row_data['CRT_temp_niegrzana' if SNIEG_LICZNIK == 'bilans_crt' else 'HRT_temp_grzana']),
                float(row_data['AT_temp_powietrza']), float(row_data.get('GHI_PRZYBLIZONE_W_M2', 0.0)), dt,
                self._rosa(row_data), self._snieg_chmury)
            mm_na_swe = 1000.0 / self._snieg_rho
            self._snieg_spadlo_mm += s * dt * mm_na_swe
            self._snieg_stopilo_mm += stopione * mm_na_swe
            self._snieg_estymowany_mm = self._snieg_swe_mm * mm_na_swe
            self._dodaj_flopy(25)
            return self._snieg_estymowany_mm
        przyrost = float(row_data.get('SNOW_snieg', 0.0)) * dt
        klucz = 'CRT_temp_niegrzana' if SNIEG_TOPNIENIE_SYGNAL == 'CRT' else 'HRT_temp_grzana'
        ubytek = min(SNIEG_TOPNIENIE_MM_S_NA_C * max(float(row_data.get(klucz, 0.0)), 0.0) * dt,
                     self._snieg_estymowany_mm + przyrost)
        self._snieg_estymowany_mm = max(0.0, self._snieg_estymowany_mm + przyrost - ubytek)
        self._snieg_spadlo_mm += przyrost
        self._snieg_stopilo_mm += ubytek
        self._dodaj_flopy(6)
        return self._snieg_estymowany_mm

    def _prognoza_sniegu(self, row_data, intensywnosc, crt_prognoza, margines_c=0.0):
        """Pokrywa na końcu każdego bloku horyzontu przy obecnym tempie opadu (gdy prognoza opadu > 0) i topnieniu
        z prognozy CRT - ta sama logika co rzutowanie pokrywy w _plan_i_cele."""
        d = self._snieg_estymowany_mm
        tempo = float(row_data['SNOW_snieg'])
        wyn = []
        if SNIEG_BILANS:
            # bez grzania: szyna grzana ~ CRT - margines; AT z bieżącego pomiaru; bieżący opad trwa co najmniej
            # SNIEG_OPAD_TRWA_KROKOW bloków (prognoza intensywności nie widzi słabego śniegu)
            swe, rho = self._snieg_swe_mm, self._snieg_rho
            at, rosa = float(row_data['AT_temp_powietrza']), self._rosa(row_data)
            for k in range(HORIZON_STEPS):
                pada = (k < SNIEG_OPAD_TRWA_KROKOW and tempo > PROG_OPADU) or intensywnosc[k] > 0
                swe, rho, _ = bilans_sniegu(swe, rho, tempo if pada else 0.0, crt_prognoza[k] - margines_c, at, 0.0,
                                            STEP_SECONDS, rosa, 1.0 if pada else self._snieg_chmury)
                wyn.append(swe * 1000.0 / rho)
            return wyn
        for k in range(HORIZON_STEPS):
            pada = (k == 0 and tempo > PROG_OPADU) or intensywnosc[k] > 0
            d = max(0.0, d + ((tempo if pada else 0.0)
                              - SNIEG_TOPNIENIE_MM_S_NA_C * max(crt_prognoza[k], 0.0)) * STEP_SECONDS)
            wyn.append(d)
        return wyn

    def _bramka_sniegu(self, row_data, reason, need_heat, target, forecast_min_c, czas_teraz):
        """Decyzja użytkownika: przy śniegu NIE grzej, dopóki przewidywana pokrywa w 2 h <= 5 mm. Wtedy kaskada
        schodzi do niższych priorytetów (ochrona CRT przed -10 °C, suchy mróz), jak gdyby śniegu nie było."""
        if not (BRAMKA_SNIEGU and need_heat and (reason == 'opad śniegu do wytopienia'
                                                 or reason.startswith('zalegający śnieg'))):
            return need_heat, target, reason
        forecast_crt = self._prognoza_crt_pelna(czas_teraz)
        if not forecast_crt:
            return need_heat, target, reason
        intensywnosc = list(self._prognoza_intensywnosci_opadu(
            row_data, float(row_data['PRECIP_opad']) + float(row_data['SNOW_snieg'])))
        for lst in (forecast_crt, intensywnosc):
            while len(lst) < HORIZON_STEPS:
                lst.append(lst[-1])
        if max(self._prognoza_sniegu(row_data, intensywnosc, forecast_crt)) > RISK_SNOW_LINGER_THRESHOLD_MM:
            return need_heat, target, reason
        self._krokow_bramki_sniegu += 1
        crt = float(row_data['CRT_temp_niegrzana'])
        if crt <= RISK_HRT_FLOOR_TRIGGER_C or forecast_min_c <= RISK_FORECAST_COLD_TRIGGER_C:
            return True, RISK_HRT_FLOOR_TARGET_C, f'ochrona przed spadkiem CRT poniżej {RISK_HRT_ABSOLUTE_FLOOR_C:.0f}°C (bramka śniegu)'
        if float(row_data['AT_temp_powietrza']) <= self.at_low_freeze:
            return True, self.hrt_on_dry, 'suchy mróz'
        return False, crt, 'śnieg <= 5 mm w horyzoncie 2 h - bez grzania (bramka śniegu)'

    def _snieg_cel_i_potwierdzenie(self, row_data, reason, need_heat, target, forecast_min_c, czas_teraz):
        """Cel HRT przy śniegu z bilansu ciepła (dźwignie 1 i 3) + potwierdzenie początku opadu (dźwignia 2)."""
        s = float(row_data['SNOW_snieg'])
        pada = s > 0.0001
        if pada:
            if self._snieg_od is None:
                self._snieg_od = czas_teraz
        else:
            self._snieg_od = None
        self._cel_sniegu_c = float('nan')
        # dźwignia 1: wyjątek funkcji ryzyka 'CRT ociepli się w ~30 min -> nie grzej' tylko wtedy, gdy bilans śniegu
        # (szyna = prognoza CRT - margines) potwierdza, że pokrywa w 2 h zostanie <= SNIEG_PROG_OCIEPLENIA_MM.
        # Bez tego przy CRT ~0 °C i opadzie 1,4 mm/h prognoza +0,02 °C wyłączała grzanie (Suwałki, 6,3 mm).
        if (SNIEG_BILANS and not need_heat and reason.startswith('śnieg, ale prognoza szyny')):
            forecast_crt = self._prognoza_crt_pelna(czas_teraz)
            if forecast_crt:
                intensywnosc = list(self._prognoza_intensywnosci_opadu(row_data, float(row_data['PRECIP_opad']) + s))
                for lst in (forecast_crt, intensywnosc):
                    while len(lst) < HORIZON_STEPS:
                        lst.append(lst[-1] if lst else 0)
                if max(self._prognoza_sniegu(row_data, intensywnosc, forecast_crt,
                                             SNIEG_MARGINES_OCIEPLENIA_C)) > SNIEG_PROG_OCIEPLENIA_MM:
                    self._krokow_bez_ocieplenia += 1
                    need_heat = True
                    target = self.hrt_on_precip + min(self._snieg_estymowany_mm * self.risk_snow_penalty_per_mm_c,
                                                      self.risk_snow_penalty_max_c)
                    reason = SNIEG_POWODY[0]
        if not (need_heat and reason.startswith(SNIEG_POWODY)):
            return need_heat, target, reason
        at = float(row_data['AT_temp_powietrza'])
        front = reason.startswith(SNIEG_POWODY[2])
        if front and at > PROG_MARZNIECIA_C:
            return need_heat, target, reason          # front deszczowy - bez zmian
        # dźwignia 2: szyna pusta, opad dopiero ruszył, prognoza nie widzi opadu w najbliższym bloku -> czekamy
        if (SNIEG_POTWIERDZENIE and reason == SNIEG_POWODY[0] and self._snieg_od is not None
                and self._snieg_estymowany_mm < SNIEG_PROG_PUSTO_MM
                and (czas_teraz - self._snieg_od).total_seconds() < SNIEG_CZAS_POTWIERDZENIA_S):
            prog = list(self._prognoza_intensywnosci_opadu(row_data, float(row_data['PRECIP_opad']) + s))
            if len(prog) == 0 or int(prog[0]) == 0:
                self._krokow_potwierdzenia += 1
                crt = float(row_data['CRT_temp_niegrzana'])
                if crt <= RISK_HRT_FLOOR_TRIGGER_C or forecast_min_c <= RISK_FORECAST_COLD_TRIGGER_C:
                    return True, RISK_HRT_FLOOR_TARGET_C, f'ochrona przed spadkiem CRT poniżej {RISK_HRT_ABSOLUTE_FLOOR_C:.0f}°C (początek opadu)'
                if at <= self.at_low_freeze:
                    return True, self.hrt_on_dry, 'suchy mróz'
                return False, crt, 'początek opadu śniegu, brak prognozy dalszego opadu - czekamy 15 min'
        if SNIEG_CEL == 'bilans':
            s_cel = s if pada else 0.2 / 3600.0       # front: zakładany słaby opad 0,2 mm/h w.e.
            cel = cel_hrt_sniegu(s_cel, at, float(row_data.get('GHI_PRZYBLIZONE_W_M2', 0.0)),
                                 self._snieg_swe_mm if SNIEG_BILANS else 0.0,
                                 self._rosa(row_data), self._snieg_chmury) + SNIEG_ZAPAS_C
            cel = min(max(cel, target), SNIEG_CEL_MAKS_C)
            self._cel_sniegu_c = cel
            return need_heat, cel, reason
        return need_heat, target, reason

    # ---------- kończenie grzania przed ociepleniem ----------
    def _ogon_krok(self, row_data):
        """Co krok: kara CRT zebrana dotąd, strata z rezygnacji i ślad ciepła, z którego zrezygnowano."""
        dt = self._dt_sterowania
        crt, at = float(row_data['CRT_temp_niegrzana']), float(row_data['AT_temp_powietrza'])
        progi = [RISK_HRT_ABSOLUTE_FLOOR_C]
        if float(row_data['PRECIP_opad']) > PROG_OPADU and at > 0.0 and (crt <= PROG_MARZNIECIA_C or at <= PROG_MARZNIECIA_C):
            progi.append(WYM_MARZNACY_DESZCZ_C)
        for prog in progi:
            self._ogon_kara += dt * max(0.0, prog - crt)
            self._ogon_strata += dt * (max(0.0, prog - crt) - max(0.0, prog - crt - self._ogon_slad_c))
        z = math.exp(-dt / T1_H_CRT_KONTROLER)
        moc = 0.0 if self._ostatnia_moc_rzeczywista > 0.0 else self._ogon_moc
        self._ogon_slad_c = z * self._ogon_slad_c + (1.0 - z) * K_H_CRT_KONTROLER * moc / 100.0
        self._dodaj_flopy(15)

    def _slad_crt(self):
        return float((self._model_crt_C @ self._model_crt_x)[0, 0]) if getattr(self, '_model_crt_zbudowany', False) else 0.0

    def _ogon_ucz_profil(self, row_data, bin_id):
        x = float(row_data['CRT_temp_niegrzana']) - self._slad_crt()
        if self._ogon_srednia is None:
            self._ogon_srednia = x
        self._ogon_srednia += 0.0104 * (x - self._ogon_srednia)              # ~1 doba
        g = int(bin_id % 96)
        self._ogon_profil[g] += 0.25 * ((x - self._ogon_srednia) - self._ogon_profil[g])
        self._dodaj_flopy(8)

    def _ogon_uzytecznosc(self, row_data, bin_id):
        g, slad = int(bin_id % 96), self._slad_crt()
        godz = (g + np.arange(1, OGON_BLOKOW + 1)) % 96
        crt = (float(row_data['CRT_temp_niegrzana']) - slad + 0.7 * (self._ogon_profil[godz] - self._ogon_profil[g])
               + slad * OGON_ZANIK)
        self._dodaj_flopy(OGON_BLOKOW * 12)
        return float(sum(w * 0.5 * (1.0 + math.erf(v)) for w, v in zip(
            OGON_WAGI, (RISK_HRT_ABSOLUTE_FLOOR_C - crt) / (OGON_SIGMA_C * math.sqrt(2.0)))))

    def _ogon_rezygnuj(self, row_data, bin_id, moc_proc):
        eta = self._ogon_uzytecznosc(row_data, bin_id)
        if eta >= OGON_PROG:
            return False
        # strata już poniesiona + spodziewana ze śladu, który jeszcze wisi, i z tego bloku
        czeka = eta * (T1_H_CRT_KONTROLER * self._ogon_slad_c + STEP_SECONDS * K_H_CRT_KONTROLER * moc_proc / 100.0)
        return self._ogon_strata + czeka <= OGON_BUDZET * self._ogon_kara

    # ---------- 2b: samouczące się w_C ----------
    def _wc_mnoznik(self):
        ur, er, up, ep = self._wc_akum
        if er < WC_ADAPT_MIN_MASA or ep < WC_ADAPT_MIN_MASA or up <= 0.0:
            return 1.0
        return float(min(max((ur / er) / (up / ep), WC_ADAPT_ZAKRES[0]), WC_ADAPT_ZAKRES[1]))

    def _wc_adapt_krok(self, row_data):
        dt = self._dt_sterowania
        z = float(np.exp(-dt / WC_ADAPT_TAU_S))
        self._wc_akum = [v * z for v in self._wc_akum]
        crt = float(row_data['CRT_temp_niegrzana'])
        at = float(row_data['AT_temp_powietrza'])
        md = float(row_data['PRECIP_opad']) > PROG_OPADU and at > 0.0 and (crt <= PROG_MARZNIECIA_C or at <= PROG_MARZNIECIA_C)
        prog = WYM_MARZNACY_DESZCZ_C if md else RISK_HRT_ABSOLUTE_FLOOR_C + ZAPAS_MROZU_C
        # ślad grzania z OSTATNICH 2 h (to samo okno co plan): C·x(t) - C·A^N·x(t-N), bufor stanów bliźniaka
        slad = 0.0
        if getattr(self, '_model_crt_zbudowany', False):
            n_kr = int(round(HORIZON_STEPS * STEP_SECONDS / dt))
            if not hasattr(self, '_wc_bufor'):
                self._wc_bufor = []
                self._wc_CAN = self._model_crt_C @ np.linalg.matrix_power(self._model_crt_A, n_kr)
            x = self._model_crt_x.copy()
            self._wc_bufor.append(x)
            stary = self._wc_bufor.pop(0) if len(self._wc_bufor) > n_kr else np.zeros_like(x)
            slad = float((self._model_crt_C @ x)[0, 0] - (self._wc_CAN @ stary)[0, 0])
        unikniety = max(0.0, prog - (crt - slad)) - max(0.0, prog - crt)
        blok = dt / STEP_SECONDS
        self._wc_akum[0] += unikniety * blok
        self._wc_akum[1] += max(slad, 0.0) * blok
        if int(row_data['Timestamp'].value // 10**9) % 86400 < dt:
            self._wc_mnoznik_hist.append(self._wc_mnoznik())

    def _wc_adapt_plan(self, wyniki, wybrany):
        zero = next((w[1] for w in wyniki if w[0][0] == HORIZON_STEPS), None)
        wyb = next((w[1] for w in wyniki if w[0] == wybrany), None)
        if zero is None or wyb is None or wyb[3] <= 0.0:
            return
        # plan liczony na 2 h, ale obowiązuje tylko do następnego przeszukania (1 blok): skalujemy do 1 bloku
        udzial = 1.0 / HORIZON_STEPS
        self._wc_akum[2] += max(0.0, zero[1] - wyb[1]) * udzial
        self._wc_akum[3] += wyb[3] * udzial

    def _wymagania_crt(self, row_data, target, intensywnosc, at_prognoza, crt_prognoza):
        at = float(row_data['AT_temp_powietrza'])
        crt = float(row_data['CRT_temp_niegrzana'])
        md_teraz = float(row_data['PRECIP_opad']) > PROG_OPADU and at > 0.0 and \
            (crt <= PROG_MARZNIECIA_C or at <= PROG_MARZNIECIA_C)
        md = []
        for k in range(HORIZON_STEPS):
            if k == 0:
                md.append(md_teraz)
            else:
                md.append(intensywnosc[k] > 0 and at_prognoza[k] > 0.0
                          and (at_prognoza[k] <= PROG_MARZNIECIA_C or crt_prognoza[k] <= PROG_MARZNIECIA_C))
        if WYMAGANIA == 'cel':
            wym = [max(target, RISK_HRT_ABSOLUTE_FLOOR_C)] * HORIZON_STEPS
        else:
            wym = [WYM_MARZNACY_DESZCZ_C if m else RISK_HRT_ABSOLUTE_FLOOR_C + ZAPAS_MROZU_C for m in md]
        return wym, md

    def fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model_crt_zjawiska_kosztcrt(self, row_data):
        hrt_temp = float(row_data['HRT_temp_grzana'])
        at_temp = float(row_data['AT_temp_powietrza'])

        if self._autotest_startowy(row_data):
            self._krok_modelu_rls_e(row_data, hrt_temp, at_temp)
            self._ostatnia_moc_rzeczywista = self._ostatnia_moc_autotestu
            return self._ostatnia_moc_autotestu, {'faza': 'autotest', 'autotest_wynik': self.autotest_result}

        czas_teraz = row_data['Timestamp']
        precip = float(row_data['PRECIP_opad'])
        snow = float(row_data['SNOW_snieg'])

        self._krok_modelu_rls_e(row_data, hrt_temp, at_temp)
        korekta = self._model.korekta()

        target_temperature, need_heat, reason, forecast_min_c, warmup_soon = self._evaluate_risk_setpoint(row_data)
        need_heat, target_temperature, reason = self._snieg_cel_i_potwierdzenie(
            row_data, reason, need_heat, target_temperature, forecast_min_c, czas_teraz)
        need_heat, target_temperature, reason = self._bramka_sniegu(row_data, reason, need_heat, target_temperature,
                                                                    forecast_min_c, czas_teraz)
        if (MROZ_TRYB != 'norma' and need_heat and _klasa_powodu(reason, True) in ('ochrona CRT < -10 (mroz)', 'suchy mroz')
                and hrt_temp > RISK_HRT_FLOOR_TRIGGER_C and precip <= PROG_OPADU and snow <= 0.0):
            need_heat, reason = False, f'suchy mróz CRT - tryb {MROZ_TRYB}'
        poziom_ryzyka = self._poziom_ryzyka_funkcji(reason)
        deficyt_prognozy_c = max(0.0, target_temperature - forecast_min_c)

        if WC_ADAPT:
            self._wc_adapt_krok(row_data)
        if OGON_BUDZET > 0.0:
            self._ogon_krok(row_data)
        w_c_eff = W_C * self._wc_mnoznik() if WC_ADAPT else W_C

        bin_id = czas_teraz.value // NANOS_PER_BIN
        cel_hrt = target_temperature
        # przeszukanie: nowy blok 15 min ALBO funkcja ryzyka właśnie zaczęła kazać grzać w trakcie bloku (bez tego
        # start grzania przy nagłym marznącym deszczu czekałby do 15 min)
        if bin_id != self._ostatni_bin_przeszukania or (need_heat and not self._need_w_przeszukaniu):
            if OGON_BUDZET > 0.0 and bin_id != self._ostatni_bin_przeszukania:
                self._ogon_ucz_profil(row_data, bin_id)
            self._ogon_moc = 0.0
            self._ostatni_bin_przeszukania = bin_id
            self._need_w_przeszukaniu = need_heat
            self._dozwolone_grzanie_w_bloku = need_heat
            self._poziom_w_bloku = 'fuzzy'
            if need_heat or WYPRZEDZANIE:
                forecast_crt = self._prognoza_crt_pelna(czas_teraz)
                at_prognoza = list(self.temperature_prediction() or [])
                if forecast_crt and at_prognoza:
                    intensywnosc = list(self._prognoza_intensywnosci_opadu(row_data, precip + snow))
                    for lst in (forecast_crt, at_prognoza, intensywnosc):
                        while len(lst) < HORIZON_STEPS:
                            lst.append(lst[-1])
                    wym, md = self._wymagania_crt(row_data, target_temperature, intensywnosc, at_prognoza, forecast_crt)
                    zagrozenie = any(md) or min(forecast_crt[:HORIZON_STEPS]) < RISK_HRT_ABSOLUTE_FLOOR_C + ZAPAS_MROZU_C
                    if MROZ_TRYB == 'off' and not need_heat:
                        wym = [w_ if m else -1e9 for w_, m in zip(wym, md)]
                        zagrozenie = any(md)
                    if not need_heat:
                        cel_hrt = RISK_FREEZING_RAIN_TARGET_C if any(md) else RISK_HRT_FLOOR_TARGET_C
                    if need_heat or zagrozenie:
                        plan, typ, _ = self._plan_i_cele(row_data, cel_hrt, poziom_ryzyka, intensywnosc,
                                                         forecast_crt, at_prognoza, forecast_min_c)
                        predyktor = self._model.predyktor(czas_teraz, hrt_temp, plan, typ)
                        if predyktor is not None:
                            ghi_teraz = float(row_data.get('GHI_PRZYBLIZONE_W_M2', 0.0))
                            (start, _, poziom), wyniki_planow = wybierz_plan_crt(
                                predyktor, at_prognoza[:HORIZON_STEPS], [ghi_teraz] * HORIZON_STEPS, cel_hrt,
                                forecast_crt[:HORIZON_STEPS], wym, intensywnosc[:HORIZON_STEPS], korekta,
                                poziom_ryzyka, self._ocena_energia_ryzyko, _fuzzy_najbardziej_agresywny,
                                K_H_CRT_KONTROLER, T1_H_CRT_KONTROLER, POZIOMY, W_E, w_c_eff,
                                W_H if need_heat else 0.0, W_S,
                                self._prognoza_sniegu(row_data, intensywnosc, forecast_crt),
                                float(row_data['SNOW_snieg']), LINIOWO,
                                # topnienie dodatkowe od planu: h_k·ΔCRT / L_f [mm w.e./s/°C] -> mm pokrywy
                                SNIEG_H_K_W_M2K / SNIEG_LF_J_NA_MM * 1000.0 / self._snieg_rho, skladniki=WC_ADAPT)
                            if WC_ADAPT:
                                self._wc_adapt_plan(wyniki_planow, (start, _, poziom))
                            self._dozwolone_grzanie_w_bloku = (start == 0)
                            self._poziom_w_bloku = poziom
                            if OGON_BUDZET > 0.0 and start == 0 and not need_heat and not any(md):
                                moc_proc = 50.0 if poziom == 'fuzzy' else float(poziom)
                                if self._ogon_rezygnuj(row_data, bin_id, moc_proc):
                                    self._dozwolone_grzanie_w_bloku = False
                                    self._ogon_moc = moc_proc
                                    self._ogon_blokow += 1
                            self._przeszukan_okna += 1
                            if not need_heat:
                                self._przeszukan_wyprzedzajacych += 1
                                self._grzan_wyprzedzajacych += int(start == 0)
                        else:
                            self._dozwolone_grzanie_w_bloku = need_heat
                    else:
                        self._dozwolone_grzanie_w_bloku = False
            self._cel_hrt_w_bloku = cel_hrt
        cel_hrt = target_temperature if need_heat else getattr(self, '_cel_hrt_w_bloku', target_temperature)

        if not self._dozwolone_grzanie_w_bloku:
            power_percent = 0.0
            mnoznik_er = self._ocena_energia_ryzyko.krok_oceny(poziom_ryzyka, deficyt_prognozy_c, 0.0)
        elif self._poziom_w_bloku != 'fuzzy':
            power_percent = float(self._poziom_w_bloku)
            mnoznik_er = self._ocena_energia_ryzyko.krok_oceny(poziom_ryzyka, deficyt_prognozy_c, power_percent)
        else:
            blad_T_efektywny = (cel_hrt - hrt_temp) * korekta
            wynik = _fuzzy_najbardziej_agresywny(blad_T_efektywny, hrt_temp, snow > 0.0, precip > 0.0)
            mnoznik_er = self._ocena_energia_ryzyko.krok_oceny(poziom_ryzyka, deficyt_prognozy_c, wynik)
            power_percent = klamra_fl1(wynik * mnoznik_er)
            self._dodaj_flopy(40 + 9 + 5)

        self._ostatnia_moc_rzeczywista = power_percent
        self._krok_modelu(power_percent)
        if power_percent > 0.0:
            kl = _klasa_powodu(reason, need_heat)
            self._energia_wg_powodu[kl] = self._energia_wg_powodu.get(kl, 0.0) + power_percent
            self._korekta_suma_przy_grzaniu = getattr(self, '_korekta_suma_przy_grzaniu', 0.0) + power_percent * korekta

        par = self._model.parametry()
        return power_percent, {
            'target_temperature': target_temperature,
            'need_heat': need_heat,
            'reason': reason,
            'forecast_min_c': forecast_min_c,
            'warmup_soon': warmup_soon,
            'model_K_C_na_kW': float(par['K_C_na_kW']),
            'korekta_bledu': float(korekta),
            'mnoznik_energia_ryzyko': float(mnoznik_er),
            'dozwolone_grzanie_w_bloku': bool(self._dozwolone_grzanie_w_bloku),
            'poziom_w_bloku': str(self._poziom_w_bloku),
            'zjawisko': self._model.zjawisko_teraz() or '',
            'ogon_strata': float(self._ogon_strata),
            'ogon_kara': float(self._ogon_kara),
            'ogon_blokow': int(self._ogon_blokow),
            'snieg_licznik_mm': float(self._snieg_estymowany_mm),
            'snieg_spadlo_mm': float(self._snieg_spadlo_mm),
            'snieg_stopilo_mm': float(self._snieg_stopilo_mm),
            'snieg_cel_c': float(self._cel_sniegu_c),
            'snieg_krokow_potwierdzenia': int(self._krokow_potwierdzenia),
            'snieg_krokow_bez_ocieplenia': int(self._krokow_bez_ocieplenia),
        }
