# Algorytmy/model_obiektu_rls_c.py
#
# Model obiektu "C" (HRT) ze STAŁYM opóźnieniem nasłonecznienia, uczony na bieżąco RLS-em (2026-12-13) -
# struktura z projektu analizy danych D:\Pulpit\Szyna (12_porownanie_tygodniowe.py, model C; wzory w
# analiza_danych_wyciętych/5_model_grzania/wzory.md), mechanizm uczenia jak model E (model_obiektu_rls_e.py):
#
#   HRT(t) = c + alfa * AT_lp(t) + beta * GHI_lp(t - 25 min)/100   [+ w oknie grzania: c0 + K * P_f(t)]
#     AT_lp, GHI_lp - filtr dolnoprzepustowy 1. rzędu tau = 60 min (jak modele A/B/C w raporcie),
#     opóźnienie GHI 85 min (mediana opóźnień dziennych dla HRT) minus tau filtra = 25 min, opóźnienie AT = 0,
#     P_f - moc [kW] przez filtr 1. rzędu tau = 40 min, opóźnienie 0 (jak w modelu C).
#   Dopasowanie offline w raporcie (całe dane): HRT = 2,148 + 0,9546 AT + 0,00355 GHI(t-85) + -0,213 + 6,102 Pf.
#
# Różnice względem E: alfa przy AT jest uczona (w E stałe 1), filtr 60 min zamiast 130/10 min, stałe opóźnienie GHI.
# START: c = 0, alfa = 1, beta = 0 (NIE alfa = 0) - w mroźnym klimacie okno grzania trwa 100% czasu, więc część
# pogodowa się nie uczy; z alfa = 0 model "nie wiedziałby", że szyna idzie za powietrzem, i c0 musiałoby
# wchłonąć całe AT. Alfa = 1 to ta sama wiedza a priori, którą model E ma wpisaną na stałe.
# Uczenie, okno grzania, prior K, użycie w sterowniku - bez zmian względem E (dziedziczone).

from collections import deque

import numpy as np

from model_obiektu_rls_e import ModelObiektuRLS_E, _alfa, _filtr_serii, KROK_UCZENIA_S

TAU_LP_S = 60 * 60.0
OPOZNIENIE_GHI_S = 25 * 60.0
_OPOZNIENIE_BLOKOW = int(round(OPOZNIENIE_GHI_S / KROK_UCZENIA_S))


class ModelObiektuRLS_C(ModelObiektuRLS_E):
    THETA0_POGODA = (0.0, 1.0, 0.0)     # c, alfa (AT), beta (GHI na 100 W/m²)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._at_lp = None
        self._ghi_lp = None
        self._ghi_bufor = deque(maxlen=_OPOZNIENIE_BLOKOW + 1)

    def _pogoda_z_bloku(self, at, ghi):
        if self._at_lp is None:
            self._at_lp, self._ghi_lp = at, ghi
        else:
            self._at_lp += _alfa(KROK_UCZENIA_S, TAU_LP_S) * (at - self._at_lp)
            self._ghi_lp += _alfa(KROK_UCZENIA_S, TAU_LP_S) * (ghi - self._ghi_lp)
        self._ghi_bufor.append(self._ghi_lp)
        ghi_opozn = self._ghi_bufor[0]          # wartość sprzed 25 min (na rozbiegu: najstarsza dostępna)
        return np.array([1.0, self._at_lp, ghi_opozn / 100.0]), 0.0

    @staticmethod
    def regresory_serii(at, ghi, dt):
        at_lp = _filtr_serii(at, TAU_LP_S, dt)
        g = _filtr_serii(ghi, TAU_LP_S, dt)
        n = int(round(OPOZNIENIE_GHI_S / dt))
        g_opozn = np.concatenate([np.full(n, g[0]), g[:-n]]) if n else g
        return np.zeros(len(at)), np.column_stack([np.ones(len(at)), at_lp, g_opozn / 100.0])

    def parametry(self):
        c, alfa, beta = self.pogoda.th
        c0, K = self.grzanie.th
        return {'a': c, 'alfa_AT': alfa, 'b_slonce': beta, 'c0': c0, 'K_C_na_kW': K}
