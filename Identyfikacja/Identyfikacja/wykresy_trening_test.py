"""Model wbudowany: uczenie na 2 tygodniach, test na 3. tygodniu (dane rzeczywiste).

Uczenie: od początku logu do T_TEST (14 dni). Test: T_TEST -> koniec logu (7 dni, w tym 2. test grzania 30.04).
Dwa warianty w teście:
  'zamrozony' - parametry RLS zamrożone w chwili T_TEST (czysty test poza próbą uczącą),
  'online'    - model uczy się dalej (tak działa w sterowniku).
Prognoza AT: Kalman + godzinowa korekta (ocena_model_wbudowany_autotest.KOREKTA, jak w sterowniku). Bez filtra na wyjściu.

Wyjście (wyniki_identyfikacja/):
  embedded_test_week_crt_EN.png, embedded_test_week_hrt_EN.png, embedded_test_heating_EN.png,
  embedded_test_week_metrics.csv
"""
import os

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

import ocena_model_wbudowany_autotest as m

oc, wm, oe, me = m.oc, m.wm, m.oe, m.me
H = m.H
OUT = m.OUT
T_TEST = pd.Timestamp('2026-04-29 11:15')


# ------------------------------------------------------------------ CRT
def crt(zamroz):
    g = oc.dane_900()
    at, crt_, S, ghi, u, sel = (g[c].to_numpy() for c in ['at', 'crt', 'S', 'ghi', 'u', 'sin_el'])
    biny = pd.DatetimeIndex(g['bin'])
    grz = pd.Series(u > 0).rolling(oc.OKNO_PO_GRZANIU_KROKOW + 1, min_periods=1).max().to_numpy() > 0
    mE = oc.ModelE_CRT()
    st, R, P, Y = [], [], [], []
    for i in range(len(g) - H - 1):
        mE.wejscie(at[i], ghi[i])
        if not grz[i] and not (zamroz and biny[i] >= T_TEST):
            mE.ucz(crt_[i])
        if biny[i] < T_TEST or grz[i:i + H + 1].any():
            continue
        at_kal = m.kalman_at(at, i)
        okno = slice(max(0, i - 3), i + 1)
        fr = float(np.sum(S[okno]) / np.sum(sel[okno])) if np.sum(sel[okno]) > 0.05 else 0.5
        ghi_geo = (490.0 * fr + 363.0) * sel[i + 1:i + 1 + H]
        st.append(biny[i])
        R.append(mE.prognoza(crt_[i], at_kal, ghi_geo))
        P.append([crt_[i]] * H)
        Y.append(crt_[i + 1:i + 1 + H])
    return pd.DatetimeIndex(st), np.array(R), np.array(P), np.array(Y), g


# ------------------------------------------------------------------ HRT (model E + RLS, jak w sterowniku)
def hrt(g, zamroz):
    d = wm.zbuduj_dane()
    t = pd.DatetimeIndex(pd.to_datetime(d['t']))
    hrt_, at, u = d['hrt'], d['at'], d['u']
    ghi10 = oe.ghi_przyblizone(t)
    at_g, S, sel = (g[c].to_numpy() for c in ['at', 'S', 'sin_el'])
    biny = pd.DatetimeIndex(g['bin'])
    u_g = pd.Series(u, index=t).resample('15min').mean().reindex(biny).fillna(0.0).to_numpy()
    tn = t.to_numpy()
    n = len(t)
    model = m.model_hrt()
    zamrozony = False
    st, R, P, Y, G = [], [], [], [], []
    poprz_bin = None
    for k in range(n):
        if zamroz and not zamrozony and t[k] >= T_TEST:
            model.pogoda.ucz = lambda *a, **kw: None        # parametry zamrożone od początku tygodnia testowego
            model.grzanie.ucz = lambda *a, **kw: None
            if hasattr(model, '_kappa'):
                model._kappa.ucz = lambda *a, **kw: None
            zamrozony = True
        b = t[k].floor('15min')
        if b != poprz_bin and poprz_bin is not None and t[k] >= T_TEST:
            i = biny.get_indexer([b])[0] - 1
            if 0 <= i and i + 1 + H < len(g):
                pr = model.predyktor(t[k], hrt_[k])
                if pr is not None:
                    at_kal = m.kalman_at(at_g, i)
                    okno = slice(max(0, i - 3), i + 1)
                    fr = float(np.sum(S[okno]) / np.sum(sel[okno])) if np.sum(sel[okno]) > 0.05 else 0.5
                    ghi_geo = (490.0 * fr + 363.0) * sel[i + 1:i + 1 + H]
                    ps = []
                    for j in range(H):
                        pr.krok(at_kal[j], ghi_geo[j], u_g[i + 1 + j], oc.D)
                        ps.append(pr.hrt())
                    cz = t[k] + pd.to_timedelta(np.arange(1, H + 1) * oc.D, unit='s')
                    idx = np.clip(np.searchsorted(tn, cz.to_numpy()), 0, n - 1)
                    st.append(t[k].floor('15min'))
                    R.append(ps); P.append([hrt_[k]] * H); Y.append(hrt_[idx])
                    G.append(bool(u_g[max(0, i - 15):i + 1 + H].max() > 0))
        poprz_bin = b
        model.krok(t[k], hrt_[k], at[k], ghi10[k], u[k - 1] if k else 0.0)
    th_w, th_g = model.theta()
    print(f'HRT ({"zamrożony" if zamroz else "online"}): pogoda a,b = {th_w.round(3)}, grzanie c0,K = {th_g.round(3)}')
    return (pd.DatetimeIndex(st), np.array(R), np.array(P), np.array(Y), np.array(G), (t, hrt_, u))


def rmse(e):
    return np.sqrt(np.mean(e ** 2, axis=0))


def wykres_tydzien(plik, tytul, szyna, pomiar_t, pomiar, st, F, Fo, Y, grzanie=None):
    t0, t1 = T_TEST, pomiar_t[-1]
    mp = (pomiar_t >= t0)
    siatka = pd.date_range(t0, t1, freq='15min')
    fig, ax = plt.subplots(2, 1, figsize=(11, 6), sharex=True, gridspec_kw={'height_ratios': [2.2, 1]})
    if grzanie is not None:
        on = grzanie[grzanie]
        if len(on):
            ax[0].axvspan(on.index[0], on.index[-1], color='#f4cccc', alpha=0.7, lw=0, label='Heating on')
            ax[1].axvspan(on.index[0], on.index[-1], color='#f4cccc', alpha=0.7, lw=0)
    ax[0].plot(pomiar_t[mp], pomiar[mp], color='#222222', lw=1.5, label=f'Measured {szyna}')
    kolory = {1: '#9fc5e8', 3: '#6fa8dc', 7: '#1f4e8c'}
    for j, lab in ((3, '1 h'), (7, '2 h')):
        tp = st + pd.Timedelta(minutes=15 * (j + 1))
        s = pd.Series(F[:, j], index=tp)
        s = s[~s.index.duplicated()].reindex(siatka)
        ax[0].plot(s.index, s.to_numpy(), color=kolory[j], lw=1.1, label=f'Forecast made {lab} earlier')
        e = pd.Series(F[:, j] - Y[:, j], index=tp)
        e = e[~e.index.duplicated()].reindex(siatka)
        ax[1].plot(e.index, e.to_numpy(), color=kolory[j], lw=1.0)
    ax[1].axhline(0, color='k', lw=0.8)
    r, ro = rmse(F - Y), rmse(Fo - Y)
    txt = (f'RMSE (frozen model)  15 min {r[0]:.2f} · 1 h {r[3]:.2f} · 2 h {r[7]:.2f} °C\n'
           f'RMSE (keeps learning) 15 min {ro[0]:.2f} · 1 h {ro[3]:.2f} · 2 h {ro[7]:.2f} °C')
    ax[1].text(0.005, 0.97, txt, transform=ax[1].transAxes, va='top', fontsize=7.5,
               bbox=dict(facecolor='white', edgecolor='#cccccc', alpha=0.9))
    ax[0].set_ylabel('Temperature [°C]')
    ax[1].set_ylabel('Error [°C]')
    ax[0].legend(loc='upper left', fontsize=8, ncol=4)
    ax[0].set_title(tytul, fontsize=11)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, plik), dpi=200)
    plt.close(fig)


def main():
    g0 = oc.dane_900()
    m.GODZ = np.asarray(pd.DatetimeIndex(g0['bin']).hour + pd.DatetimeIndex(g0['bin']).minute / 60.0)
    stc, Rc, Pc, Yc, g = crt(True)
    _, Rco, _, _, _ = crt(False)
    sth, Rh, Ph, Yh, Gh, (t10, hrt10, u10) = hrt(g, True)
    _, Rho, _, _, _, _ = hrt(g, False)
    print(f'Test od {T_TEST}: CRT {len(Rc)} prognoz, HRT {len(Rh)} (z grzaniem {Gh.sum()})')

    rows = []
    for grupa, R, Ro, P, Y in (('CRT', Rc, Rco, Pc, Yc),
                               ('HRT bez grzania', Rh[~Gh], Rho[~Gh], Ph[~Gh], Yh[~Gh]),
                               ('HRT z grzaniem', Rh[Gh], Rho[Gh], Ph[Gh], Yh[Gh])):
        for nazwa, F in (('model zamrozony', R), ('model uczy sie dalej', Ro), ('persystencja', P)):
            e = F - Y
            r = rmse(e)
            rows.append({'grupa': grupa, 'prognoza': nazwa, 'n': len(e), 'RMSE_15': r[0], 'RMSE_60': r[3],
                         'RMSE_120': r[7], 'bias_120': e[:, 7].mean(), 'MAE_120': np.abs(e[:, 7]).mean(),
                         'P95_abs_120': np.percentile(np.abs(e[:, 7]), 95)})
    tab = pd.DataFrame(rows)
    tab.to_csv(os.path.join(OUT, 'embedded_test_week_metrics.csv'), index=False)
    pd.set_option('display.width', 200)
    print(tab.round(2).to_string(index=False))

    # 1. CRT, tydzień testowy
    wykres_tydzien('embedded_test_week_crt_EN.png',
                   'Unheated rail (CRT), test week (model trained on the previous 2 weeks)', 'CRT',
                   pd.DatetimeIndex(g['bin']) + pd.Timedelta('7.5min'), g['crt'].to_numpy(), stc, Rc, Rco, Yc)
    # 2. HRT, tydzień testowy (bez prognoz z grzaniem w oknie -> osobny wykres 3)
    grz = pd.Series(u10 > 0, index=t10)
    wykres_tydzien('embedded_test_week_hrt_EN.png',
                   'Heated rail (HRT), test week (model trained on the previous 2 weeks)', 'HRT',
                   t10, hrt10, sth, Rh, Rho, Yh, grzanie=grz[t10 >= T_TEST])

    # 3. Grzanie: wachlarz prognoz 2 h wokół testu grzania w tygodniu testowym
    on = grz[(t10 >= T_TEST) & grz]
    t0, t1 = on.index[0] - pd.Timedelta('3h'), on.index[-1] + pd.Timedelta('5h')
    fig, ax = plt.subplots(2, 1, figsize=(10, 6.2), sharex=True, gridspec_kw={'height_ratios': [2.2, 1]})
    for a_ in ax:
        a_.axvspan(on.index[0], on.index[-1], color='#f4cccc', alpha=0.7, lw=0)
    mp = (t10 >= t0) & (t10 <= t1)
    ax[0].plot(t10[mp], hrt10[mp], color='#222222', lw=1.6, label='Measured HRT', zorder=5)
    ws = np.where((sth >= t0) & (sth <= t1 - pd.Timedelta('2h')))[0]
    cmap = plt.get_cmap('viridis')
    for n_, i in enumerate(ws[::2]):
        tt = sth[i] + pd.to_timedelta(np.arange(0, H + 1) * 15, unit='min')
        yy = np.r_[Ph[i, 0], Rh[i]]
        ax[0].plot(tt, yy, color=cmap(n_ / max(1, len(ws[::2]) - 1)), lw=0.9, alpha=0.85,
                   label='2 h forecast trajectories (every 30 min)' if n_ == 0 else None)
    tp = sth + pd.Timedelta('2h')
    s = pd.Series(Rh[:, 7], index=tp)
    s = s[(s.index >= t0) & (s.index <= t1)]
    ax[0].plot(s.index, s.to_numpy(), color='#c0392b', lw=1.4, ls='--', label='Forecast made 2 h earlier')
    for j, c, lab in ((3, '#6fa8dc', '1 h'), (7, '#c0392b', '2 h')):
        e = pd.Series(Rh[:, j] - Yh[:, j], index=sth + pd.Timedelta(minutes=15 * (j + 1)))
        e = e[(e.index >= t0) & (e.index <= t1)]
        ax[1].plot(e.index, e.to_numpy(), color=c, lw=1.1, label=f'Error, {lab} ahead')
    ax[1].axhline(0, color='k', lw=0.8)
    ax[1].legend(fontsize=8, loc='lower right')
    ax[0].plot([], [], color='#f4cccc', lw=8, label='Heating on')
    ax[0].legend(fontsize=8, loc='upper left')
    ax[0].set_ylabel('Temperature [°C]')
    ax[1].set_ylabel('Error [°C]')
    ax[0].set_title(f'Heated rail during the test-week heating run ({on.index[0]:%d.%m}), frozen model', fontsize=11)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'embedded_test_heating_EN.png'), dpi=200)
    plt.close(fig)


if __name__ == '__main__':
    main()
