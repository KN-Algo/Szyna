# Algorytmy/model_obiektu_crt_e.py
#
# (2026-12-20) Bliźniak szyny NIEOGRZEWANEJ (CRT) = model E z projektu D:\Pulpit\Szyna (11_model_transmitancyjny.py,
# 17_model_rls.py) dla CRT, uczony na bieżąco RLS-em:
#     CRT_pogoda = AT_f + a + b * GHI_f / 100
#     AT_f, GHI_f - filtry I rzędu, tau 100 min / 20 min (dopasowanie offline dla CRT, parametry_E.csv);
#     a, b - RLS (lambda 0,999 na 5 min = 0,997 na krok 15 min), start a = 0, b = 0.
#   CRT_pogoda = CRT_zmierzone - ślad grzania (bliźniak grzanie->CRT sterownika), więc model uczy się także przy
#   nieprzerwanym grzaniu.
# Prognoza 8 x 15 min: AT z prognozy Kalmana sterownika, GHI z GEOMETRII słońca: 490·f·sin h + 363·sin h, gdzie
#   sin h - wysokość słońca w przyszłości (astronomia, znana), f - ułamek usłonecznienia z ostatniej godziny
#   dziennej trzymany stały. Poprawka offsetu b = CRT_pogoda(ostatni blok) - model(ostatni blok).
# Wybór (Identyfikacja/Identyfikacja/ocena_blizniaka_crt_rls.py, prawdziwy log, prognoza 2 h z AT z Kalmana):
#   obecny bliźniak (G_W + Kalman, bez słońca) 4,45 °C; ten model 2,67 °C; ze stałym GHI 3,67 °C;
#   transmitancja + RLS 3,05 °C; bilans cieplny D + RLS 2,97 °C (oba z GHI z geometrii).

import numpy as np

KROK_S = 900.0
TAU_AT_S = 100 * 60.0
TAU_GHI_S = 20 * 60.0
LAMBDA_15 = 0.999 ** 3
P0 = 100.0
MIN_BLOKOW = 4
GHI_Z_S_WSP = 490.0
GHI_Z_SIN_WSP = 363.0
FRAKCJA_DOMYSLNA = 0.5


class BliznakCRT_E:
    def __init__(self):
        self.th = np.zeros(2)
        self.P = np.eye(2) * P0
        self.aa = np.exp(-KROK_S / TAU_AT_S)
        self.ag = np.exp(-KROK_S / TAU_GHI_S)
        self.af = None
        self.gf = 0.0
        self.n_blokow = 0
        self.frakcja = FRAKCJA_DOMYSLNA
        self._blok = None
        self._suma = np.zeros(5)     # crt_pogoda, at, ghi, frakcja*sin_h, sin_h
        self._n = 0
        self._ost_y = None

    def krok(self, timestamp, crt_pogoda, at, ghi, frakcja, sin_h):
        b = timestamp.value // int(KROK_S * 1e9)
        if self._blok is not None and b != self._blok and self._n > 0:
            self._zamknij_blok()
        self._blok = b
        self._suma += (crt_pogoda, at, ghi, frakcja * sin_h, sin_h)
        self._n += 1

    def _zamknij_blok(self):
        y, at, ghi, fs, s = self._suma / self._n
        self._suma[:] = 0.0
        self._n = 0
        if s > 0.05:
            self.frakcja = fs / s
        self.af = at if self.af is None else self.aa * self.af + (1 - self.aa) * at
        self.gf = self.ag * self.gf + (1 - self.ag) * ghi / 100.0
        phi = np.array([1.0, self.gf])
        yr = y - self.af
        Pp = self.P @ phi
        L = Pp / (LAMBDA_15 + phi @ Pp)
        self.th = self.th + L * (yr - phi @ self.th)
        self.P = (self.P - np.outer(L, Pp)) / LAMBDA_15
        self.P = (self.P + self.P.T) / 2.0
        self._ost_y = y
        self.n_blokow += 1

    def gotowy(self):
        return self.n_blokow >= MIN_BLOKOW and self._ost_y is not None

    def model_teraz(self):
        return self.af + self.th @ [1.0, self.gf]

    def prognoza(self, at_prognoza, sin_h_prognoza):
        bias = self._ost_y - self.model_teraz()
        af, gf, wyn = self.af, self.gf, []
        for at_f, sh in zip(at_prognoza, sin_h_prognoza):
            ghi = (GHI_Z_S_WSP * self.frakcja + GHI_Z_SIN_WSP) * max(sh, 0.0)
            af = self.aa * af + (1 - self.aa) * at_f
            gf = self.ag * gf + (1 - self.ag) * ghi / 100.0
            wyn.append(float(af + self.th @ [1.0, gf] + bias))
        return wyn

    def parametry(self):
        return {'a_C': float(self.th[0]), 'slonce_C_na_100W': float(self.th[1]), 'frakcja': float(self.frakcja)}
