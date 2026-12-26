"""Ocena godzinowej, uczonej korekty prognozy AT (Algorytmy/korekta_godzinowa_at.py).

Zestawy:
  log     - prawdziwy log stanowiska (21 dni wiosny): uczenie 2 tyg., test 3. tydzień; dodatkowo prognoza CRT 2 h
            modelem wbudowanym (ModelE_CRT) z każdą wersją prognozy AT.
  wroclaw - plik pogodowy 15 min (zima 2024/25), region płd.-zach. Polski.
  suwalki, abisko - pliki godzinowe 2025 (interpolowane do 15 min, jak w symulatorze).
Na plikach pogodowych: ocena od 15. dnia (wcześniej rozbieg uczenia). Korekta uczy się cały czas (online).

Wyjście: wyniki_identyfikacja/korekta_godzinowa_at_metrics.csv, korekta_godzinowa_at_EN.png
"""
import os
import sys

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BENCH = os.path.join(SCRIPT_DIR, '..', '..', 'Benchmark_crt', 'benchmark')
sys.path.insert(0, os.path.join(BENCH, 'Algorytmy'))
import korekta_godzinowa_at as kg            # noqa: E402

H = kg.H
OUT = os.path.join(SCRIPT_DIR, '..', 'wyniki_identyfikacja')
T_TEST_LOG = pd.Timestamp('2026-04-29 11:15')

WARIANTY = [('Kalman', None), ('godz. bias', dict(tryb='bias')), ('godz. trend+bias', dict(tryb='trend_bias')),
            ('godz. pelny', dict(tryb='pelny')), ('godz. pelny λ0,95', dict(tryb='pelny', lam=0.95)),
            ('godz. pelny λ0,99', dict(tryb='pelny', lam=0.99))]


def prognozy(t, at):
    """Dla każdego binu i (start) prognozy AT[i+1..i+8] każdego wariantu. Zwraca dict nazwa -> (N, H)."""
    modele = {n: (kg.KorektaGodzinowaAT(**kw) if kw is not None else kg.KorektaGodzinowaAT(tryb='bias'))
              for n, kw in WARIANTY}
    wyn = {n: np.full((len(at), H), np.nan) for n, _ in WARIANTY}
    godz = np.asarray(t.hour + t.minute / 60.0)
    for i in range(len(at)):
        for n, kw in WARIANTY:
            mdl = modele[n]
            mdl.nowy_bin(at[i])
            if i < 2:
                continue
            f, f_kalman = mdl.prognoza(godz[i], zapamietaj=kw is not None)
            wyn[n][i] = f if kw is not None else f_kalman
    return wyn, modele


def cele(at):
    Y = np.full((len(at), H), np.nan)
    for j in range(H):
        Y[:len(at) - 1 - j, j] = at[1 + j:]
    return Y


def metryki(nazwa_zestawu, t, wyn, Y, maska):
    h2 = np.asarray((t + pd.Timedelta('2h')).hour)
    pory = {'cala doba': np.ones(len(t), bool), 'noc 20-06': (h2 >= 20) | (h2 < 6),
            'rano 06-12': (h2 >= 6) & (h2 < 12), 'popol. 12-20': (h2 >= 12) & (h2 < 20)}
    rows = []
    for n, F in wyn.items():
        e = F - Y
        for pora, mp in pory.items():
            m = maska & mp & ~np.isnan(e).any(axis=1)
            rows.append({'zestaw': nazwa_zestawu, 'wariant': n, 'pora': pora, 'n': int(m.sum()),
                         'RMSE_AT_1h': float(np.sqrt(np.mean(e[m, 3] ** 2))),
                         'RMSE_AT_2h': float(np.sqrt(np.mean(e[m, 7] ** 2))), 'bias_AT_2h': float(e[m, 7].mean())})
    return rows


def plik_pogodowy(nazwa):
    df = pd.read_csv(os.path.join(BENCH, 'Pogoda_pomiary_15_minut', f'{nazwa}.csv'), parse_dates=['data_czas'])
    s = df.set_index('data_czas')['temperatura_powietrza_C'].astype(float)
    s = s[~s.index.duplicated()].resample('15min').mean().interpolate(limit=12).dropna()
    return s


def main():
    rows = []
    # --- pliki pogodowe ---
    for nazwa, etyk in (('wroclaw_15min_2024', 'SW Poland 15 min (winter)'), ('suwalki_60min_2025', 'Suwalki 60 min'),
                        ('abisko_60min_2025', 'Abisko 60 min')):
        s = plik_pogodowy(nazwa)
        t, at = s.index, s.to_numpy()
        wyn, _ = prognozy(t, at)
        Y = cele(at)
        maska = np.asarray(t >= t[0] + pd.Timedelta('14D'))
        rows += metryki(etyk, t, wyn, Y, maska)
        print(f'{etyk}: {t[0]:%Y-%m-%d} .. {t[-1]:%Y-%m-%d}, {maska.sum()} prognoz w ocenie')

    # --- prawdziwy log + CRT ---
    import ocena_blizniaka_crt_rls as oc
    g = oc.dane_900()
    t = pd.DatetimeIndex(g['bin'])
    at, crt, S, ghi, u, sel = (g[c].to_numpy() for c in ['at', 'crt', 'S', 'ghi', 'u', 'sin_el'])
    wyn, modele = prognozy(t, at)
    Y = cele(at)
    maska = np.asarray(t >= T_TEST_LOG)
    rows += metryki('field log, test week', t, wyn, Y, maska)
    # CRT 2 h z każdą prognozą AT
    grz = pd.Series(u > 0).rolling(oc.OKNO_PO_GRZANIU_KROKOW + 1, min_periods=1).max().to_numpy() > 0
    crt_rows = []
    for n in list(wyn) + ['prawdziwa AT']:
        mE = oc.ModelE_CRT()
        e = []
        for i in range(len(g) - H - 1):
            mE.wejscie(at[i], ghi[i])
            if not grz[i] and t[i] < T_TEST_LOG:
                mE.ucz(crt[i])
            if t[i] < T_TEST_LOG or grz[i:i + H + 1].any():
                continue
            okno = slice(max(0, i - 3), i + 1)
            fr = float(np.sum(S[okno]) / np.sum(sel[okno])) if np.sum(sel[okno]) > 0.05 else 0.5
            ghi_geo = (490.0 * fr + 363.0) * sel[i + 1:i + 1 + H]
            atf = at[i + 1:i + 1 + H] if n == 'prawdziwa AT' else wyn[n][i]
            e.append(np.asarray(mE.prognoza(crt[i], atf, ghi_geo)) - crt[i + 1:i + 1 + H])
        e = np.array(e)
        crt_rows.append({'wariant': n, 'n': len(e), 'RMSE_CRT_1h': np.sqrt(np.mean(e[:, 3] ** 2)),
                         'RMSE_CRT_2h': np.sqrt(np.mean(e[:, 7] ** 2)), 'bias_CRT_2h': e[:, 7].mean()})
    tab = pd.DataFrame(rows)
    tab.to_csv(os.path.join(OUT, 'korekta_godzinowa_at_metrics.csv'), index=False)
    pd.DataFrame(crt_rows).to_csv(os.path.join(OUT, 'korekta_godzinowa_at_crt_metrics.csv'), index=False)
    pd.set_option('display.width', 220)
    piv = tab.pivot_table(index=['zestaw', 'wariant'], columns='pora', values=['RMSE_AT_2h', 'bias_AT_2h'],
                          sort=False)
    print(piv.round(2).to_string())
    print(pd.DataFrame(crt_rows).round(2).to_string(index=False))

    # nauczone wagi (log, tryb pelny, lead 2 h) - do opisu
    th = modele['godz. pelny'].th[:, 7, :]
    print('log, pelny, j=2h: godz | waga trendu | c | v (doba wstecz)')
    for h in range(0, 24, 2):
        print(f'  {h:02d}  {th[h, 0]:6.2f} {th[h, 1]:6.2f} {th[h, 2]:6.2f}')

    # wykres: RMSE AT 2 h wg pory dnia, Kalman vs najlepszy wariant godzinowy, każdy zestaw
    zest = list(dict.fromkeys(tab['zestaw']))
    pory = ['cala doba', 'noc 20-06', 'rano 06-12', 'popol. 12-20']
    pory_en = ['whole\nday', 'night\n20–06', 'morning\n06–12', 'afternoon\n12–20']
    fig, axs = plt.subplots(1, len(zest), figsize=(4 * len(zest), 3.8), sharey=False)
    for ax, z in zip(axs, zest):
        for v, (w, c) in enumerate((('Kalman', '#d9822b'), ('godz. trend+bias', '#9fc5e8'), ('godz. pelny', '#1f6fb4'))):
            vals = [tab[(tab.zestaw == z) & (tab.wariant == w) & (tab.pora == p)]['RMSE_AT_2h'].iloc[0] for p in pory]
            x = np.arange(4) + (v - 1) * 0.27
            lab = {'Kalman': 'Kalman (level + trend)', 'godz. trend+bias': 'Hour-of-day weights: trend + offset',
                   'godz. pelny': 'Hour-of-day weights: trend + offset + yesterday'}[w]
            ax.bar(x, vals, 0.27, color=c, label=lab, edgecolor='white', linewidth=0.5)
            for xx, val in zip(x, vals):
                ax.text(xx, val, f'{val:.1f}', ha='center', va='bottom', fontsize=6.5)
        ax.set_xticks(np.arange(4))
        ax.set_xticklabels(pory_en, fontsize=7.5)
        ax.set_title(z, fontsize=9.5)
    axs[0].set_ylabel('RMSE of 2 h air-temperature forecast [°C]')
    h_, l_ = axs[0].get_legend_handles_labels()
    fig.legend(h_, l_, loc='lower center', ncol=3, fontsize=8.5, frameon=False)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.savefig(os.path.join(OUT, 'korekta_godzinowa_at_EN.png'), dpi=200)
    plt.close(fig)


if __name__ == '__main__':
    main()
