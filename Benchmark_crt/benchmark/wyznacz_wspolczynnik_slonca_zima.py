# Benchmark_crt/benchmark/wyznacz_wspolczynnik_slonca_zima.py
#
# COMPUTES the winter solar factor (WSPOLCZYNNIK_SLONCA_ZIMA, so far an assumed 0.5) from the snow model that the
# simulator already contains, instead of assuming it.
#
# Physics: the solar channel G_S was fitted in spring, on a rail with snow-free surroundings (SnowClim ground
# albedo alpha_0 = 0.25). The rail absorbs a fraction (1 - alpha) of the incoming sunlight, so with snow on the
# rail the solar gain scales by
#       w(t) = (1 - alpha(t)) / (1 - alpha_0)          (w = 1 without snow, w = 0.18 under fresh snow, alpha = 0.85)
# where alpha(t) is SnowClim's own (VIC) snow albedo: fresh snow 0.85, decaying with age, back to the ground
# value when the snow is gone.
#
# Run on the only real winter from the device location: Pogoda_pomiary_15_minut/wroclaw_15min_2024.csv
# (Nov 2024 - Mar 2025). Rail = UNHEATED rail (CRT): T = G_W(AT) + G_S,CRT(w * sun), snow on it from SnowClim
# driven by that temperature; w and the snow are solved together (fixed-point iteration). A heated rail (HRT)
# loses its snow faster, so its factor lies between the CRT value and 1.
#
# The effective constant is the SUN-WEIGHTED mean of w(t) (w only matters while the sun shines).
# Outputs: Identyfikacja/wyniki_identyfikacja/winter_solar_factor{,_locations}_EN.png and .csv
# (the same computation is repeated for the snowy benchmark locations: Suwalki, Sapporo, Tromso, Murmansk, Norilsk)
# Run: python wyznacz_wspolczynnik_slonca_zima.py   (needs numpy/pandas/scipy/numba/matplotlib)

import os
import sys

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.dates as mdates
import matplotlib.gridspec as gridspec
import matplotlib.pyplot as plt
from scipy import signal

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, 'Algorytmy'))
import symulacja_fizyczna as fiz                                          # noqa: E402
import wejscie_slonca                                                     # noqa: E402
from Model_sniegu_SnowClim.snowclim_physical_model import SnowClimPhysicalModel   # noqa: E402

WEATHER = os.path.join(BASE_DIR, 'Pogoda_pomiary_15_minut', 'wroclaw_15min_2024.csv')
OUT = os.path.normpath(os.path.join(BASE_DIR, '..', '..', 'Identyfikacja', 'wyniki_identyfikacja'))
DT = 60.0
LAT = 51.121933
ALPHA_0 = 0.25                 # SnowClim P_GROUND_ALBEDO = snow-free surface, as during the spring fit
N_ITER = 4

C_SNOW, C_W, C_SUN, INK, INK2, GRID, SURF = '#257de0', '#f47230', '#c9a000', '#1f2328', '#5b6270', '#e3e6eb', '#ffffff'


def lsim(tf, x, steady=False):
    A, B, C, D, _ = signal.cont2discrete(signal.tf2ss(tf.num, tf.den), DT, method='zoh')
    b, a = signal.ss2tf(A, B, C, D)
    b, a = np.atleast_1d(b.ravel()), np.atleast_1d(a.ravel())
    if steady:
        return signal.lfilter(b, a, x, zi=signal.lfilter_zi(b, a) * x[0])[0]
    return signal.lfilter(b, a, x)


def run_snow(df, rail_temp, lat):
    snow = SnowClimPhysicalModel(latitude_deg=lat, h_rail_contact=fiz.SNIEG_H_KONTAKTU)
    n = len(df)
    alb, depth = np.empty(n), np.empty(n)
    ts = df['Timestamp'].tolist()
    at, dpt, wind = df['temperatura_powietrza_C'].to_numpy(), df['punkt_rosy_C'].to_numpy(), df['wiatr_m_s'].to_numpy()
    prec, sunsec = df['opad_mm'].to_numpy() * DT, df['naslonecznienie_sekundy'].to_numpy()
    for k in range(n):
        d_mm, _, _ = snow.update(ts[k], at[k], dpt[k], wind[k], 1009.0, prec[k], sunsec[k], rail_temp[k], dt=DT)
        alb[k], depth[k] = snow.albedo, d_mm
    return alb, depth


SNOWY = ['suwalki', 'sapporo', 'tromso', 'murmansk', 'norylsk']


def compute(path, lat, verbose=True):
    """Fixed-point solution of snow + factor for one weather file. Returns (frame, summary table)."""
    df = fiz.wczytaj_pogode_1s(path, dt=DT)
    df = df.dropna(subset=['temperatura_powietrza_C']).reset_index(drop=True)
    sun = df['slonce_wejscie'].to_numpy()
    weather_part = lsim(fiz.TF_WEATHER, df['temperatura_powietrza_C'].to_numpy(), steady=True)

    w = np.ones(len(df))
    for it in range(N_ITER):
        rail = weather_part + lsim(fiz.TF_SUN_CRT, w * sun)
        alb, depth = run_snow(df, rail, lat)
        w_new = (1.0 - alb) / (1.0 - ALPHA_0)
        change = np.max(np.abs(w_new - w))
        w = w_new
        w_eff = np.sum(w * sun) / np.sum(sun)
        if verbose:
            print(f'  iteration {it + 1}: sun-weighted factor = {w_eff:.3f}   (max change of w = {change:.3f})')

    t = pd.DatetimeIndex(df['Timestamp'])
    frame = pd.DataFrame({'w': w, 'sun': sun, 'snow': depth > 0.5, 'depth_mm': depth, 'albedo': alb}, index=t)
    monthly = frame.groupby(frame.index.to_period('M')).apply(
        lambda g: pd.Series({'sun-weighted factor': np.sum(g.w * g.sun) / max(np.sum(g.sun), 1e-9),
                             'share of sunshine with snow on rail': np.sum(g.sun * g.snow) / max(np.sum(g.sun), 1e-9),
                             'share of time with snow on rail': g.snow.mean(),
                             'mean albedo when snow': g.albedo[g.snow].mean() if g.snow.any() else np.nan}))
    total = pd.Series({'sun-weighted factor': np.sum(w * sun) / np.sum(sun),
                       'share of sunshine with snow on rail': np.sum(sun * frame.snow) / np.sum(sun),
                       'share of time with snow on rail': frame.snow.mean(),
                       'mean albedo when snow': frame.albedo[frame.snow].mean()}, name='whole winter')
    monthly.index = monthly.index.astype(str)
    return frame, pd.concat([monthly, total.to_frame().T])


def main():
    frame, table = compute(WEATHER, LAT)
    w = frame['w'].to_numpy()
    total = table.loc['whole winter']
    os.makedirs(OUT, exist_ok=True)
    table.round(4).to_csv(os.path.join(OUT, 'winter_solar_factor.csv'))
    print('\n' + table.round(3).to_string())

    # ---- figure ----
    plt.rcParams.update({'font.size': 9, 'axes.edgecolor': '#c4c9d2', 'axes.labelcolor': INK2, 'xtick.color': INK2,
                         'ytick.color': INK2, 'legend.frameon': False})
    fig = plt.figure(figsize=(16, 9.5), facecolor=SURF)
    gs = gridspec.GridSpec(3, 2, figure=fig, left=0.06, right=0.98, top=0.90, bottom=0.10, hspace=0.25, wspace=0.18,
                           width_ratios=[2.6, 1])
    axs = [fig.add_subplot(gs[0, 0])]
    axs += [fig.add_subplot(gs[i, 0], sharex=axs[0]) for i in (1, 2)]
    for ax in axs:
        ax.set_facecolor(SURF)
        ax.grid(True, color=GRID, lw=0.6)
        for s in ('top', 'right'):
            ax.spines[s].set_visible(False)
    h = frame.resample('1h').mean()
    axs[0].fill_between(h.index, h.depth_mm, color=C_SNOW, alpha=0.35, lw=0)
    axs[0].plot(h.index, h.depth_mm, color=C_SNOW, lw=1.0)
    axs[0].set_ylabel('Snow on the unheated\nrail [mm]')
    axs[1].plot(h.index, h.albedo, color=INK2, lw=1.0)
    axs[1].axhline(ALPHA_0, color=INK2, lw=0.8, ls=':')
    axs[1].text(h.index[5], ALPHA_0 + 0.02, 'snow-free surface (spring fit), 0.25', fontsize=8, color=INK2)
    axs[1].set_ylabel('Albedo (SnowClim)')
    axs[1].set_ylim(0, 0.95)
    axs[2].plot(h.index, h.w, color=C_W, lw=1.2, label='factor w(t) = (1 − albedo) / (1 − 0.25)')
    axs[2].axhline(0.5, color='#d6336c', lw=1.2, ls='--', label='assumed constant 0.5')
    axs[2].axhline(total['sun-weighted factor'], color=C_W, lw=1.2, ls=':',
                   label=f"computed sun-weighted constant {total['sun-weighted factor']:.2f}")
    axs[2].set_ylim(0, 1.08)
    axs[2].set_ylabel('Solar factor')
    axs[2].legend(loc='lower left', ncol=3, fontsize=8)
    axs[2].xaxis.set_major_locator(mdates.MonthLocator())
    axs[2].xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'))
    for ax in axs[:2]:
        plt.setp(ax.get_xticklabels(), visible=False)

    ax = fig.add_subplot(gs[:, 1])
    ax.set_facecolor(SURF)
    ax.grid(True, axis='y', color=GRID, lw=0.6)
    for s in ('top', 'right'):
        ax.spines[s].set_visible(False)
    xs = np.arange(len(table))
    vals = table['sun-weighted factor'].to_numpy()
    cols = [C_W] * (len(table) - 1) + ['#8a4b1f']
    ax.bar(xs, vals, color=cols, width=0.6)
    for x, v in zip(xs, vals):
        ax.text(x, v + 0.015, f'{v:.2f}', ha='center', fontsize=8.5, color=INK)
    ax.axhline(0.5, color='#d6336c', lw=1.2, ls='--', label='assumed 0.5')
    ax.set_xticks(xs)
    ax.set_xticklabels([s if s == 'whole winter' else pd.Period(s).strftime('%b\n%Y') for s in table.index], fontsize=8)
    ax.set_ylim(0, 1.1)
    ax.set_ylabel('Sun-weighted solar factor')
    ax.set_title('Effective factor per month', loc='left', fontsize=10, color=INK)
    ax.legend(loc='upper left', fontsize=8)

    fig.text(0.06, 0.95, 'Winter solar factor computed from the snow model — unheated rail, Wrocław winter 2024/25',
             fontsize=14, color=INK)
    fig.text(0.06, 0.03, 'Weather: real 15-min measurements, Wrocław, Nov 2024 – Mar 2025.  Rail temperature = air and sun '
             'channels of the identified model; snow and albedo from SnowClim (VIC albedo), solved together with the factor.',
             fontsize=8.5, color=INK2)
    fig.text(0.06, 0.012, 'A heated rail loses its snow faster, so its factor lies between the value shown and 1.',
             fontsize=8.5, color=INK2)
    path = os.path.join(OUT, 'winter_solar_factor_EN.png')
    fig.savefig(path, dpi=150, facecolor=SURF)
    plt.close(fig)
    print('Saved:', path)

    # ---- the same computation for the snowy benchmark locations ----
    rows = [('wroclaw (2024/25, real site)', total)]
    for key in SNOWY:
        f = os.path.join(BASE_DIR, 'Pogoda_pomiary_15_minut', f'{key}_60min_2025.csv')
        lat = wejscie_slonca.wspolrzedne(f)[0]
        print(f'\n{key}:')
        _, tab = compute(f, lat, verbose=False)
        rows.append((key, tab.loc['whole winter']))
    summ = pd.DataFrame({k: v for k, v in rows}).T
    summ.round(4).to_csv(os.path.join(OUT, 'winter_solar_factor_locations.csv'))
    print('\n' + summ.round(3).to_string())

    fig, ax = plt.subplots(figsize=(10, 5.5), facecolor=SURF)
    fig.subplots_adjust(left=0.09, right=0.98, top=0.86, bottom=0.2)
    ax.set_facecolor(SURF)
    ax.grid(True, axis='y', color=GRID, lw=0.6)
    for sp in ('top', 'right'):
        ax.spines[sp].set_visible(False)
    xs = np.arange(len(summ))
    vals = summ['sun-weighted factor'].to_numpy()
    ax.bar(xs, vals, color=C_W, width=0.6)
    for x, v, sh in zip(xs, vals, summ['share of sunshine with snow on rail']):
        ax.text(x, v + 0.015, f'{v:.2f}', ha='center', fontsize=9, color=INK)
        ax.text(x, 0.04, f'snow during\n{100 * sh:.0f}% of sun', ha='center', fontsize=7.5, color=SURF)
    ax.axhline(0.5, color='#d6336c', lw=1.2, ls='--', label='assumed constant 0.5')
    ax.set_xticks(xs)
    ax.set_xticklabels([k.split(' ')[0].capitalize() for k in summ.index])
    ax.set_ylim(0, 1.1)
    ax.set_ylabel('Sun-weighted solar factor')
    ax.legend(loc='upper right', fontsize=8.5)
    fig.text(0.09, 0.93, 'Computed winter solar factor per location (unheated rail)', fontsize=13, color=INK)
    fig.text(0.09, 0.03, 'Same computation as for Wrocław: SnowClim snow and albedo on the unheated rail, factor = '
             '(1 − albedo) / (1 − 0.25), weighted by sunshine.', fontsize=8, color=INK2)
    path = os.path.join(OUT, 'winter_solar_factor_locations_EN.png')
    fig.savefig(path, dpi=150, facecolor=SURF)
    plt.close(fig)
    print('Saved:', path)


if __name__ == '__main__':
    main()
