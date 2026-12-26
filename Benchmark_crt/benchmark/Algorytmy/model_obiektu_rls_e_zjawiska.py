# Algorytmy/model_obiektu_rls_e_zjawiska.py
#
# (2026-12-20, koncepcja użytkownika) Model E HRT (model_obiektu_rls_e.ModelObiektuRLS_E) + UCZĄCE SIĘ CZŁONY ZJAWISK.
# Gdy sterownik wykrywa zjawisko (te same flagi, które widzi funkcja ryzyka):
#     'lod'    - marznący deszcz (opad przy CRT lub AT <= 1 °C),
#     'snieg'  - PADAJĄCY śnieg (2026-12-20: bez zalegającej pokrywy - patrz nagłówek algorytmu ..._zjawiska),
#     'deszcz' - opad deszczu powyżej progu marznięcia,
# do modelu dochodzą TRZY człony, osobny zestaw na każde zjawisko (3 x 3 parametry):
#     (1) opóźnienie grzania d_z   - moc działa na szynę później (śnieg/lód trzeba najpierw nagrzać/stopić),
#     (2) zmiana wzmocnienia dK_z  - część mocy idzie na topnienie/odparowanie, nie na szynę [°C/kW],
#     (3) przesunięcie o_z         - dodatkowe chłodzenie szyny przez opad, niezależne od grzania [°C].
#   HRT = AT_f + a + b·GHI_f/100 + [okno grzania: c0 + (K + dK_z)·P_f(t - d_z)] + o_z        (gdy zjawisko z trwa)
#   HRT = model E bez zmian                                                                    (gdy nie ma zjawiska)
#
# UCZENIE (co blok 5 min, jak model bazowy):
#   - blok jest "blokiem zjawiska z", gdy w co najmniej połowie kroków bloku flaga = z,
#   - w blokach zjawiska model BAZOWY (pogoda a,b i grzanie c0,K) NIE uczy się - inaczej wchłonąłby efekt zjawiska
#     (c0 zjechałby w dół przy każdym śniegu, a lambda = 1 nigdy by tego nie zapomniała); uczy się tylko człon zjawiska,
#     na reszcie y - model bazowy,
#   - (dK_z, o_z) - RLS liniowy w parametrach, regresory [1, P_f(t - d)·okno],
#   - d_z - nieliniowe, więc BANK KANDYDATÓW: osobny RLS dla każdego d z OPOZNIENIA_MIN (0/15/30/45/60 min); wybrany
#     ten o najmniejszym wykładniczo ważonym błędzie predykcji a priori (z histerezą, po MIN_BLOKOW_WYBORU blokach),
#   - człony zjawiska uczą się dopiero, gdy model bazowy jest po rozbiegu (1 doba) - inaczej o_z przejąłby brak
#     modelu pogody,
#   - po końcu zjawiska wyuczone wartości ZOSTAJĄ (decyzja użytkownika) i są punktem startu przy kolejnym zdarzeniu;
#     zapominanie (LAMBDA_ZJAWISKA) działa tylko w blokach zjawiska.
#   - projekcja po każdej aktualizacji: dK_z w [DK_MIN_FRAC, DK_MAX_FRAC]·K (fizycznie: zjawisko nie może odwrócić
#     znaku grzania), o_z w [O_MIN_C, O_MAX_C].
#
# PREDYKTOR (_PredyktorHRTZjawiska) - jak _PredyktorHRT, plus plan zjawiska na każdy blok horyzontu (wołający podaje,
# w których blokach zjawisko trwa, np. z prognozy intensywności opadu) - w tych blokach liczy człony zjawiska.
#
# PARAMETRY strojenia - dobrane testem syntetycznym testy/test_zjawiska_synteza.py (znane efekty, szum jak w danych).

import copy
from collections import deque

import numpy as np

import model_obiektu_rls_e as me
from model_obiektu_rls_e import (ModelObiektuRLS_E, _PredyktorHRT, _RLS, _alfa, KROK_UCZENIA_S, TAU_GRZ_S,
                                 P_NOM_KW, ROZBIEG_POGODY_KROKOW, LAMBDA_POGODA)

ZJAWISKA = ('snieg', 'deszcz', 'lod')
OPOZNIENIA_MIN = (0, 15, 30, 45, 60)
OPOZNIENIA_BLOKOW = tuple(int(round(m * 60 / KROK_UCZENIA_S)) for m in OPOZNIENIA_MIN)
LAMBDA_ZJAWISKA = 0.995        # zapominanie na blok zjawiska (5 min) - pamięć ~200 bloków = ~17 h zjawiska
P0_ZJAWISKA = (25.0, 0.25)     # niepewność startowa (o [°C²], dK [(°C/kW)²]). 2026-12-20: dK MAŁE - przy prawie stałej
                               # mocy (ciągłe grzanie, Suwałki) o i dK są współliniowe; przy dK0 = 4 RLS przypisywał efekt
                               # głównie dK i oba parametry uciekały w granice projekcji (dK -80% K, o +2 °C) także bez
                               # żadnego prawdziwego efektu. Z małym P0 stały efekt trafia do o, dK uczy się z pobudzenia.
                               # Diagonala P jest też przycinana do P0 (anti-windup kowariancji przy zapominaniu).
LAMBDA_WYNIKU = 0.98           # ważenie błędu kandydatów opóźnienia (pamięć ~50 bloków = ~4 h)
MIN_BLOKOW_WYBORU = 24         # tyle bloków zjawiska (2 h), zanim wolno wybrać d > 0
HISTEREZA_WYBORU = 0.85        # nowy kandydat musi mieć wynik < 0,85 x wynik obecnego
DK_MIN_FRAC, DK_MAX_FRAC = -0.8, 0.3
O_MIN_C, O_MAX_C = -10.0, 2.0
UDZIAL_BLOKU = 0.5
# Zabezpieczenie kontrastu (2026-12-20): człony zjawiska są identyfikowalne tylko wtedy, gdy są też okresy BEZ zjawiska
# (różnica między nimi). Gdy zjawisko zajmuje > MAKS_UDZIAL_ZJAWISK ostatnich OKNO_KONTRASTU_BLOKOW bloków, uznajemy je
# za "nowy stan normalny": model bazowy uczy się zwyczajnie, człony nie uczą się i nie są używane w predykcji
# (test syntetyczny 'zero_ciagle': bez tego o_z uciekał do +2 / -9 °C, RMSE 2 h 4-7,7 °C vs 2,3 °C samego modelu E).
OKNO_KONTRASTU_BLOKOW = int(48 * 3600 / KROK_UCZENIA_S)
MAKS_UDZIAL_ZJAWISK = 0.9   # 2026-12-20: było 0,5 - wyłączało poprawne człony przy częstych zjawiskach (test ciężki)
# Test przydatności (2026-12-20, test ciężkich warunków): sam próg udziału wyłączał POPRAWNIE nauczone człony, gdy
# zjawiska są częste (scenariusz 'czeste', ~70% czasu: RMSE 2 h 7,7 °C z progiem 0,5 vs 0,5-1,2 °C bez progu).
# Człon jest używany w predykcji tylko, gdy jego ważony błąd a priori < PROG_PRZYDATNOSCI x błąd bez członów.
PROG_PRZYDATNOSCI = 0.8

# ---------- NASTAWY UCZENIA (2026-12-20, prośba użytkownika: "ostrzejsze nastawy, żeby szybciej / wolniej") ----------
# Wybór: env SZYNA_ZJ_NASTAWY albo ustaw_nastawy(nazwa) PRZED utworzeniem modelu. 'domyslne' = wartości powyżej.
#   lam_z   - zapominanie członów na blok zjawiska (mniejsze = szybciej zapomina / szybciej się przestawia),
#   p0      - niepewność startowa (o, dK) - większa = większe pierwsze kroki RLS,
#   lam_w   - pamięć błędu kandydatów opóźnienia, min - bloków przed wyborem d > 0, hist - histereza wyboru,
#   start   - wartości startowe (o [°C], dK [ułamek K0]) na zjawisko: 'pesymistyczny_start' zakłada z góry, że śnieg/lód
#             chłodzą i osłabiają grzanie, więc przy PIERWSZYM zdarzeniu sterownik grzeje wcześniej, zanim się nauczy.
_START_ZERO = {'snieg': (0.0, 0.0), 'deszcz': (0.0, 0.0), 'lod': (0.0, 0.0)}
NASTAWY = {
    'wolne':          dict(lam_z=0.999, p0=(4.0, 0.05), lam_w=0.99, min=48, hist=0.80, start=_START_ZERO),
    'domyslne':       dict(lam_z=0.995, p0=(25.0, 0.25), lam_w=0.98, min=24, hist=0.85, start=_START_ZERO),
    'szybkie':        dict(lam_z=0.98, p0=(100.0, 1.0), lam_w=0.95, min=12, hist=0.90, start=_START_ZERO),
    'bardzo_szybkie': dict(lam_z=0.95, p0=(400.0, 4.0), lam_w=0.90, min=6, hist=0.95, start=_START_ZERO),
    'pesymistyczny_start': dict(lam_z=0.995, p0=(25.0, 0.25), lam_w=0.98, min=24, hist=0.85,
                                start={'snieg': (-1.5, -0.3), 'deszcz': (-0.5, -0.1), 'lod': (-1.0, -0.3)}),
}
NASTAWY_NAZWA = 'domyslne'
START_ZJAWISK = dict(_START_ZERO)


def ustaw_nastawy(nazwa):
    """Przestawia globalne nastawy uczenia członów (działa na modele tworzone PO wywołaniu)."""
    global LAMBDA_ZJAWISKA, P0_ZJAWISKA, LAMBDA_WYNIKU, MIN_BLOKOW_WYBORU, HISTEREZA_WYBORU, START_ZJAWISK, NASTAWY_NAZWA
    n = NASTAWY[nazwa]
    LAMBDA_ZJAWISKA, P0_ZJAWISKA, LAMBDA_WYNIKU = n['lam_z'], tuple(n['p0']), n['lam_w']
    MIN_BLOKOW_WYBORU, HISTEREZA_WYBORU, START_ZJAWISK = n['min'], n['hist'], dict(n['start'])
    NASTAWY_NAZWA = nazwa


import os as _os                                                               # noqa: E402
if _os.environ.get('SZYNA_ZJ_NASTAWY'):
    ustaw_nastawy(_os.environ['SZYNA_ZJ_NASTAWY'])


def _filtruj_opoznione(pf_d, hist_p, p_kw_teraz, al):
    """Krok filtrów P_f opóźnionych o kandydatów: d = 0 - moc bieżąca (= bazowe P_f), d > 0 bloków - średnia moc
    bloku sprzed d bloków (hist_p[-1] = ostatni zamknięty blok). Kwantyzacja opóźnienia do bloku 5 min."""
    for i, d in enumerate(OPOZNIENIA_BLOKOW):
        p = p_kw_teraz if d == 0 else hist_p[-d]
        pf_d[i] += al * (p - pf_d[i])


def _przytnij_kowariancje(P, p0):
    """Anti-windup: gdy diagonala P przekracza wartość startową (zapominanie bez pobudzenia), skaluje wiersz/kolumnę."""
    for i in range(len(p0)):
        if P[i, i] > p0[i]:
            c = np.sqrt(p0[i] / P[i, i])
            P[i, :] *= c
            P[:, i] *= c


class _CzlonZjawiska:
    """Trzy uczone człony jednego zjawiska: bank RLS (o, dK) po kandydatach opóźnienia + wybór opóźnienia."""

    def __init__(self, lam=None, p0=None, start=(0.0, 0.0)):
        lam = LAMBDA_ZJAWISKA if lam is None else lam
        p0 = P0_ZJAWISKA if p0 is None else p0
        self.rls = [_RLS(list(start), p0, lam) for _ in OPOZNIENIA_BLOKOW]
        self.p0 = np.asarray(p0, dtype=float)
        self.wynik = np.zeros(len(OPOZNIENIA_BLOKOW))
        self.wybrany = 0
        self.n = 0
        self.wynik_bez = 0.0          # ten sam ważony błąd a priori, ale BEZ członów (o = dK = 0, d = 0)

    def ucz(self, y_reszta_bez_grzania, c0, K, pf_d, okno):
        """y_reszta_bez_grzania = HRT - pogoda; pf_d[i] = P_f opóźnione o kandydata i."""
        for i, r in enumerate(self.rls):
            u = pf_d[i] if okno else 0.0
            cel = y_reszta_bez_grzania - ((c0 + K * u) if okno else 0.0)
            if i == 0:
                self.wynik_bez = LAMBDA_WYNIKU * self.wynik_bez + cel * cel
            phi = np.array([1.0, u])
            e = cel - r.prognoza(phi)
            self.wynik[i] = LAMBDA_WYNIKU * self.wynik[i] + e * e
            r.ucz(phi, cel)
            _przytnij_kowariancje(r.P, self.p0)
            r.th[0] = min(max(r.th[0], O_MIN_C), O_MAX_C)
            r.th[1] = min(max(r.th[1], DK_MIN_FRAC * K), DK_MAX_FRAC * K)
        self.n += 1
        if self.n >= MIN_BLOKOW_WYBORU:
            naj = int(np.argmin(self.wynik))
            if naj != self.wybrany and self.wynik[naj] < HISTEREZA_WYBORU * self.wynik[self.wybrany]:
                self.wybrany = naj

    def przydatny(self):
        """Test przydatności (2026-12-20): człony wolno użyć w predykcji, gdy na ostatnich blokach zjawiska
        (pamięć LAMBDA_WYNIKU) prognozują lepiej niż sam model bazowy."""
        return self.wynik[self.wybrany] <= PROG_PRZYDATNOSCI * self.wynik_bez

    def o(self):
        return float(self.rls[self.wybrany].th[0])

    def dK(self):
        return float(self.rls[self.wybrany].th[1])

    def opoznienie_min(self):
        return OPOZNIENIA_MIN[self.wybrany]


class ModelObiektuRLS_EZjawiska(ModelObiektuRLS_E):

    def __init__(self, lam_pogoda=LAMBDA_POGODA, lam_zjawiska=None, p0_zjawiska=None):
        super().__init__(lam_pogoda=lam_pogoda)
        self.zjawiska = {z: _CzlonZjawiska(lam_zjawiska, p0_zjawiska,
                                           (START_ZJAWISK[z][0], START_ZJAWISK[z][1] * me.K0_C_NA_KW))
                         for z in ZJAWISKA}
        self._zjawisko_teraz = None
        self._licznik_zjawisk = {z: 0 for z in ZJAWISKA}
        self._suma_p = 0.0
        self._n_p = 0
        dmax = max(OPOZNIENIA_BLOKOW)
        self._hist_p = deque([0.0] * (dmax + 1), maxlen=dmax + 1)   # średnia surowa moc [kW] zamkniętych bloków 5 min
        self._pf_d = np.zeros(len(OPOZNIENIA_BLOKOW))                # P_f opóźnione o kandydatów - filtr NA KROKU
        self._suma_pf_d = np.zeros(len(OPOZNIENIA_BLOKOW))           #   sterowania (jak bazowe _pf), średnia bloku
        self._ostatni_czas_zj = None                                 #   do uczenia
        self.n_blokow_zjawisk = 0
        self._ostatnie_zjawisko_bloku = None
        self._hist_zjawisk = deque(maxlen=OKNO_KONTRASTU_BLOKOW)

    def czlony_aktywne(self):
        """Czy jest kontrast (zjawisko nie dominuje ostatnich 48 h) - patrz MAKS_UDZIAL_ZJAWISK."""
        if not self._hist_zjawisk:
            return True
        return sum(self._hist_zjawisk) / len(self._hist_zjawisk) <= MAKS_UDZIAL_ZJAWISK

    # ---------- wejście ----------
    def ustaw_zjawisko(self, z):
        """Wołane PRZED krok(): None albo jedno z ZJAWISKA (flagi funkcji ryzyka w tym kroku)."""
        self._zjawisko_teraz = z if z in ZJAWISKA else None

    def zjawisko_teraz(self):
        return self._zjawisko_teraz

    def krok(self, timestamp, hrt, at, ghi, moc_frac_poprzednia):
        dt = 10.0 if self._ostatni_czas_zj is None else max((timestamp - self._ostatni_czas_zj).total_seconds(), 1e-3)
        self._ostatni_czas_zj = timestamp
        super().krok(timestamp, hrt, at, ghi, moc_frac_poprzednia)   # może zamknąć poprzedni blok (-> _hist_p)
        p_kw = moc_frac_poprzednia * P_NOM_KW
        _filtruj_opoznione(self._pf_d, self._hist_p, p_kw, _alfa(dt, TAU_GRZ_S))
        self._suma_pf_d += self._pf_d
        self._suma_p += p_kw
        self._n_p += 1
        if self._zjawisko_teraz is not None:
            self._licznik_zjawisk[self._zjawisko_teraz] += 1

    def _baza_gotowa(self):
        return self.n_uczen_pogody >= ROZBIEG_POGODY_KROKOW or self.n_blokow >= ROZBIEG_POGODY_KROKOW

    def _zamknij_blok(self):
        n = self._n
        hrt, at, ghi, pf, okno_frac = self._suma / n
        p_blok = self._suma_p / max(self._n_p, 1)
        self._suma_p, self._n_p = 0.0, 0
        self._hist_p.append(p_blok)
        pf_d_blok = self._suma_pf_d / max(n, 1)
        self._suma_pf_d[:] = 0.0
        z, ile = max(self._licznik_zjawisk.items(), key=lambda kv: kv[1])
        z = z if ile >= UDZIAL_BLOKU * n else None
        self._licznik_zjawisk = {k: 0 for k in ZJAWISKA}
        self._ostatnie_zjawisko_bloku = z
        self._hist_zjawisk.append(z is not None)

        if z is None or not self._baza_gotowa() or not self.czlony_aktywne():
            super()._zamknij_blok()
            return
        # blok zjawiska: model bazowy zamrożony, uczy się tylko człon zjawiska
        self._suma[:] = 0.0
        self._n = 0
        phi_w, offset = self._pogoda_z_bloku(at, ghi)
        self._ostatnie_phi_off = (phi_w, offset)
        self.n_blokow += 1
        self.n_blokow_zjawisk += 1
        y = hrt - offset - self.pogoda.prognoza(phi_w)
        self.zjawiska[z].ucz(y, float(self.grzanie.th[0]), self.K_c_na_kw(), pf_d_blok, okno_frac > 0.0)

    # ---------- predyktor ----------
    def predyktor(self, timestamp, hrt_teraz, plan_zjawiska=None, typ_planu=None):
        """plan_zjawiska: lista bool na kolejne bloki 15 min (czy zjawisko typ_planu trwa); None = brak zjawisk
        w horyzoncie. Stan "teraz" (do korekty biasu) - bieżąca flaga zjawiska."""
        if self._ostatnie_phi_off is None:
            return None
        t_od = None if self._ostatnia_moc_dodatnia is None else \
            (timestamp - self._ostatnia_moc_dodatnia).total_seconds()
        if not self.czlony_aktywne():
            return _PredyktorHRTZjawiska(self, hrt_teraz, t_od, None, None, None)
        return _PredyktorHRTZjawiska(self, hrt_teraz, t_od, self._zjawisko_teraz, plan_zjawiska, typ_planu)

    def parametry(self):
        p = super().parametry()
        for z, c in self.zjawiska.items():
            p[f'{z}_o_C'] = c.o()
            p[f'{z}_dK_C_na_kW'] = c.dK()
            p[f'{z}_opoznienie_min'] = c.opoznienie_min()
            p[f'{z}_n_blokow'] = c.n
        return p


class _PredyktorHRTZjawiska(_PredyktorHRT):

    def __init__(self, model, hrt_teraz, t_od_mocy_s, zjawisko_teraz, plan, typ_planu):
        self._zj_teraz = zjawisko_teraz
        self._plan = list(plan) if plan is not None else []
        self._typ = typ_planu
        self._kb = 0                                   # indeks bloku 15 min horyzontu
        self._hist_p = deque(model._hist_p, maxlen=model._hist_p.maxlen)
        self._pf_d = model._pf_d.copy()
        self._czlony = {z: (c.o(), c.dK(), c.wybrany) if c.przydatny() else None for z, c in model.zjawiska.items()}
        super().__init__(model, hrt_teraz, t_od_mocy_s)   # liczy bias przez hrt() - stan "teraz"

    def _aktywne(self):
        """(typ zjawiska albo None) w bieżącym bloku predykcji."""
        if self._kb == 0:
            return self._zj_teraz          # chwila startu - flaga zmierzona teraz (do niej liczony bias)
        if self._typ is None or not self._plan:
            return None
        return self._typ if self._plan[min(self._kb, len(self._plan) - 1)] else None

    def hrt(self):
        h = self._off + float(self._phi @ self._thw) + self._bias
        z = self._aktywne()
        okno = self._okno()
        if z is None or self._czlony.get(z) is None:
            if okno:
                h += self._c0 + self._K * self._pf
            return h
        o, dK, i = self._czlony[z]
        if okno:
            h += self._c0 + (self._K + dK) * self._pf_d[i]
        return h + o

    def krok(self, at, ghi, moc_frac, dt_s):
        n = max(int(round(dt_s / KROK_UCZENIA_S)), 1)
        al = _alfa(KROK_UCZENIA_S, TAU_GRZ_S)
        for _ in range(n):
            _filtruj_opoznione(self._pf_d, self._hist_p, moc_frac * P_NOM_KW, al)
            self._hist_p.append(moc_frac * P_NOM_KW)
        super().krok(at, ghi, moc_frac, dt_s)
        self._kb += 1

    def kopia(self):
        k = super().kopia()
        k._hist_p = deque(self._hist_p, maxlen=self._hist_p.maxlen)
        k._pf_d = self._pf_d.copy()
        return k
