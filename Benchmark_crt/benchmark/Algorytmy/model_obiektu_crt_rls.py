# Algorytmy/model_obiektu_crt_rls.py
#
# (2026-12-20) Bliźniak szyny NIEOGRZEWANEJ (CRT) uczony na bieżąco, ze słońcem - zamiennik
# rdzen_kontrolera.crt_transmittance_prediction (stała transmitancja AT->CRT + Kalman, BEZ słońca).
# Powód: na prawdziwym logu stary bliźniak ma RMSE prognozy 2 h = 4,45 °C i bias -2,4 °C (brak słońca);
# ten model: 2,98 °C (Identyfikacja/Identyfikacja/ocena_blizniaka_crt_rls.py, wariant C).
#
# Model (siatka 15 min, jak bufor kroczący sterownika):
#   CRT_pogoda = th0 + th1 * AT_w + th2 * G_f / 100
#   AT_w - AT przez G_W o JEDNOSTKOWYM wzmocnieniu (T1 = 5145,5 s, Tz = 1321,4 s - struktura z identyfikacji,
#          wzmocnienie th1 uczy RLS), G_f - GHI przybliżone przez filtr I rzędu T = 5658,6 s (stała G_S,CRT).
#   CRT_pogoda = CRT_zmierzone - ślad grzania (bliźniak grzanie->CRT sterownika, ZAŁOŻONY) - dzięki temu RLS
#   uczy się także przy nieprzerwanym grzaniu (zimne lokalizacje), bez zakleszczenia jak w modelu E.
# RLS: lambda = 0,999 na 5 min (0,997 na krok 15 min), start th = [0, K_W, 0], P0 = 100.
# Prognoza: od stanu po ostatnim zamkniętym binie, przyszłe AT z prognozy Kalmana sterownika, GHI stałe
#   (wartość bieżąca), z poprawką offsetu b = CRT_pogoda(ostatni bin) - model(ostatni bin).

import numpy as np

T1_W = 5145.5
TZ_W = 1321.4
K_W_START = 0.9866
T_SLONCE = 5658.6
KROK_S = 900.0
LAMBDA_15 = 0.999 ** 3
P0 = 100.0
MIN_BINOW = 4          # zanim bliźniak zacznie prognozować (1 h) - wcześniej stara ścieżka


class BliznakCRT_RLS:
    def __init__(self):
        self.th = np.array([0.0, K_W_START, 0.0])
        self.P = np.eye(3) * P0
        self.a = np.exp(-KROK_S / T1_W)
        self.b = 1.0 - self.a
        self.c = (T1_W - TZ_W) / T1_W
        self.d = TZ_W / T1_W
        self.a_s = np.exp(-KROK_S / T_SLONCE)
        self.x = None          # stan G_W (°C)
        self.g = 0.0           # GHI przefiltrowane / 100
        self.n_binow = 0
        self.n_uczen = 0
        self._bin = None
        self._suma = np.zeros(3)   # crt_pogoda, at, ghi
        self._n = 0
        self._ost = None           # (phi, y) ostatniego zamkniętego binu

    def krok(self, timestamp, crt_pogoda, at, ghi):
        b = timestamp.value // int(KROK_S * 1e9)
        if self._bin is not None and b != self._bin and self._n > 0:
            self._zamknij_bin()
        self._bin = b
        self._suma += (crt_pogoda, at, ghi)
        self._n += 1

    def _zamknij_bin(self):
        y, at, ghi = self._suma / self._n
        self._suma[:] = 0.0
        self._n = 0
        if self.x is None:
            self.x = at
        self.x = self.a * self.x + self.b * at
        self.g = self.a_s * self.g + (1.0 - self.a_s) * ghi / 100.0
        phi = np.array([1.0, self.c * self.x + self.d * at, self.g])
        Pp = self.P @ phi
        L = Pp / (LAMBDA_15 + phi @ Pp)
        self.th = self.th + L * (y - phi @ self.th)
        self.P = (self.P - np.outer(L, Pp)) / LAMBDA_15
        self.P = (self.P + self.P.T) / 2.0
        self._ost = (phi, y)
        self.n_binow += 1
        self.n_uczen += 1

    def gotowy(self):
        return self.n_binow >= MIN_BINOW and self._ost is not None

    def prognoza(self, at_prognoza, ghi_teraz):
        phi, y = self._ost
        bias = y - phi @ self.th
        x, g = self.x, self.g
        wyn = []
        for at_f in at_prognoza:
            x = self.a * x + self.b * at_f
            g = self.a_s * g + (1.0 - self.a_s) * ghi_teraz / 100.0
            wyn.append(float(np.array([1.0, self.c * x + self.d * at_f, g]) @ self.th + bias))
        return wyn

    def parametry(self):
        return {'offset_C': float(self.th[0]), 'wzm_AT': float(self.th[1]), 'slonce_C_na_100W': float(self.th[2])}
