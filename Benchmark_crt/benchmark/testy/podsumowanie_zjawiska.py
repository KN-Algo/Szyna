# testy/podsumowanie_zjawiska.py - zbiera logi wyniki/zjawiska/log_*.txt (ocena_rls_e_symulacja.py) do jednej tabeli.
import glob
import os
import re

import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
KAT = os.path.join(BASE_DIR, 'wyniki', 'zjawiska', *sys.argv[1:2])   # argument: podfolder, np. 'ciezkie'
LOKS = ('wroclaw_15min_2024', 'suwalki_60min_2025', 'abisko_60min_2025')

wiersze = []
for f in sorted(glob.glob(os.path.join(KAT, 'log_*.txt'))):
    nazwa = os.path.basename(f)[4:-4]
    lok = next((l for l in LOKS if nazwa.endswith(l)), None)
    if lok is None:
        continue
    wariant = nazwa[:-len(lok) - 1].replace('rls_e_przeszukiwanie_model_crt', 'model_crt').replace('_n-', '')
    t = open(f, encoding='utf-8', errors='replace').read()
    w = {'lokalizacja': lok.split('_')[0], 'wariant': wariant}
    m = re.search(r'energia (\d+) kWh, min HRT (-?[\d.]+), min CRT (-?[\d.]+), kara bezp\. (\d+)', t)
    if not m:
        continue
    w.update(energia_kWh=int(m[1]), min_HRT=float(m[2]), kara=int(m[4]))
    m = re.search(r'zablokowane przez przeszukiwanie ([\d.]+)%', t)
    w['zablokowane_%'] = float(m[1]) if m else None
    m = re.search(r'bloków zjawisk (\d+) z (\d+); przeszukań okna (\d+), wyłączeń przed końcem zjawiska (\d+)', t)
    if m:
        w['zjawisko_%'] = round(100 * int(m[1]) / int(m[2]), 1)
        w['wylaczen_wczesniej'] = int(m[4])
    for z in ('snieg', 'deszcz', 'lod'):
        m = re.search(rf'  {z}\s*: n\s+(\d+), opóźnienie\s+(\d+) min, dK ([+-][\d.]+) °C/kW \(([+-]\d+)% K\), o ([+-][\d.]+)', t)
        if m and int(m[1]) > 0:
            w[z] = f'n{m[1]} d{m[2]} dK{m[4]}% o{m[5]}'
    wiersze.append(w)

df = pd.DataFrame(wiersze).sort_values(['lokalizacja', 'wariant'])
df.to_csv(os.path.join(KAT, 'podsumowanie_petla.csv'), index=False)
pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 30)
print(df.to_string(index=False))
