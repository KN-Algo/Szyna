# Zestawienie testu nocnego 2026-12-23 (pomysły 1/2a/2b/3): kara A (= marzn_deszcz_CRT + floor_CRT + snieg_HRT) i
# energia z logów tylko_crt/log_<wariant>_<lok>.txt, względem wariantu bazowego 'godz' i normy.
# Kryterium użytkownika: energia w dół ORAZ kara A <= +1 % w KAŻDEJ lokalizacji.
import os
import re
import sys

KAT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tylko_crt')
LOK = ['wroclaw_15min_2024', 'krakow_60min_2025', 'suwalki_60min_2025', 'abisko_60min_2025', 'oslo_60min_2025',
       'puszcza_bialowieska_60min_2025', 'sapporo_60min_2025']
WARIANTY = sys.argv[1:] or ['m1plan', 'adapt', 'stygfix', 'styg', 'wc90', 'wc60']


def wczytaj(wariant, lok):
    p = os.path.join(KAT, f'log_{wariant}_{lok}.txt')
    if not os.path.exists(p):
        return None
    t = open(p, encoding='utf-8', errors='replace').read()
    m = re.search(r'energia (\d+) kWh, min HRT (-?[\d.]+), min CRT (-?[\d.]+)', t)
    r = re.search(r'rozklad kary: (.*?) \|', t)
    if not m or not r:
        return None
    skl = {k: float(v) for k, v in re.findall(r'(\w+)=(-?[\d.]+)', r.group(1))}
    d = {'E': float(m.group(1)), 'minHRT': float(m.group(2)),
         'A': skl['marzn_deszcz_CRT'] + skl['floor_CRT'] + skl['snieg_HRT']}
    e = re.search(r'energia wg powodu \[kWh\]: (.*?) \|', t)
    d['powody'] = e.group(1) if e else ''
    a = re.search(r'adaptacja w_C: mnoznik srednio ([\d.]+), min ([\d.]+), max ([\d.]+)', t)
    d['adapt'] = f'{a.group(1)} ({a.group(2)}-{a.group(3)})' if a else ''
    return d


def proc(a, b):
    return 100.0 * (a - b) / b if b else float('nan')


baza = {l: wczytaj('godz', l) for l in LOK}
norma = {l: wczytaj('norma', l) for l in LOK}
print('BAZA godz vs norma: lok | kara A godz | dA vs norma | E godz | dE vs norma | min HRT')
for l in LOK:
    b, n = baza[l], norma[l]
    if b and n:
        print(f'  {l:32s} {b["A"]:>12.0f} {proc(b["A"], n["A"]):+6.1f}% {b["E"]:>6.0f} {proc(b["E"], n["E"]):+6.1f}% {b["minHRT"]:5.1f}')
    else:
        print(f'  {l:32s} brak logu')
for w in WARIANTY:
    print(f'\n=== {w} vs godz: lok | dA % | dE % | min HRT | spełnia (E<0, A<=+1%) | energia wg powodu | adaptacja')
    ok_all, n_ok = True, 0
    for l in LOK:
        d, b = wczytaj(w, l), baza[l]
        if not d or not b:
            print(f'  {l:32s} brak logu'); ok_all = False
            continue
        dA, dE = proc(d['A'], b['A']), proc(d['E'], b['E'])
        ok = dE < 0 and dA <= 1.0
        ok_all &= ok; n_ok += ok
        print(f'  {l:32s} {dA:+6.2f} {dE:+6.2f} {d["minHRT"]:5.1f}  {"TAK" if ok else "nie"} | {d["powody"]} | {d["adapt"]}')
    print(f'  -> spełnia w {n_ok}/7; kryterium w każdej lokalizacji: {"TAK" if ok_all else "NIE"}')
