"""Czy uczenie modelu wbudowanego ma sens? Błąd prognozy 2 h w kolejnych oknach czasu (dane rzeczywiste).

Trzy warianty tych samych modeli co w sterowniku (CRT: model E + RLS; HRT: model E + RLS, prognoza AT Kalman +
korekta godzinowa, słońce z geometrii):
  'online'      - RLS uczy się cały czas (tak działa sterownik),
  'po 2 dniach' - uczy się tylko przez pierwsze 2 doby logu, potem parametry zamrożone,
  'bez uczenia' - parametry startowe przez cały log (RLS wyłączony od początku).
Okna: kolejne 2 doby. W każdym oknie wykres pudełkowy |błędu| prognozy na 2 h (wszystkie starty prognoz w oknie).

Wyjście (wyniki_identyfikacja/): embedded_learning_over_time_EN.png, embedded_learning_over_time.csv,
embedded_learning_parameters_EN.png, embedded_learning_last_week_EN.png + embedded_learning_last_week.csv,
embedded_learning_rmse_EN.png + embedded_learning_rmse.csv (RMSE 2 h dobowe i narastające przez cały log)
(2026-12-23, prośba użytkownika: model uczy się cały czas -> ostatni tydzień, wariant online, pudełko na dobę:
|błąd 2 h| CRT/HRT i wartości parametrów RLS w danej dobie).
"""
import os

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates

import ocena_model_wbudowany_autotest as m

oc, wm, oe = m.oc, m.wm, m.oe
H = m.H
OUT = m.OUT
OKNO = pd.Timedelta('2D')
WARIANTY = ('online', 'po 2 dniach', 'bez uczenia')
NAZWY_EN = {'online': 'learning online (controller)', 'po 2 dniach': 'learned 2 days, then frozen',
            'bez uczenia': 'no learning (initial values)'}
KOLORY = {'online': '#2a6fdb', 'po 2 dniach': '#e8a33d', 'bez uczenia': '#9a9a9a'}


def _ghi_geo(S, sel, i):
    okno = slice(max(0, i - 3), i + 1)
    fr = float(np.sum(S[okno]) / np.sum(sel[okno])) if np.sum(sel[okno]) > 0.05 else 0.5
    return (490.0 * fr + 363.0) * sel[i + 1:i + 1 + H]


def czy_uczyc(wariant, t, t0):
    return wariant == 'online' or (wariant == 'po 2 dniach' and t < t0 + OKNO)


# ------------------------------------------------------------------ CRT
def crt(wariant):
    g = oc.dane_900()
    at, crt_, S, ghi, u, sel = (g[c].to_numpy() for c in ['at', 'crt', 'S', 'ghi', 'u', 'sin_el'])
    biny = pd.DatetimeIndex(g['bin'])
    grz = pd.Series(u > 0).rolling(oc.OKNO_PO_GRZANIU_KROKOW + 1, min_periods=1).max().to_numpy() > 0
    mE = oc.ModelE_CRT()
    st, E, par = [], [], []
    for i in range(len(g) - H - 1):
        mE.wejscie(at[i], ghi[i])
        if not grz[i] and czy_uczyc(wariant, biny[i], biny[0]):
            mE.ucz(crt_[i])
        par.append((biny[i], *mE.r.th))
        if i < 4 or grz[i:i + H + 1].any():
            continue
        R = mE.prognoza(crt_[i], m.kalman_at(at, i), _ghi_geo(S, sel, i))
        st.append(biny[i])
        E.append(R[-1] - crt_[i + H])
    return pd.DatetimeIndex(st), np.array(E), par


# ------------------------------------------------------------------ HRT
def hrt(wariant, g):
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
    orig = (model.pogoda.ucz, model.grzanie.ucz)
    nic = lambda *a, **kw: None                     # noqa: E731
    st, E, G, par = [], [], [], []
    poprz_bin = None
    for k in range(n):
        uczy = czy_uczyc(wariant, t[k], t[0])
        model.pogoda.ucz, model.grzanie.ucz = orig if uczy else (nic, nic)
        b = t[k].floor('15min')
        if b != poprz_bin and poprz_bin is not None:
            i = biny.get_indexer([b])[0] - 1
            if 0 <= i and i + 1 + H < len(g):
                th_w, th_g = model.theta()
                par.append((b, *th_w, *th_g))
                pr = model.predyktor(t[k], hrt_[k])
                if pr is not None:
                    at_kal = m.kalman_at(at_g, i)
                    ghi_geo = _ghi_geo(S, sel, i)
                    for j in range(H):
                        pr.krok(at_kal[j], ghi_geo[j], u_g[i + 1 + j], oc.D)
                    idx = min(int(np.searchsorted(tn, (t[k] + pd.Timedelta(seconds=H * oc.D)).to_datetime64())), n - 1)
                    st.append(b)
                    E.append(pr.hrt() - hrt_[idx])
                    G.append(bool(u_g[max(0, i - 15):i + 1 + H].max() > 0))
        poprz_bin = b
        model.krok(t[k], hrt_[k], at[k], ghi10[k], u[k - 1] if k else 0.0)
    return pd.DatetimeIndex(st), np.array(E), np.array(G), par


def okna(st, t0):
    return ((st - t0) // OKNO).astype(int)


def main():
    g = oc.dane_900()
    m.GODZ = np.asarray(pd.DatetimeIndex(g['bin']).hour + pd.DatetimeIndex(g['bin']).minute / 60.0)
    t0 = pd.DatetimeIndex(g['bin'])[0].floor('D')
    wyn, param = {}, {}
    for w in WARIANTY:
        s, e, p = crt(w)
        wyn[('CRT', w)] = (s, e)
        param[('CRT', w)] = p
        s, e, gz, p = hrt(w, g)
        wyn[('HRT', w)] = (s, e)
        wyn[('HRT z grzaniem', w)] = (s[gz], e[gz])
        param[('HRT', w)] = p
        print(w, 'CRT RMSE', np.sqrt(np.mean(wyn[('CRT', w)][1] ** 2)).round(2),
              'HRT RMSE', np.sqrt(np.mean(e ** 2)).round(2))

    wiersze = []
    for (szyna, w), (s, e) in wyn.items():
        k = okna(s, t0)
        for o in np.unique(k):
            eo = e[k == o]
            wiersze.append({'szyna': szyna, 'wariant': w, 'okno': int(o) + 1,
                            'od': (t0 + o * OKNO).strftime('%d.%m'), 'n': len(eo),
                            'rmse_2h': float(np.sqrt(np.mean(eo ** 2))), 'mediana_abs': float(np.median(np.abs(eo))),
                            'p95_abs': float(np.percentile(np.abs(eo), 95))})
    df = pd.DataFrame(wiersze)
    df.to_csv(os.path.join(OUT, 'embedded_learning_over_time.csv'), index=False, float_format='%.3f')
    print(df.pivot_table(index=['szyna', 'okno', 'od'], columns='wariant', values='rmse_2h').round(2).to_string())

    # ---------- wykres pudełkowy
    panele = [('CRT', 'Unheated rail (CRT)'), ('HRT', 'Heated rail (HRT)')]
    fig, axes = plt.subplots(len(panele), 1, figsize=(12, 7.5), sharex=True)
    for ax, (szyna, tytul) in zip(axes, panele):
        n_okien = int(df[df.szyna == szyna]['okno'].max())
        szer = 0.26
        for j, w in enumerate(WARIANTY):
            s, e = wyn[(szyna, w)]
            k = okna(s, t0)
            dane = [np.abs(e[k == o]) for o in range(n_okien)]
            poz = np.arange(1, n_okien + 1) + (j - 1) * szer
            bp = ax.boxplot(dane, positions=poz, widths=szer * 0.85, patch_artist=True, showfliers=False,
                            medianprops=dict(color='black', lw=1.2), whiskerprops=dict(color=KOLORY[w]),
                            capprops=dict(color=KOLORY[w]), boxprops=dict(edgecolor=KOLORY[w]))
            for b in bp['boxes']:
                b.set_facecolor(KOLORY[w]); b.set_alpha(0.55)
            r = [np.sqrt(np.mean(x ** 2)) if len(x) else np.nan for x in dane]
            ax.plot(poz, r, 'D', color=KOLORY[w], ms=5, mec='white', mew=0.8,
                    label=f'{NAZWY_EN[w]}  (box: |error|, ◆: RMSE)')
        ax.axvspan(0.5, 1.5, color='#f2f2f2', zorder=0)
        ax.set_title(tytul, loc='left', fontsize=11)
        ax.set_ylabel('|2 h forecast error| [°C]')
        ax.grid(axis='y', color='#e5e5e5', lw=0.8)
        ax.set_axisbelow(True)
        for sp in ('top', 'right'):
            ax.spines[sp].set_visible(False)
    etyk = [f'{(t0 + o * OKNO):%d.%m}' for o in range(n_okien)]
    axes[-1].set_xticks(np.arange(1, n_okien + 1))
    axes[-1].set_xticklabels(etyk)
    axes[-1].set_xlabel('2-day window (start date); shaded = first window, used by "learned 2 days"')
    axes[0].legend(loc='upper right', fontsize=8.5, frameon=False)
    fig.suptitle('Embedded model: 2 h forecast error over time, by learning variant (real data)', fontsize=12)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'embedded_learning_over_time_EN.png'), dpi=200)
    plt.close(fig)

    ostatni_tydzien(wyn, param)
    rmse_w_czasie(wyn)

    # ---------- parametry w czasie (online)
    fig, axes = plt.subplots(2, 1, figsize=(12, 5.5), sharex=True)
    for ax, szyna in zip(axes, ('CRT', 'HRT')):
        p = param[(szyna, 'online')]
        if not p:
            continue
        tt = pd.DatetimeIndex([x[0] for x in p])
        arr = np.array([x[1:] for x in p], dtype=float)
        nazwy = ['a (weather)', 'b (sun)', 'c0 (heat offset)', 'K (heat gain)'] if szyna == 'HRT' else \
            ['a (offset; absorbed by bias)', 'b (sun gain)']
        for c in range(arr.shape[1]):
            ax.plot(tt, arr[:, c], lw=1.6, label=nazwy[c] if c < len(nazwy) else f'θ{c + 1}')
        ax.set_ylim(*((-1.5, 3.0) if szyna == 'CRT' else (-1.0, 8.0)))
        ax.set_title(f'{szyna}: model parameters, online learning (start-up transient of the first hours clipped)'
                     + ('' if szyna == 'CRT' else '; heat terms learn only during heating (22.04, 30.04)'),
                     loc='left', fontsize=10)
        ax.grid(color='#e5e5e5', lw=0.8)
        ax.legend(fontsize=8.5, frameon=False, ncol=4, loc='upper right')
        for sp in ('top', 'right'):
            ax.spines[sp].set_visible(False)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'embedded_learning_parameters_EN.png'), dpi=200)
    plt.close(fig)


def rmse_w_czasie(wyn):
    """RMSE prognozy 2 h w czasie całego logu: dobowe (każdy wariant) i narastające od początku (online)."""
    fig, axes = plt.subplots(2, 1, figsize=(12, 7), sharex=True)
    wiersze = []
    for ax, (szyna, tytul) in zip(axes, [('CRT', 'Unheated rail (CRT)'), ('HRT', 'Heated rail (HRT)')]):
        for w in WARIANTY:
            s, e = wyn[(szyna, w)]
            d = pd.Series(e ** 2, index=s)
            dob = np.sqrt(d.groupby(d.index.floor('D')).mean())
            n = d.groupby(d.index.floor('D')).size()
            dob = dob[n >= 24]                       # doby z >= 6 h prognoz (bez kawałków na brzegach logu)
            ax.plot(dob.index + pd.Timedelta('12h'), dob.values, '-o', color=KOLORY[w], lw=1.4, ms=4,
                    alpha=0.9 if w == 'online' else 0.75, label=f'{NAZWY_EN[w]}: daily RMSE')
            for t_, v in dob.items():
                wiersze.append({'szyna': szyna, 'wariant': w, 'doba': f'{t_:%d.%m}', 'rmse_dobowe': v})
            if w == 'online':
                nar = np.sqrt(d.expanding().mean())
                nar = nar[nar.index >= nar.index[0] + pd.Timedelta('12h')]   # pierwsze 12 h: za mało prognoz
                ax.plot(nar.index, nar.values, color=KOLORY[w], lw=3.0, alpha=0.35,
                        label=f'{NAZWY_EN[w]}: cumulative RMSE since start')
                for t_, v in nar.resample('D').last().dropna().items():
                    wiersze.append({'szyna': szyna, 'wariant': 'online (narastające)', 'doba': f'{t_:%d.%m}',
                                    'rmse_dobowe': v})
        for t_g in (pd.Timestamp('2026-04-22 07:00'), pd.Timestamp('2026-04-30 07:00')):
            ax.axvline(t_g, color='#c0392b', lw=0.9, ls='--')
        for t_g in ('2026-04-22 09:00', '2026-04-30 09:00'):
            ax.text(pd.Timestamp(t_g), 0.15, 'heating test', color='#c0392b', fontsize=8)
        ax.set_title(tytul, loc='left', fontsize=11)
        ax.set_ylabel('2 h forecast RMSE [°C]')
        ax.set_ylim(bottom=0)
        ax.grid(color='#e5e5e5', lw=0.8)
        for sp in ('top', 'right'):
            ax.spines[sp].set_visible(False)
    h_, l_ = axes[0].get_legend_handles_labels()
    fig.legend(h_, l_, fontsize=8.5, frameon=False, loc='lower center', ncol=2, bbox_to_anchor=(0.5, 0.0))
    axes[-1].xaxis.set_major_formatter(matplotlib.dates.DateFormatter('%d.%m'))
    axes[-1].set_xlabel('date (real log, 3 weeks)')
    fig.suptitle('Embedded model: 2 h forecast RMSE over the three weeks of real data', fontsize=12)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.savefig(os.path.join(OUT, 'embedded_learning_rmse_EN.png'), dpi=200)
    plt.close(fig)
    df = pd.DataFrame(wiersze)
    df.to_csv(os.path.join(OUT, 'embedded_learning_rmse.csv'), index=False, float_format='%.3f')
    print(df[df.wariant.str.startswith('online')].pivot_table(index='doba', columns=['szyna', 'wariant'],
                                                             values='rmse_dobowe', sort=False).round(2).to_string())


def ostatni_tydzien(wyn, param):
    """Ostatnie 7 dób logu, wariant online: pudełko na dobę dla |błędu 2 h| i dla każdego parametru RLS."""
    koniec = max(wyn[('CRT', 'online')][0].max(), wyn[('HRT', 'online')][0].max())
    dni = pd.date_range((koniec - pd.Timedelta('7D')).ceil('D'), koniec.floor('D'), freq='D')
    etyk = [f'{d:%d.%m}' for d in dni]

    def po_dniach(t, v):
        t = pd.DatetimeIndex(t).floor('D')
        return [np.asarray(v)[t == d] for d in dni]

    p_crt = param[('CRT', 'online')]
    p_hrt = param[('HRT', 'online')]
    t_c = [x[0] for x in p_crt]; a_c = np.array([x[1:] for x in p_crt], dtype=float)
    t_h = [x[0] for x in p_hrt]; a_h = np.array([x[1:] for x in p_hrt], dtype=float)
    panele = [  # (tytuł, oś Y, dane na dobę, kolor)
        ('CRT: |2 h forecast error|', '°C', po_dniach(*wyn[('CRT', 'online')]) , '#2a6fdb', True),
        ('HRT: |2 h forecast error|', '°C', po_dniach(*wyn[('HRT', 'online')]), '#2a6fdb', True),
        ('CRT: sun gain b', '°C per 100 W/m²', po_dniach(t_c, a_c[:, 1]), '#e8a33d', False),
        ('HRT: weather offset a', '°C', po_dniach(t_h, a_h[:, 0]), '#3c9a5f', False),
        ('HRT: sun gain b', '°C per 100 W/m²', po_dniach(t_h, a_h[:, 1]), '#e8a33d', False),
        ('HRT: heating gain K', '°C/kW', po_dniach(t_h, a_h[:, 3]), '#c0392b', False),
    ]
    wiersze = []
    fig, axes = plt.subplots(3, 2, figsize=(12, 9), sharex=True)
    for ax, (tyt, jedn, dane, kol, blad) in zip(axes.ravel(), panele):
        dane_abs = [np.abs(x) if blad else x for x in dane]
        bp = ax.boxplot(dane_abs, positions=np.arange(len(dni)), widths=0.6, patch_artist=True, showfliers=False,
                        medianprops=dict(color='black', lw=1.2), whiskerprops=dict(color=kol),
                        capprops=dict(color=kol), boxprops=dict(edgecolor=kol))
        for b in bp['boxes']:
            b.set_facecolor(kol); b.set_alpha(0.5)
        if blad:
            r = [np.sqrt(np.mean(x ** 2)) if len(x) else np.nan for x in dane]
            ax.plot(np.arange(len(dni)), r, 'D', color=kol, ms=5, mec='white', mew=0.8, label='RMSE')
            ax.legend(fontsize=8.5, frameon=False, loc='upper right')
        for d, x in zip(etyk, dane):
            if len(x):
                wiersze.append({'panel': tyt, 'doba': d, 'n': len(x), 'mediana': float(np.median(np.abs(x) if blad else x)),
                                'rmse' if blad else 'min': float(np.sqrt(np.mean(x ** 2))) if blad else float(np.min(x)),
                                'max': float(np.max(np.abs(x) if blad else x))})
        ax.set_title(tyt, loc='left', fontsize=10.5)
        ax.set_ylabel(jedn)
        ax.grid(axis='y', color='#e5e5e5', lw=0.8)
        ax.set_axisbelow(True)
        for sp in ('top', 'right'):
            ax.spines[sp].set_visible(False)
    for ax in axes[-1]:
        ax.set_xticks(np.arange(len(dni)))
        ax.set_xticklabels(etyk)
        ax.set_xlabel('day')
    fig.suptitle('Embedded model, online learning: last week of real data, one box per day '
                 '(heating test 30.04; heat gain learns only while heating)', fontsize=11.5)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'embedded_learning_last_week_EN.png'), dpi=200)
    plt.close(fig)
    df = pd.DataFrame(wiersze)
    df.to_csv(os.path.join(OUT, 'embedded_learning_last_week.csv'), index=False, float_format='%.3f')
    print(df.to_string())


if __name__ == '__main__':
    main()
