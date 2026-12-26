# testy/ocena_rls_symulacja.py
#
# Ocena żywego modelu RLS (Algorytmy/model_obiektu_rls.py) W PĘTLI ZAMKNIĘTEJ w symulatorze -
# prawdziwy algorytm fuzzy_ryzyko_najbardziej_agresywny_model_adaptacyjny_przeszukiwanie steruje,
# my tylko podsłuchujemy (a, b, c) w każdym kroku i decyzje przeszukiwania.
# Uzupełnia Identyfikacja/Identyfikacja/ocena_rls_dane_rzeczywiste.py (prawdziwy log ma tylko
# 2 okna grzania - tu zimą grzanie jest częste, a prawdziwy obiekt jest znany).
#
# Te same miary co na danych rzeczywistych: predykcja HRT 15 min / 1 h / 2 h ze startem co
# 15 min, parametry zamrożone w chwili startu, przyszłe AT/CRT/moc znane:
#   A) model RLS sam:            dHRT/dt = a u + b (AT - HRT) + c proxy
#   B) predyktor przeszukiwania: HRT = CRT + y,  y = FOPDT(K=a/b, T=1/b) od y0 = HRT - CRT
#
# Uruchom (z Benchmark_crt/benchmark):  python testy/ocena_rls_symulacja.py
# Env: SZYNA_RLS_LOKALIZACJA (domyślnie wroclaw_15min_2024), SZYNA_RLS_DNI (30).

import io
import os
import sys
from contextlib import redirect_stdout

import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, 'Algorytmy'))

import symulacja_fizyczna as fiz                                     # noqa: E402
from rejestr_algorytmow import stworz_kontroler                      # noqa: E402
from model_obiektu_rls import A0_DOMYSLNE, B0_DOMYSLNE, C0_DOMYSLNE  # noqa: E402

ALG = 'fuzzy_ryzyko_najbardziej_agresywny_model_adaptacyjny_przeszukiwanie'
LOK = os.environ.get('SZYNA_RLS_LOKALIZACJA', 'wroclaw_15min_2024')
DNI = int(os.environ.get('SZYNA_RLS_DNI', '30'))
DT = 10.0
OUT = os.path.join(BASE_DIR, 'wyniki', 'ocena_rls')
os.makedirs(OUT, exist_ok=True)
HORYZONTY = {'15 min': 90, '1 h': 360, '2 h': 720}


def pred_A(th, h0, at, u, px):
    a, b, c = th
    h = np.empty(len(at)); x = h0
    for j in range(len(at)):
        h[j] = x
        x = x + DT * (a * u[j] + b * (at[j] - x) + c * px[j])
    return h


def pred_B(th, y0, crt, u):
    a, b = th[0], max(th[1], 1e-6)
    al = np.exp(-b * DT)
    y = np.empty(len(u)); x = y0
    for j in range(len(u)):
        y[j] = x
        x = al * x + (1 - al) * (a / b) * u[j]
    return crt + y


def main():
    sciezka = os.path.join(BASE_DIR, 'Pogoda_pomiary_15_minut', f'{LOK}.csv')
    with redirect_stdout(io.StringIO()):
        zakres = fiz.wybierz_najzimniejsze_okno(sciezka, DNI)
        df = fiz.wczytaj_pogode_1s(sciezka, zakres_dat=zakres, dt=DT)
    A_wd, B_wd, C_wd, D_wd, A_hd, B_hd, C_hd, D_hd, opoz = fiz.przygotuj_modele_stanowe(DT)
    w = fiz.wylicz_skladowa_pogodowa(df['temperatura_powietrza_C'].to_numpy(), A_wd, B_wd, C_wd, D_wd, DT)

    k, metoda = stworz_kontroler(ALG, max_switches_per_day=100)
    log = []
    model = k._model
    oryg_akt = model.aktualizuj_i_pobierz

    def akt(ts, hrt, at):
        a, b, c, p = oryg_akt(ts, hrt, at)
        log.append((ts, a, b, c, p))
        return a, b, c, p
    model.aktualizuj_i_pobierz = akt

    oryg_met = getattr(k, metoda)
    diag = []

    def met(row):
        moc, d = oryg_met(row)
        diag.append((row['Timestamp'], d.get('faza', 'praca'), d.get('need_heat'), d.get('dozwolone_grzanie_w_bloku'),
                     d.get('korekta_bledu'), d.get('reason')))
        return moc, d
    setattr(k, metoda, met)

    print(f'{ALG} | {LOK} | {zakres} | krok {DT} s')
    df_hist, stats, _, _ = fiz.uruchom_kontroler(ALG, k, metoda, df, w, A_hd, B_hd, C_hd, D_hd, opoz, dt=DT,
                                                 print_progress=False)
    print(f"energia {stats['energia_kwh']:.0f} kWh, min HRT {stats['min_hrt']:.1f}, min CRT {stats['min_crt']:.1f}, "
          f"kara bezp. {stats.get('kara_bezpieczenstwa', float('nan')):.0f}")

    th = pd.DataFrame(log, columns=['Timestamp', 'a', 'b', 'c', 'proxy'])
    dg = pd.DataFrame(diag, columns=['Timestamp', 'faza', 'need_heat', 'dozwolone', 'korekta', 'reason'])
    h = df_hist[['Timestamp', 'AT', 'HRT', 'CRT', 'Moc_procent']].copy()
    h = h.merge(th, on='Timestamp', how='inner').merge(dg, on='Timestamp', how='left')
    h['K'] = h['a'] / h['b'].clip(lower=1e-9)
    h['T_s'] = 1.0 / h['b'].clip(lower=1e-9)
    h.iloc[::90].to_csv(os.path.join(OUT, f'rls_sim_{LOK}_przebieg_15min.csv'), index=False)

    praca = h[h['faza'] != 'autotest']
    print(f"autotest: {(h['faza'] == 'autotest').sum() * DT / 3600:.1f} h; udział kroków z mocą>0: "
          f"{(praca['Moc_procent'] > 0).mean() * 100:.1f}%")
    for kol in ['a', 'b', 'c', 'K', 'T_s', 'korekta']:
        v = praca[kol].astype(float).to_numpy()
        print(f"  {kol:8s} med={np.median(v):.4g}  P5={np.percentile(v, 5):.4g}  P95={np.percentile(v, 95):.4g}")
    print(f"  priory: a0={A0_DOMYSLNE:.4g} K0={A0_DOMYSLNE / B0_DOMYSLNE:.4g} T0={1 / B0_DOMYSLNE:.0f} s; "
          f"prawda (symulator G_H): K={fiz.K_H}, T1={fiz.T1_H} s; pogoda T1_W={fiz.T1_W} s")
    print(f"  korekta = 2.0 (nasycona) w {(praca['korekta'] >= 1.999).mean() * 100:.1f}% kroków; "
          f"= 1.0 w {(praca['korekta'] <= 1.001).mean() * 100:.1f}%")
    nh = praca[praca['need_heat'] == True]  # noqa: E712
    print(f"  need_heat w {len(nh) / len(praca) * 100:.1f}% kroków, z tego blok zablokowany przez przeszukiwanie: "
          f"{(nh['dozwolone'] == False).mean() * 100:.1f}%")  # noqa: E712

    # --- predykcja wielokrokowa ---
    hrt, at, crt = h['HRT'].to_numpy(), h['AT'].to_numpy(), h['CRT'].to_numpy()
    u = h['Moc_procent'].to_numpy() / 100.0
    px = h['proxy'].to_numpy()
    TH = h[['a', 'b', 'c']].to_numpy()
    th0 = np.array([A0_DOMYSLNE, B0_DOMYSLNE, C0_DOMYSLNE])
    i0 = int(np.argmax(h['faza'].to_numpy() != 'autotest')) + int(86400 / DT)
    hmax = 720
    rows = []
    for s in range(i0, len(h) - hmax, 90):
        sl = slice(s, s + hmax + 1)
        grz = bool((u[sl] > 0).any())
        start_grz = bool(u[s] == 0 and (u[s:s + 360] > 0).any())
        pa = pred_A(TH[s], hrt[s], at[sl], u[sl], px[sl])
        pa0 = pred_A(th0, hrt[s], at[sl], u[sl], px[sl])
        pb = pred_B(TH[s], hrt[s] - crt[s], crt[sl], u[sl])
        pb0 = pred_B(th0, hrt[s] - crt[s], crt[sl], u[sl])
        for nz, hk in HORYZONTY.items():
            y = hrt[s + hk]
            rows.append({'start': h['Timestamp'].iloc[s], 'horyzont': nz, 'grzanie': grz, 'start_grzania': start_grz,
                         'A_RLS': pa[hk] - y, 'A_priory': pa0[hk] - y, 'B_RLS': pb[hk] - y, 'B_priory': pb0[hk] - y,
                         'persystencja': hrt[s] - y})
    e = pd.DataFrame(rows)
    e.to_csv(os.path.join(OUT, f'rls_sim_{LOK}_bledy_predykcji.csv'), index=False)
    tab = []
    for (hor, grz), g in e.groupby(['horyzont', 'grzanie']):
        for m in ['A_RLS', 'A_priory', 'B_RLS', 'B_priory', 'persystencja']:
            v = g[m].to_numpy()
            tab.append({'horyzont': hor, 'grzanie_w_horyzoncie': grz, 'metoda': m, 'n': len(v),
                        'RMSE': np.sqrt(np.mean(v ** 2)), 'bias': v.mean(), 'P95_abs': np.percentile(np.abs(v), 95)})
    g = e[e['start_grzania']]
    for hor, gg in g.groupby('horyzont'):
        for m in ['A_RLS', 'A_priory', 'B_RLS', 'B_priory', 'persystencja']:
            v = gg[m].to_numpy()
            tab.append({'horyzont': hor, 'grzanie_w_horyzoncie': 'START grzania (<1 h)', 'metoda': m, 'n': len(v),
                        'RMSE': np.sqrt(np.mean(v ** 2)), 'bias': v.mean(), 'P95_abs': np.percentile(np.abs(v), 95)})
    tab = pd.DataFrame(tab)
    tab.to_csv(os.path.join(OUT, f'rls_sim_{LOK}_metryki.csv'), index=False)
    pd.set_option('display.width', 200)
    print(tab.round(3).to_string(index=False))


if __name__ == '__main__':
    main()
