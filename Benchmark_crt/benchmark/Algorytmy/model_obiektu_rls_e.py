# Algorytmy/model_obiektu_rls_e.py
#
# Model obiektu "E" uczony na bieżąco RLS-em (2026-12-12) - przeniesiony z projektu analizy danych
# D:\Pulpit\Szyna (17_model_rls.py, model E z 11_model_transmitancyjny.py), na życzenie użytkownika,
# jako zamiennik model_obiektu_rls.py (jeden RLS a,b,c), którego K = a/b okazało się nieużywalne
# (ocena: testy/ocena_rls_symulacja.py, Identyfikacja/Identyfikacja/ocena_rls_dane_rzeczywiste.py).
#
# STRUKTURA (dla HRT):
#   HRT(t) = AT_f(t) + a + b * GHI_f(t)/100   [+ w oknie grzania: c0 + K * P_f(t)]
#     AT_f   - AT przez filtr 1. rzędu, tau = 130 min        (wartości z modelu E dla HRT)
#     GHI_f  - GHI przez filtr 1. rzędu, tau = 10 min
#     P_f    - moc [kW] przez filtr 1. rzędu, tau = 40 min (liczony na kroku sterowania, potem średnia 5 min)
#     okno grzania = moc > 0 teraz albo w ciągu ostatnich 4 h (jak okna_grzania w dane.py: start -> koniec + 4 h)
#
# UCZENIE co 5 min (średnie 5-minutowe), dokładnie jak 17_model_rls.symuluj:
#   - RLS pogodowy (a, b), lambda = 0.999 - uczy się TYLKO poza oknem grzania,
#   - RLS grzania (c0, K), lambda = 1 - uczy się TYLKO w oknie grzania, na reszcie y - pogoda (pogoda zamrożona).
#
# RÓŻNICE względem 17_model_rls.py (wymuszone pracą w sterowniku, nie w analizie offline):
#   1. Start części grzania z priora K0 = ADRC_FALLBACK_K / P_NOM (ta sama wiedza a priori, z której startował
#      stary RLS - uczciwe porównanie), nie od zera: sterownik potrzebuje sensownego K od pierwszego kroku.
#   2. Część grzania zaczyna się uczyć dopiero, gdy pogodowa ma >= 1 dobę uczenia (autotest na starcie
#      grzeje, zanim model zna pogodę - c0 wchłonąłby wtedy cały brak modelu pogody, a lambda = 1 nigdy by
#      tego nie zapomniało) ALBO gdy od startu minęła doba bez takiej szansy. Poprawka 2026-12-12: w mroźnym
#      klimacie (Suwałki) okno grzania trwa 100% czasu, więc pogoda nigdy się nie uczy - bez tej furtki model
#      nie nauczył się niczego przez 30 dni. Przy ciągłym grzaniu c0 przejmuje wtedy też przesunięcie pogody
#      (a, b·GHI) - w takim reżimie i tak nierozróżnialne.
#   3. GHI pochodzi z pola 'GHI_PRZYBLIZONE_W_M2' (w symulatorze przybliżone z nasłonecznienia, patrz
#      symulacja_fizyczna.GHI_Z_S_WSP) - w terenie: prognoza/analiza z serwisu pogodowego (jak Open-Meteo
#      w modelu E). Brak pola -> GHI = 0 (część słoneczna b się nie uczy).
#
# DLA STEROWNIKA wystawia:
#   K_pelna_moc() = K * P_NOM   [°C przy 100% mocy]  i  T_grzania_s() = TAU_GRZ  ->  przeszukiwanie (FOPDT),
#   korekta() = clamp(K0 / K, 1, 2)  (jak w algorytmach model_adaptacyjny),
#   prognoza_hrt(at_f, ghi_f, p_f, okno) - ten sam wzór (do oceny jakości).

import copy

import numpy as np

from funkcja_ryzyka_adrc_wspolne import ADRC_FALLBACK_K

P_NOM_KW = 7.712          # zmierzona moc grzałki (ta sama co MOC_ZAMIANOWA_GRZALKI_KW w symulatorze)
TAU_AT_S = 130 * 60.0     # model E, HRT
TAU_GHI_S = 10 * 60.0
TAU_GRZ_S = 40 * 60.0
OKNO_PO_GRZANIU_S = 4 * 3600.0
KROK_UCZENIA_S = 300.0
LAMBDA_POGODA = 0.999
P0 = 100.0
K0_C_NA_KW = ADRC_FALLBACK_K / P_NOM_KW
K_MIN_C_NA_KW, K_MAX_C_NA_KW = 0.5, 30.0     # bezpieczne granice użycia K w sterowaniu (nie w uczeniu)
# 2026-12-13 - identyfikacja w PĘTLI ZAMKNIĘTEJ: sterownik grzeje właśnie wtedy, gdy szyna stygnie szybciej niż
# przewiduje model pogody, więc przy krótkich impulsach RLS grzania przypisywał sobie błąd pogody i uczył się K < 0
# (zmierzone: K = -3,8 °C/kW w 3 dni, przeszukiwanie z modelem blokowało wtedy 83% grzania). Dwie poprawki:
PF_MIN_UCZENIA_KW = 0.3                      # (1) uczenie grzania tylko przy znaczącym grzaniu (wygładzona moc >= 0,3 kW; próg 1 kW blokował całe uczenie we Wrocławiu – impulsy ~1 kW)
K_PROJ_MIN_C_NA_KW = 0.5 * (ADRC_FALLBACK_K / P_NOM_KW)   # (2) projekcja K po każdej aktualizacji RLS na
K_PROJ_MAX_C_NA_KW = 2.0 * (ADRC_FALLBACK_K / P_NOM_KW)   #     fizycznie sensowny przedział 0,5-2 x prior
ROZBIEG_POGODY_KROKOW = int(86400 / KROK_UCZENIA_S)
KOREKTA_MIN, KOREKTA_MAX = 1.0, 2.0


class _RLS:
    def __init__(self, theta0, p0_diag, lam):
        self.th = np.asarray(theta0, dtype=float).copy()
        self.P = np.diag(np.asarray(p0_diag, dtype=float))
        self.lam = lam

    def prognoza(self, phi):
        return float(phi @ self.th)

    def ucz(self, phi, y):
        e = y - phi @ self.th
        Pphi = self.P @ phi
        k = Pphi / (self.lam + phi @ Pphi)
        self.th = self.th + k * e
        self.P = (self.P - np.outer(k, Pphi)) / self.lam
        self.P = (self.P + self.P.T) / 2.0


def _alfa(dt, tau):
    return 1.0 - np.exp(-dt / tau)


def _filtr_serii(x, tau, dt):
    x = np.asarray(x, dtype=float)
    al = _alfa(dt, tau)
    y = np.empty(len(x)); acc = x[0]
    for i, v in enumerate(x):
        acc += al * (v - acc)
        y[i] = acc
    return y


class ModelObiektuRLS_E:
    # Część pogodowa - nadpisywana w wariantach (model_obiektu_rls_c.py): start theta i regresory.
    THETA0_POGODA = (0.0, 0.0)          # a, b

    def __init__(self, lam_pogoda=LAMBDA_POGODA):
        self.pogoda = _RLS(self.THETA0_POGODA, [P0] * len(self.THETA0_POGODA), lam_pogoda)
        self.grzanie = _RLS([0.0, K0_C_NA_KW], [P0, P0], 1.0)
        self.n_uczen_pogody = 0
        self.n_uczen_grzania = 0
        self.n_blokow = 0
        # filtry (stan na kroku sterowania)
        self._pf = 0.0
        self._ostatni_czas = None
        self._ostatnia_moc_dodatnia = None
        # akumulatory bloku 5 min
        self._blok = None
        self._suma = np.zeros(5)   # hrt, at, ghi, pf, okno
        self._n = 0
        # filtry 5-minutowe AT/GHI (stan ustalony od pierwszej wartości)
        self._at_f = None
        self._ghi_f = None
        self._ostatnie_phi_off = None     # regresory pogody z ostatniego zamkniętego bloku (dla predyktora)

    # ---------- wywoływane co krok sterowania ----------
    def krok(self, timestamp, hrt, at, ghi, moc_frac_poprzednia):
        """Na POCZĄTKU kroku: moc_frac_poprzednia = moc wydana w poprzednim kroku (0..1)."""
        dt = 10.0 if self._ostatni_czas is None else max((timestamp - self._ostatni_czas).total_seconds(), 1e-3)
        self._ostatni_czas = timestamp
        p_kw = moc_frac_poprzednia * P_NOM_KW
        self._pf += _alfa(dt, TAU_GRZ_S) * (p_kw - self._pf)
        if moc_frac_poprzednia > 0.0:
            self._ostatnia_moc_dodatnia = timestamp
        okno = self.w_oknie_grzania(timestamp)

        blok = timestamp.value // int(KROK_UCZENIA_S * 1e9)
        if self._blok is not None and blok != self._blok and self._n > 0:
            self._zamknij_blok()
        self._blok = blok
        self._suma += (hrt, at, ghi, self._pf, float(okno))
        self._n += 1

    def w_oknie_grzania(self, timestamp):
        return (self._ostatnia_moc_dodatnia is not None
                and (timestamp - self._ostatnia_moc_dodatnia).total_seconds() <= OKNO_PO_GRZANIU_S)

    def _zamknij_blok(self):
        hrt, at, ghi, pf, okno_frac = self._suma / self._n
        self._suma[:] = 0.0
        self._n = 0
        phi_w, offset = self._pogoda_z_bloku(at, ghi)
        self._ostatnie_phi_off = (phi_w, offset)
        y = hrt - offset
        okno = okno_frac > 0.0
        self.n_blokow += 1
        if okno:
            if ((self.n_uczen_pogody >= ROZBIEG_POGODY_KROKOW or self.n_blokow >= ROZBIEG_POGODY_KROKOW)
                    and pf >= PF_MIN_UCZENIA_KW):
                self.grzanie.ucz(np.array([1.0, pf]), y - self.pogoda.prognoza(phi_w))
                # Projekcja K do [0,5; 2]·K0. Obcięcie samego K przy prawie stałym P_f (c0 i K współliniowe,
                # np. Suwałki: okno grzania 100 % czasu) rozpędzało c0 do 1e10 – różnicę przenosimy do c0, żeby
                # predykcja przy bieżącym P_f się nie zmieniła.
                k_stare = self.grzanie.th[1]
                k_nowe = min(max(k_stare, K_PROJ_MIN_C_NA_KW), K_PROJ_MAX_C_NA_KW)
                if k_nowe != k_stare:
                    self.grzanie.th[0] += (k_stare - k_nowe) * pf
                    self.grzanie.th[1] = k_nowe
                self.n_uczen_grzania += 1
        else:
            self.pogoda.ucz(phi_w, y)
            self.n_uczen_pogody += 1

    def _pogoda_z_bloku(self, at, ghi):
        """Model E: offset = AT_f (współczynnik 1), regresory [1, GHI_f/100]."""
        if self._at_f is None:
            self._at_f, self._ghi_f = at, ghi
        else:
            self._at_f += _alfa(KROK_UCZENIA_S, TAU_AT_S) * (at - self._at_f)
            self._ghi_f += _alfa(KROK_UCZENIA_S, TAU_GHI_S) * (ghi - self._ghi_f)
        return np.array([1.0, self._ghi_f / 100.0]), self._at_f

    @staticmethod
    def regresory_serii(at, ghi, dt):
        """Do oceny offline: (offset, Phi) dla całych serii na siatce dt - ta sama postać co w _pogoda_z_bloku."""
        return _filtr_serii(at, TAU_AT_S, dt), np.column_stack([np.ones(len(at)), _filtr_serii(ghi, TAU_GHI_S, dt) / 100.0])

    def predyktor(self, timestamp, hrt_teraz):
        """Predyktor HRT w przód (do przeszukiwania momentu załączenia) albo None, gdy model nie ma jeszcze
        żadnego zamkniętego bloku. Patrz _PredyktorHRT."""
        if self._ostatnie_phi_off is None:
            return None
        t_od = None if self._ostatnia_moc_dodatnia is None else \
            (timestamp - self._ostatnia_moc_dodatnia).total_seconds()
        return _PredyktorHRT(self, hrt_teraz, t_od)

    def theta(self):
        """(theta_pogody, [c0, K]) - kopie."""
        return self.pogoda.th.copy(), self.grzanie.th.copy()

    # ---------- dla sterownika ----------
    def K_c_na_kw(self):
        return float(np.clip(self.grzanie.th[1], K_MIN_C_NA_KW, K_MAX_C_NA_KW))

    def K_pelna_moc(self):
        return self.K_c_na_kw() * P_NOM_KW

    @staticmethod
    def T_grzania_s():
        return TAU_GRZ_S

    def a_b_dla_przeszukiwania(self):
        """(a, b) w konwencji przeszukiwania (K = a/b, T1 = 1/b)."""
        b = 1.0 / TAU_GRZ_S
        return self.K_pelna_moc() * b, b

    def korekta(self):
        return float(np.clip(K0_C_NA_KW / self.K_c_na_kw(), KOREKTA_MIN, KOREKTA_MAX))

    def parametry(self):
        a, b = self.pogoda.th
        c0, K = self.grzanie.th
        return {'a': a, 'b_slonce': b, 'c0': c0, 'K_C_na_kW': K}

    def prognoza_hrt(self, at_f, ghi_f, p_f, okno):
        """Wzór modelu E na zadanych (już przefiltrowanych) wejściach - tablice numpy."""
        a, b = self.pogoda.th
        c0, K = self.grzanie.th
        return at_f + a + b * ghi_f / 100.0 + np.where(okno, c0 + K * p_f, 0.0)


class _PredyktorHRT:
    """
    Przewidywanie HRT w przód TYM SAMYM modelem (E albo C - przez _pogoda_z_bloku kopii modelu), z parametrami
    zamrożonymi w chwili utworzenia. Krok = blok przeszukiwania (np. 900 s), wewnątrz rozbity na pod-kroki 5 min
    (siatka filtrów modelu). Wejścia przyszłe podaje wołający (AT z prognozy Kalmana, GHI, plan mocy).
    Korekta pomiarem: bias = HRT_zmierzone - HRT_modelu w chwili startu, stały na całym horyzoncie (offset-free).
    """

    def __init__(self, model, hrt_teraz, t_od_mocy_s):
        self._m = copy.copy(model)
        # płytka kopia + głęboka kopia TYLKO stanu filtrów pogody (parametry RLS się nie zmieniają)
        for nazwa in ('_at_f', '_ghi_f', '_at_lp', '_ghi_lp'):
            if hasattr(model, nazwa):
                setattr(self._m, nazwa, getattr(model, nazwa))
        if hasattr(model, '_ghi_bufor'):
            self._m._ghi_bufor = copy.copy(model._ghi_bufor)
        self._thw = model.pogoda.th.copy()
        self._c0 = float(model.grzanie.th[0])
        self._K = model.K_c_na_kw()
        self._phi, self._off = model._ostatnie_phi_off
        self._pf = model._pf
        self._t_od = t_od_mocy_s
        self._bias = 0.0
        self._bias = hrt_teraz - self.hrt()

    def _okno(self):
        return self._t_od is not None and self._t_od <= OKNO_PO_GRZANIU_S

    def hrt(self):
        h = self._off + float(self._phi @ self._thw) + self._bias
        if self._okno():
            h += self._c0 + self._K * self._pf
        return h

    def krok(self, at, ghi, moc_frac, dt_s):
        n = max(int(round(dt_s / KROK_UCZENIA_S)), 1)
        for _ in range(n):
            self._pf += _alfa(KROK_UCZENIA_S, TAU_GRZ_S) * (moc_frac * P_NOM_KW - self._pf)
            self._phi, self._off = self._m._pogoda_z_bloku(at, ghi)
            if moc_frac > 0.0:
                self._t_od = 0.0
            elif self._t_od is not None:
                self._t_od += KROK_UCZENIA_S

    def kopia(self):
        k = copy.copy(self)
        k._m = copy.copy(self._m)
        if hasattr(self._m, '_ghi_bufor'):
            k._m._ghi_bufor = copy.copy(self._m._ghi_bufor)
        return k
