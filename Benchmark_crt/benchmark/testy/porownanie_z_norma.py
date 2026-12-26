# testy/porownanie_z_norma.py
# (2026-12-20) Jeden przebieg dowolnego algorytmu w TYCH SAMYCH warunkach co testy/ocena_rls_e_symulacja.py
# (to samo okno: najzimniejsze albo najbardziej śnieżne, ten sam krok 10 s, ta sama fizyka śniegu z env) - do
# porównania z algorytmem z normy. Env: SZYNA_ALG, SZYNA_RLS_LOKALIZACJA, SZYNA_RLS_DNI, SZYNA_RLS_OKNO,
# SZYNA_SPRZEZENIE_SNIEGU. Wypisuje tę samą linię "energia ..., kara bezp. ..." co ocena_rls_e_symulacja.py.
import io
import os
import sys
from contextlib import redirect_stdout

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, 'Algorytmy'))
sys.path.insert(0, os.path.join(BASE_DIR, 'testy'))

import symulacja_fizyczna as fiz                                    # noqa: E402
from rejestr_algorytmow import stworz_kontroler                     # noqa: E402
from ocena_rls_e_symulacja import wybierz_najsniezniejsze_okno      # noqa: E402

ALG = os.environ.get('SZYNA_ALG', 'algorytm_z_normy')
LOK = os.environ.get('SZYNA_RLS_LOKALIZACJA', 'wroclaw_15min_2024')
DNI = int(os.environ.get('SZYNA_RLS_DNI', '30'))
DT = 10.0

sciezka = os.path.join(BASE_DIR, 'Pogoda_pomiary_15_minut', f'{LOK}.csv')
with redirect_stdout(io.StringIO()):
    if os.environ.get('SZYNA_RLS_OKNO') == 'calosc':      # cały sezon z pliku (XI-III)
        zakres = None
    elif os.environ.get('SZYNA_RLS_OKNO') == 'snieg':
        zakres = wybierz_najsniezniejsze_okno(sciezka, DNI)
    else:
        zakres = fiz.wybierz_najzimniejsze_okno(sciezka, DNI)
    df = fiz.wczytaj_pogode_1s(sciezka, zakres_dat=zakres, dt=DT)
A_wd, B_wd, C_wd, D_wd, A_hd, B_hd, C_hd, D_hd, opoz = fiz.przygotuj_modele_stanowe(DT)
w = fiz.wylicz_skladowa_pogodowa(df['temperatura_powietrza_C'].to_numpy(), A_wd, B_wd, C_wd, D_wd, DT)
k, metoda = stworz_kontroler(ALG, max_switches_per_day=100)
print(f'{ALG} | {LOK} | {zakres} | krok {DT} s')
# 2026-12-23: SZYNA_POSTEP=1 -> pasek postępu w logu (czyta go launcher norma_vs_obecny); domyślnie wyłączony
h, stats, _, _ = fiz.uruchom_kontroler(ALG, k, metoda, df, w, A_hd, B_hd, C_hd, D_hd, opoz, dt=DT,
                                       print_progress=os.environ.get('SZYNA_POSTEP') == '1')
if os.environ.get('SZYNA_ZAPIS_HIST'):     # 2026-12-23: przebieg uśredniony do 15 min (do wykresów/Excela)
    _h = h[['Timestamp', 'AT', 'HRT', 'CRT', 'Moc_procent', 'Snieg_CRT_mm', 'PRECIP_opad_1s', 'Energia_kWh_1s']].copy()
    _h['Timestamp'] = __import__('pandas').to_datetime(_h['Timestamp'])
    _g = _h.set_index('Timestamp').resample('15min')
    _o = _g[['AT', 'HRT', 'CRT', 'Moc_procent', 'Snieg_CRT_mm']].mean()
    _o['CRT_min'] = _g['CRT'].min()
    _o['Opad'] = _g['PRECIP_opad_1s'].mean()        # surowa wartość z symulacji (do zaznaczania opadu)
    _o['Energia_kWh'] = _g['Energia_kWh_1s'].sum()
    _o.round(4).to_csv(os.environ['SZYNA_ZAPIS_HIST'])
print(f"energia {stats['energia_kwh']:.0f} kWh, min HRT {stats['min_hrt']:.1f}, min CRT {stats['min_crt']:.1f}, "
      f"kara bezp. {stats.get('kara_bezpieczenstwa', float('nan')):.0f}")

# --- rozkład kary bezpieczeństwa na składniki (te same wzory co symulacja_fizyczna.uruchom_kontroler) ---
import numpy as np                                                   # noqa: E402
from funkcja_ryzyka_wspolne import KARA_WAGA_SNIEG_C_PER_MM as WS, KARA_WAGA_MROZ_DESZCZ as WM, KARA_WAGA_FLOOR as WF  # noqa: E402
hrt, crt, at = h['HRT'].to_numpy(), h['CRT'].to_numpy(), h['AT'].to_numpy()
mr = (h['PRECIP_opad_1s'].to_numpy() > 0.0001) & (at > 0.0) & ((crt <= 1.0) | (at <= 1.0))   # deszcz = opad przy AT > 0
skl = {
    'snieg_HRT': DT * WS * np.maximum(0.0, h['Snieg_mm'].to_numpy() - 5.0).sum(),
    'marzn_deszcz_HRT': DT * WM * np.where(mr, np.maximum(0.0, 2.0 - hrt), 0.0).sum(),
    'floor_HRT': DT * WF * np.maximum(0.0, -10.0 - hrt).sum(),
    'marzn_deszcz_CRT': DT * WM * np.where(mr, np.maximum(0.0, 2.0 - crt), 0.0).sum(),
    'floor_CRT': DT * WF * np.maximum(0.0, -10.0 - crt).sum(),
    'snieg_CRT': DT * WS * np.maximum(0.0, h['Snieg_CRT_mm'].to_numpy() - 5.0).sum(),
}
# fiz.KARA_TYLKO_CRT: kara = tylko składniki *_CRT (patrz symulacja_fizyczna.py); pozostałe wypisane informacyjnie
if fiz.KARA_TYLKO_CRT:
    suma = sum(v for k_, v in skl.items() if k_.endswith('_CRT'))
elif fiz.KARA_CRT_SNIEG_HRT:
    suma = skl['marzn_deszcz_CRT'] + skl['floor_CRT'] + skl['snieg_HRT']
else:
    suma = sum(v for k_, v in skl.items() if k_ != 'snieg_CRT')
print('rozklad kary: ' + ', '.join(f'{k}={v:.0f}' for k, v in skl.items()) + f' | suma {suma:.0f}'
      + (' (tylko CRT)' if fiz.KARA_TYLKO_CRT else ' (kara A: CRT + snieg HRT)' if fiz.KARA_CRT_SNIEG_HRT else ''))
print(f"snieg CRT: >5mm {(h['Snieg_CRT_mm'] > 5).sum() * DT / 3600:.1f} h, max {h['Snieg_CRT_mm'].max():.1f} mm")
print(f"godziny: snieg>5mm {(h['Snieg_mm'] > 5).sum() * DT / 3600:.1f}, marzn.deszcz {mr.sum() * DT / 3600:.1f}, "
      f"marzn.deszcz i HRT<2 {(mr & (hrt < 2)).sum() * DT / 3600:.1f}, max snieg {h['Snieg_mm'].max():.1f} mm")
if hasattr(k, '_snieg_spadlo_mm'):
    print(f"licznik sniegu sterownika: spadlo {k._snieg_spadlo_mm:.1f} mm, stopilo sie {k._snieg_stopilo_mm:.1f} mm, "
          f"na koncu {k._snieg_estymowany_mm:.1f} mm; krokow bramki sniegu {k._krokow_bramki_sniegu} "
          f"({k._krokow_bramki_sniegu * DT / 3600:.1f} h)")
if hasattr(k, '_energia_wg_powodu'):        # diagnostyka 2026-12-23: energia wg powodu grzania
    _kwh = {kl: v / 100.0 * fiz.MOC_ZAMIANOWA_GRZALKI_KW * k._dt_sterowania / 3600.0
            for kl, v in sorted(k._energia_wg_powodu.items(), key=lambda x: -x[1])}
    print('energia wg powodu [kWh]: ' + ', '.join(f'{kl}={v:.0f}' for kl, v in _kwh.items())
          + f' | suma {sum(_kwh.values()):.0f}')
if hasattr(k, '_korekta_suma_przy_grzaniu') and k._energia_wg_powodu:
    print(f"korekta srednia (wazona moca): {k._korekta_suma_przy_grzaniu / sum(k._energia_wg_powodu.values()):.3f}; "
          f"model na koncu: " + ', '.join(f'{a}={float(b):.3g}' for a, b in k._model.parametry().items()
                                         if not isinstance(b, (list, dict))))
if getattr(k, '_wc_mnoznik_hist', None):
    _m = np.array(k._wc_mnoznik_hist)
    print(f"adaptacja w_C: mnoznik srednio {_m.mean():.2f}, min {_m.min():.2f}, max {_m.max():.2f}, na koncu {k._wc_mnoznik():.2f}; "
          f"akum {['%.3g' % v for v in k._wc_akum]}")
