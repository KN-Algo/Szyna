# testy/test_zjawiska_synteza.py
#
# (2026-12-20) Dobór parametrów członów zjawisk (Algorytmy/model_obiektu_rls_e_zjawiska.py) na danych SYNTETYCZNYCH
# ze ZNANĄ prawdą - symulator benchmarku zostaje nietknięty (decyzja użytkownika), a w nim deszcz i lód nie zmieniają
# dynamiki szyny, więc nie da się tam sprawdzić, czy człony odzyskują prawdziwe wartości.
#
# Prawda (struktura modelu E, parametry inne niż prior sterownika):
#   HRT = AT_f + a + b·GHI_f/100 + c0 + (K + dK_z)·P_f(t - d_z) + o_z + szum AR(1)
# Scenariusze prawdy zjawisk:
#   'typowy'  - śnieg: d 30 min, K x0,6, -1,5 °C; deszcz: d 0, K x0,9, -0,5 °C; lód: d 15 min, K x0,7, -1,0 °C
#   'zero'    - zjawiska nie zmieniają szyny (test fałszywego uczenia)
#   'silny'   - śnieg: d 60 min, K x0,4, -3 °C (pozostałe jak typowy)
# Miary: odzyskane (o, dK, d) po 20 dniach; RMSE predykcji HRT 1 h / 2 h w oknach ze zjawiskiem - model z członami
# (plan zjawiska = prawdziwe flagi) vs sam model E (uczony na wszystkim, jak dotąd).
# Przesiew: LAMBDA_ZJAWISKA, LAMBDA_WYNIKU, MIN_BLOKOW_WYBORU; 3 ziarna losowe.
#
# Uruchom (z Benchmark_crt/benchmark): python testy/test_zjawiska_synteza.py   [env SZYNA_ZJ_SZYBKO=1 - tylko domyślne]

import itertools
import os
import sys

import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE_DIR, 'Algorytmy'))

import model_obiektu_rls_e as me                       # noqa: E402
import model_obiektu_rls_e_zjawiska as mz              # noqa: E402

DT = 60.0
DNI = 20
OUT = os.path.join(BASE_DIR, 'wyniki', 'zjawiska')
os.makedirs(OUT, exist_ok=True)

K_PRAWDA = 0.92 * me.K0_C_NA_KW
PRAWDA = {
    'typowy': {'snieg': (30, -0.4, -1.5), 'deszcz': (0, -0.1, -0.5), 'lod': (15, -0.3, -1.0)},
    'zero':   {'snieg': (0, 0.0, 0.0), 'deszcz': (0, 0.0, 0.0), 'lod': (0, 0.0, 0.0)},
    'silny':  {'snieg': (60, -0.6, -3.0), 'deszcz': (0, -0.1, -0.5), 'lod': (15, -0.3, -1.0)},
    # jak Suwałki w pętli zamkniętej: zjawisko ~90% czasu, grzanie prawie stałe (współliniowość o i dK), brak efektu
    'zero_ciagle': {'snieg': (0, 0.0, 0.0), 'deszcz': (0, 0.0, 0.0), 'lod': (0, 0.0, 0.0)},
}
# (2026-12-20) CIĘŻKIE warunki - testy/test_zjawiska_ciezkie.py (nie wchodzą do przesiewu main() powyżej):
#   'ekstremalny' - śnieg d 60 min, K x0,3, -5 °C; lód d 45 min, K x0,4, -3 °C; deszcz d 15 min, K x0,7, -1,5 °C
#   'zmienny'     - do 10. doby jak 'typowy', potem jak 'ekstremalny' (np. zmiana rodzaju śniegu) - test szybkości
#   'czeste'      - efekty 'silny', ale zjawiska ok. 45% czasu (długie epizody 6-20 h, krótkie przerwy)
#   'poza_bankiem'- śnieg z opóźnieniem 90 min (bank kandydatów kończy się na 60 min), K x0,5, -2 °C
PRAWDA_CIEZKIE = {
    'ekstremalny': {'snieg': (60, -0.7, -5.0), 'deszcz': (15, -0.3, -1.5), 'lod': (45, -0.6, -3.0)},
    'zmienny':     {'snieg': (30, -0.4, -1.5), 'deszcz': (0, -0.1, -0.5), 'lod': (15, -0.3, -1.0)},
    'czeste':      {'snieg': (60, -0.6, -3.0), 'deszcz': (0, -0.1, -0.5), 'lod': (15, -0.3, -1.0)},
    'poza_bankiem': {'snieg': (90, -0.5, -2.0), 'deszcz': (0, -0.1, -0.5), 'lod': (15, -0.3, -1.0)},
}
PRAWDA_PO_ZMIANIE = {'zmienny': (10, PRAWDA_CIEZKIE['ekstremalny'])}     # (doba zmiany, prawda po zmianie)
PRAWDA_WSZYSTKIE = {**PRAWDA, **PRAWDA_CIEZKIE}


def filtr(x, tau):
    al = 1.0 - np.exp(-DT / tau)
    y = np.empty(len(x)); acc = x[0]
    for i, v in enumerate(x):
        acc += al * (v - acc)
        y[i] = acc
    return y


def generuj(scen, ziarno):
    rng = np.random.default_rng(ziarno)
    n = int(DNI * 86400 / DT)
    t = np.arange(n) * DT
    ts = pd.date_range('2024-01-01', periods=n, freq=f'{int(DT)}s')
    at = -2.0 + 4.0 * np.sin(2 * np.pi * (t / 86400 - 0.375)) + np.cumsum(rng.normal(0, 0.03, n))
    at -= np.linspace(0, at[-1] - at[0], n) * 0.5
    sinh = np.maximum(np.sin(2 * np.pi * (t / 86400 - 0.3)), 0.0)
    ghi = sinh * (363 + 490 * rng.uniform(0, 1, n // 1440 + 1).repeat(1440)[:n])
    # zjawiska: epizody 2-8 h, ~1 na dobę, typ losowy (śnieg najczęściej)
    zj = np.array([None] * n, dtype=object)
    i = int(1.5 * 86400 / DT)
    przerwa, dlug = ((1, 8), (6, 20)) if scen == 'czeste' else ((6, 30), (2, 8))
    while i < n:
        i += int(rng.uniform(*przerwa) * 3600 / DT)
        dl = int(rng.uniform(*dlug) * 3600 / DT)
        zj[i:i + dl] = rng.choice(mz.ZJAWISKA, p=[0.6, 0.2, 0.2])
        i += dl
    if scen == 'zero_ciagle':
        zj[int(1.5 * 86400 / DT):] = 'snieg'
        zj[rng.uniform(0, 1, n) < 0.0] = None
        for a in range(int(1.5 * 86400 / DT), n, int(86400 / DT)):
            zj[a:a + int(2.4 * 3600 / DT)] = None              # krótkie przerwy - ok. 90% czasu zjawisko
    # moc: impulsy 30-120 min, częściej i mocniej w zjawisku (jak w pętli zamkniętej)
    u = np.zeros(n)
    i = 0
    while i < n:
        w_zj = zj[i] is not None
        if rng.uniform() < (0.5 if w_zj else 0.12):
            dl = int(rng.uniform(30, 120) * 60 / DT)
            u[i:i + dl] = rng.uniform(0.3, 1.0) if w_zj else rng.uniform(0.2, 0.7)
            i += dl
        else:
            i += int(rng.uniform(20, 90) * 60 / DT)
    if scen == 'zero_ciagle':
        u = np.clip(0.5 + 0.03 * np.cumsum(rng.normal(0, 0.05, n)) % 0.1, 0.0, 1.0)   # prawie stała moc
    p_kw = u * me.P_NOM_KW
    pr = PRAWDA_WSZYSTKIE[scen]
    pf = {d: filtr(np.concatenate([np.zeros(int(d * 60 / DT)), p_kw])[:n], me.TAU_GRZ_S)
          for d in (0, 15, 30, 45, 60, 90)}
    ost = pd.Series(np.where(u > 0, np.arange(n), np.nan)).ffill().to_numpy()
    okno = ~np.isnan(ost) & ((np.arange(n) - np.nan_to_num(ost, nan=-1e12)) * DT <= me.OKNO_PO_GRZANIU_S)
    hrt = filtr(at, me.TAU_AT_S) - 0.5 + 1.5 * filtr(ghi, me.TAU_GHI_S) / 100.0
    grz = np.where(okno, 0.3 + K_PRAWDA * pf[0], 0.0)
    dod = np.zeros(n)
    od_doby, pr_po = PRAWDA_PO_ZMIANIE.get(scen, (None, None))
    po = (t >= od_doby * 86400) if od_doby is not None else np.zeros(n, dtype=bool)
    for z, (d, dkf, o) in pr.items():
        m = (zj == z) & ~po
        grz = np.where(m & okno, 0.3 + K_PRAWDA * (1 + dkf) * pf[d], grz)
        dod[m] = o
        if pr_po is not None:
            d2, dkf2, o2 = pr_po[z]
            m2 = (zj == z) & po
            grz = np.where(m2 & okno, 0.3 + K_PRAWDA * (1 + dkf2) * pf[d2], grz)
            dod[m2] = o2
    e = np.zeros(n)
    for k in range(1, n):
        e[k] = 0.97 * e[k - 1] + rng.normal(0, 0.06)
    hrt = hrt + grz + dod + e + rng.normal(0, 0.1, n)
    return ts, hrt, at, ghi, u, zj


def uruchom(dane, lam_z, z_czlonami=True, p0=None):
    ts, hrt, at, ghi, u, zj = dane
    m = mz.ModelObiektuRLS_EZjawiska(lam_zjawiska=lam_z, p0_zjawiska=p0 or mz.P0_ZJAWISKA) if z_czlonami \
        else me.ModelObiektuRLS_E()
    n = len(hrt)
    krok_p = int(900 / DT)
    bledy = []
    for k in range(n):
        if z_czlonami:
            m.ustaw_zjawisko(zj[k])
        m.krok(ts[k], hrt[k], at[k], ghi[k], u[k - 1] if k else 0.0)
        if k > 3 * 86400 / DT and k % krok_p == 0 and k + 8 * krok_p < n:
            fut = zj[k:k + 8 * krok_p + 1:krok_p]   # 9 punktów: start + koniec każdego z 8 bloków
            if not any(f is not None for f in fut) and zj[k] is None:
                continue
            if z_czlonami:
                typ = next((f for f in fut if f is not None), None)
                p = m.predyktor(ts[k], hrt[k], [f is not None for f in fut], typ)
            else:
                p = m.predyktor(ts[k], hrt[k])
            if p is None:
                continue
            for kb in range(8):
                a0 = k + kb * krok_p
                p.krok(at[a0:a0 + krok_p].mean(), ghi[a0:a0 + krok_p].mean(), u[a0:a0 + krok_p].mean(), 900.0)
                if kb + 1 in (4, 8):
                    bledy.append((kb + 1, p.hrt() - hrt[k + (kb + 1) * krok_p], k * DT / 86400))
    b = pd.DataFrame(bledy, columns=['blok', 'e', 'doba'])
    uruchom.ostatnie_bledy = b
    rmse = b.groupby('blok')['e'].apply(lambda v: float(np.sqrt(np.mean(v ** 2))))
    return m, rmse.get(4, np.nan), rmse.get(8, np.nan)


def main():
    szybko = os.environ.get('SZYNA_ZJ_SZYBKO', '0') == '1'
    siatka = [(mz.LAMBDA_ZJAWISKA, mz.LAMBDA_WYNIKU, mz.MIN_BLOKOW_WYBORU)] if szybko else \
        list(itertools.product((0.99, 0.995, 0.999), (0.95, 0.98, 0.99), (12, 24, 48)))
    domyslne = (mz.LAMBDA_WYNIKU, mz.MIN_BLOKOW_WYBORU)
    wiersze = []
    for scen in PRAWDA:
        for ziarno in (1, 2, 3):
            dane = generuj(scen, ziarno)
            _, b1, b2 = uruchom(dane, None, z_czlonami=False)
            wiersze.append({'scenariusz': scen, 'ziarno': ziarno, 'wariant': 'model E (bez członów)',
                            'RMSE_1h': b1, 'RMSE_2h': b2})
            for lam_z, lam_w, min_b in siatka:
                mz.LAMBDA_WYNIKU, mz.MIN_BLOKOW_WYBORU = lam_w, min_b
                m, b1, b2 = uruchom(dane, lam_z, p0=mz.P0_ZJAWISKA)
                w = {'scenariusz': scen, 'ziarno': ziarno, 'wariant': f'lam_z={lam_z} lam_w={lam_w} min={min_b}',
                     'lam_z': lam_z, 'lam_w': lam_w, 'min_blokow': min_b, 'RMSE_1h': b1, 'RMSE_2h': b2}
                for z, (d, dkf, o) in PRAWDA[scen].items():
                    c = m.zjawiska[z]
                    w[f'{z}_d'] = c.opoznienie_min(); w[f'{z}_d_prawda'] = d
                    w[f'{z}_dK_frac'] = c.dK() / K_PRAWDA; w[f'{z}_dK_prawda'] = dkf
                    w[f'{z}_o'] = c.o(); w[f'{z}_o_prawda'] = o
                    w[f'{z}_n'] = c.n
                    w[f'{z}_blad_o'] = abs(c.o() - o)
                    w[f'{z}_blad_dK'] = abs(c.dK() / K_PRAWDA - dkf)
                    w[f'{z}_trafione_d'] = int(c.opoznienie_min() == d)
                wiersze.append(w)
                print(f"{scen:7s} z{ziarno} {w['wariant']:32s} RMSE 1h {b1:.3f} 2h {b2:.3f} | " + ' | '.join(
                    f"{z}: d {w[f'{z}_d']}/{w[f'{z}_d_prawda']} dK {w[f'{z}_dK_frac']:+.2f}/{w[f'{z}_dK_prawda']:+.2f} "
                    f"o {w[f'{z}_o']:+.2f}/{w[f'{z}_o_prawda']:+.2f}" for z in mz.ZJAWISKA), flush=True)
    mz.LAMBDA_WYNIKU, mz.MIN_BLOKOW_WYBORU = domyslne
    df = pd.DataFrame(wiersze)
    df.to_csv(os.path.join(OUT, 'synteza_przesiew.csv'), index=False)
    zb = df[df['wariant'] != 'model E (bez członów)'].groupby('wariant').agg(
        RMSE_2h=('RMSE_2h', 'mean'),
        **{f'{z}_trafione_d': (f'{z}_trafione_d', 'mean') for z in mz.ZJAWISKA},
        **{f'{z}_blad_o': (f'{z}_blad_o', 'mean') for z in mz.ZJAWISKA},
        **{f'{z}_blad_dK': (f'{z}_blad_dK', 'mean') for z in mz.ZJAWISKA}).sort_values('RMSE_2h')
    zb.to_csv(os.path.join(OUT, 'synteza_zbiorczo.csv'))
    pd.set_option('display.width', 250)
    print('\nBez członów (model E), RMSE 2 h:', df[df['wariant'] == 'model E (bez członów)'].groupby('scenariusz')['RMSE_2h'].mean().round(3).to_dict())
    print(zb.round(3).head(15).to_string())


if __name__ == '__main__':
    main()
