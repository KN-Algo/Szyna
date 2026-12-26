# testy/podsumowanie_ocena_rls.py
#
# Zbiera wyniki ocen modelu obiektu (stary RLS / model E / model C, przeszukiwanie FOPDT albo z predykcją modelu)
# z logów wyniki/ocena_rls/log_*.txt w jedną tabelę: energia, kara bezpieczeństwa, min HRT, % blokad przeszukiwania,
# K nauczone. Zapis: wyniki/ocena_rls/podsumowanie_sterowanie.csv.
# Uruchom (z Benchmark_crt/benchmark): python testy/podsumowanie_ocena_rls.py

import glob
import os
import re

import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE_DIR, 'wyniki', 'ocena_rls')
LOKALIZACJE = ['wroclaw_15min_2024', 'suwalki_60min_2025', 'abisko_60min_2025']
WARIANTY = {'stary': 'stary RLS (FOPDT a/b)', 'rls_e_przeszukiwanie': 'E, przeszukiwanie FOPDT',
            'rls_c_przeszukiwanie': 'C, przeszukiwanie FOPDT', 'rls_e_przeszukiwanie_model': 'E, przeszukiwanie z modelu',
            'rls_c_przeszukiwanie_model': 'C, przeszukiwanie z modelu'}


def czytaj(sciezka):
    t = open(sciezka, encoding='utf-8', errors='replace').read()
    w = {}
    m = re.search(r'energia (\S+) kWh, min HRT (\S+?), min CRT (\S+?), kara bezp\. (\S+)', t)
    if m:
        w.update(energia_kWh=float(m[1]), min_HRT=float(m[2]), min_CRT=float(m[3]), kara=float(m[4]))
    m = re.search(r'zablokowane przez przeszukiwanie:? (\S+)%', t) or re.search(r'blok zablokowany przez przeszukiwanie: (\S+)%', t)
    if m:
        w['blokady_pct'] = float(m[1])
    m = re.search(r'na końcu (\S+), mediana', t)
    if m:
        w['K_koniec_C_na_kW'] = float(m[1])
    m = re.search(r'^  K +med=(\S+)', t, re.M)          # stary RLS: K = a/b w °C przy pełnej mocy
    if m:
        w['K_koniec_C_na_kW'] = float(m[1]) / 7.712
    m = re.search(r'przeszukiwania: z modelu (\d+), FOPDT (\d+)', t)
    if m:
        w['przeszukan_z_modelu'] = int(m[1]); w['przeszukan_FOPDT'] = int(m[2])
    return w


def main():
    rows = []
    for lok in LOKALIZACJE:
        for klucz, opis in WARIANTY.items():
            p = os.path.join(OUT, f'log_{klucz}_{lok}.txt')
            if not os.path.exists(p):
                p = os.path.join(OUT, f'log_{klucz}_{lok.split("_")[0]}.txt')
            if not os.path.exists(p):
                continue
            rows.append({'lokalizacja': lok.split('_')[0], 'wariant': opis, **czytaj(p)})
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, 'podsumowanie_sterowanie.csv'), index=False)
    pd.set_option('display.width', 250)
    print(df.to_string(index=False))


if __name__ == '__main__':
    main()
