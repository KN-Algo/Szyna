# Identyfikacja/Identyfikacja/ocena_rls_e_dane_rzeczywiste.py
#
# Model E uczony RLS-em (Benchmark_crt/benchmark/Algorytmy/model_obiektu_rls_e.py - TA SAMA klasa co w
# sterowniku) na prawdziwym logu szyny, te same miary co ocena_rls_dane_rzeczywiste.py (stary RLS):
# predykcja HRT 15 min / 1 h / 2 h ze startem co 15 min, parametry zamrożone w chwili startu, przyszłe
# wejścia znane. Dwa warianty nasłonecznienia:
#   'przyblizone' - GHI = 490 S + 363 sin(wys.) z sekund słońca (to, co dostaje sterownik w symulatorze),
#   'openmeteo'   - GHI z Open-Meteo (to, czego używał model E w projekcie D:\Pulpit\Szyna).
# Log w czasie lokalnym (jak w D:\Pulpit\Szyna\dane.py). Moc: u z okien testu, poza nimi 0.
#
# Uruchom: ../termowizja/.venv/Scripts/python.exe ocena_rls_e_dane_rzeczywiste.py

import os
import sys

import numpy as np
import pandas as pd

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BENCH = os.path.normpath(os.path.join(SCRIPT_DIR, '..', '..', 'Benchmark_crt', 'benchmark'))
sys.path.insert(0, SCRIPT_DIR)
sys.path.insert(0, BENCH)
sys.path.insert(0, os.path.join(BENCH, 'Algorytmy'))

import wykres_modelu_polaczonego as wm          # noqa: E402
import wejscie_slonca as ws                     # noqa: E402
import model_obiektu_rls_e as me                # noqa: E402
import model_obiektu_rls_c as mc                # noqa: E402

OUT = os.path.join(os.path.dirname(SCRIPT_DIR), 'wyniki_identyfikacja')
DT = 10.0
HORYZONTY = {'15 min': 90, '1 h': 360, '2 h': 720}


def ghi_przyblizone(t):
    s = pd.read_csv(os.path.join(SCRIPT_DIR, 'pogoda_wroclaw_popowice_15min.csv'), parse_dates=['Timestamp'],
                    encoding='utf-8-sig')
    lat, lon, tz = ws.LOKALIZACJE['wroclaw']
    _, sin_el, S = ws.wejscie_slonca(ws.na_utc(s['Timestamp'], tz), s['naslonecznienie_sekundy'].to_numpy(), 900,
                                     ws.na_utc(t, tz), lat, lon)
    return 490.0 * S + 363.0 * sin_el


def ghi_openmeteo(t):
    g = pd.read_csv(os.path.join(SCRIPT_DIR, '..', 'Identyfikacja_3', 'pogoda_promieniowanie_15min.csv'),
                    parse_dates=['Timestamp'])
    tg = (g['Timestamp'] - pd.Timedelta('7.5min')).to_numpy().astype('int64')   # średnia z poprzedzających 15 min
    return np.interp(t.to_numpy().astype('int64'), tg, g['GHI_W_m2'].to_numpy())


def filtr(x, tau):
    al = 1.0 - np.exp(-DT / tau)
    y = np.empty(len(x)); acc = x[0]
    for i, v in enumerate(x):
        acc += al * (v - acc)
        y[i] = acc
    return y


def ocen(nazwa, t, hrt, crt, at, u, ghi, okna, klasa=me.ModelObiektuRLS_E):
    m = klasa()
    n = len(t)
    P = np.empty((n, 4))
    TW = []
    for k in range(n):
        m.krok(t[k], hrt[k], at[k], ghi[k], u[k - 1] if k else 0.0)
        p = m.parametry()
        P[k] = (p['a'], p['b_slonce'], p['c0'], p['K_C_na_kW'])
        TW.append(m.theta()[0])
    TW = np.array(TW)
    ost = pd.Series(np.where(u > 0, np.arange(n), np.nan)).ffill().to_numpy()
    okno = ~np.isnan(ost) & ((np.arange(n) - np.nan_to_num(ost, nan=-1e12)) * DT <= me.OKNO_PO_GRZANIU_S)
    off, Phi = klasa.regresory_serii(at, ghi, DT)
    pf = filtr(u * me.P_NOM_KW, me.TAU_GRZ_S)
    w_oknie_testu = np.zeros(n, dtype=bool)
    for a_, b_ in okna:
        w_oknie_testu |= (t >= a_) & (t <= b_)
    rows = []
    for s in range(int(86400 / DT), n - 720, 90):
        sl = slice(s, s + 721)
        _, _, c0, K = P[s]
        pred = off[sl] + Phi[sl] @ TW[s] + np.where(okno[sl], c0 + K * pf[sl], 0.0)
        Kc = float(np.clip(K, me.K_MIN_C_NA_KW, me.K_MAX_C_NA_KW)) * me.P_NOM_KW
        al = np.exp(-DT / me.TAU_GRZ_S); y = hrt[s] - crt[s]; yb = np.empty(721)
        for j in range(721):
            yb[j] = y
            y = al * y + (1 - al) * Kc * u[s + j]
        pB = crt[sl] + yb
        grz = bool(w_oknie_testu[sl].any())
        for nz, hk in HORYZONTY.items():
            rows.append({'wariant': nazwa, 'horyzont': nz, 'grzanie': grz, 'E_RLS': pred[hk] - hrt[s + hk],
                         'B_RLS_E': pB[hk] - hrt[s + hk], 'persystencja': hrt[s] - hrt[s + hk]})
    print(f"[{nazwa}] parametry: {', '.join(f'{k}={v:+.3f}' for k, v in m.parametry().items())}")
    print(f"[{nazwa}] koniec: a {P[-1, 0]:+.2f} °C, b {P[-1, 1]:+.2f} °C/100 W/m², c0 {P[-1, 2]:+.2f} °C, "
          f"K {P[-1, 3]:.2f} °C/kW (×7,712 = {P[-1, 3] * me.P_NOM_KW:.1f} °C); uczeń pogody {m.n_uczen_pogody}, "
          f"grzania {m.n_uczen_grzania}")
    for a_, b_ in okna:
        i0 = np.searchsorted(t, a_); i1 = min(np.searchsorted(t, b_ + pd.Timedelta('4h')), n - 1)
        print(f"   test {a_:%d.%m}: K przed {P[i0, 3]:.2f}, 4 h po końcu {P[i1, 3]:.2f} °C/kW")
    return pd.DataFrame(rows)


def main():
    d = wm.zbuduj_dane()
    t = pd.to_datetime(d['t'])
    hrt, crt, at, u, okna = d['hrt'], d['crt'], d['at'], d['u'], d['okna']
    gp, go = ghi_przyblizone(t), ghi_openmeteo(t)
    e = pd.concat([ocen('E_przyblizone', t, hrt, crt, at, u, gp, okna),
                   ocen('E_openmeteo', t, hrt, crt, at, u, go, okna),
                   ocen('C_przyblizone', t, hrt, crt, at, u, gp, okna, mc.ModelObiektuRLS_C),
                   ocen('C_openmeteo', t, hrt, crt, at, u, go, okna, mc.ModelObiektuRLS_C)])
    tab = []
    for (war, hor, grz), g in e.groupby(['wariant', 'horyzont', 'grzanie']):
        for mtd in ['E_RLS', 'B_RLS_E', 'persystencja']:
            v = g[mtd].to_numpy()
            tab.append({'wariant_GHI': war, 'horyzont': hor, 'grzanie': grz, 'metoda': mtd, 'n': len(v),
                        'RMSE': np.sqrt(np.mean(v ** 2)), 'MAE': np.mean(np.abs(v)), 'bias': v.mean()})
    tab = pd.DataFrame(tab)
    tab.to_csv(os.path.join(OUT, 'rls_e_prediction_metrics.csv'), index=False)
    pd.set_option('display.width', 200)
    print(tab.round(3).to_string(index=False))


if __name__ == '__main__':
    main()
