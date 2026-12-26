"""Godzinowa, uczona korekta prognozy temperatury powietrza z filtru Kalmana (2026-12-22, prośba użytkownika).

Kalman (poziom + trend, bez zmian) zna tylko ostatnie godziny, więc w punktach zwrotnych doby myli się systematycznie:
rano zaniża (nie wie, że zaraz zrobi się ciepło), po południu zawyża. Ten moduł WAŻY prognozę Kalmana osobno dla
każdej godziny doby h (24 przedziały, godzina startu prognozy) i każdego kroku horyzontu j (8 x 15 min):

    AT[k+j] = poziom + theta[h, j] · x[j],
    x[j] = [ (j+1)·trend ,  1 ,  AT[k+j-96] - AT[k-96] ]      (tryb 'pelny')
           [ (j+1)·trend ,  1 ]                                (tryb 'trend_bias')
           [ (j+1)·trend ,  1 ] z wagą trendu = 1 (sama korekta c) (tryb 'bias')

  - waga trendu w: ile ufać trendowi Kalmana o tej godzinie (start 1 = sam Kalman),
  - c: stała poprawka o tej godzinie (start 0),
  - v: ile dołożyć zmiany z tej samej pory doby poprzedniego dnia (start 0).

theta[h, j] uczy się RLS z zapominaniem, gdy po j+1 krokach przychodzi prawdziwa temperatura (sterownik ma ją
z własnego czujnika). Na start (theta = [1, 0, 0]) wynik = czysty Kalman, więc moduł niczego nie psuje, zanim się
nauczy. Wszystko na siatce 15 min (bin = średnia z pomiarów).
"""
from collections import deque, defaultdict

import numpy as np

H = 8                     # 8 x 15 min = 2 h
BINY_DOBA = 96
Q_KALMAN, R_KALMAN = 0.05, 0.25
HIST_KALMAN = 36


def kalman_poziom_trend(seria):
    """Ten sam filtr co rdzen_kontrolera._kalman_forecast_core (poziom + trend). Zwraca (poziom, trend)."""
    if len(seria) < 2:
        return float(seria[-1]), 0.0
    level, trend = seria[-1], seria[-1] - seria[-2]
    p00, p01, p11 = 1.0, 0.0, 1.0
    for y in seria:
        lp, tp = level + trend, trend
        p00p, p01p, p11p = p00 + 2 * p01 + p11 + Q_KALMAN, p01 + p11, p11 + Q_KALMAN
        s_ = p00p + R_KALMAN
        k0, k1 = p00p / s_, p01p / s_
        level, trend = lp + k0 * (y - lp), tp + k1 * (y - lp)
        p00, p01, p11 = (1 - k0) * p00p, (1 - k0) * p01p, p11p - k1 * p01p
    return float(level), float(trend)


class KorektaGodzinowaAT:
    def __init__(self, tryb='pelny', lam=0.975, p0=0.05, godziny=24, p_max=1.0):
        self.tryb = tryb
        self.n_par = {'pelny': 3, 'trend_bias': 2, 'bias': 2}[tryb]
        self.lam = lam
        self.godziny = godziny
        self.th = np.zeros((godziny, H, self.n_par))
        self.th[:, :, 0] = 1.0
        self.P = np.tile(np.eye(self.n_par) * p0, (godziny, H, 1, 1))
        if tryb == 'bias':
            self.P[:, :, 0, 0] = 0.0          # waga trendu zamrożona na 1
        self.hist = deque(maxlen=BINY_DOBA + H + HIST_KALMAN + 4)
        self.n = -1                            # indeks ostatniego binu
        self.oczekujace = defaultdict(list)    # n_cel -> [(h, j, x, poziom)]
        self.p_max = p_max
        self.n_uczen = 0

    def _h(self, godzina):
        return int(godzina * self.godziny // 24) % self.godziny

    def nowy_bin(self, at_bin):
        """Domknięty bin 15 min: dopisz i naucz wszystkie prognozy, których cel to ten bin."""
        self.n += 1
        self.hist.append(float(at_bin))
        for h, j, x, poziom in self.oczekujace.pop(self.n, []):
            y = at_bin - poziom
            th, P = self.th[h, j], self.P[h, j]
            Px = P @ x
            k = Px / (self.lam + x @ Px)
            th += k * (y - x @ th)
            Pn = (P - np.outer(k, Px)) / self.lam
            tr = np.trace(Pn)
            if tr > self.p_max:              # słabe pobudzenie (np. płaski trend w nocy) - nie pozwól P rosnąć bez końca
                Pn *= self.p_max / tr
            self.P[h, j] = Pn
            self.n_uczen += 1

    def regresory(self, poziom, trend):
        hist = np.asarray(self.hist)
        X = np.zeros((H, self.n_par))
        X[:, 0] = trend * np.arange(1, H + 1)
        X[:, 1] = 1.0
        if self.tryb == 'pelny':
            # zmiana od "teraz - doba" do "teraz + j - doba"
            n_h = len(hist)
            i_teraz = n_h - 1
            i0 = i_teraz - BINY_DOBA
            if i0 >= 0:
                cele = i0 + np.arange(1, H + 1)
                X[:, 2] = hist[cele] - hist[i0]
        return X

    def prognoza(self, godzina_startu, zapamietaj=True):
        """Prognoza AT na 8 kroków po ostatnim binie. godzina_startu = godzina (0-24, float) ostatniego binu."""
        hist = np.asarray(self.hist)
        poziom, trend = kalman_poziom_trend(hist[-HIST_KALMAN:])
        X = self.regresory(poziom, trend)
        h = self._h(godzina_startu)
        f = poziom + np.einsum('jp,jp->j', X, self.th[h])
        if zapamietaj:
            for j in range(H):
                self.oczekujace[self.n + 1 + j].append((h, j, X[j].copy(), poziom))
        return f, poziom + trend * np.arange(1, H + 1)

    def zastosuj(self, poziom, trend, godzina_startu):
        """Tylko zastosowanie nauczonych wag do podanej prognozy Kalmana (bez uczenia) - tryby bez członu
        'doba wstecz' (bias, trend_bias); w trybie 'pelny' człon doby liczony z historii zamkniętych binów."""
        X = self.regresory(poziom, trend)
        return poziom + np.einsum('jp,jp->j', X, self.th[self._h(godzina_startu)])
