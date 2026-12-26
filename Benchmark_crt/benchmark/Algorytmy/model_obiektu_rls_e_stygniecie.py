# Algorytmy/model_obiektu_rls_e_stygniecie.py
#
# (2026-12-22, prośba użytkownika) Model E z poprawionym STYGNIĘCIEM po grzaniu.
#
# Problem modelu E (model_obiektu_rls_e.py): grzanie = c0 + K·P_f, P_f = moc przez filtr τ = 40 min, aktywne w oknie
# 4 h po grzaniu. Po wyłączeniu całe ciepło znika z τ = 40 min, a w danych szyna szybko traci ~połowę nadwyżki
# (ciepło przy grzałce/czujniku), potem stoi wyżej i stygnie powoli - z bezwładnością wymiany z otoczeniem.
# Na teście grzania 30.04 model przewidywał spadek do 13-17 °C zamiast ~20 °C.
#
# STRUKTURA:
#   HRT = AT_f + a + b·GHI_f/100                     (pogoda - bez zmian, model E, RLS a, b)
#         + K_s · P_s + K_w · P_w                    (grzanie: dwa człony mocy, bez okna i bez c0)
#     P_s = moc [kW] przez filtr τ_s (szybki): ciepło przy grzałce/czujniku, znika szybko po wyłączeniu,
#     P_w = moc [kW] przez filtr τ_w (wolny): ciepło zmagazynowane w szynie, oddawane do otoczenia (bilans Newtona:
#           nadwyżka nad temperaturą "pogodową" AT_f + a + b·GHI_f zanika z τ_w). Po wyłączeniu zostaje sama
#           część pogodowa (AT i słońce) - grzanie nie przesuwa już niczego na stałe.
#   Brak okna 4 h i c0: człony same zanikają do zera (koniec "okna" wynika z dynamiki, nie z zegara).
#   Na logu (autotest 22.04): K_s 2,4 °C/kW, τ_s 15 min; K_w 4,6 °C/kW, τ_w 80 min (R² 0,999); 30.04 (poza próbą)
#   to samo dopasowanie daje K_s 1,5 / K_w 5,0 przy τ 10/60 - kształt powtarzalny.
#
# UCZENIE (co 5 min, średnie bloków, jak model E):
#   - AUTOTEST ONLINE przy pierwszym załączeniu po rozbiegu pogody (>= 1 doba): zbiera skok + 3 h stygnięcia,
#     cel = HRT - pogoda, NNLS na siatce (τ_s, τ_w) -> K_s, K_w, τ_s, τ_w (autotest_dwa_czlony()); do tego czasu
#     kształt startowy (UDZIAL_SZYBKI_0, TAU_*_S) ze wzmocnieniem K0 jak model E,
#   - po autoteście adaptacja (ADAPTACJA): 'wzmocnienie' = RLS jednego mnożnika κ (kształt z autotestu), uczy się
#     tylko przy znaczącym członie szybkim (P_s >= 0,3 kW) i nadwyżce >= H_UCZ_GRZ_C; projekcja sumy K do
#     [0,5; 2]·K0 jak model E (identyfikacja w pętli zamkniętej),
#   - RLS pogody uczy się na y - grzanie, gdy nadwyżka z grzania < H_UCZ_POG_C (ciepło praktycznie zanikło).
# Ocena: Identyfikacja/Identyfikacja/ocena_stygniecie_hrt.py.
#
# Interfejs dla sterownika jak ModelObiektuRLS_E (K_pelna_moc, T_grzania_s, predyktor, theta, parametry).

import copy

import numpy as np

from model_obiektu_rls_e import (ModelObiektuRLS_E, _RLS, _alfa, P_NOM_KW, TAU_AT_S, TAU_GRZ_S, KROK_UCZENIA_S,
                                 LAMBDA_POGODA, P0, K0_C_NA_KW, K_MIN_C_NA_KW, K_MAX_C_NA_KW,
                                 ROZBIEG_POGODY_KROKOW, KOREKTA_MIN, KOREKTA_MAX, PF_MIN_UCZENIA_KW)

# Kształt startowy (do autotestu): z autotestu 22.04 na logu (HRT - pogoda: K_s 1,6 / K_w 5,0 °C/kW, τ 10 / 60 min) -
# zapisany jako udział członu szybkiego i stałe czasowe; wzmocnienie startowe = prior K0 (jak model E).
TAU_SZYBKI_S = 600.0
TAU_WOLNY_S = 3600.0
UDZIAL_SZYBKI_0 = 0.25
# Autotest online: pierwsze załączenie po rozbiegu pogody (>= 1 doba), dane: skok + stygnięcie AUTOTEST_STYG_S po
# ostatniej mocy; cel = HRT - pogoda (RLS pogody z chwili testu, NIE HRT - CRT: rano słońce grzeje CRT mocniej,
# różnica spada poniżej zera i zaniża ciepło zmagazynowane). NNLS (K_s, K_w >= 0, + stała) na siatce τ.
AUTOTEST_STYG_S = 3 * 3600.0
AUTOTEST_MAX_S = 12 * 3600.0
SIATKA_TAU_S = (300.0, 600.0, 900.0, 1200.0, 1800.0, 2400.0)
SIATKA_TAU_W = (1800.0, 2700.0, 3600.0, 4800.0, 6000.0, 7800.0, 10800.0, 14400.0)
LAMBDA_GRZANIE = 0.999          # powolna adaptacja po autoteście (stare dane grzania zapominane w ~1000 bloków ~3,5 doby grzania)
P0_PO_AUTOTESCIE = 1.0          # zaufanie do autotestu (prior "bez autotestu": P0 = 100 jak model E)
H_UCZ_GRZ_C = 1.0               # uczenie grzania, gdy przewidywana nadwyżka z grzania >= 1 °C
H_UCZ_POG_C = 0.3               # uczenie pogody, gdy nadwyżka < 0,3 °C
ADAPTACJA = 'wzmocnienie'       # patrz ModelObiektuRLS_E_Stygniecie.__init__
K_SUMA_MIN = 0.5 * K0_C_NA_KW   # projekcja sumy K_s + K_w (pętla zamknięta, jak model E)
K_SUMA_MAX = 2.0 * K0_C_NA_KW


def odpowiedz_filtrow(u_frac, dt_s, tau_s, tau_w):
    """P_s, P_w [kW] (filtry 1. rzędu od zera) dla serii mocy u (0..1) na siatce dt_s."""
    a_s, a_w = _alfa(dt_s, tau_s), _alfa(dt_s, tau_w)
    ps = pw = 0.0
    P = np.empty((len(u_frac), 2))
    for k, u in enumerate(u_frac):
        ps += a_s * (u * P_NOM_KW - ps)
        pw += a_w * (u * P_NOM_KW - pw)
        P[k] = ps, pw
    return P


def autotest_dwa_czlony(dt_s, y, u_frac, tau_s_siatka=SIATKA_TAU_S, tau_w_siatka=SIATKA_TAU_W, bloki=None,
                        stala=True):
    """Autotest: y = przyrost temperatury od grzania w oknie skok + stygnięcie, u_frac = moc 0..1 (siatka dt_s).
    bloki: opcjonalnie indeks bloku dla każdej próbki u - wtedy y jest na blokach (średnie), regresory też uśredniane.
    Dla każdej pary (τ_s < τ_w) z siatki: K_s, K_w >= 0 (+ stała, gdy stala) metodą NNLS; wybór pary o min. SSE.
    Zwraca dict(K_s, K_w [°C/kW], tau_s, tau_w [s], c, rmse, r2, P_koniec = (P_s, P_w) na końcu serii)."""
    from scipy.optimize import nnls
    y = np.asarray(y, dtype=float)
    best = None
    for tw in tau_w_siatka:
        for ts in tau_s_siatka:
            if ts >= tw:
                continue
            P = odpowiedz_filtrow(u_frac, dt_s, ts, tw)
            X = P if bloki is None else np.column_stack(
                [np.bincount(bloki, P[:, j]) / np.bincount(bloki) for j in (0, 1)])
            if stala:
                X = np.column_stack([X, np.ones(len(X)), -np.ones(len(X))])   # stała dowolnego znaku przy NNLS
            k, res = nnls(X, y)
            sse = float(res ** 2)
            if best is None or sse < best[0]:
                best = (sse, k, ts, tw, P[-1].copy())
    sse, k, ts, tw, pk = best
    return {'K_s': float(k[0]), 'K_w': float(k[1]), 'tau_s': float(ts), 'tau_w': float(tw),
            'c': float(k[2] - k[3]) if stala else 0.0, 'P_koniec': pk,
            'rmse': float(np.sqrt(sse / len(y))), 'r2': 1.0 - sse / float(np.sum((y - y.mean()) ** 2))}


class ModelObiektuRLS_E_Stygniecie(ModelObiektuRLS_E):

    def __init__(self, lam_pogoda=LAMBDA_POGODA, autotest=None, tau_s=None, tau_w=None, lam_grzanie=LAMBDA_GRZANIE,
                 adaptacja=ADAPTACJA, p0_grzanie=None, autotest_online=True):
        """adaptacja (po autoteście): 'wzmocnienie' - kształt (τ_s, τ_w, K_s:K_w) z autotestu, RLS uczy tylko wspólny
        mnożnik κ (1 parametr - odporne na współliniowość P_s i P_w); 'pelna' - RLS na (K_s, K_w); 'brak'.
        autotest: gotowy wynik autotest_dwa_czlony() (podany z zewnątrz); autotest_online: model sam robi autotest
        przy pierwszym załączeniu po rozbiegu pogody (gdy autotest nie podany)."""
        super().__init__(lam_pogoda)
        self.lam_grzanie = lam_grzanie
        self.adaptacja = adaptacja
        self.p0_grzanie = p0_grzanie
        self.autotest_wynik = None
        if autotest is not None:
            self._ustaw_ksztalt(autotest['K_s'], autotest['K_w'], tau_s or autotest['tau_s'],
                                tau_w or autotest['tau_w'], P0_PO_AUTOTESCIE)
            self.autotest_wynik = autotest
        else:
            self._ustaw_ksztalt(UDZIAL_SZYBKI_0 * K0_C_NA_KW, (1 - UDZIAL_SZYBKI_0) * K0_C_NA_KW,
                                tau_s or TAU_SZYBKI_S, tau_w or TAU_WOLNY_S, P0)
        self._at_stan = 'czeka' if (autotest is None and autotest_online) else 'zrobiony'
        self._at_u, self._at_b, self._at_y, self._at_dt = [], [], [], []
        self._at_blok_u = []
        self._pw = 0.0
        self._suma = np.zeros(5)   # hrt, at, ghi, ps, pw

    def _ustaw_ksztalt(self, ks, kw, tau_s, tau_w, p0):
        p0 = p0 if self.p0_grzanie is None else self.p0_grzanie
        self.tau_s, self.tau_w = float(tau_s), float(tau_w)
        th0 = np.array([ks, kw], dtype=float)
        self._ksztalt = th0.copy()
        self.grzanie = _RLS(th0, [p0, p0], self.lam_grzanie)
        # κ: wariancja startowa przeskalowana tak, by niepewność sumy K była jak przy p0 na K bezpośrednio
        self._kappa = _RLS([1.0], [p0 / max(float(np.sum(th0)), 1e-6) ** 2], self.lam_grzanie)

    def _pogoda_gotowa(self):
        return self.n_uczen_pogody >= ROZBIEG_POGODY_KROKOW or self.n_blokow >= ROZBIEG_POGODY_KROKOW

    def _autotest_krok(self, timestamp, moc_frac, dt):
        """Zbieranie danych autotestu (moc na kroku sterowania); zakończenie -> dopasowanie."""
        if self._at_stan == 'czeka' and moc_frac > 0.0 and self._pogoda_gotowa():
            self._at_stan, self._at_start = 'zbiera', timestamp
        if self._at_stan != 'zbiera':
            return
        self._at_blok_u.append((moc_frac, dt))
        od_mocy = (timestamp - self._ostatnia_moc_dodatnia).total_seconds()
        if od_mocy >= AUTOTEST_STYG_S or (timestamp - self._at_start).total_seconds() >= AUTOTEST_MAX_S:
            self._autotest_dopasuj()

    def _autotest_dopasuj(self):
        self._at_stan = 'zrobiony'
        if len(self._at_y) < 12:
            return
        u = np.array(self._at_u)
        b = np.array(self._at_b)
        dt = float(np.median(self._at_dt))
        wyn = autotest_dwa_czlony(dt, np.array(self._at_y), u, bloki=b)
        self.autotest_wynik = wyn
        self.autotest_dane = (u, b, np.array(self._at_y), dt, self._at_start)     # do wykresów/diagnostyki
        if wyn['K_s'] + wyn['K_w'] <= 0 or wyn['r2'] < 0.8:
            return                                          # nieudany autotest -> zostaje kształt startowy
        # filtry w nowych stałych czasowych od początku testu (wcześniej brak grzania) + zanik do teraz
        P = odpowiedz_filtrow(np.r_[u, np.zeros(len(self._at_blok_u))], dt, wyn['tau_s'], wyn['tau_w'])[-1]
        self._ustaw_ksztalt(wyn['K_s'], wyn['K_w'], wyn['tau_s'], wyn['tau_w'], P0_PO_AUTOTESCIE)
        self._pf, self._pw = float(P[0]), float(P[1])
        self._at_u = self._at_b = self._at_y = self._at_dt = []

    # ---------- co krok sterowania ----------
    def krok(self, timestamp, hrt, at, ghi, moc_frac_poprzednia):
        dt = 10.0 if self._ostatni_czas is None else max((timestamp - self._ostatni_czas).total_seconds(), 1e-3)
        self._ostatni_czas = timestamp
        p_kw = moc_frac_poprzednia * P_NOM_KW
        self._pf += _alfa(dt, self.tau_s) * (p_kw - self._pf)
        self._pw += _alfa(dt, self.tau_w) * (p_kw - self._pw)
        if moc_frac_poprzednia > 0.0:
            self._ostatnia_moc_dodatnia = timestamp
        blok = timestamp.value // int(KROK_UCZENIA_S * 1e9)
        if self._blok is not None and blok != self._blok and self._n > 0:
            self._zamknij_blok()
        self._blok = blok
        if self._at_stan != 'zrobiony':
            self._autotest_krok(timestamp, moc_frac_poprzednia, dt)
        self._suma += (hrt, at, ghi, self._pf, self._pw)
        self._n += 1

    def nadwyzka_grzania(self, ps=None, pw=None):
        ps = self._pf if ps is None else ps
        pw = self._pw if pw is None else pw
        return float(self.grzanie.th @ np.array([ps, pw]))

    def _zamknij_blok(self):
        hrt, at, ghi, ps, pw = self._suma / self._n
        self._suma[:] = 0.0
        self._n = 0
        phi_w, offset = self._pogoda_z_bloku(at, ghi)
        self._ostatnie_phi_off = (phi_w, offset)
        y = hrt - offset
        phi_g = np.array([ps, pw])
        h = float(self.grzanie.th @ phi_g)
        self.n_blokow += 1
        if self._at_stan == 'zbiera':
            # blok autotestu: cel = HRT - pogoda; moc z kroków tego bloku (bez uczenia czegokolwiek w trakcie)
            if self._at_blok_u:
                nr = len(self._at_y)
                for uu, dd in self._at_blok_u:
                    self._at_u.append(uu); self._at_b.append(nr); self._at_dt.append(dd)
                self._at_y.append(y - self.pogoda.prognoza(phi_w))
                self._at_blok_u = []
            return
        if h >= H_UCZ_GRZ_C:
            # uczenie grzania tylko przy znaczącym członie szybkim (grzanie trwa / skończyło się niedawno): w ogonie
            # stygnięcia nadwyżka 1-2 °C ginie w błędzie pogody (poranne słońce) i psuła κ (RMSE 2 h 1,96 -> 3,08)
            if self.adaptacja != 'brak' and ps >= PF_MIN_UCZENIA_KW and (self.n_uczen_pogody >= ROZBIEG_POGODY_KROKOW
                                             or self.n_blokow >= ROZBIEG_POGODY_KROKOW):
                if self.adaptacja == 'wzmocnienie':
                    self._kappa.ucz(np.array([float(self._ksztalt @ phi_g)]), y - self.pogoda.prognoza(phi_w))
                    self.grzanie.th = self._kappa.th[0] * self._ksztalt
                else:
                    self.grzanie.ucz(phi_g, y - self.pogoda.prognoza(phi_w))
                th = np.maximum(self.grzanie.th, 0.0)
                s = th.sum()
                if s > 0 and not (K_SUMA_MIN <= s <= K_SUMA_MAX):
                    th *= min(max(s, K_SUMA_MIN), K_SUMA_MAX) / s
                self.grzanie.th = th
                self.n_uczen_grzania += 1
        elif h < H_UCZ_POG_C:
            self.pogoda.ucz(phi_w, y - h)
            self.n_uczen_pogody += 1

    # ---------- dla sterownika ----------
    def K_c_na_kw(self):
        """K w stanie ustalonym (suma członów) - do przeszukiwania FOPDT."""
        return float(np.clip(self.grzanie.th.sum(), K_MIN_C_NA_KW, K_MAX_C_NA_KW))

    def T_grzania_s(self):
        """Zastępcza stała czasowa (ważona udziałem członów) dla przeszukiwania FOPDT."""
        ks, kw = np.maximum(self.grzanie.th, 0.0)
        return float((ks * self.tau_s + kw * self.tau_w) / max(ks + kw, 1e-9))

    def a_b_dla_przeszukiwania(self):
        b = 1.0 / self.T_grzania_s()
        return self.K_pelna_moc() * b, b

    def korekta(self):
        return float(np.clip(K0_C_NA_KW / self.K_c_na_kw(), KOREKTA_MIN, KOREKTA_MAX))

    def parametry(self):
        a, b = self.pogoda.th
        ks, kw = self.grzanie.th
        return {'a': a, 'b_slonce': b, 'K_szybki_C_na_kW': ks, 'K_wolny_C_na_kW': kw, 'K_C_na_kW': ks + kw,
                'tau_szybki_min': self.tau_s / 60, 'tau_wolny_min': self.tau_w / 60}

    def prognoza_hrt(self, at_f, ghi_f, p_s, p_w):
        a, b = self.pogoda.th
        ks, kw = self.grzanie.th
        return at_f + a + b * ghi_f / 100.0 + ks * p_s + kw * p_w

    def predyktor(self, timestamp, hrt_teraz):
        if self._ostatnie_phi_off is None:
            return None
        return _PredyktorHRT_Stygniecie(self, hrt_teraz)


class _PredyktorHRT_Stygniecie:
    """Jak model_obiektu_rls_e._PredyktorHRT: parametry zamrożone, pod-kroki 5 min, bias offset-free stały w horyzoncie."""

    def __init__(self, model, hrt_teraz):
        self._m = copy.copy(model)
        self._m._at_f, self._m._ghi_f = model._at_f, model._ghi_f
        self._thw = model.pogoda.th.copy()
        self._thg = np.maximum(model.grzanie.th.copy(), 0.0)
        self._phi, self._off = model._ostatnie_phi_off
        self._ps, self._pw = model._pf, model._pw
        self._tau_s, self._tau_w = model.tau_s, model.tau_w
        self._bias = 0.0
        self._bias = hrt_teraz - self.hrt()

    def hrt(self):
        return self._off + float(self._phi @ self._thw) + self._bias + float(self._thg @ (self._ps, self._pw))

    def krok(self, at, ghi, moc_frac, dt_s):
        n = max(int(round(dt_s / KROK_UCZENIA_S)), 1)
        for _ in range(n):
            p = moc_frac * P_NOM_KW
            self._ps += _alfa(KROK_UCZENIA_S, self._tau_s) * (p - self._ps)
            self._pw += _alfa(KROK_UCZENIA_S, self._tau_w) * (p - self._pw)
            self._phi, self._off = self._m._pogoda_z_bloku(at, ghi)

    def kopia(self):
        k = copy.copy(self)
        k._m = copy.copy(self._m)
        return k
