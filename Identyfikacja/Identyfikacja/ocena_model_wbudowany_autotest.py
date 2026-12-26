# Identyfikacja/Identyfikacja/ocena_model_wbudowany_autotest.py
#
# (2026-12-22, prośba użytkownika) Poprawa prognozy modelu wbudowanego na prawdziwym logu:
#   1. AUTOTEST: część grzewcza HRT = transmitancja I rzędu z opóźnieniem (FOPDT) K, T, L wyznaczona ze skoku
#      grzania (pierwszy test w logu, 22.04 = "autotest" sterownika). Skok trwa 80 min i nie dochodzi do stanu
#      ustalonego, więc metody odczytu (63 %, Smith) odpadają - dopasowanie FOPDT najmniejszymi kwadratami do
#      odpowiedzi y = (HRT - CRT) - wartość początkowa (jak _identify_sopdt w rdzen_kontrolera.py, tylko I rząd).
#      Model HRT: HRT = pogoda (AT_f + a + b·GHI_f/100, RLS jak model E, uczony ZAWSZE na HRT - H) + H,
#      H = FOPDT(moc). Prognoza: pogoda (AT z Kalmana, GHI z geometrii) + H dalej z planem mocy, start od pomiaru.
#      Porównanie: dotychczasowy model E (RLS grzania, predyktor sterownika), ten sam okres (po autoteście).
#   2. FILTR I RZĘDU NA WYJŚCIU, wzdłuż czasu przy stałym wyprzedzeniu j: F_s[j] = β·F_{s-1}[j] + (1-β)·R_s[j],
#      β = exp(-15 min / τ) (start co 15 min); przerwa w startach -> reset. (Pierwsza wersja mieszała F_{s-1}[j+1],
#      czyli tę samą chwilę docelową - nie ruszała prognozy 2 h, a pogarszała krótkie horyzonty.)
#      Test τ = 0 / 15 / 30 / 60 / 120 min: RMSE wg horyzontu i "szarpanie" (RMS różnic kolejnych prognoz 2 h).
#   3. Wykresy pudełkowe błędu wg horyzontu: CRT / HRT bez grzania / HRT z grzaniem.
#
# Uruchom: ../termowizja/.venv/Scripts/python.exe ocena_model_wbudowany_autotest.py

import os
import sys

import numpy as np
import pandas as pd
from scipy.optimize import curve_fit
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

import wykresy_model_wbudowany as wmw          # noqa: E402
import ocena_blizniaka_crt_rls as oc           # noqa: E402
import ocena_rls_e_dane_rzeczywiste as oe      # noqa: E402
import predykcja_kalman_crt as pk              # noqa: E402
import wykres_modelu_polaczonego as wm         # noqa: E402
import model_obiektu_rls_e as me               # noqa: E402

try:
    sys.stdout.reconfigure(encoding='utf-8')
except (AttributeError, ValueError):
    pass

OUT = oc.OUT
H = oc.H
DT = 10.0
TAU_TEST_MIN = (0, 15, 'r15', 'r30')
WARIANT_FILTRA = 0         # 2026-12-22 decyzja użytkownika: RMSE najważniejsze -> bez filtra na wyjściu (r15 tylko do porównania)
# autotest: skok (czas trwania z logu, 80 min) + obserwacja stygnięcia po wyłączeniu; env SZYNA_AT_STYG_S (0 = sam skok)
AUTOTEST_STYGNIECIE_S = float(os.environ.get('SZYNA_AT_STYG_S', '7200'))
plt.rcParams.update({'font.size': 10, 'axes.grid': True, 'grid.alpha': 0.3})


# ------------------------------------------------------------------ prognoza AT: Kalman z tłumionym trendem
# (2026-12-22, decyzja użytkownika) Kalman poziom + trend jak w sterowniku (rdzen_kontrolera._kalman_forecast_core,
# q = 0,05, r = 0,25, historia MAX_ROLLING_HISTORY = 36 bloków po 15 min), ale prognoza z TREND TŁUMIONYM:
#   AT[k+j] = poziom + trend·(φ + φ² + ... + φ^j)      (φ = 1: dotychczasowy trend liniowy)
# Powód: rano Kalman przedłużał wzrost temperatury liniowo na 2 h -> przeszacowanie szyny o ~10 °C.
# 2026-12-22: tłumienie trendu ODRZUCONE (domyślnie φ = 1); zamiast tego godzinowa, uczona korekta prognozy Kalmana
# (Algorytmy/korekta_godzinowa_at.py, jak w sterowniku): KOREKTA = True.
PHI = float(os.environ.get('SZYNA_KALMAN_PHI', '1.0'))
HIST_KALMAN = int(os.environ.get('SZYNA_KALMAN_HIST', '36'))     # 0 = cała historia (stare skrypty oceny)
KOREKTA = os.environ.get('SZYNA_AT_KOREKTA_GODZ', '1') == '1'
GODZ = None                    # godziny binów serii AT (ustawiane w main z oc.dane_900())
# 2026-12-22: model HRT ze stygnięciem w dwóch członach + autotest (model_obiektu_rls_e_stygniecie.py, jak w sterowniku
# z SZYNA_HRT_STYGNIECIE=1). env SZYNA_HRT_STYGNIECIE=0 -> dawny model E (c0 + K·P_f, okno 4 h).
HRT_STYGNIECIE = os.environ.get('SZYNA_HRT_STYGNIECIE', '0') == '1'   # 2026-12-23: odrzucone przez użytkownika (+2-4 % energii w symulacji)


def model_hrt():
    if HRT_STYGNIECIE:
        import model_obiektu_rls_e_stygniecie as ms
        return ms.ModelObiektuRLS_E_Stygniecie()
    return me.ModelObiektuRLS_E()
_KOR_CACHE = {}


def _prognozy_korekta(seria):
    import korekta_godzinowa_at as kg
    mdl = kg.KorektaGodzinowaAT(tryb='trend_bias')
    F = np.zeros((len(seria), H))
    for i, v in enumerate(seria):
        mdl.nowy_bin(v)
        F[i] = mdl.prognoza(GODZ[i], zapamietaj=True)[0] if i >= 1 else v
    return F


def kalman_at(seria_pelna, i, phi=None, hist=None):
    if KOREKTA:
        klucz = (len(seria_pelna), float(seria_pelna[0]), float(seria_pelna[-1]), float(np.nansum(seria_pelna)))
        if klucz not in _KOR_CACHE:
            assert GODZ is not None and len(GODZ) == len(seria_pelna)
            _KOR_CACHE[klucz] = _prognozy_korekta(np.asarray(seria_pelna, dtype=float))
        return _KOR_CACHE[klucz][i]
    phi = PHI if phi is None else phi
    hist = HIST_KALMAN if hist is None else hist
    seria = seria_pelna[max(0, i + 1 - hist) if hist > 0 else 0:i + 1]
    if len(seria) < 2:
        return np.full(H, seria[-1])
    q, r = 0.05, 0.25
    level, trend = seria[-1], seria[-1] - seria[-2]
    p00, p01, p11 = 1.0, 0.0, 1.0
    for y in seria:
        lp, tp = level + trend, trend
        p00p, p01p, p11p = p00 + 2 * p01 + p11 + q, p01 + p11, p11 + q
        s_ = p00p + r
        k0, k1 = p00p / s_, p01p / s_
        level, trend = lp + k0 * (y - lp), tp + k1 * (y - lp)
        p00, p01, p11 = (1 - k0) * p00p, (1 - k0) * p01p, p11p - k1 * p01p
    return level + trend * np.cumsum(phi ** np.arange(1, H + 1))


# ------------------------------------------------------------------ autotest: FOPDT
def fopdt(t, K, T, L):
    return np.where(t < L, 0.0, K * (1.0 - np.exp(-(np.maximum(t - L, 0.0)) / T)))


def odp_fopdt(u, K, T, L):
    """Odpowiedź FOPDT (krok DT) na dowolny sygnał mocy u (0-1)."""
    a, Ld = np.exp(-DT / T), int(round(L / DT))
    h, y = 0.0, np.empty(len(u))
    for k in range(len(u)):
        y[k] = h
        h = a * h + (1 - a) * K * (u[k - Ld] if k >= Ld else 0.0)
    return y


def autotest_fopdt(t, hrt, crt, u, okno, stygniecie_s=AUTOTEST_STYGNIECIE_S):
    """FOPDT ze skoku (stygniecie_s = 0) albo z impulsu: skok + obserwacja stygnięcia po wyłączeniu."""
    a_, b_ = okno
    m = (t >= a_) & (t <= b_ + pd.Timedelta(seconds=stygniecie_s))
    ts = (t[m] - t[m][0]).total_seconds().to_numpy()
    y = (hrt[m] - crt[m]) - (hrt[m][0] - crt[m][0])
    um = u[m]
    f = lambda tt, K, T, L: odp_fopdt(um, K, T, L)
    best = None
    for k0 in (1.0, 1.5, 2.5):
        for T0 in (1500.0, 3000.0, 6000.0):
            try:
                p, _ = curve_fit(f, ts, y, p0=[y.max() * k0, T0, 30.0],
                                 bounds=([0.1, 60.0, 0.0], [300.0, 50000.0, 1200.0]), maxfev=4000)
            except RuntimeError:
                continue
            sse = float(np.sum((y - f(ts, *p)) ** 2))
            if best is None or sse < best[1]:
                best = (p, sse)
    K, T, L = best[0]
    r2 = 1 - best[1] / float(np.sum((y - y.mean()) ** 2))
    return K, T, L, r2, ts, y, um


class ModelHRTAutotest:
    """HRT = pogoda (model E: AT_f + a + b·GHI_f/100, RLS) + H (FOPDT z autotestu, krok 10 s)."""
    def __init__(self, K, T, L):
        self.K, self.a, self.Ld = K, np.exp(-DT / T), int(round(L / DT))
        self.w = oc.ModelE_CRT()
        self.w.aa = np.exp(-oc.D / me.TAU_AT_S)     # stałe czasowe modelu E dla HRT
        self.w.ag = np.exp(-oc.D / me.TAU_GHI_S)

    def seria_H(self, u):
        Hs = np.zeros(len(u))
        h = 0.0
        for k in range(len(u)):
            Hs[k] = h
            uu = u[k - self.Ld] if k >= self.Ld else 0.0
            h = self.a * h + (1 - self.a) * self.K * uu
        return Hs

    def H_w_przod(self, h0, u_przyszle):
        """H na końcu każdego bloku 15 min, od stanu h0, z mocą u_przyszle (krok 10 s, z opóźnieniem)."""
        h, wyn = h0, []
        n_blok = int(oc.D / DT)
        for k in range(len(u_przyszle)):
            h = self.a * h + (1 - self.a) * self.K * u_przyszle[k]
            if (k + 1) % n_blok == 0:
                wyn.append(h)
        return np.array(wyn)


# ------------------------------------------------------------------ filtr wyjścia
def filtruj(starty, R, tau_min, wylacz=None):
    """starty: czasy startów (posortowane); R: [n, H] surowe prognozy. Zwraca F [n, H].
    tau_min liczba = ta sama stała dla każdego wyprzedzenia; 'r30' itp. = stała rośnie z wyprzedzeniem:
    τ_j = τ·(j+1)/H (krótki horyzont prawie bez filtra - świeży pomiar, 2 h pełne τ)."""
    if tau_min == 0:
        return R.copy()
    if isinstance(tau_min, str):
        tau = float(tau_min[1:])
        beta = np.exp(-15.0 / (tau * np.arange(1, H + 1) / H))
    else:
        beta = np.exp(-15.0 / tau_min)
    F = R.copy()
    for s in range(1, len(R)):
        if (starty[s] - starty[s - 1]) != pd.Timedelta('15min'):
            continue
        if wylacz is not None and wylacz[s]:          # grzanie w horyzoncie / niedawno: bez filtra (reset)
            continue
        F[s] = beta * F[s - 1] + (1 - beta) * R[s]
    return F


def szarpanie(starty, F):
    """RMS różnic kolejnych prognoz 2 h (ta sama długość horyzontu, start co 15 min)."""
    d = np.diff(F[:, -1])
    ok = np.diff(starty) == pd.Timedelta('15min')
    return float(np.sqrt(np.mean(d[ok] ** 2)))


# ------------------------------------------------------------------ CRT (surowe prognozy z czasami)
def crt_surowe():
    g = oc.dane_900()
    at, crt, S, ghi, u, sel = (g[c].to_numpy() for c in ['at', 'crt', 'S', 'ghi', 'u', 'sin_el'])
    grz = pd.Series(u > 0).rolling(oc.OKNO_PO_GRZANIU_KROKOW + 1, min_periods=1).max().to_numpy() > 0
    mE = oc.ModelE_CRT()
    st, R, P, Y = [], [], [], []
    for i in range(len(g) - H - 1):
        mE.wejscie(at[i], ghi[i])
        if not grz[i]:
            mE.ucz(crt[i])
        if i < 2 * 96 or grz[i:i + H + 1].any():
            continue
        at_kal = kalman_at(at, i)
        okno = slice(max(0, i - 3), i + 1)
        fr = float(np.sum(S[okno]) / np.sum(sel[okno])) if np.sum(sel[okno]) > 0.05 else 0.5
        ghi_geo = (490.0 * fr + 363.0) * sel[i + 1:i + 1 + H]
        st.append(g['bin'][i])
        R.append(mE.prognoza(crt[i], at_kal, ghi_geo))
        P.append([crt[i]] * H)
        Y.append(crt[i + 1:i + 1 + H])
    return pd.DatetimeIndex(st), np.array(R), np.array(P), np.array(Y)


# ------------------------------------------------------------------ HRT: stary (model E + RLS) i nowy (autotest)
def hrt_surowe(g):
    d = wm.zbuduj_dane()
    t = pd.DatetimeIndex(pd.to_datetime(d['t']))
    hrt, crt, at, u, okna = d['hrt'], d['crt'], d['at'], d['u'], d['okna']
    K, T, L, r2, ts, y, um = autotest_fopdt(t, hrt, crt, u, okna[0])
    print(f'AUTOTEST ({okna[0][0]:%d.%m %H:%M}, okno {ts[-1] / 60:.0f} min, stygnięcie {AUTOTEST_STYGNIECIE_S / 60:.0f} min): FOPDT K = {K:.1f} °C przy 100 %, '
          f'T = {T / 60:.0f} min, L = {L / 60:.1f} min, R² = {r2:.4f}')
    ghi10 = oe.ghi_przyblizone(t)
    at_g, S, sel, ghi_g = (g[c].to_numpy() for c in ['at', 'S', 'sin_el', 'ghi'])
    biny = pd.DatetimeIndex(g['bin'])
    u_g = pd.Series(u, index=t).resample('15min').mean().reindex(biny).fillna(0.0).to_numpy()
    nowy = ModelHRTAutotest(K, T, L)
    Hs = nowy.seria_H(u)
    y_w = pd.Series(hrt - Hs, index=t).resample('15min').mean().reindex(biny).to_numpy()
    tn = t.to_numpy()
    n = len(t)
    stary = model_hrt()
    koniec_autotestu = okna[0][1]
    st, Rs, Rn, P, Y, G = [], [], [], [], [], []
    poprz_bin = None
    i_zamk = -1
    for k in range(n):
        b = t[k].floor('15min')
        if b != poprz_bin and poprz_bin is not None:
            i = biny.get_indexer([b])[0] - 1
            # nowy model: domknięcie bloku i (wejścia + uczenie pogody na HRT - H)
            while i_zamk < i:
                i_zamk += 1
                nowy.w.wejscie(at_g[i_zamk], ghi_g[i_zamk])
                if not np.isnan(y_w[i_zamk]):
                    nowy.w.ucz(y_w[i_zamk])
            if t[k] > koniec_autotestu and i + 1 + H < len(g):
                pr = stary.predyktor(t[k], hrt[k])
                if pr is not None:
                    at_kal = kalman_at(at_g, i)
                    okno = slice(max(0, i - 3), i + 1)
                    fr = float(np.sum(S[okno]) / np.sum(sel[okno])) if np.sum(sel[okno]) > 0.05 else 0.5
                    ghi_geo = (490.0 * fr + 363.0) * sel[i + 1:i + 1 + H]
                    ps = []
                    for j in range(H):
                        pr.krok(at_kal[j], ghi_geo[j], u_g[i + 1 + j], oc.D)
                        ps.append(pr.hrt())
                    # nowy: pogoda + H; plan mocy = moc faktyczna (10 s), z opóźnieniem L
                    n_h = int(H * oc.D / DT)
                    idx_u = np.arange(k - nowy.Ld, k - nowy.Ld + n_h)
                    u_fut = np.where((idx_u >= 0) & (idx_u < n), u[np.clip(idx_u, 0, n - 1)], 0.0)
                    pw = np.array(nowy.w.prognoza(hrt[k] - Hs[k], at_kal, ghi_geo))
                    pn = pw + nowy.H_w_przod(Hs[k], u_fut)
                    cz = t[k] + pd.to_timedelta(np.arange(1, H + 1) * oc.D, unit='s')
                    idx = np.clip(np.searchsorted(tn, cz.to_numpy()), 0, n - 1)
                    st.append(t[k].floor('15min'))
                    Rs.append(ps); Rn.append(pn); P.append([hrt[k]] * H); Y.append(hrt[idx])
                    G.append(bool(u_g[max(0, i - 15):i + 1 + H].max() > 0))
        poprz_bin = b
        stary.krok(t[k], hrt[k], at[k], ghi10[k], u[k - 1] if k else 0.0)
    return (pd.DatetimeIndex(st), np.array(Rs), np.array(Rn), np.array(P), np.array(Y), np.array(G),
            (K, T, L, r2, ts, y, um), (t, hrt, u))


def rmse(e):
    return np.sqrt(np.mean(e ** 2, axis=0))


def main():
    global KOREKTA, GODZ
    g = oc.dane_900()
    GODZ = np.asarray(pd.DatetimeIndex(g['bin']).hour + pd.DatetimeIndex(g['bin']).minute / 60.0)
    kor_konc = KOREKTA
    KOREKTA = False                                # odniesienie: czysty Kalman (poziom + trend liniowy)
    stc1, Rc1, _, Yc1 = crt_surowe()
    sth1, Rs1, _, _, Yh1, Gh1, _, _ = hrt_surowe(g)
    KOREKTA = kor_konc
    stc, Rc, Pc, Yc = crt_surowe()
    sth, Rs, Rn, Ph, Yh, Gh, at_wyn, surowe_hrt = hrt_surowe(g)
    print(f'CRT {len(Rc)} prognoz; HRT po autoteście {len(Rn)} prognoz, z grzaniem {Gh.sum()}')

    # --- tabela: modele x filtr ---
    rows = []
    zestawy = [('CRT', 'model wbudowany', stc, Rc, Yc, None),
               ('CRT', 'persystencja', stc, Pc, Yc, None)]
    for nz_g, m in (('HRT bez grzania', ~Gh), ('HRT z grzaniem', Gh)):
        zestawy += [(nz_g, 'stary (RLS grzania)', sth, Rs, Yh, m), (nz_g, 'nowy (autotest FOPDT)', sth, Rn, Yh, m),
                    (nz_g, 'persystencja', sth, Ph, Yh, m)]
    filtrowane = {}
    for szyna, model, st, R, Y, m in zestawy:
        taus = TAU_TEST_MIN if model != 'persystencja' else (0,)
        for tau in taus:
            F = filtruj(st, R, tau, None if m is None else Gh)   # cała seria startów, potem maska; HRT: bez filtra przy grzaniu
            filtrowane[(szyna, model, tau)] = (F if m is None else F[m], Y if m is None else Y[m],
                                               st if m is None else st[m])
            e = (F - Y) if m is None else (F[m] - Y[m])
            r = rmse(e)
            rows.append({'szyna': szyna, 'model': model, 'tau_min': tau, 'n': len(e), 'RMSE_15': r[0],
                         'RMSE_60': r[3], 'RMSE_120': r[7], 'bias_120': float(e[:, 7].mean()),
                         'szarpanie_2h': szarpanie(st, F)})
    tab = pd.DataFrame(rows)
    tab.to_csv(os.path.join(OUT, 'embedded_autotest_filtr_metrics.csv'), index=False)
    pd.set_option('display.width', 220)
    print(tab.round(3).to_string(index=False))

    # --- wykres słupkowy: persystencja / trend liniowy / trend tłumiony / tłumiony + filtr ---
    warianty = [('Persistence (no change)', '#bfbfbf'), ('Embedded model, Kalman air-temp. forecast', '#d9822b'),
                ('Embedded model, Kalman + hour-of-day correction', '#1f6fb4')]

    def serie(szyna_m):
        """[(F, Y, starty)] dla 4 wariantów (bez maski/maską grzania)."""
        szyna, m = szyna_m
        if szyna == 'CRT':
            return [(Pc, Yc, stc), (Rc1, Yc1, stc1), (Rc, Yc, stc)]
        mk, mk1 = (Gh, Gh1) if m else (~Gh, ~Gh1)
        return [(Ph[mk], Yh[mk], sth[mk]), (Rs1[mk1], Yh1[mk1], sth1[mk1]), (Rs[mk], Yh[mk], sth[mk])]
    panele_b = [(('CRT', None), 'Unheated rail (CRT)'), (('HRT', False), 'Heated rail (HRT), no heating'),
                (('HRT', True), 'Heated rail (HRT), heating in horizon')]
    fig, axs = plt.subplots(1, 4, figsize=(16, 4.2), gridspec_kw={'width_ratios': [1, 1, 1, 0.8]})
    hk = [0, 3, 7]
    szer = 0.26
    for ax, (klucz, tytul) in zip(axs[:3], panele_b):
        ss = serie(klucz)
        for v, ((F, Y, _), (lab, c)) in enumerate(zip(ss, warianty)):
            r = rmse(F - Y)
            x = np.arange(3) + (v - 1) * szer
            ax.bar(x, r[hk], szer, color=c, label=lab, edgecolor='white', linewidth=0.5)
            for xx, val in zip(x, r[hk]):
                ax.text(xx, val, f'{val:.1f}', ha='center', va='bottom', fontsize=6.5)
        ax.set_xticks(np.arange(3))
        ax.set_xticklabels(['15 min', '1 h', '2 h'])
        ax.set_title(f'{tytul}, n = {len(ss[2][0])}', fontsize=9.5)
        ax.grid(axis='x', visible=False)
    axs[0].set_ylabel('RMSE [°C]')
    # gładkość: RMS zmiany prognozy 2 h między kolejnymi startami (15 min)
    ax = axs[3]
    for v, (lab, c) in enumerate(warianty[1:], start=1):
        vals = []
        for klucz in (('CRT', None), ('HRT', False)):
            F, _, st = serie(klucz)[v]
            vals.append(szarpanie(st, F))
        x = np.arange(2) + (v - 1.5) * 0.3
        ax.bar(x, vals, 0.3, color=c, edgecolor='white', linewidth=0.5)
        for xx, val in zip(x, vals):
            ax.text(xx, val, f'{val:.2f}', ha='center', va='bottom', fontsize=6.5)
    ax.set_xticks(np.arange(2))
    ax.set_xticklabels(['CRT', 'HRT, no heating'])
    ax.set_ylabel('RMS change of 2 h forecast [°C]')
    ax.set_title('Forecast smoothness (lower = smoother)', fontsize=9.5)
    ax.grid(axis='x', visible=False)
    h_, l_ = axs[0].get_legend_handles_labels()
    fig.legend(h_, l_, loc='lower center', ncol=3, fontsize=8.5, frameon=False)
    fig.suptitle('Embedded model forecast error on field data', fontsize=11)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.savefig(os.path.join(OUT, 'embedded_rmse_bars_EN.png'), dpi=200)
    plt.close(fig)

    # --- wykresy pudełkowe błędu wg horyzontu (model bez filtra vs persystencja) ---
    panele = [('CRT', 'model wbudowany', 'Unheated rail (CRT)'),
              ('HRT bez grzania', 'stary (RLS grzania)', 'Heated rail (HRT), no heating'),
              ('HRT z grzaniem', 'stary (RLS grzania)', 'Heated rail (HRT), heating in horizon')]
    fig, axs = plt.subplots(1, 3, figsize=(13, 4.2))
    hor = np.arange(1, H + 1) * 15
    for ax, (szyna, model, tytul) in zip(axs, panele):
        F, Y, _ = filtrowane[(szyna, model, WARIANT_FILTRA)]
        Fp, Yp, _ = filtrowane[(szyna, 'persystencja', 0)]
        e, ep = F - Y, Fp - Yp
        pos = np.arange(H)
        b1 = ax.boxplot([e[:, j] for j in range(H)], positions=pos - 0.18, widths=0.32, whis=(5, 95),
                        showfliers=False, patch_artist=True, medianprops=dict(color='k'))
        b2 = ax.boxplot([ep[:, j] for j in range(H)], positions=pos + 0.18, widths=0.32, whis=(5, 95),
                        showfliers=False, patch_artist=True, medianprops=dict(color='k'))
        for bb, c in ((b1, '#6fa8dc'), (b2, '#d9d9d9')):
            for patch in bb['boxes']:
                patch.set_facecolor(c)
        ax.axhline(0, color='k', lw=0.8)
        ax.set_xticks(pos)
        ax.set_xticklabels(hor)
        ax.set_xlabel('Forecast horizon [min]')
        ax.set_title(f'{tytul}, n = {len(e)}', fontsize=10)
    axs[0].set_ylabel('Forecast error (forecast − measured) [°C]')
    axs[0].legend([b1['boxes'][0], b2['boxes'][0]], ['Embedded model', 'Persistence (no change)'], fontsize=8,
                  loc='lower left')
    fig.suptitle('Forecast error distribution on field data (box: 25–75 %, whiskers: 5–95 %)', fontsize=10)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'embedded_error_boxplots_EN.png'), dpi=200)
    plt.close(fig)

    # --- przebiegi czasowe: pomiar vs prognoza 2 h (wariant końcowy) ---
    t10, hrt10, u10 = surowe_hrt
    for szyna, model, plik, tytul, okno in (
            ('CRT', 'model wbudowany', 'embedded_crt_timeseries_EN.png', 'Unheated rail (CRT)',
             ('2026-04-22 14:00', '2026-04-27 14:00')),
            ('HRT', 'stary (RLS grzania)', 'embedded_hrt_timeseries_EN.png', 'Heated rail (HRT)',
             ('2026-04-28 00:00', '2026-05-03 00:00'))):
        t0, t1 = pd.Timestamp(okno[0]), pd.Timestamp(okno[1])
        if szyna == 'CRT':
            F, Y, st = filtrowane[('CRT', model, WARIANT_FILTRA)]
            tp = st + pd.Timedelta('2h')
            pomiar_t, pomiar = g['bin'] + pd.Timedelta('7.5min'), g['crt'].to_numpy()
        else:
            F = filtruj(sth, Rs, WARIANT_FILTRA, Gh)
            Y, tp = Yh, sth + pd.Timedelta('2h')
            pomiar_t, pomiar = t10, hrt10
        mt = (tp >= t0) & (tp < t1)
        mp = (pomiar_t >= t0) & (pomiar_t < t1)
        fig, ax = plt.subplots(2, 1, figsize=(10, 5.6), sharex=True, gridspec_kw={'height_ratios': [2.2, 1]})
        if szyna == 'HRT':
            on = pd.Series(u10 > 0, index=t10)[(t10 >= t0) & (t10 < t1)]
            if on.any():
                ax[0].axvspan(on[on].index[0], on[on].index[-1], color='#f4cccc', alpha=0.6, lw=0, label='Heating on')
        ax[0].plot(pomiar_t[mp], pomiar[mp], color='#222222', lw=1.4, label=f'Measured {szyna}')
        # przerwy w startach -> przerwa w linii
        fp = pd.Series(F[:, -1], index=tp).reindex(pd.date_range(t0, t1, freq='15min', inclusive='left'))
        ep = pd.Series(F[:, -1] - Y[:, -1], index=tp).reindex(fp.index)
        ax[0].plot(fp.index, fp.to_numpy(), color='#1f6fb4', lw=1.2, label='Embedded model, forecast made 2 h earlier')
        ax[0].set_ylabel('Temperature [°C]')
        ax[0].legend(loc='upper left', fontsize=8.5)
        ax[0].set_title(f'{tytul}: 2-hour-ahead forecast on field data', fontsize=11)
        ax[1].axhline(0, color='k', lw=0.8)
        ax[1].plot(ep.index, ep.to_numpy(), color='#1f6fb4', lw=1.0)
        ax[1].set_ylabel('Error [°C]')
        fig.autofmt_xdate()
        fig.tight_layout()
        fig.savefig(os.path.join(OUT, plik), dpi=200)
        plt.close(fig)

    # --- autotest: wykres dopasowania ---
    K, T, L, r2, ts, y, um = at_wyn
    fig, ax = plt.subplots(figsize=(6, 3.6))
    on = ts[um > 0]
    ax.axvspan(on[0] / 60, on[-1] / 60, color='#f4cccc', alpha=0.6, lw=0, label='Heating on (100 %)')
    ax.plot(ts / 60, y, color='#222222', lw=1.4, label='Measured HRT − CRT')
    ax.plot(ts / 60, odp_fopdt(um, K, T, L), color='#1f6fb4', lw=1.3,
            label=f'First-order model: K = {K:.1f} °C, T = {T / 60:.0f} min, L = {L / 60:.1f} min')
    ax.set_xlabel('Time since autotest start [min]')
    ax.set_ylabel('Temperature rise [°C]')
    ax.set_title('Start-up autotest: heating pulse and first-order fit', fontsize=10)
    ax.legend(fontsize=7.5, loc='upper right')
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'embedded_autotest_fit_EN.png'), dpi=200)
    plt.close(fig)
    return g, filtrowane, surowe_hrt


if __name__ == '__main__':
    main()
