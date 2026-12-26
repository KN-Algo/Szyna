# testy/diagnostyka_sniegu.py
# (2026-12-20) Przebieg krok po kroku (co 1 min) do diagnozy, dlaczego śnieg zalega na szynie: pokrywa z modelu
# fizycznego, HRT/CRT/AT, opad śniegu, moc, decyzje sterownika (reason, need_heat, cel, dozwolone, licznik śniegu).
# Env jak testy/porownanie_z_norma.py; wynik: wyniki/zjawiska/diag/<alg>_<lok>_<okno>.csv
import io
import os
import sys
from contextlib import redirect_stdout

import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, 'Algorytmy'))
sys.path.insert(0, os.path.join(BASE_DIR, 'testy'))

import symulacja_fizyczna as fiz                                    # noqa: E402
from rejestr_algorytmow import stworz_kontroler                     # noqa: E402
from ocena_rls_e_symulacja import wybierz_najsniezniejsze_okno      # noqa: E402

ALG = os.environ.get('SZYNA_ALG', 'algorytm_z_normy')
LOK = os.environ.get('SZYNA_RLS_LOKALIZACJA', 'suwalki_60min_2025')
DNI = int(os.environ.get('SZYNA_RLS_DNI', '30'))
OKNO = os.environ.get('SZYNA_RLS_OKNO', '')
DT = 10.0
OUT = os.path.join(BASE_DIR, 'wyniki', 'zjawiska', 'diag')
os.makedirs(OUT, exist_ok=True)

sciezka = os.path.join(BASE_DIR, 'Pogoda_pomiary_15_minut', f'{LOK}.csv')
with redirect_stdout(io.StringIO()):
    zakres = (None if OKNO == 'calosc' else wybierz_najsniezniejsze_okno(sciezka, DNI) if OKNO == 'snieg'
              else fiz.wybierz_najzimniejsze_okno(sciezka, DNI))
    df = fiz.wczytaj_pogode_1s(sciezka, zakres_dat=zakres, dt=DT)
A_wd, B_wd, C_wd, D_wd, A_hd, B_hd, C_hd, D_hd, opoz = fiz.przygotuj_modele_stanowe(DT)
w = fiz.wylicz_skladowa_pogodowa(df['temperatura_powietrza_C'].to_numpy(), A_wd, B_wd, C_wd, D_wd, DT)
k, metoda = stworz_kontroler(ALG, max_switches_per_day=100)
oryg = getattr(k, metoda)
diag = []


def met(row):
    wyn = oryg(row)
    moc, d = wyn if isinstance(wyn, tuple) else (wyn, {})
    d = d or {}
    diag.append((row['Timestamp'], d.get('reason', ''), d.get('need_heat'), d.get('target_temperature'),
                 d.get('dozwolone_grzanie_w_bloku'), getattr(k, '_snieg_estymowany_mm', float('nan')),
                 float(row.get('SNOW_snieg', 0.0))))
    return wyn


setattr(k, metoda, met)
h, stats, _, _ = fiz.uruchom_kontroler(ALG, k, metoda, df, w, A_hd, B_hd, C_hd, D_hd, opoz, dt=DT, print_progress=False)
dg = pd.DataFrame(diag, columns=['Timestamp', 'reason', 'need_heat', 'cel', 'dozwolone', 'licznik_mm', 'snieg_mm_s'])
h = h.merge(dg, on='Timestamp', how='left')
h.iloc[::6].to_csv(os.path.join(OUT, f'{ALG[:40]}_{LOK}_{OKNO or "zimne"}.csv'), index=False)
print(f"{ALG} {LOK} energia {stats['energia_kwh']:.0f}, kara {stats['kara_bezpieczenstwa']:.0f}, max snieg {h['Snieg_mm'].max():.1f}")
