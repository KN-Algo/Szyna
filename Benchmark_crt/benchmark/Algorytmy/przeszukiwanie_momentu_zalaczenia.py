# Algorytmy/przeszukiwanie_momentu_zalaczenia.py
#
# NOWY mechanizm (2026-10-19, na życzenie użytkownika): POŁĄCZENIE silnika fuzzy "pełnej
# adaptacji" (RLS + mnożnik energia/ryzyko - patrz funkcja_fuzzy_ryzyko_*_model_adaptacyjny.py
# i energia_ryzyko_wspolna.py) z przeszukiwaniem HORYZONTU 2h (HORIZON_STEPS=8 bloków
# 15-minutowych, ta sama siatka co MPC - mpc_wspolne.py): zamiast grzać natychmiast, gdy
# _evaluate_risk_setpoint zgłosi need_heat=True, sprawdzamy 9 kandydatów - "zacznij grzać od
# bloku i" dla i=0..7, plus "wcale w tym horyzoncie" (i=HORIZON_STEPS) - i wybieramy ten o
# najniższym koszcie (energia + kara bezpieczeństwa, TA SAMA filozofia kosztu co MPC - patrz
# mpc_wspolne._koszt_mpc/_kara_bezpieczenstwa_mpc).
#
# Fuzzy WCIĄŻ decyduje ILE grzać (z całą adaptacją RLS/energia-ryzyko) - to przeszukiwanie
# decyduje TYLKO, w którym bloku w ogóle wolno zacząć grzać. Dla bloków ON w próbnej symulacji,
# moc jest liczona TĄ SAMĄ ścieżką co w prawdziwym kroku (silnik fuzzy + korekta RLS + mnożnik
# energia/ryzyko), ale na PROGNOZOWANYM (nie prawdziwym) stanie przyszłych bloków - realna
# decyzja i tak zostanie przeliczona na żywo, krok po kroku, gdy ten blok faktycznie nadejdzie.
#
# MODEL DO SYMULACJI KANDYDATÓW: NIE autotest/SOPDT (ten jest w rozdzielczości kroku
# sterowania ~10s, zbyt kosztowny do przeskalowania na 9 kandydatów x 8 bloków na każde
# odświeżenie), ale FOPDT zbudowany z ŻYWEGO (a,b) z RLS, w rozdzielczości BLOKU 15-min -
# TA SAMA metoda co już istniejący funkcja_mpc_model_adaptacyjny.py (K=a/b, T1=1/b, bez
# drugiego bieguna/opóźnienia - uproszczenie uzasadnione tam samo, model RLS ma jeden biegun).
#
# STAN STARTOWY liczony ANALITYCZNIE na nowo przy KAŻDYM przeszukaniu (żadnego dodatkowego
# "pamiętanego" stanu bloku między wywołaniami): y0 = hrt_temp - crt_temp (realny, zmierzony
# "nadmiar" HRT nad nieogrzewaną szyną - to, co faktycznie dał dotychczasowy przebieg
# grzania), u0 = ostatnia REALNIE wydana moc. Z modelu y=C@x+D@u: x0 = (y0 - D*u0)/C.
#
# PROGNOZA OPADU per blok: z już istniejącego KontrolerRyzykaBazowy._prognoza_intensywnosci_opadu
# (8 wartości intensywności 0-3) - jeśli prognoza pokazuje nadchodzący opad w bloku k,
# scenariusze zakładające "czekaj do bloku >k" automatycznie dostają wyższą karę (fuzzy w tym
# bloku zobaczy jest_opad=True i silniej zareaguje/da wyższy cel efektywnie przez wyższe HRT
# wymagane) - to realizuje ideę użytkownika ("jeśli prognoza opadu jest bliska/silna, reaguj
# szybciej") przez już istniejący klasyfikator intensywności, bez specjalnej reguły.
#
# BEZPIECZEŃSTWO: żadnego hardkodowanego wyjątku dla priorytetu 1 (marznący deszcz) - na
# życzenie użytkownika ("mierz ryzyko, algorytm sam musi się regulować") - severity wchodzi do
# kosztu WYŁĄCZNIE przez target_temperature (marznący deszcz ma wyższy/ostrzejszy cel niż
# suchy mróz) i przez prognozę opadu wyżej - więc scenariusze "czekaj" dla poważnych/bliskich
# zagrożeń wychodzą kosztowo gorsze SAME Z SIEBIE, bez specjalnych reguł.
#
# CADENCJA: przeszukanie odświeżane raz na blok 15-min (jak MPC - bin_id), nie co krok
# sterowania - w ramach "dozwolonego" bloku moc liczona normalnie (fuzzy+RLS+energia/ryzyko)
# na ŻYWYCH danych, przeszukiwanie tylko mówi "czy ten blok wolno w ogóle zagrzać".

import copy

import numpy as np
from scipy import signal

from rdzen_kontrolera import HORIZON_STEPS, STEP_SECONDS, SNIEG_TOPNIENIE_MM_S_NA_C
from mpc_wspolne import MPC_WAGA_ENERGIA, MPC_WAGA_BEZPIECZENSTWO
from silniki_fuzzy import klamra_fl1
from funkcja_ryzyka_wspolne import RISK_SNOW_LINGER_THRESHOLD_MM
from model_obiektu_rls import A_MIN


def _zbuduj_model_blokowy(a, b):
    """FOPDT (K=a/b, T1=1/b, bez zera/opóźnienia) z żywego (a,b) RLS, zdyskretyzowany na
    siatce bloku 15-min - identyczna metoda co funkcja_mpc_model_adaptacyjny._odswiez_model_blokowy."""
    b_bezp = max(b, 1e-6)
    K = a / b_bezp
    T1 = 1.0 / b_bezp
    tf = signal.TransferFunction([K], [T1, 1.0])
    sys_ss = signal.tf2ss(tf.num, tf.den)
    A_d, B_d, C_d, D_d, _ = signal.cont2discrete(sys_ss, STEP_SECONDS, method='zoh')
    return A_d, B_d, C_d, D_d


def _stan_startowy(C_d, D_d, hrt_temp, crt_temp, ostatnia_moc_frac):
    """x0 analityczny z realnego y0=hrt-crt i ostatniej realnej mocy - patrz nagłówek pliku."""
    c_skalar = float(C_d[0, 0])
    if abs(c_skalar) < 1e-9:
        return np.zeros((C_d.shape[1], 1))
    y0 = hrt_temp - crt_temp
    d_skalar = float(D_d[0, 0])
    x0_skalar = (y0 - d_skalar * ostatnia_moc_frac) / c_skalar
    x0 = np.zeros((C_d.shape[1], 1))
    x0[0, 0] = x0_skalar
    return x0


def _symuluj_kandydata(blok_startowy, A_d, B_d, C_d, D_d, x0, crt_forecast, target_temperature,
                        korekta, intensywnosc_opadu, poziom_ryzyka_biezacy, energia_ryzyko_klon, fuzzy_fn):
    """
    Symuluje JEDNEGO kandydata (grzanie dozwolone od bloku `blok_startowy`; blok_startowy ==
    HORIZON_STEPS oznacza "wcale w tym horyzoncie") przez cały horyzont. Zwraca
    (koszt, moc_pierwszego_bloku_pct).

    poziom_ryzyka_biezacy: bieżący (REALNY, zmierzony TERAZ z _poziom_ryzyka_funkcji(reason))
        poziom ryzyka 0-4, trzymany STAŁY przez cały próbny horyzont - re-derywowanie pełnej
        kaskady priorytetów _evaluate_risk_setpoint dla KAŻDEGO przyszłego bloku wymagałoby
        prognozy wielu dodatkowych pól (grubość śniegu, wilgotność...), których nie mamy.
        Główna czułość na ryzyko w tym przeszukiwaniu i tak płynie z kary deficytu (niżej),
        nie z tego mnożnika - ten jest tylko drugorzędną korektą, jak w prawdziwym kroku.
    """
    x = x0.copy()
    moc_blokow = np.empty(HORIZON_STEPS, dtype=np.float64)
    hrt_pred_blokow = np.empty(HORIZON_STEPS, dtype=np.float64)

    for k in range(HORIZON_STEPS):
        # Estymata HRT na POCZĄTEK bloku k (stan x sprzed przesunięcia tym blokiem),
        # tak jak w rdzen_kontrolera._prognoza_zanikania_ciepla.
        hrt_estymata = crt_forecast[k] + float((C_d @ x)[0, 0])

        if k < blok_startowy:
            moc_pct = 0.0
        else:
            jest_opad = intensywnosc_opadu[k] > 0
            blad_T = target_temperature - hrt_estymata
            blad_T_eff = blad_T * korekta
            wynik = fuzzy_fn(blad_T_eff, hrt_estymata, jest_opad, jest_opad)
            deficyt = max(0.0, target_temperature - hrt_estymata)
            mnoznik = energia_ryzyko_klon.krok_oceny(poziom_ryzyka_biezacy, deficyt, wynik)
            moc_pct = klamra_fl1(wynik * mnoznik)

        moc_blokow[k] = moc_pct
        hrt_pred_blokow[k] = hrt_estymata
        u = moc_pct / 100.0
        x = A_d @ x + B_d * u

    deficyt_kara = np.maximum(target_temperature - hrt_pred_blokow, 0.0)
    koszt = float(MPC_WAGA_ENERGIA * np.sum(moc_blokow ** 2)
                  + MPC_WAGA_BEZPIECZENSTWO * np.sum(deficyt_kara ** 2))
    return koszt, moc_blokow[0]


def wybierz_moment_zalaczenia(a, b, hrt_temp, crt_temp, ostatnia_moc_procent, crt_forecast,
                               target_temperature, intensywnosc_opadu, korekta,
                               poziom_ryzyka_biezacy, energia_ryzyko_ewaluator, fuzzy_fn):
    """
    Przeszukuje HORIZON_STEPS+1 kandydatów ("zacznij od bloku i" dla i=0..HORIZON_STEPS-1,
    plus "wcale") i zwraca (blok_startowy_najlepszy, kandydaci) - kandydaci to lista
    (blok_startowy, koszt) dla diagnostyki/debugowania.

    energia_ryzyko_ewaluator: INSTANCJA OcenaEnergiaRyzyko kontrolera - klonowana (deepcopy)
    PRZED każdą próbną symulacją, żeby żadna z nich nie mutowała prawdziwego stanu wag.
    """
    A_d, B_d, C_d, D_d = _zbuduj_model_blokowy(max(a, A_MIN), b)
    x0 = _stan_startowy(C_d, D_d, hrt_temp, crt_temp, ostatnia_moc_procent / 100.0)

    wyniki = []
    for blok_startowy in range(HORIZON_STEPS + 1):
        klon = copy.deepcopy(energia_ryzyko_ewaluator)
        koszt, _ = _symuluj_kandydata(blok_startowy, A_d, B_d, C_d, D_d, x0, crt_forecast,
                                       target_temperature, korekta, intensywnosc_opadu,
                                       poziom_ryzyka_biezacy, klon, fuzzy_fn)
        wyniki.append((blok_startowy, koszt))

    najlepszy = min(wyniki, key=lambda w: w[1])[0]
    return najlepszy, wyniki


# ==========================================================================================================
# WARIANT 2026-12-13: przeszukiwanie z PREDYKCJĄ HRT WPROST Z MODELU (E albo C, model_obiektu_rls_e/_c), zamiast
# "CRT_prognoza + FOPDT(K, T) od y0 = HRT - CRT" wyżej. Ten sam koszt, te same kandydaty, ta sama ścieżka mocy
# (fuzzy + korekta + mnożnik energia/ryzyko) - różni się WYŁĄCZNIE tym, skąd bierze się przewidywane HRT.
# predyktor: obiekt z metodami hrt(), krok(at, ghi, moc_frac, dt_s), kopia() (model_obiektu_rls_e._PredyktorHRT).
# at_prognoza / ghi_prognoza: wejścia na kolejne bloki (AT z Kalmana, GHI - wartość bieżąca trzymana stała).
# ==========================================================================================================

def _symuluj_kandydata_z_modelu(blok_startowy, predyktor, at_prognoza, ghi_prognoza, target_temperature,
                                korekta, intensywnosc_opadu, poziom_ryzyka_biezacy, energia_ryzyko_klon, fuzzy_fn):
    p = predyktor.kopia()
    moc_blokow = np.empty(HORIZON_STEPS, dtype=np.float64)
    hrt_pred_blokow = np.empty(HORIZON_STEPS, dtype=np.float64)
    for k in range(HORIZON_STEPS):
        hrt_estymata = p.hrt()
        if k < blok_startowy:
            moc_pct = 0.0
        else:
            jest_opad = intensywnosc_opadu[k] > 0
            blad_T_eff = (target_temperature - hrt_estymata) * korekta
            wynik = fuzzy_fn(blad_T_eff, hrt_estymata, jest_opad, jest_opad)
            deficyt = max(0.0, target_temperature - hrt_estymata)
            mnoznik = energia_ryzyko_klon.krok_oceny(poziom_ryzyka_biezacy, deficyt, wynik)
            moc_pct = klamra_fl1(wynik * mnoznik)
        moc_blokow[k] = moc_pct
        hrt_pred_blokow[k] = hrt_estymata
        p.krok(at_prognoza[k], ghi_prognoza[k], moc_pct / 100.0, STEP_SECONDS)
    deficyt_kara = np.maximum(target_temperature - hrt_pred_blokow, 0.0)
    return float(MPC_WAGA_ENERGIA * np.sum(moc_blokow ** 2) + MPC_WAGA_BEZPIECZENSTWO * np.sum(deficyt_kara ** 2))


def wybierz_moment_zalaczenia_z_modelu(predyktor, at_prognoza, ghi_prognoza, target_temperature, intensywnosc_opadu,
                                       korekta, poziom_ryzyka_biezacy, energia_ryzyko_ewaluator, fuzzy_fn):
    wyniki = []
    for blok_startowy in range(HORIZON_STEPS + 1):
        klon = copy.deepcopy(energia_ryzyko_ewaluator)
        koszt = _symuluj_kandydata_z_modelu(blok_startowy, predyktor, at_prognoza, ghi_prognoza, target_temperature,
                                            korekta, intensywnosc_opadu, poziom_ryzyka_biezacy, klon, fuzzy_fn)
        wyniki.append((blok_startowy, koszt))
    return min(wyniki, key=lambda w: w[1])[0], wyniki


# ==========================================================================================================
# WARIANT 2026-12-20 (człony zjawisk, model_obiektu_rls_e_zjawiska): przeszukiwanie OKNA grzania (start, stop)
# z celem NA KAŻDY BLOK. Funkcja ryzyka się nie zmienia - podaje cel teraz; wołający rozkłada go na bloki
# horyzontu (cel zjawiska w blokach, w których zjawisko wg prognozy trwa, cel bez opadu - albo None = brak
# wymagania - po jego końcu). Kandydaci: "grzej od bloku s do bloku e-1" dla 0 <= s < e <= HORIZON_STEPS plus
# "wcale" (37 kandydatów). Dzięki kandydatom z e < HORIZON_STEPS koszt "grzej teraz" nie jest zawyżony energią
# grzania do końca horyzontu - jeśli inercja szyny wystarczy do końca zjawiska, wygrywa krótkie grzanie albo
# "wcale" (wcześniejsze wyłączenie). Decyzja dla bieżącego bloku: grzać, gdy najlepszy kandydat ma s == 0.
# Przy stałym celu i e = HORIZON_STEPS koszt kandydata jest identyczny z wybierz_moment_zalaczenia_z_modelu.
# ==========================================================================================================

def _symuluj_okno_z_modelu(start, stop, predyktor, at_prognoza, ghi_prognoza, cele, korekta, intensywnosc_opadu,
                           poziom_ryzyka_biezacy, energia_ryzyko_klon, fuzzy_fn):
    p = predyktor.kopia()
    energia = 0.0
    kara = 0.0
    for k in range(HORIZON_STEPS):
        hrt_estymata = p.hrt()
        cel = cele[k]
        moc_pct = 0.0
        if cel is not None:
            deficyt = max(0.0, cel - hrt_estymata)
            kara += deficyt * deficyt
            if start <= k < stop:
                jest_opad = intensywnosc_opadu[k] > 0
                wynik = fuzzy_fn((cel - hrt_estymata) * korekta, hrt_estymata, jest_opad, jest_opad)
                mnoznik = energia_ryzyko_klon.krok_oceny(poziom_ryzyka_biezacy, deficyt, wynik)
                moc_pct = klamra_fl1(wynik * mnoznik)
        energia += moc_pct * moc_pct
        p.krok(at_prognoza[k], ghi_prognoza[k], moc_pct / 100.0, STEP_SECONDS)
    return float(MPC_WAGA_ENERGIA * energia + MPC_WAGA_BEZPIECZENSTWO * kara)


def wybierz_okno_grzania_z_modelu(predyktor, at_prognoza, ghi_prognoza, cele, intensywnosc_opadu, korekta,
                                  poziom_ryzyka_biezacy, energia_ryzyko_ewaluator, fuzzy_fn):
    """Zwraca ((start, stop) najlepszy, lista ((start, stop), koszt)). cele: HORIZON_STEPS wartości (None = brak
    wymagania w bloku)."""
    kandydaci = [(s, e) for s in range(HORIZON_STEPS) for e in range(s + 1, HORIZON_STEPS + 1)]
    kandydaci.append((HORIZON_STEPS, HORIZON_STEPS))
    wyniki = []
    for s, e in kandydaci:
        klon = copy.deepcopy(energia_ryzyko_ewaluator)
        wyniki.append(((s, e), _symuluj_okno_z_modelu(s, e, predyktor, at_prognoza, ghi_prognoza, cele, korekta,
                                                      intensywnosc_opadu, poziom_ryzyka_biezacy, klon, fuzzy_fn)))
    return min(wyniki, key=lambda w: w[1])[0], wyniki


# ==========================================================================================================
# (2026-12-20, decyzja użytkownika) KOSZT LICZONY NA SZYNIE ZIMNEJ (CRT). Rozkład kary bezpieczeństwa pokazał,
# że >98 % kary to CRT (marznący deszcz przy CRT < 2 °C, CRT < -10 °C), a dotychczasowy koszt patrzył tylko na HRT.
# "Jeżeli na CRT nie będzie zagrożenia, to na HRT też nie" - HRT reaguje szybciej i mocniej.
#   CRT_k(plan) = prognoza CRT bez nowego grzania (bliźniak CRT + ślad już wydanej mocy) + Δ_k(plan),
#   Δ_{k+1} = a·Δ_k + (1 - a)·K_HC·u_k/100,  a = exp(-15 min / T_HC)  (bliźniak grzanie->CRT sterownika)
#   J = w_E·Σ u_k² + w_C·Σ max(0, wym_k - CRT_{k+1})²  [+ w_H·Σ max(0, T* - HRT_k)² - wariant łączony, w_h > 0]
#       [+ w_S·Σ max(0, D_k(plan) - 5 mm)² - pokrywa śniegu wg licznika sterownika, w_s > 0]
# wym_k - wymaganie na CRT w bloku k (wołający: np. 2 °C w blokach marznącego deszczu, -10 °C zawsze).
# Kandydaci: (start, stop, poziom mocy); poziom 'fuzzy' = moc z regulatora jak dotąd (uchyb na HRT), liczba = stała moc [%].
# ==========================================================================================================
def _symuluj_plan_crt(start, stop, poziom, predyktor, at_prognoza, ghi_prognoza, cel_hrt, crt_bez_grzania, wymagania,
                      korekta, intensywnosc_opadu, poziom_ryzyka_biezacy, energia_ryzyko_klon, fuzzy_fn,
                      k_hc_pelna, a_hc, w_e, w_c, w_h=0.0, w_s=0.0, snieg_bez=None, liniowo=False,
                      topnienie_mm_s_na_c=SNIEG_TOPNIENIE_MM_S_NA_C, skladniki=False):
    p = predyktor.kopia()
    def_suma = 0.0                         # skladniki=True (2026-12-23, adaptacja w_C): Σ niedoboru CRT i Σ mocy [%]
    e_lin = 0.0
    delta_suma = 0.0
    delta = 0.0
    snieg_plan = 0.0                       # dodatkowo stopiony śnieg dzięki planowi (z Δ CRT, jak licznik sterownika)
    energia = 0.0
    kara = 0.0
    for k in range(HORIZON_STEPS):
        moc_pct = 0.0
        if w_h > 0.0:                      # wariant łączony: dotychczasowy koszt HRT (jak _symuluj_okno_z_modelu)
            kara += (w_h / max(w_c, 1e-9)) * max(0.0, cel_hrt - p.hrt()) ** 2
        if start <= k < stop:
            if poziom == 'fuzzy':
                hrt_estymata = p.hrt()
                jest_opad = intensywnosc_opadu[k] > 0
                wynik = fuzzy_fn((cel_hrt - hrt_estymata) * korekta, hrt_estymata, jest_opad, jest_opad)
                mnoznik = energia_ryzyko_klon.krok_oceny(poziom_ryzyka_biezacy, max(0.0, cel_hrt - hrt_estymata), wynik)
                moc_pct = klamra_fl1(wynik * mnoznik)
            else:
                moc_pct = float(poziom)
        energia += moc_pct * moc_pct
        e_lin += moc_pct
        p.krok(at_prognoza[k], ghi_prognoza[k], moc_pct / 100.0, STEP_SECONDS)
        delta = a_hc * delta + (1.0 - a_hc) * k_hc_pelna * moc_pct / 100.0
        deficyt = max(0.0, wymagania[k] - (crt_bez_grzania[k] + delta))
        # liniowo (2026-12-21, decyzja użytkownika): niedobór liczony liniowo jak w karze bezpieczeństwa symulatora
        # (tam: całka °C·s) - mały niedobór zawsze coś kosztuje; domyślnie kwadrat (stare zachowanie)
        kara += deficyt if liniowo else deficyt * deficyt
        def_suma += deficyt
        delta_suma += delta
        if w_s > 0.0 and snieg_bez is not None:
            crt_k = crt_bez_grzania[k] + delta
            snieg_plan += topnienie_mm_s_na_c * (max(crt_k, 0.0) - max(crt_bez_grzania[k], 0.0)) * STEP_SECONDS
            nadmiar = max(0.0, snieg_bez[k] - snieg_plan - RISK_SNOW_LINGER_THRESHOLD_MM)
            kara += (w_s / max(w_c, 1e-9)) * (nadmiar if liniowo else nadmiar * nadmiar)
    if skladniki:
        return float(w_e * energia + w_c * kara), def_suma, e_lin, delta_suma
    return float(w_e * energia + w_c * kara)


def wybierz_plan_crt(predyktor, at_prognoza, ghi_prognoza, cel_hrt, crt_bez_grzania, wymagania, intensywnosc_opadu,
                     korekta, poziom_ryzyka_biezacy, energia_ryzyko_ewaluator, fuzzy_fn, k_hc_pelna, t_hc_s,
                     poziomy=('fuzzy',), w_e=0.01, w_c=20.0, w_h=0.0, w_s=0.0, snieg_bez=None, tempo_sniegu=0.0,
                     liniowo=False, topnienie_mm_s_na_c=SNIEG_TOPNIENIE_MM_S_NA_C, skladniki=False):
    """Zwraca ((start, stop, poziom) najlepszy, lista (kandydat, koszt)). crt_bez_grzania[k] = CRT na końcu bloku k.
    skladniki=True: koszt w liście to krotka (koszt, Σ niedoboru CRT, Σ mocy %, Σ ΔCRT od planu), wybór dalej po koszcie."""
    a_hc = float(np.exp(-STEP_SECONDS / t_hc_s))
    kandydaci = [(s, e, pz) for pz in poziomy for s in range(HORIZON_STEPS) for e in range(s + 1, HORIZON_STEPS + 1)]
    kandydaci.append((HORIZON_STEPS, HORIZON_STEPS, 'fuzzy'))
    wyniki = []
    for s, e, pz in kandydaci:
        klon = copy.deepcopy(energia_ryzyko_ewaluator) if pz == 'fuzzy' else None
        wyniki.append(((s, e, pz), _symuluj_plan_crt(s, e, pz, predyktor, at_prognoza, ghi_prognoza, cel_hrt,
                                                     crt_bez_grzania, wymagania, korekta, intensywnosc_opadu,
                                                     poziom_ryzyka_biezacy, klon, fuzzy_fn, k_hc_pelna, a_hc, w_e, w_c,
                                                     w_h, w_s, snieg_bez, liniowo, topnienie_mm_s_na_c,
                                                     skladniki)))
    if skladniki:
        return min(wyniki, key=lambda w: w[1][0])[0], wyniki
    return min(wyniki, key=lambda w: w[1])[0], wyniki
