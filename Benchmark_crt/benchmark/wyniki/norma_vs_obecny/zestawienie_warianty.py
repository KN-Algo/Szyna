# wyniki/norma_vs_obecny/zestawienie_warianty.py
# (2026-12-24) Tabela z uruchom_warianty.py: energia, kara A, śnieg; różnice względem wskazanego wariantu.
# Użycie: python zestawienie_warianty.py norma_ch obecny_ch rosa_ch ...   (pierwszy = odniesienie)
import os
import re
import sys

WAR, sys.argv = sys.argv[1:], sys.argv[:1]
import raport                                       # noqa: E402
import uruchom as u                                 # noqa: E402

raport.LOGI = os.path.join(raport.TU, 'warianty')
suma = {w: [0.0, 0.0, 0.0] for w in WAR}
print(f"{'lokalizacja':14s} {'wariant':10s} {'E kWh':>7s} {'dE %':>7s} {'kara A':>9s} {'dA %':>7s} {'kara CRT k':>10s} "
      f"{'dCRT %':>7s} {'snieg_HRT':>9s} {'max snieg':>9s} {'min HRT':>7s}")
for l in map(u.pelna_nazwa, u.DOMYSLNE_LOK):
    odn = None
    wiersze = [(w, raport.wczytaj_log(w, l)) for w in WAR]
    kompletna = all(d for _, d in wiersze)
    for w, d in wiersze:
        if d is None:
            print(f'{raport.ladna(l):14s} {w:10s} (brak)')
            continue
        odn = odn or d
        t = open(os.path.join(raport.LOGI, f'log_{w}_{l}.txt'), encoding='utf-8', errors='replace').read()
        ms = re.search(r'max snieg ([\d.]+) mm', t)
        P = lambda k: raport.proc(d[k], odn[k])     # noqa: E731
        print(f"{raport.ladna(l):14s} {w:10s} {d['energia_kWh']:7.0f} {P('energia_kWh'):+7.2f} {d['kara_A'] / 1e3:8.1f}k "
              f"{P('kara_A'):+7.2f} {d['kara_pelna_CRT'] / 1e3:9.0f}k {P('kara_pelna_CRT'):+7.2f} "
              f"{d['kara_snieg_HRT'] / 1e3:8.1f}k {ms.group(1) if ms else '':>9s} {d['min_HRT_C']:7.1f}")
        if d['powody']:
            print(' ' * 26 + ', '.join(f'{k.split(" (")[0]} {v:.0f}' for k, v in d['powody'].items() if v >= 5))
        if kompletna:
            for i, k in enumerate(('energia_kWh', 'kara_A', 'kara_pelna_CRT')):
                suma[w][i] += d[k]
o = suma[WAR[0]]
for w in WAR:
    if o[0]:
        print(f"{'RAZEM':14s} {w:10s} {suma[w][0]:7.0f} {raport.proc(suma[w][0], o[0]):+7.2f} {suma[w][1] / 1e3:8.0f}k "
              f"{raport.proc(suma[w][1], o[1]):+7.2f} {suma[w][2] / 1e3:9.0f}k {raport.proc(suma[w][2], o[2]):+7.2f}")
