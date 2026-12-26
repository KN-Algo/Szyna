# testy/test_zjawiska_ciezkie.py
#
# (2026-12-20) Człony zjawisk w CIĘŻKICH warunkach + NASTAWY uczenia (wolne / domyślne / szybkie / bardzo szybkie /
# pesymistyczny start) - dane syntetyczne ze znaną prawdą (generator z testy/test_zjawiska_synteza.py).
# Scenariusze: typowy, silny (odniesienie) + ekstremalny, zmienny, czeste, poza_bankiem (opis w test_zjawiska_synteza.py).
# Miary (predykcja HRT 2 h w oknach ze zjawiskiem, plan zjawiska = prawdziwe flagi):
#   RMSE_2h        - cały przebieg (od 3. doby),
#   RMSE_poczatek  - doby 3-6 (pierwsze zdarzenia: tu liczy się szybkość uczenia i start),
#   RMSE_koniec    - doby 14-20 (po nauczeniu: tu liczy się dokładność / szum parametrów),
#   RMSE_po_zmianie- doby 10-13 w scenariuszu 'zmienny' (jak szybko przestawia się po zmianie prawdy),
#   śnieg: odzyskane d, dK/K, o vs prawda (na końcu).
# Uruchom (z Benchmark_crt/benchmark): python testy/test_zjawiska_ciezkie.py

import os
import sys

import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE_DIR, 'testy'))
sys.path.insert(0, os.path.join(BASE_DIR, 'Algorytmy'))

import model_obiektu_rls_e_zjawiska as mz              # noqa: E402
import test_zjawiska_synteza as ts                     # noqa: E402

SCEN = ('typowy', 'silny', 'ekstremalny', 'zmienny', 'czeste', 'poza_bankiem')
NASTAWY = ('wolne', 'domyslne', 'szybkie', 'bardzo_szybkie', 'pesymistyczny_start')
ZIARNA = (1, 2, 3)


def rmse(b, od, do):
    v = b[(b['blok'] == 8) & (b['doba'] >= od) & (b['doba'] < do)]['e']
    return float(np.sqrt(np.mean(v ** 2))) if len(v) else np.nan


def main():
    wiersze = []
    for scen in SCEN:
        prawda_konc = ts.PRAWDA_PO_ZMIANIE.get(scen, (None, ts.PRAWDA_WSZYSTKIE[scen]))[1]
        for ziarno in ZIARNA:
            dane = ts.generuj(scen, ziarno)
            warianty = [('model E (bez członów)', None)] + [(n, n) for n in NASTAWY]
            for nazwa, nast in warianty:
                if nast is None:
                    m, _, b2 = ts.uruchom(dane, None, z_czlonami=False)
                else:
                    mz.ustaw_nastawy(nast)
                    m, _, b2 = ts.uruchom(dane, None, p0=mz.P0_ZJAWISKA)
                b = ts.uruchom.ostatnie_bledy
                w = {'scenariusz': scen, 'ziarno': ziarno, 'wariant': nazwa, 'RMSE_2h': b2,
                     'RMSE_poczatek': rmse(b, 3, 7), 'RMSE_koniec': rmse(b, 14, 21),
                     'RMSE_po_zmianie': rmse(b, 10, 14) if scen == 'zmienny' else np.nan}
                if nast is not None:
                    c = m.zjawiska['snieg']
                    d, dkf, o = prawda_konc['snieg']
                    w.update(snieg_d=c.opoznienie_min(), snieg_d_prawda=d,
                             snieg_dK_frac=c.dK() / ts.K_PRAWDA, snieg_dK_prawda=dkf, snieg_o=c.o(), snieg_o_prawda=o)
                wiersze.append(w)
                print(f"{scen:12s} z{ziarno} {nazwa:22s} 2h {b2:.2f} | pocz {w['RMSE_poczatek']:.2f} "
                      f"kon {w['RMSE_koniec']:.2f} po_zm {w['RMSE_po_zmianie']:.2f}"
                      + (f" | snieg d {w['snieg_d']}/{d} dK {w['snieg_dK_frac']:+.2f}/{dkf:+.2f} "
                         f"o {w['snieg_o']:+.2f}/{o:+.2f}" if nast else ''), flush=True)
    mz.ustaw_nastawy('domyslne')
    df = pd.DataFrame(wiersze)
    df.to_csv(os.path.join(ts.OUT, 'ciezkie_przebiegi.csv'), index=False)
    zb = df.groupby(['scenariusz', 'wariant'], sort=False)[
        ['RMSE_2h', 'RMSE_poczatek', 'RMSE_koniec', 'RMSE_po_zmianie', 'snieg_d', 'snieg_dK_frac', 'snieg_o']].mean()
    zb.to_csv(os.path.join(ts.OUT, 'ciezkie_zbiorczo.csv'))
    pd.set_option('display.width', 250)
    print(zb.round(2).to_string())


if __name__ == '__main__':
    main()
