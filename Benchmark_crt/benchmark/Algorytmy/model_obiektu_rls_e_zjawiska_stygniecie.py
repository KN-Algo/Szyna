# Algorytmy/model_obiektu_rls_e_zjawiska_stygniecie.py
#
# (2026-12-22, prośba użytkownika) Model E ze STYGNIĘCIEM w dwóch członach (model_obiektu_rls_e_stygniecie.py:
# grzanie = K_s·P_s + K_w·P_w, autotest przy pierwszym załączeniu, adaptacja wzmocnienia) + UCZONE CZŁONY ZJAWISK
# jak w model_obiektu_rls_e_zjawiska.py (śnieg / deszcz / lód: opóźnienie d_z, zmiana wzmocnienia dK_z, przesunięcie o_z).
#
# Człony zjawisk działają na CAŁE ciepło z grzania, wyrażone jako "moc równoważna" [kW]:
#     u_eq(t - d) = (K_s·P_s(t - d) + K_w·P_w(t - d)) / (K_s + K_w)
#   HRT = pogoda + (K + dK_z)·u_eq(t - d_z) + o_z      (gdy zjawisko z trwa; K = K_s + K_w)
# dzięki temu _CzlonZjawiska (bank RLS po kandydatach opóźnienia) jest użyty BEZ ZMIAN (c0 = 0, okno zawsze).
# Reguły uczenia jak w modelu zjawisk: w blokach zjawiska model bazowy (pogoda + grzanie) zamrożony, uczy się tylko
# człon; zabezpieczenia kontrastu / przydatności - te same (czlony_aktywne, przydatny).
# Używany przez ..._kosztcrt, gdy env SZYNA_HRT_STYGNIECIE=1.

import copy
from collections import deque

import numpy as np

import model_obiektu_rls_e_zjawiska as mz
from model_obiektu_rls_e import _alfa, KROK_UCZENIA_S, P_NOM_KW, LAMBDA_POGODA, K0_C_NA_KW
from model_obiektu_rls_e_stygniecie import ModelObiektuRLS_E_Stygniecie, _PredyktorHRT_Stygniecie

ZJAWISKA = mz.ZJAWISKA
OPOZNIENIA_BLOKOW = mz.OPOZNIENIA_BLOKOW


def _filtruj_opoznione_2(ps_d, pw_d, hist_p, p_kw_teraz, al_s, al_w):
    for i, d in enumerate(OPOZNIENIA_BLOKOW):
        p = p_kw_teraz if d == 0 else hist_p[-d]
        ps_d[i] += al_s * (p - ps_d[i])
        pw_d[i] += al_w * (p - pw_d[i])


class ModelObiektuRLS_EZjawiskaStygniecie(ModelObiektuRLS_E_Stygniecie):

    def __init__(self, lam_pogoda=LAMBDA_POGODA, lam_zjawiska=None, p0_zjawiska=None, **kw):
        super().__init__(lam_pogoda=lam_pogoda, **kw)
        self.zjawiska = {z: mz._CzlonZjawiska(lam_zjawiska, p0_zjawiska,
                                              (mz.START_ZJAWISK[z][0], mz.START_ZJAWISK[z][1] * K0_C_NA_KW))
                         for z in ZJAWISKA}
        self._zjawisko_teraz = None
        self._licznik_zjawisk = {z: 0 for z in ZJAWISKA}
        self._suma_p = 0.0
        self._n_p = 0
        dmax = max(OPOZNIENIA_BLOKOW)
        self._hist_p = deque([0.0] * (dmax + 1), maxlen=dmax + 1)
        self._ps_d = np.zeros(len(OPOZNIENIA_BLOKOW))
        self._pw_d = np.zeros(len(OPOZNIENIA_BLOKOW))
        self._suma_u_d = np.zeros(len(OPOZNIENIA_BLOKOW))
        self._ostatni_czas_zj = None
        self.n_blokow_zjawisk = 0
        self._ostatnie_zjawisko_bloku = None
        self._hist_zjawisk = deque(maxlen=mz.OKNO_KONTRASTU_BLOKOW)

    czlony_aktywne = mz.ModelObiektuRLS_EZjawiska.czlony_aktywne
    ustaw_zjawisko = mz.ModelObiektuRLS_EZjawiska.ustaw_zjawisko
    zjawisko_teraz = mz.ModelObiektuRLS_EZjawiska.zjawisko_teraz

    def u_rownowazne(self, ps, pw):
        k = np.maximum(self.grzanie.th, 0.0)
        s = max(float(k.sum()), 1e-9)
        return (k[0] * ps + k[1] * pw) / s

    def _autotest_dopasuj(self):
        stare = (self.tau_s, self.tau_w)
        super()._autotest_dopasuj()
        if (self.tau_s, self.tau_w) != stare:          # nowe stałe czasowe -> filtry opóźnione od bieżącego stanu
            self._ps_d[:] = self._pf
            self._pw_d[:] = self._pw

    def krok(self, timestamp, hrt, at, ghi, moc_frac_poprzednia):
        dt = 10.0 if self._ostatni_czas_zj is None else max((timestamp - self._ostatni_czas_zj).total_seconds(), 1e-3)
        self._ostatni_czas_zj = timestamp
        super().krok(timestamp, hrt, at, ghi, moc_frac_poprzednia)
        p_kw = moc_frac_poprzednia * P_NOM_KW
        _filtruj_opoznione_2(self._ps_d, self._pw_d, self._hist_p, p_kw, _alfa(dt, self.tau_s), _alfa(dt, self.tau_w))
        self._suma_u_d += self.u_rownowazne(self._ps_d, self._pw_d)
        self._suma_p += p_kw
        self._n_p += 1
        if self._zjawisko_teraz is not None:
            self._licznik_zjawisk[self._zjawisko_teraz] += 1

    def _zamknij_blok(self):
        n = self._n
        hrt, at, ghi, ps, pw = self._suma / n
        p_blok = self._suma_p / max(self._n_p, 1)
        self._suma_p, self._n_p = 0.0, 0
        self._hist_p.append(p_blok)
        u_d_blok = self._suma_u_d / max(n, 1)
        self._suma_u_d[:] = 0.0
        z, ile = max(self._licznik_zjawisk.items(), key=lambda kv: kv[1])
        z = z if ile >= mz.UDZIAL_BLOKU * n else None
        self._licznik_zjawisk = {k: 0 for k in ZJAWISKA}
        self._ostatnie_zjawisko_bloku = z
        self._hist_zjawisk.append(z is not None)
        if z is None or not self._pogoda_gotowa() or not self.czlony_aktywne() or self._at_stan == 'zbiera':
            super()._zamknij_blok()
            return
        self._suma[:] = 0.0
        self._n = 0
        phi_w, offset = self._pogoda_z_bloku(at, ghi)
        self._ostatnie_phi_off = (phi_w, offset)
        self.n_blokow += 1
        self.n_blokow_zjawisk += 1
        y = hrt - offset - self.pogoda.prognoza(phi_w)
        self.zjawiska[z].ucz(y, 0.0, self.K_c_na_kw(), u_d_blok, True)

    def predyktor(self, timestamp, hrt_teraz, plan_zjawiska=None, typ_planu=None):
        if self._ostatnie_phi_off is None:
            return None
        if not self.czlony_aktywne():
            return _PredyktorZjawiskaStygniecie(self, hrt_teraz, None, None, None)
        return _PredyktorZjawiskaStygniecie(self, hrt_teraz, self._zjawisko_teraz, plan_zjawiska, typ_planu)

    def parametry(self):
        p = super().parametry()
        for z, c in self.zjawiska.items():
            p[f'{z}_o_C'] = c.o()
            p[f'{z}_dK_C_na_kW'] = c.dK()
            p[f'{z}_opoznienie_min'] = c.opoznienie_min()
            p[f'{z}_n_blokow'] = c.n
        aw = self.autotest_wynik
        p['autotest_r2'] = float('nan') if aw is None else aw['r2']
        return p


class _PredyktorZjawiskaStygniecie(_PredyktorHRT_Stygniecie):

    def __init__(self, model, hrt_teraz, zjawisko_teraz, plan, typ_planu):
        self._zj_teraz = zjawisko_teraz
        self._plan = list(plan) if plan is not None else []
        self._typ = typ_planu
        self._kb = 0
        self._hist_p = deque(model._hist_p, maxlen=model._hist_p.maxlen)
        self._ps_d, self._pw_d = model._ps_d.copy(), model._pw_d.copy()
        self._czlony = {z: (c.o(), c.dK(), c.wybrany) if c.przydatny() else None for z, c in model.zjawiska.items()}
        super().__init__(model, hrt_teraz)

    def _aktywne(self):
        if self._kb == 0:
            return self._zj_teraz
        if self._typ is None or not self._plan:
            return None
        return self._typ if self._plan[min(self._kb, len(self._plan) - 1)] else None

    def hrt(self):
        z = self._aktywne()
        cz = None if z is None else self._czlony.get(z)
        if cz is None:
            return super().hrt()
        o, dK, i = cz
        h = self._off + float(self._phi @ self._thw) + self._bias
        K = max(float(self._thg.sum()), 1e-9)
        u = (self._thg[0] * self._ps_d[i] + self._thg[1] * self._pw_d[i]) / K
        return h + (K + dK) * u + o

    def krok(self, at, ghi, moc_frac, dt_s):
        n = max(int(round(dt_s / KROK_UCZENIA_S)), 1)
        al_s, al_w = _alfa(KROK_UCZENIA_S, self._tau_s), _alfa(KROK_UCZENIA_S, self._tau_w)
        for _ in range(n):
            _filtruj_opoznione_2(self._ps_d, self._pw_d, self._hist_p, moc_frac * P_NOM_KW, al_s, al_w)
            self._hist_p.append(moc_frac * P_NOM_KW)
        super().krok(at, ghi, moc_frac, dt_s)
        self._kb += 1

    def kopia(self):
        k = super().kopia()
        k._hist_p = deque(self._hist_p, maxlen=self._hist_p.maxlen)
        k._ps_d, k._pw_d = self._ps_d.copy(), self._pw_d.copy()
        return k
