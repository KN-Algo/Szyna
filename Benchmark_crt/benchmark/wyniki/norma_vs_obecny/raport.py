# wyniki/norma_vs_obecny/raport.py
# (2026-12-23) Wykresy (po angielsku) i Excel z porównania: algorytm z normy vs obecny algorytm, pełny sezon.
# Czyta logi/log_<alg>_<lok>.txt i przebiegi/<alg>_<lok>.csv (zapisane przez uruchom.py).
# Kara A = marzn_deszcz_CRT + floor_CRT + snieg_HRT (jak w zestawienie_nocne.py); kara pełna CRT = suma z logu
# (dochodzi śnieg na CRT; przy CRT ~0 °C w czasie śnieżycy bardzo czuły na 0,2 °C - Quebec).
import os
import re

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt                     # noqa: E402
import numpy as np                                  # noqa: E402
import pandas as pd                                 # noqa: E402

import sys                                          # noqa: E402
sys.stdout.reconfigure(encoding='utf-8')
TU = os.path.dirname(os.path.abspath(__file__))
if len(sys.argv) > 1:                               # katalog z logami (uruchom.py --test podaje test/)
    TU = os.path.abspath(sys.argv[1])
LOGI, HIST, OUT = os.path.join(TU, 'logi'), os.path.join(TU, 'przebiegi'), os.path.join(TU, 'raport')
ALG = ['norma', 'obecny']
ETYKIETA = {'norma': 'Standard algorithm', 'obecny': 'Proposed algorithm'}
KOLOR = {'norma': '#9A6B3F', 'obecny': '#2A6FBB'}
MIESIACE = {11: 'Nov', 12: 'Dec', 1: 'Jan', 2: 'Feb', 3: 'Mar', 4: 'Apr', 5: 'May', 6: 'Jun', 7: 'Jul',
            8: 'Aug', 9: 'Sep', 10: 'Oct'}
TEKST = '#333333'
plt.rcParams.update({'font.size': 10, 'axes.edgecolor': '#999999', 'axes.labelcolor': TEKST,
                     'xtick.color': TEKST, 'ytick.color': TEKST, 'axes.spines.top': False,
                     'axes.spines.right': False, 'axes.grid': True, 'grid.color': '#E5E5E5',
                     'grid.linewidth': 0.8, 'axes.axisbelow': True})


def ladna(lok):
    n = re.sub(r'_(15|60)min_\d{4}$', '', lok)
    return {'garmisch_partenkirchen': 'Garmisch-P.', 'quebec_city': 'Quebec City',
            'puszcza_bialowieska': 'Białowieża', 'ostersund': 'Östersund'}.get(n, n.replace('_', ' ').title())


def wczytaj_log(alg, lok):
    p = os.path.join(LOGI, f'log_{alg}_{lok}.txt')
    if not os.path.exists(p):
        return None
    t = open(p, encoding='utf-8', errors='replace').read()
    m = re.search(r'energia (\d+) kWh, min HRT (-?[\d.]+), min CRT (-?[\d.]+), kara bezp\. (\d+)', t)
    r = re.search(r'rozklad kary: (.*?) \| suma (\d+)', t)
    if not m or not r:
        return None
    skl = {k: float(v) for k, v in re.findall(r'(\w+)=(-?[\d.]+)', r.group(1))}
    d = {'energia_kWh': float(m.group(1)), 'min_HRT_C': float(m.group(2)), 'min_CRT_C': float(m.group(3)),
         'kara_A': skl['marzn_deszcz_CRT'] + skl['floor_CRT'] + skl['snieg_HRT'],
         'kara_pelna_CRT': float(r.group(2)), **{f'kara_{k}': v for k, v in skl.items()}}
    s = re.search(r'snieg CRT: >5mm ([\d.]+) h', t)
    d['godz_snieg_CRT_ponad_5mm'] = float(s.group(1)) if s else np.nan
    g = re.search(r'marzn\.deszcz ([\d.]+),', t)
    d['godz_marzn_deszcz'] = float(g.group(1)) if g else np.nan
    e = re.search(r'energia wg powodu \[kWh\]: (.*?) \|', t)
    d['powody'] = dict((k.strip(), float(v)) for k, v in re.findall(r'([^,=]+)=(-?[\d.]+)', e.group(1))) if e else {}
    return d


def proc(a, b):
    return 100.0 * (a - b) / b if b else np.nan


def oznacz(ax, rects, fmt):
    for r in rects:
        h = r.get_height()
        ax.annotate(fmt.format(h), (r.get_x() + r.get_width() / 2, h), xytext=(0, 3 if h >= 0 else -11),
                    textcoords='offset points', ha='center', fontsize=8, color=TEKST)


def main():
    os.makedirs(OUT, exist_ok=True)
    plik_lok = os.path.join(TU, 'lokalizacje.txt')
    lok = [l.strip() for l in open(plik_lok, encoding='utf-8') if l.strip()]
    wyn = {(a, l): wczytaj_log(a, l) for a in ALG for l in lok}
    lok = [l for l in lok if wyn[('norma', l)] and wyn[('obecny', l)]]
    brak = [l for l in open(plik_lok, encoding='utf-8').read().split() if l not in lok]
    if brak:
        print('Pomijam (brak kompletnych logów obu algorytmów): ' + ', '.join(brak))
    if not lok:
        print('Nie ma czego porównać.')
        return
    hist = {}
    for a in ALG:
        for l in lok:
            p = os.path.join(HIST, f'{a}_{l}.csv')
            if os.path.exists(p):
                hist[(a, l)] = pd.read_csv(p, parse_dates=['Timestamp'], index_col='Timestamp')

    # ---------------- tabele ----------------
    wiersze = []
    for l in lok:
        for a in ALG:
            d = {k: v for k, v in wyn[(a, l)].items() if k != 'powody'}
            wiersze.append({'Lokalizacja': ladna(l), 'Plik pogody': l, 'Algorytm': ETYKIETA[a], **d})
    t_wyn = pd.DataFrame(wiersze)

    por = []
    for l in lok:
        n, o = wyn[('norma', l)], wyn[('obecny', l)]
        por.append({'Lokalizacja': ladna(l),
                    'Energia norma [kWh]': n['energia_kWh'], 'Energia obecny [kWh]': o['energia_kWh'],
                    'Zmiana energii [kWh]': o['energia_kWh'] - n['energia_kWh'],
                    'Zmiana energii [%]': proc(o['energia_kWh'], n['energia_kWh']),
                    'Kara A norma': n['kara_A'], 'Kara A obecny': o['kara_A'],
                    'Zmiana kary A [%]': proc(o['kara_A'], n['kara_A']),
                    'Kara pełna CRT norma': n['kara_pelna_CRT'], 'Kara pełna CRT obecny': o['kara_pelna_CRT'],
                    'Zmiana kary pełnej CRT [%]': proc(o['kara_pelna_CRT'], n['kara_pelna_CRT']),
                    'Min HRT norma [°C]': n['min_HRT_C'], 'Min HRT obecny [°C]': o['min_HRT_C'],
                    'Min CRT norma [°C]': n['min_CRT_C'], 'Min CRT obecny [°C]': o['min_CRT_C'],
                    'Lepszy w obu (energia i kara A)': 'TAK' if (o['energia_kWh'] < n['energia_kWh']
                                                                and o['kara_A'] <= n['kara_A']) else 'nie'})
    t_por = pd.DataFrame(por)
    suma = {'Lokalizacja': 'RAZEM'}
    for k in ['Energia norma [kWh]', 'Energia obecny [kWh]', 'Zmiana energii [kWh]', 'Kara A norma', 'Kara A obecny',
              'Kara pełna CRT norma', 'Kara pełna CRT obecny']:
        suma[k] = t_por[k].sum()
    suma['Zmiana energii [%]'] = proc(suma['Energia obecny [kWh]'], suma['Energia norma [kWh]'])
    suma['Zmiana kary A [%]'] = proc(suma['Kara A obecny'], suma['Kara A norma'])
    suma['Zmiana kary pełnej CRT [%]'] = proc(suma['Kara pełna CRT obecny'], suma['Kara pełna CRT norma'])
    suma['Lepszy w obu (energia i kara A)'] = f"{(t_por['Lepszy w obu (energia i kara A)'] == 'TAK').sum()}/{len(lok)}"
    t_por = pd.concat([t_por, pd.DataFrame([suma])], ignore_index=True)

    mies, dob = [], []
    for (a, l), h in hist.items():
        m = h['Energia_kWh'].groupby([h.index.year, h.index.month]).sum()
        for (r, mm), v in m.items():
            mies.append({'Lokalizacja': ladna(l), 'Miesiąc': f'{r}-{mm:02d}', 'Algorytm': ETYKIETA[a], 'kWh': v})
        g = h.resample('D')
        dd = pd.DataFrame({'Energia [kWh]': g['Energia_kWh'].sum(), 'Min CRT [°C]': g['CRT_min'].min(),
                           'Śr. AT [°C]': g['AT'].mean(), 'Śr. moc [%]': g['Moc_procent'].mean()})
        dd.insert(0, 'Algorytm', ETYKIETA[a])
        dd.insert(0, 'Lokalizacja', ladna(l))
        dob.append(dd.reset_index().rename(columns={'Timestamp': 'Dzień'}))
    t_mies = (pd.DataFrame(mies).pivot_table(index=['Lokalizacja', 'Miesiąc'], columns='Algorytm', values='kWh')
              .reset_index() if mies else pd.DataFrame())
    if not t_mies.empty:
        t_mies['Zmiana [%]'] = 100 * (t_mies[ETYKIETA['obecny']] - t_mies[ETYKIETA['norma']]) / t_mies[ETYKIETA['norma']].replace(0, np.nan)
    t_dob = pd.concat(dob, ignore_index=True) if dob else pd.DataFrame()

    pow_w = []
    for l in lok:
        for k, v in wyn[('obecny', l)]['powody'].items():
            pow_w.append({'Lokalizacja': ladna(l), 'Powód grzania': k, 'kWh': v})
    t_pow = (pd.DataFrame(pow_w).pivot_table(index='Powód grzania', columns='Lokalizacja', values='kWh', fill_value=0)
             .reset_index() if pow_w else pd.DataFrame())

    opis = pd.DataFrame({'Opis': [
        'Porównanie: algorytm z normy vs obecny algorytm (kosztcrt, ustawienia domyślne: W_C 90, MROZ_TRYB=plan, '
        'korekta godzinowa AT), pełny sezon zimowy z pliku pogody, krok 10 s.',
        'Warunki jak w wyniki/zjawiska/uruchom_tylko_crt.sh: kara tylko CRT, sprzężenie śniegu, poprawka chmur, '
        'waga śniegu 1,0.',
        'Kara A = marznący deszcz na CRT + CRT poniżej -10 °C + śnieg na HRT > 5 mm (tę część kary grzanie '
        'może zmienić). Kara pełna CRT = z logu, z dodanym śniegiem na CRT > 5 mm (zwykle różnica mała, ale przy CRT ~0 °C w czasie śnieżycy 0,2 °C potrafi ją zmienić o kilkadziesiąt % - Quebec).',
        'Zmiana [%] = (obecny - norma) / norma. Ujemna = obecny lepszy.',
        'Arkusze: Porównanie, Wyniki (wszystkie liczby z logów), Miesięcznie, Dobowo, Energia wg powodu.']})

    xlsx = os.path.join(OUT, 'norma_vs_obecny.xlsx')
    with pd.ExcelWriter(xlsx, engine='openpyxl') as w:
        t_por.to_excel(w, sheet_name='Porównanie', index=False)
        t_wyn.to_excel(w, sheet_name='Wyniki', index=False)
        if not t_mies.empty:
            t_mies.to_excel(w, sheet_name='Miesięcznie', index=False)
        if not t_dob.empty:
            t_dob.to_excel(w, sheet_name='Dobowo', index=False)
        if not t_pow.empty:
            t_pow.to_excel(w, sheet_name='Energia wg powodu', index=False)
        opis.to_excel(w, sheet_name='Opis', index=False)
        formatuj(w.book)
    print('Excel: ' + xlsx)

    # ---------------- wykresy ----------------
    x = np.arange(len(lok))
    nazwy = [ladna(l) for l in lok]
    bw = 0.38

    # 1) energia na sezon
    fig, ax = plt.subplots(figsize=(1.6 * len(lok) + 2.5, 4.2))
    for i, a in enumerate(ALG):
        r = ax.bar(x + (i - 0.5) * bw, [wyn[(a, l)]['energia_kWh'] for l in lok], bw * 0.94,
                   color=KOLOR[a], label=ETYKIETA[a])
        oznacz(ax, r, '{:.0f}')
    ax.set_xticks(x, nazwy)
    ax.set_ylabel('Energy per season [kWh]')
    ax.set_title('Heating energy over the winter season', loc='left', color=TEKST)
    ax.legend(frameon=False, loc='upper left')
    ax.grid(axis='x', visible=False)
    zapisz(fig, 'energy_per_season_EN.png')

    # 2) zmiana względem normy
    fig, ax = plt.subplots(figsize=(1.6 * len(lok) + 2.5, 4.2))
    dE = [proc(wyn[('obecny', l)]['energia_kWh'], wyn[('norma', l)]['energia_kWh']) for l in lok]
    dA = [proc(wyn[('obecny', l)]['kara_A'], wyn[('norma', l)]['kara_A']) for l in lok]
    r1 = ax.bar(x - bw / 2, dE, bw * 0.94, color='#2A6FBB', label='Energy')
    r2 = ax.bar(x + bw / 2, dA, bw * 0.94, color='#7FB3E0', label='Penalty A (risk)')
    oznacz(ax, r1, '{:+.1f}%')
    oznacz(ax, r2, '{:+.1f}%')
    ax.axhline(0, color='#666666', lw=1)
    ax.set_xticks(x, nazwy)
    ax.set_ylabel('Change vs standard algorithm [%]')
    ax.set_title('Proposed vs standard algorithm (negative = better)', loc='left', color=TEKST)
    ax.legend(frameon=False, loc='lower left')
    ax.grid(axis='x', visible=False)
    zapisz(fig, 'change_vs_standard_EN.png')

    # 3) kara A w liczbach bezwzględnych (każda lokalizacja w swojej skali: wartości różnią się o rzędy wielkości)
    fig, axs = plt.subplots(1, len(lok), figsize=(2.1 * len(lok) + 1, 3.6), squeeze=False)
    for ax, l in zip(axs[0], lok):
        v = [wyn[(a, l)]['kara_A'] / 1e3 for a in ALG]
        r = ax.bar([0, 1], v, 0.7, color=[KOLOR[a] for a in ALG])
        oznacz(ax, r, '{:.0f}')
        ax.set_xticks([0, 1], ['Std', 'Prop'])
        ax.set_title(ladna(l), fontsize=10, color=TEKST)
        ax.grid(axis='x', visible=False)
        ax.set_ylim(0, max(v) * 1.18 if max(v) > 0 else 1)
    axs[0][0].set_ylabel('Penalty A [×10³]')
    fig.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=KOLOR[a]) for a in ALG],
               labels=[ETYKIETA[a] for a in ALG], loc='lower center', ncol=2, frameon=False)
    fig.suptitle('Risk penalty A (freezing rain on CRT + CRT below −10 °C + snow on HRT)', x=0.01, ha='left',
                 color=TEKST, fontsize=11)
    fig.tight_layout(rect=(0, 0.07, 1, 0.95))
    zapisz(fig, 'penalty_A_per_location_EN.png', tight=False)

    # 4) energia narastająco w sezonie
    if hist:
        fig, axs = plt.subplots(1, len(lok), figsize=(2.6 * len(lok) + 1, 3.6), squeeze=False, sharey=False)
        for ax, l in zip(axs[0], lok):
            for a in ALG:
                if (a, l) in hist:
                    h = hist[(a, l)]['Energia_kWh'].cumsum()
                    ax.plot(h.index, h.values, color=KOLOR[a], lw=2)
                    ax.annotate(f'{h.values[-1]:.0f}', (h.index[-1], h.values[-1]), xytext=(3, 0),
                                textcoords='offset points', fontsize=8, color=TEKST, va='center')
            ax.set_title(ladna(l), fontsize=10, color=TEKST)
            ax.xaxis.set_major_locator(matplotlib.dates.MonthLocator())
            ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(
                lambda v, _: MIESIACE[matplotlib.dates.num2date(v).month]))
        axs[0][0].set_ylabel('Cumulative energy [kWh]')
        fig.legend(handles=[plt.Line2D([], [], color=KOLOR[a], lw=2) for a in ALG],
                   labels=[ETYKIETA[a] for a in ALG], loc='lower center', ncol=2, frameon=False)
        fig.suptitle('Cumulative heating energy over the season', x=0.01, ha='left', color=TEKST, fontsize=11)
        fig.tight_layout(rect=(0, 0.07, 1, 0.95))
        zapisz(fig, 'cumulative_energy_EN.png', tight=False)

        # 5) energia miesięczna
        fig, axs = plt.subplots(1, len(lok), figsize=(2.6 * len(lok) + 1, 3.6), squeeze=False)
        for ax, l in zip(axs[0], lok):
            mm = {a: hist[(a, l)]['Energia_kWh'].resample('MS').sum() for a in ALG if (a, l) in hist}
            if not mm:
                continue
            idx = mm[ALG[0]].index if ALG[0] in mm else next(iter(mm.values())).index
            xx = np.arange(len(idx))
            for i, a in enumerate(ALG):
                if a in mm:
                    ax.bar(xx + (i - 0.5) * bw, mm[a].reindex(idx).fillna(0).values, bw * 0.94, color=KOLOR[a])
            ax.set_xticks(xx, [MIESIACE[d.month] for d in idx])
            ax.set_title(ladna(l), fontsize=10, color=TEKST)
            ax.grid(axis='x', visible=False)
        axs[0][0].set_ylabel('Energy per month [kWh]')
        fig.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=KOLOR[a]) for a in ALG],
                   labels=[ETYKIETA[a] for a in ALG], loc='lower center', ncol=2, frameon=False)
        fig.suptitle('Monthly heating energy', x=0.01, ha='left', color=TEKST, fontsize=11)
        fig.tight_layout(rect=(0, 0.07, 1, 0.95))
        zapisz(fig, 'monthly_energy_EN.png', tight=False)

        # 6) rozkład CRT (pudełka): cały sezon, tylko chwile z AT < 0 °C - tam grzanie ma znaczenie
        fig, axs = plt.subplots(1, len(lok), figsize=(2.1 * len(lok) + 1, 3.8), squeeze=False)
        for ax, l in zip(axs[0], lok):
            dane = [hist[(a, l)].loc[hist[(a, l)]['AT'] < 0, 'CRT'].dropna().values for a in ALG if (a, l) in hist]
            if len(dane) < 2:
                continue
            b = ax.boxplot(dane, widths=0.6, patch_artist=True, showfliers=False,
                           medianprops={'color': 'white', 'lw': 1.5})
            for p, a in zip(b['boxes'], ALG):
                p.set_facecolor(KOLOR[a]); p.set_edgecolor(KOLOR[a])
            for i, a in enumerate(ALG):
                for el in ('whiskers', 'caps'):
                    for ln in b[el][2 * i:2 * i + 2]:
                        ln.set_color(KOLOR[a])
            ax.set_xticks([1, 2], ['Std', 'Prop'])
            ax.set_title(ladna(l), fontsize=10, color=TEKST)
            ax.grid(axis='x', visible=False)
        axs[0][0].set_ylabel('CRT when air < 0 °C [°C]')
        fig.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=KOLOR[a]) for a in ALG],
                   labels=[ETYKIETA[a] for a in ALG], loc='lower center', ncol=2, frameon=False)
        fig.suptitle('Rail-centre temperature (CRT) while air < 0 °C', x=0.01, ha='left',
                     color=TEKST, fontsize=11)
        fig.tight_layout(rect=(0, 0.07, 1, 0.95))
        zapisz(fig, 'crt_distribution_frost_EN.png', tight=False)

    print('\nPodsumowanie (obecny vs norma):')
    for _, r in t_por.iterrows():
        print(f"  {r['Lokalizacja']:14s} energia {r['Zmiana energii [%]']:+6.1f}%   kara A {r['Zmiana kary A [%]']:+6.1f}%"
              f"   lepszy w obu: {r['Lepszy w obu (energia i kara A)']}")
    print('Wykresy i Excel w: ' + OUT)


def zapisz(fig, nazwa, tight=True):
    if tight:
        fig.tight_layout()
    fig.savefig(os.path.join(OUT, nazwa), dpi=200)
    plt.close(fig)


def formatuj(wb):
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    naglowek = PatternFill('solid', fgColor='DCE6F1')
    zielony, czerwony = PatternFill('solid', fgColor='D8EED8'), PatternFill('solid', fgColor='F6D5D5')
    for ws in wb.worksheets:
        ws.freeze_panes = 'B2' if ws.title != 'Opis' else None
        for c in ws[1]:
            c.font = Font(bold=True)
            c.fill = naglowek
            c.alignment = Alignment(wrap_text=True, vertical='center')
        ws.row_dimensions[1].height = 45
        for j, col in enumerate(ws.iter_cols(min_row=1, max_row=min(ws.max_row, 200)), start=1):
            n = str(col[0].value or '')
            szer = max([len(n) * 0.55 + 2] + [len(f'{c.value:.1f}' if isinstance(c.value, float) else str(c.value or ''))
                                               + 2 for c in col[1:]])
            ws.column_dimensions[get_column_letter(j)].width = min(max(szer, 9), 60 if ws.title == 'Opis' else 40)
            for c in col[1:]:
                if isinstance(c.value, float):
                    c.number_format = '0.0' if ('%' in n or '°C' in n or 'Śr.' in n) else '#,##0'
            if '%' in n and ws.max_row > 1:
                zakres = f'{get_column_letter(j)}2:{get_column_letter(j)}{ws.max_row}'
                ws.conditional_formatting.add(zakres, CellIsRule(operator='lessThan', formula=['0'], fill=zielony))
                ws.conditional_formatting.add(zakres, CellIsRule(operator='greaterThan', formula=['0'], fill=czerwony))
        if ws.title == 'Porównanie':
            for c in ws[ws.max_row]:
                c.font = Font(bold=True)


if __name__ == '__main__':
    main()
