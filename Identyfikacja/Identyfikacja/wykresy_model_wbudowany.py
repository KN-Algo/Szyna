# Identyfikacja/Identyfikacja/wykresy_model_wbudowany.py
#
# (2026-12-22) Wykresy do sekcji „Embedded model” artykułu: jak modele wbudowane w sterownik radzą sobie na
# prawdziwym logu szyny. Te same obliczenia co ocena_blizniaka_crt_rls.py (CRT) i ocena_rls_e_dane_rzeczywiste.py
# (HRT) - tu tylko zbierane per horyzont i rysowane. Opisy na wykresach po angielsku.
#
#   1. embedded_crt_timeseries_EN.png  - CRT zmierzone vs prognoza 2 h (model wbudowany vs bliźniak bez słońca)
#   2. embedded_crt_error_horizon_EN.png - RMSE i bias w funkcji horyzontu 15-120 min
#   3. embedded_hrt_heating_EN.png     - HRT w dniach testów grzania + prognozy 2 h z kolejnych startów
#   + embedded_model_metrics.csv
#
# Uruchom: ../termowizja/.venv/Scripts/python.exe wykresy_model_wbudowany.py

import os
import sys

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

import ocena_blizniaka_crt_rls as oc          # noqa: E402
import ocena_rls_e_dane_rzeczywiste as oe     # noqa: E402
import predykcja_kalman_crt as pk             # noqa: E402
import wykres_modelu_polaczonego as wm        # noqa: E402
import model_obiektu_rls_e as me              # noqa: E402

try:
    sys.stdout.reconfigure(encoding='utf-8')
except (AttributeError, ValueError):
    pass

OUT = oc.OUT
H = oc.H
KOLORY = {'meas': '#222222', 'emb': '#1f6fb4', 'emb_true': '#6fa8dc', 'old': '#d9822b', 'pers': '#999999'}
plt.rcParams.update({'font.size': 10, 'axes.grid': True, 'grid.alpha': 0.3})


# ---------------------------------------------------------------- CRT
def crt_prognozy():
    g = oc.dane_900()
    at, crt, S, ghi, u, sel = (g[c].to_numpy() for c in ['at', 'crt', 'S', 'ghi', 'u', 'sin_el'])
    n = len(g)
    grz = pd.Series(u > 0).rolling(oc.OKNO_PO_GRZANIU_KROKOW + 1, min_periods=1).max().to_numpy() > 0
    mE = oc.ModelE_CRT()
    err = {m: [] for m in ['emb', 'emb_true', 'old', 'pers']}
    p2h = {m: np.full(n, np.nan) for m in ['emb', 'old']}
    for i in range(n - H - 1):
        mE.wejscie(at[i], ghi[i])
        if not grz[i]:
            mE.ucz(crt[i])
        if i < 2 * 96 or grz[i:i + H + 1].any():
            continue
        prawda = crt[i + 1:i + 1 + H]
        at_true = at[i + 1:i + 1 + H]
        at_kal = np.array(pk.prognoza_kalman_generyczny(at, at, i, H))
        okno = slice(max(0, i - 3), i + 1)
        fr = float(np.sum(S[okno]) / np.sum(sel[okno])) if np.sum(sel[okno]) > 0.05 else 0.5
        ghi_geo = 490.0 * fr * sel[i + 1:i + 1 + H] + 363.0 * sel[i + 1:i + 1 + H]
        pe = np.array(mE.prognoza(crt[i], at_kal, ghi_geo))
        po = np.array(oc.prognoza_A_B(at, crt, S, i, at_kal, None, False))
        err['emb'].append(pe - prawda)
        err['emb_true'].append(np.array(mE.prognoza(crt[i], at_true, ghi_geo)) - prawda)
        err['old'].append(po - prawda)
        err['pers'].append(crt[i] - prawda)
        p2h['emb'][i + H] = pe[-1]
        p2h['old'][i + H] = po[-1]
    err = {k: np.array(v) for k, v in err.items()}
    print(f'CRT: {len(err["emb"])} startów prognozy, model E na końcu a {mE.r.th[0]:+.2f} °C, '
          f'b {mE.r.th[1]:.2f} °C/100 W/m²')
    return g, err, p2h


def wykres_crt(g, err, p2h):
    t = g['bin'] + pd.Timedelta('7.5min')
    # okno 5 dni o największej liczbie ważnych prognoz
    ok = ~np.isnan(p2h['emb'])
    dni = 5
    w = int(dni * 96)
    best = int(np.argmax(np.convolve(ok.astype(float), np.ones(w), 'valid')))
    sl = slice(best, best + w)
    fig, ax = plt.subplots(2, 1, figsize=(10, 5.6), sharex=True, gridspec_kw={'height_ratios': [2.2, 1]})
    ax[0].plot(t[sl], g['crt'].to_numpy()[sl], color=KOLORY['meas'], lw=1.4, label='Measured CRT')
    ax[0].plot(t[sl], p2h['emb'][sl], color=KOLORY['emb'], lw=1.2,
               label='Embedded model, 2 h ahead (Kalman air temp., solar geometry)')
    ax[0].plot(t[sl], p2h['old'][sl], color=KOLORY['old'], lw=1.0, ls='--',
               label='Fixed transfer function without solar input, 2 h ahead')
    ax[0].set_ylabel('Temperature [°C]')
    ax[0].legend(loc='upper left', fontsize=8.5)
    ax[0].set_title('Unheated rail (CRT): 2-hour-ahead forecast on field data')
    crt_ = g['crt'].to_numpy()
    ax[1].axhline(0, color='k', lw=0.8)
    ax[1].plot(t[sl], p2h['emb'][sl] - crt_[sl], color=KOLORY['emb'], lw=1.0, label='Embedded model')
    ax[1].plot(t[sl], p2h['old'][sl] - crt_[sl], color=KOLORY['old'], lw=0.9, ls='--', label='Without solar input')
    ax[1].set_ylabel('Error [°C]')
    ax[1].legend(loc='lower left', fontsize=8.5, ncol=2)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'embedded_crt_timeseries_EN.png'), dpi=200)
    plt.close(fig)

    h_min = np.arange(1, H + 1) * 15
    fig, ax = plt.subplots(1, 2, figsize=(10, 3.8))
    opis = {'emb': 'Embedded model (Kalman air temp.)', 'emb_true': 'Embedded model (measured future air temp.)',
            'old': 'Fixed transfer function, no solar input', 'pers': 'Persistence (no change)'}
    for m, lab in opis.items():
        e = err[m]
        st = '--' if m == 'old' else (':' if m == 'pers' else '-')
        ax[0].plot(h_min, np.sqrt(np.mean(e ** 2, axis=0)), marker='o', ms=3.5, ls=st, color=KOLORY[m], label=lab)
        ax[1].plot(h_min, np.mean(e, axis=0), marker='o', ms=3.5, ls=st, color=KOLORY[m], label=lab)
    ax[0].set_ylabel('RMSE [°C]')
    ax[1].set_ylabel('Bias (forecast − measured) [°C]')
    ax[1].axhline(0, color='k', lw=0.8)
    for a in ax:
        a.set_xlabel('Forecast horizon [min]')
        a.set_xticks(h_min)
    ax[0].legend(fontsize=8)
    fig.suptitle(f'Unheated rail (CRT) forecast error vs horizon, field data, n = {len(err["emb"])} forecast starts',
                 fontsize=10)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'embedded_crt_error_horizon_EN.png'), dpi=200)
    plt.close(fig)


# ---------------------------------------------------------------- HRT
def hrt_prognozy():
    d = wm.zbuduj_dane()
    t = pd.to_datetime(d['t'])
    hrt, crt, at, u, okna = d['hrt'], d['crt'], d['at'], d['u'], d['okna']
    ghi = oe.ghi_przyblizone(t)
    m = me.ModelObiektuRLS_E()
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
    okno = ~np.isnan(ost) & ((np.arange(n) - np.nan_to_num(ost, nan=-1e12)) * oe.DT <= me.OKNO_PO_GRZANIU_S)
    off, Phi = me.ModelObiektuRLS_E.regresory_serii(at, ghi, oe.DT)
    pf = oe.filtr(u * me.P_NOM_KW, me.TAU_GRZ_S)

    def prognoza(s):
        sl = slice(s, s + 721)
        _, _, c0, K = P[s]
        return off[sl] + Phi[sl] @ TW[s] + np.where(okno[sl], c0 + K * pf[sl], 0.0)
    print(f'HRT: K na końcu {P[-1, 3]:.2f} °C/kW (×7,712 = {P[-1, 3] * me.P_NOM_KW:.1f} °C przy 100 %)')
    return t, hrt, u, okna, prognoza


def wykres_hrt(t, hrt, u, okna, prognoza):
    n = len(okna)
    fig, ax = plt.subplots(1, n, figsize=(4.0 * n, 3.6), sharey=True, squeeze=False)
    ax = ax[0]
    for j, (a_, b_) in enumerate(okna):
        t0 = a_ - pd.Timedelta('2h')
        t1 = b_ + pd.Timedelta('3h')
        i0, i1 = np.searchsorted(t, t0), min(np.searchsorted(t, t1), len(t) - 1)
        sl = slice(i0, i1)
        ax[j].axvspan(a_, b_, color='#f4cccc', alpha=0.6, lw=0, label='Heating on' if j == 0 else None)
        for k, s in enumerate(range(i0, i1 - 720, 90)):          # start co 15 min
            p = prognoza(s)
            ax[j].plot(t[s:s + 721], p, color=KOLORY['emb'], lw=0.7, alpha=0.55,
                       label='Embedded model, 2 h forecasts (new start every 15 min)' if (j == 0 and k == 0) else None)
        ax[j].plot(t[sl], hrt[sl], color=KOLORY['meas'], lw=1.5, label='Measured HRT' if j == 0 else None)
        ax[j].set_title(f'Heating test {j + 1}', fontsize=10)
        ax[j].tick_params(axis='x', labelrotation=30, labelsize=8)
        ax[j].xaxis.set_major_formatter(matplotlib.dates.DateFormatter('%H:%M'))
    ax[0].set_ylabel('Temperature [°C]')
    fig.legend(*ax[0].get_legend_handles_labels(), loc='lower center', ncol=3, fontsize=8, frameon=False)
    fig.suptitle('Heated rail (HRT): embedded model forecasts during field heating tests', fontsize=10)
    fig.tight_layout(rect=(0, 0.1, 1, 1))
    fig.savefig(os.path.join(OUT, 'embedded_hrt_heating_EN.png'), dpi=200)
    plt.close(fig)


def hrt_przebieg(g):
    """Prognoza HRT TYM predyktorem, którego używa sterownik (model.predyktor: start od pomiaru, parametry
    zamrożone): co 15 min, 8 bloków; AT z Kalmana (średnie 15 min), GHI z geometrii słońca, plan mocy = moc
    faktycznie wydana (znana z logu)."""
    d = wm.zbuduj_dane()
    t = pd.to_datetime(d['t'])
    hrt, at, u = d['hrt'], d['at'], d['u']
    ghi = oe.ghi_przyblizone(t)
    at_g, S, sel = g['at'].to_numpy(), g['S'].to_numpy(), g['sin_el'].to_numpy()
    biny = pd.DatetimeIndex(g['bin'])
    u_g = pd.Series(u, index=t).resample('15min').mean().reindex(biny).fillna(0.0).to_numpy()
    tn = t.to_numpy()
    m = me.ModelObiektuRLS_E()
    n = len(t)
    poprz_bin = None
    p2h = np.full(len(g), np.nan)
    err = []          # (grzanie_w_horyzoncie, błędy 8 bloków)
    for k in range(n):
        b = t[k].floor('15min')
        if b != poprz_bin and poprz_bin is not None:
            i = biny.get_indexer([b])[0] - 1                  # ostatni zamknięty blok
            if i >= 2 * 96 and i + 1 + H < len(g):
                pr = m.predyktor(t[k], hrt[k])
                if pr is not None:
                    at_kal = pk.prognoza_kalman_generyczny(at_g, at_g, i, H)
                    okno = slice(max(0, i - 3), i + 1)
                    fr = float(np.sum(S[okno]) / np.sum(sel[okno])) if np.sum(sel[okno]) > 0.05 else 0.5
                    ghi_geo = (490.0 * fr + 363.0) * sel[i + 1:i + 1 + H]
                    pred = []
                    for j in range(H):
                        pr.krok(at_kal[j], ghi_geo[j], u_g[i + 1 + j], oc.D)
                        pred.append(pr.hrt())
                    cz = t[k] + pd.to_timedelta(np.arange(1, H + 1) * oc.D, unit='s')
                    idx = np.clip(np.searchsorted(tn, cz.to_numpy()), 0, n - 1)
                    prawda = hrt[idx]
                    grz = bool(u_g[i - 15:i + 1 + H].max() > 0)
                    err.append((grz, np.array(pred) - prawda, hrt[k] - prawda))
                    p2h[i + H] = pred[-1]
        poprz_bin = b
        m.krok(t[k], hrt[k], at[k], ghi[k], u[k - 1] if k else 0.0)
    print(f'HRT (predyktor sterownika): {len(err)} prognoz, z grzaniem {sum(e[0] for e in err)}')
    return t, hrt, u, p2h, err


def wykres_hrt_przebieg(g, t, hrt, u, p2h):
    tb = g['bin'] + pd.Timedelta('15min')                  # p2h[i] = prognoza na koniec bloku i
    t0, t1 = pd.Timestamp('2026-04-28 00:00'), pd.Timestamp('2026-05-03 00:00')
    mb = (tb >= t0) & (tb < t1)
    mt = (t >= t0) & (t < t1)
    hrt_b = pd.Series(hrt, index=t).reindex(tb, method='nearest').to_numpy()
    fig, ax = plt.subplots(2, 1, figsize=(10, 5.6), sharex=True, gridspec_kw={'height_ratios': [2.2, 1]})
    grz = pd.Series(u[mt] > 0, index=t[mt])
    if grz.any():
        ax[0].axvspan(grz[grz].index[0], grz[grz].index[-1], color='#f4cccc', alpha=0.6, lw=0, label='Heating on')
    ax[0].plot(t[mt], hrt[mt], color=KOLORY['meas'], lw=1.4, label='Measured HRT')
    ax[0].plot(tb[mb], p2h[mb], color=KOLORY['emb'], lw=1.2,
               label='Embedded model, 2 h ahead (Kalman air temp., solar geometry)')
    ax[0].set_ylabel('Temperature [°C]')
    ax[0].legend(loc='upper left', fontsize=8.5)
    ax[0].set_title('Heated rail (HRT): 2-hour-ahead forecast on field data')
    ax[1].axhline(0, color='k', lw=0.8)
    ax[1].plot(tb[mb], p2h[mb] - hrt_b[mb], color=KOLORY['emb'], lw=1.0)
    ax[1].set_ylabel('Error [°C]')
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'embedded_hrt_timeseries_EN.png'), dpi=200)
    plt.close(fig)


def main():
    g, err, p2h = crt_prognozy()
    t, hrt, u, p2h_h, err_h = hrt_przebieg(g)
    wykres_hrt_przebieg(g, t, hrt, u, p2h_h)
    rows_h = []
    for grz in (False, True):
        e = np.array([x[1] for x in err_h if x[0] == grz])
        ep = np.array([x[2] for x in err_h if x[0] == grz])
        for h in range(H):
            for nz, ee in (('HRT_emb', e), ('HRT_pers', ep)):
                rows_h.append({'model': nz, 'grzanie': grz, 'horyzont_min': (h + 1) * 15, 'n': len(ee),
                               'RMSE': float(np.sqrt(np.mean(ee[:, h] ** 2))), 'bias': float(np.mean(ee[:, h]))})
    th = pd.DataFrame(rows_h)
    th.to_csv(os.path.join(OUT, 'embedded_hrt_metrics.csv'), index=False)
    print(th[th.horyzont_min.isin([15, 60, 120])].round(3).to_string(index=False))
    wykres_crt(g, err, p2h)
    rows = []
    for m, e in err.items():
        for h in range(H):
            rows.append({'model': 'CRT_' + m, 'horyzont_min': (h + 1) * 15, 'n': len(e),
                         'RMSE': float(np.sqrt(np.mean(e[:, h] ** 2))), 'MAE': float(np.mean(np.abs(e[:, h]))),
                         'bias': float(np.mean(e[:, h])), 'P95_abs': float(np.percentile(np.abs(e[:, h]), 95))})
    tab = pd.DataFrame(rows)
    tab.to_csv(os.path.join(OUT, 'embedded_model_metrics.csv'), index=False)
    print(tab[tab.horyzont_min.isin([15, 60, 120])].round(3).to_string(index=False))
    wykres_hrt(*hrt_prognozy())
    print('Zapisano wykresy embedded_*_EN.png w', OUT)


if __name__ == '__main__':
    main()
