# testy/ocena_rls_e_symulacja.py
#
# Ocena modelu E uczonego RLS-em (Algorytmy/model_obiektu_rls_e.py) W PĘTLI ZAMKNIĘTEJ: steruje algorytm
# fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie, my podsłuchujemy parametry modelu co krok.
# Miary jak w testy/ocena_rls_symulacja.py (stary RLS) - wyniki są wprost porównywalne:
#   predykcja HRT 15 min / 1 h / 2 h, start co 15 min, parametry zamrożone w chwili startu, przyszłe
#   AT / GHI / moc znane (ocena samego modelu, nie prognozy pogody):
#     E) model E:                  HRT = AT_f + a + b GHI_f/100 [+ c0 + K P_f w oknie grzania]
#     B) predyktor przeszukiwania: HRT = CRT + y, y = FOPDT(K*P_nom, T = 40 min) od y0 = HRT - CRT
#   + K modelu vs prawda symulatora (K_H / P_nom).
# Filtry AT_f/GHI_f/P_f do oceny liczone na siatce 10 s (model w sterowniku: średnie 5-min) - różnica pomijalna.
#
# Uruchom (z Benchmark_crt/benchmark): python testy/ocena_rls_e_symulacja.py
# Env: SZYNA_RLS_LOKALIZACJA (wroclaw_15min_2024), SZYNA_RLS_DNI (30), SZYNA_RLS_ALG (algorytm E; dla modelu C:
#      fuzzy_ryzyko_najbardziej_agresywny_rls_c_przeszukiwanie).

import io
import os
import sys
from contextlib import redirect_stdout

import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, 'Algorytmy'))

import symulacja_fizyczna as fiz                                    # noqa: E402
from rejestr_algorytmow import stworz_kontroler                     # noqa: E402
import model_obiektu_rls_e as me                                    # noqa: E402

ALG = os.environ.get('SZYNA_RLS_ALG', 'fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie')
LOK = os.environ.get('SZYNA_RLS_LOKALIZACJA', 'wroclaw_15min_2024')
DNI = int(os.environ.get('SZYNA_RLS_DNI', '30'))
DT = 10.0
OUT = os.path.join(BASE_DIR, 'wyniki', 'ocena_rls')
os.makedirs(OUT, exist_ok=True)
HORYZONTY = {'15 min': 90, '1 h': 360, '2 h': 720}
TAG = (('rls_c' if '_rls_c_' in ALG else 'rls_e') + ('_pm' if '_przeszukiwanie_model' in ALG else '')
       + ('_crt' if ('_model_crt' in ALG) else '') + ('_zj' if ALG.endswith('_zjawiska') else '')
       + ('_snieg' if fiz.SPRZEZENIE_SNIEGU_WLACZONE else '')
       + (('_abl_' + os.environ['SZYNA_ZJ_ABLACJA']) if os.environ.get('SZYNA_ZJ_ABLACJA') else '')
       + (('_n_' + os.environ['SZYNA_ZJ_NASTAWY']) if os.environ.get('SZYNA_ZJ_NASTAWY') else '')
       + (('_okno_' + os.environ['SZYNA_RLS_OKNO']) if os.environ.get('SZYNA_RLS_OKNO') else ''))   # prefiks plików wyników
# (2026-12-20) SZYNA_RLS_OKNO=snieg: zamiast najzimniejszego okna - okno DNI dni z NAJWIĘKSZĄ sumą opadu śniegu
# (opad przy AT <= 0,5 °C) - "cięższe warunki" dla członów zjawisk. W najzimniejszym oknie Suwałk/Abiska grzałka jest
# w nasyceniu (moc 100% przez pół czasu), więc tam żaden model nie zmienia decyzji.


def wybierz_najsniezniejsze_okno(sciezka, dni):
    d = pd.read_csv(sciezka, usecols=['data_czas', 'temperatura_powietrza_C', 'opad_mm'])
    d['data_czas'] = pd.to_datetime(d['data_czas'])
    d = d.sort_values('data_czas').drop_duplicates('data_czas').set_index('data_czas')
    sn = d['opad_mm'].where(d['temperatura_powietrza_C'] <= 0.5, 0.0).fillna(0.0)
    suma = sn.rolling(f'{dni}D').sum()
    suma = suma[suma.index >= suma.index[0] + pd.Timedelta(days=dni)]
    koniec = suma.idxmax()
    return koniec - pd.Timedelta(days=dni), koniec


def filtr(x, tau, dt=DT):
    al = 1.0 - np.exp(-dt / tau)
    y = np.empty(len(x)); acc = x[0]
    for i, v in enumerate(x):
        acc += al * (v - acc)
        y[i] = acc
    return y


def pred_B(K, T, y0, crt, u):
    al = np.exp(-DT / T)
    y = np.empty(len(u)); x = y0
    for j in range(len(u)):
        y[j] = x
        x = al * x + (1 - al) * K * u[j]
    return crt + y


def main():
    sciezka = os.path.join(BASE_DIR, 'Pogoda_pomiary_15_minut', f'{LOK}.csv')
    with redirect_stdout(io.StringIO()):
        zakres = wybierz_najsniezniejsze_okno(sciezka, DNI) if os.environ.get('SZYNA_RLS_OKNO') == 'snieg' \
            else fiz.wybierz_najzimniejsze_okno(sciezka, DNI)
        df = fiz.wczytaj_pogode_1s(sciezka, zakres_dat=zakres, dt=DT)
    A_wd, B_wd, C_wd, D_wd, A_hd, B_hd, C_hd, D_hd, opoz = fiz.przygotuj_modele_stanowe(DT)
    w = fiz.wylicz_skladowa_pogodowa(df['temperatura_powietrza_C'].to_numpy(), A_wd, B_wd, C_wd, D_wd, DT)

    k, metoda = stworz_kontroler(ALG, max_switches_per_day=100)
    model = k._model
    log = []
    oryg_krok = model.krok

    thw_log = []

    predyktory = []

    def krok(ts, hrt, at, ghi, u_prev):
        oryg_krok(ts, hrt, at, ghi, u_prev)
        if len(thw_log) % 90 == 0:
            pr = model.predyktor(ts, hrt)
            if pr is not None:
                predyktory.append((len(thw_log), pr, ghi))
        p = model.parametry()
        tw, _ = model.theta()
        thw_log.append(tw)
        log.append((ts, ghi, p['a'], p['b_slonce'], p['c0'], p['K_C_na_kW'], model.korekta(),
                    model.n_uczen_pogody, model.n_uczen_grzania))
    model.krok = krok

    oryg_met = getattr(k, metoda)
    diag = []

    prognozy_crt = []   # (indeks kroku, 8 wartości prognozy CRT dla funkcji ryzyka) co 15 min

    def met(row):
        moc, d = oryg_met(row)
        if len(diag) % 90 == 0 and d.get('faza', 'praca') != 'autotest':
            prognozy_crt.append((len(diag), list(k._prognoza_crt_pelna(row['Timestamp']))))
        diag.append((row['Timestamp'], d.get('faza', 'praca'), d.get('need_heat'), d.get('dozwolone_grzanie_w_bloku')))
        return moc, d
    setattr(k, metoda, met)

    print(f'{ALG} | {LOK} | {zakres} | krok {DT} s')
    df_hist, stats, _, _ = fiz.uruchom_kontroler(ALG, k, metoda, df, w, A_hd, B_hd, C_hd, D_hd, opoz, dt=DT,
                                                 print_progress=False)
    print(f"energia {stats['energia_kwh']:.0f} kWh, min HRT {stats['min_hrt']:.1f}, min CRT {stats['min_crt']:.1f}, "
          f"kara bezp. {stats.get('kara_bezpieczenstwa', float('nan')):.0f}")

    th = pd.DataFrame(log, columns=['Timestamp', 'GHI', 'a', 'b', 'c0', 'K', 'korekta', 'n_pog', 'n_grz'])
    th['i_log'] = np.arange(len(th))
    dg = pd.DataFrame(diag, columns=['Timestamp', 'faza', 'need_heat', 'dozwolone'])
    h = df_hist[['Timestamp', 'AT', 'HRT', 'CRT', 'Moc_procent']].merge(th, on='Timestamp', how='inner') \
        .merge(dg, on='Timestamp', how='left')
    h.iloc[::90].to_csv(os.path.join(OUT, f'{TAG}_sim_{LOK}_przebieg_15min.csv'), index=False)

    K_prawda = fiz.K_H / me.P_NOM_KW
    u = h['Moc_procent'].to_numpy() / 100.0
    # okno grzania: moc > 0 teraz albo w ostatnich 4 h
    ost = pd.Series(np.where(u > 0, np.arange(len(u)), np.nan)).ffill().to_numpy()
    okno = ~np.isnan(ost) & ((np.arange(len(u)) - np.nan_to_num(ost, nan=-1e12)) * DT <= me.OKNO_PO_GRZANIU_S)

    praca = h[h['faza'] != 'autotest']
    print(f"autotest {(h['faza'] == 'autotest').sum() * DT / 3600:.1f} h; moc>0 w {(u > 0).mean() * 100:.1f}% kroków; "
          f"okno grzania {okno.mean() * 100:.1f}% czasu; uczenia: pogoda {h['n_pog'].iloc[-1]}, grzanie {h['n_grz'].iloc[-1]}")
    print(f"K [°C/kW]: prawda symulatora {K_prawda:.2f}, prior {me.K0_C_NA_KW:.2f}, na końcu {h['K'].iloc[-1]:.2f}, "
          f"mediana pracy {praca['K'].median():.2f} (P5 {praca['K'].quantile(.05):.2f}, P95 {praca['K'].quantile(.95):.2f})")
    print(f"  parametry na końcu: {', '.join(f'{k}={v:+.3f}' for k, v in model.parametry().items())}")
    print(f"  a {h['a'].iloc[-1]:+.2f} °C, b {h['b'].iloc[-1]:+.2f} °C/100 W/m², c0 {h['c0'].iloc[-1]:+.2f} °C; "
          f"korekta mediana {praca['korekta'].median():.2f}, =2.0 w {(praca['korekta'] >= 1.999).mean() * 100:.0f}%")
    nh = praca[praca['need_heat'] == True]  # noqa: E712
    if len(nh):
        print(f"need_heat w {len(nh) / len(praca) * 100:.1f}% kroków, zablokowane przez przeszukiwanie "
              f"{(nh['dozwolone'] == False).mean() * 100:.1f}%")  # noqa: E712

    hrt, at, crt = h['HRT'].to_numpy(), h['AT'].to_numpy(), h['CRT'].to_numpy()
    off, Phi = type(model).regresory_serii(at, h['GHI'].to_numpy(), DT)
    pf = filtr(u * me.P_NOM_KW, me.TAU_GRZ_S)
    TW = np.array(thw_log)[h['i_log'].to_numpy()]
    P = h[['a', 'b', 'c0', 'K']].to_numpy()
    i0 = int(np.argmax(h['faza'].to_numpy() != 'autotest')) + int(86400 / DT)
    hmax = 720
    rows = []
    for s in range(i0, len(h) - hmax, 90):
        sl = slice(s, s + hmax + 1)
        _, _, c0, K = P[s]
        predE = off[sl] + Phi[sl] @ TW[s] + np.where(okno[sl], c0 + K * pf[sl], 0.0)
        Kc = float(np.clip(K, me.K_MIN_C_NA_KW, me.K_MAX_C_NA_KW)) * me.P_NOM_KW
        pB = pred_B(Kc, me.TAU_GRZ_S, hrt[s] - crt[s], crt[sl], u[sl])
        grz = bool((u[sl] > 0).any())
        start_grz = bool(u[s] == 0 and (u[s:s + 360] > 0).any())
        for nz, hk in HORYZONTY.items():
            y = hrt[s + hk]
            rows.append({'start': h['Timestamp'].iloc[s], 'horyzont': nz, 'grzanie': grz, 'start_grzania': start_grz,
                         'E_RLS': predE[hk] - y, 'B_RLS_E': pB[hk] - y, 'persystencja': hrt[s] - y})
    # --- predyktor przeszukiwania z modelu (z korektą biasu), wejścia w blokach 15 min: prawdziwe AT/moc,
    #     GHI prawdziwe albo stałe (jak w sterowniku) ---
    idx_log = {i: j for j, i in enumerate(h['i_log'].to_numpy())}
    ghi_all = h['GHI'].to_numpy()
    rows_p = []
    for i_log, pr, ghi0 in predyktory:
        s0 = idx_log.get(i_log - 1)
        if s0 is None or s0 < i0 or s0 + 720 >= len(h):
            continue
        for wariant in ('GHI_prawdziwe', 'GHI_stale'):
            p = pr.kopia()
            bledy = {}
            for kb in range(8):
                a0 = s0 + 90 * kb
                p.krok(at[a0:a0 + 90].mean(), ghi_all[a0:a0 + 90].mean() if wariant == 'GHI_prawdziwe' else ghi0,
                       u[a0:a0 + 90].mean(), 900.0)
                if kb + 1 in (1, 4, 8):
                    bledy[{1: '15 min', 4: '1 h', 8: '2 h'}[kb + 1]] = p.hrt() - hrt[s0 + 90 * (kb + 1)]
            grz = bool((u[s0:s0 + 721] > 0).any())
            for hor, v in bledy.items():
                rows_p.append({'horyzont': hor, 'grzanie': grz, 'wariant': wariant, 'blad': v})
    ep = pd.DataFrame(rows_p)
    if len(ep):
        tp = ep.groupby(['grzanie', 'horyzont', 'wariant'])['blad'].agg(
            RMSE=lambda v: np.sqrt(np.mean(v ** 2)), bias='mean', n='size').reset_index()
        tp.to_csv(os.path.join(OUT, f'{TAG}_sim_{LOK}_predyktor_przeszukiwania.csv'), index=False)
        print('Predyktor przeszukiwania z modelu (bias korygowany pomiarem):')
        print(tp.round(3).to_string(index=False))
    print(f"przeszukiwania: z modelu {getattr(k, '_przeszukan_z_modelu', 0)}, FOPDT {getattr(k, '_przeszukan_fopdt', 0)}")

    # --- trafność prognozy CRT, której używa funkcja ryzyka (prognoza j = CRT za 15*(j+1) min) ---
    crt_all = df_hist['CRT'].to_numpy()
    rows_c = []
    for i_k, prog in prognozy_crt:
        if i_k < int(86400 / DT) or len(prog) < 8:
            continue
        for j, hor in ((3, '1 h'), (7, '2 h')):
            t_idx = i_k + 90 * (j + 1)
            if t_idx < len(crt_all):
                rows_c.append({'horyzont': hor, 'blad': prog[j] - crt_all[t_idx]})
    if rows_c:
        tc = pd.DataFrame(rows_c).groupby('horyzont')['blad'].agg(
            RMSE=lambda v: np.sqrt(np.mean(v ** 2)), bias='mean', n='size').reset_index()
        tc.to_csv(os.path.join(OUT, f'{TAG}_sim_{LOK}_prognoza_crt.csv'), index=False)
        print('Prognoza CRT dla funkcji ryzyka (po 1. dobie):')
        print(tc.round(3).to_string(index=False))
    if hasattr(model, 'zjawiska'):
        print(f"człony zjawisk (bloków zjawisk {model.n_blokow_zjawisk} z {model.n_blokow}; przeszukań okna "
              f"{getattr(k, '_przeszukan_okna', 0)}, wyłączeń przed końcem zjawiska "
              f"{getattr(k, '_wylaczen_przed_koncem_zjawiska', 0)}):")
        for z, c in model.zjawiska.items():
            print(f"  {z:6s}: n {c.n:5d}, opóźnienie {c.opoznienie_min():2d} min, dK {c.dK():+.2f} °C/kW "
                  f"({c.dK() / max(model.K_c_na_kw(), 1e-6) * 100:+.0f}% K), o {c.o():+.2f} °C")
    if hasattr(k, '_bliznak_crt'):
        print(f"bliźniak CRT: {k._bliznak_crt.parametry()}, bloków {k._bliznak_crt.n_blokow}")

    e = pd.DataFrame(rows)
    tab = []
    for grupa, g in [('bez grzania', e[~e['grzanie']]), ('z grzaniem', e[e['grzanie']]),
                     ('START grzania (<1 h)', e[e['start_grzania']])]:
        for hor, gg in g.groupby('horyzont'):
            for m in ['E_RLS', 'B_RLS_E', 'persystencja']:
                v = gg[m].to_numpy()
                tab.append({'horyzont': hor, 'grupa': grupa, 'metoda': m, 'n': len(v),
                            'RMSE': np.sqrt(np.mean(v ** 2)), 'bias': v.mean(), 'P95_abs': np.percentile(np.abs(v), 95)})
    tab = pd.DataFrame(tab)
    tab.to_csv(os.path.join(OUT, f'{TAG}_sim_{LOK}_metryki.csv'), index=False)
    pd.set_option('display.width', 200)
    print(tab.round(3).to_string(index=False))


if __name__ == '__main__':
    main()
