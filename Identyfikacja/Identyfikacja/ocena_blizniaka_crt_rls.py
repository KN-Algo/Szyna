# Identyfikacja/Identyfikacja/ocena_blizniaka_crt_rls.py
#
# Czy bliźniak szyny NIEOGRZEWANEJ (CRT) powinien uczyć się na bieżąco (RLS), jak bliźniak HRT?
# Prawdziwy log (znak poprawiony), siatka 900 s jak w sterowniku, prognoza 2 h (8 x 15 min) z każdego
# punktu startowego. Oceniamy tylko okna BEZ grzania (w horyzoncie i 4 h przed startem) - grzanie wpływa
# na CRT słabo (G_HC), a sterownik dodaje je osobno.
#
#   A  obecny bliźniak sterownika: G_W (0,9866 / 5145,5 / 1321,4 s) + Kalman (Q=R=1e-2), BEZ słońca
#      (dokładnie rdzen_kontrolera.crt_transmittance_prediction).
#   B  A + kanał słońca STAŁY z identyfikacji offline: G_S,CRT = 12,784/(5658,6 s + 1), wejście S.
#   C  RLS online (lambda 0,997 na krok 15 min = 0,999 na 5 min, jak model E): CRT = th0 + th1*AT_w + th2*G_f/100,
#      AT_w = AT przez G_W o jednostkowym wzmocnieniu, G_f = GHI przybliżone przez filtr 94 min (T z G_S,CRT);
#      prognoza z poprawką offsetu b = CRT_teraz - model_teraz (jak predyktor bliźniaka HRT).
#   P  persystencja.
# Przyszłe AT: 'prawdziwe' albo 'Kalman' (poziom+trend, jak temperature_prediction w sterowniku).
# Przyszłe GHI/S (B, C): 'prawdziwe' albo 'stałe' (wartość bieżąca, jak w przeszukiwaniu).
#
# Uruchom: ../termowizja/.venv/Scripts/python.exe ocena_blizniaka_crt_rls.py

import os
import sys

import numpy as np
import pandas as pd

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BENCH = os.path.normpath(os.path.join(SCRIPT_DIR, '..', '..', 'Benchmark_crt', 'benchmark'))
sys.path.insert(0, SCRIPT_DIR)
sys.path.insert(0, BENCH)

import wykres_modelu_polaczonego as wm   # noqa: E402
import wejscie_slonca as ws              # noqa: E402
import predykcja_kalman_crt as pk        # noqa: E402

try:
    sys.stdout.reconfigure(encoding='utf-8')
except (AttributeError, ValueError):
    pass

OUT = os.path.join(os.path.dirname(SCRIPT_DIR), 'wyniki_identyfikacja')
D = 900.0
H = 8
K_W, T1_W, TZ_W = 0.9866, 5145.5, 1321.4          # rdzen_kontrolera.py
K_S, T_S = 12.784, 5658.6                          # model_transfer_functions.tex, G_S,CRT
Q_K, R_K = 1e-2, 1e-2
LAMBDA_15 = 0.999 ** 3
OKNO_PO_GRZANIU_KROKOW = 16                        # 4 h
HIST = 36                                          # historia Kalmana (9 h), jak predykcja_kalman_crt.py


def dane_900():
    d = wm.zbuduj_dane()
    t = pd.to_datetime(d['t'])
    df = pd.DataFrame({'t': t, 'crt': d['crt'], 'at': d['at'], 'u': d['u']})
    df['bin'] = df['t'].dt.floor('15min')
    g = df.groupby('bin').agg(crt=('crt', 'mean'), at=('at', 'mean'), u=('u', 'max')).reset_index()
    s = pd.read_csv(os.path.join(SCRIPT_DIR, 'pogoda_wroclaw_popowice_15min.csv'), parse_dates=['Timestamp'],
                    encoding='utf-8-sig')
    lat, lon, tz = ws.LOKALIZACJE['wroclaw']
    srodek = g['bin'] + pd.Timedelta('7.5min')
    _, sin_el, S = ws.wejscie_slonca(ws.na_utc(s['Timestamp'], tz), s['naslonecznienie_sekundy'].to_numpy(), 900,
                                     ws.na_utc(srodek, tz), lat, lon)
    g['S'] = S
    g['sin_el'] = sin_el
    g['ghi'] = 490.0 * S + 363.0 * sin_el
    return g.dropna(subset=['crt', 'at']).reset_index(drop=True)


def model_gw():
    a = np.exp(-D / T1_W)
    return a, (1 - a), K_W * (T1_W - TZ_W) / T1_W, K_W * TZ_W / T1_W


def prognoza_A_B(at, crt, S, i, at_fut, S_fut, ze_sloncem):
    """Jak crt_transmittance_prediction (predykcja+korekta przez historię, potem fizyka w przód)."""
    a, b, c, dff = model_gw()
    a_s = np.exp(-D / T_S)
    x, P, s = 0.0, 1.0, 0.0
    start = max(0, i - HIST + 1)
    # stan słońca rozbiegany z dłuższej historii (open loop, nie korygowany)
    for k in range(max(0, i - 200), start):
        s = a_s * s + (1 - a_s) * S[k]
    for k in range(start, i + 1):
        x = a * x + b * at[k]
        P = a * P * a + Q_K
        if ze_sloncem:
            s = a_s * s + (1 - a_s) * S[k]
        y = c * x + dff * at[k] + (K_S * s if ze_sloncem else 0.0)
        Sk = c * P * c + R_K
        Kk = P * c / Sk
        x += Kk * (crt[k] - y)
        P = (1 - Kk * c) * P
    wyn = []
    for h in range(H):
        y = c * x + dff * at_fut[h] + (K_S * s if ze_sloncem else 0.0)
        wyn.append(y)
        x = a * x + b * at_fut[h]
        if ze_sloncem:
            s = a_s * s + (1 - a_s) * S_fut[h]
    return wyn


class RLSCRT:
    def __init__(self):
        self.th = np.array([0.0, 1.0, 0.0])
        self.P = np.eye(3) * 100.0
        self.a, self.b, self.c, self.d = model_gw()
        self.c, self.d = self.c / K_W, self.d / K_W      # jednostkowe wzmocnienie - K uczy RLS
        self.a_s = np.exp(-D / T_S)
        self.x = None
        self.g = 0.0

    def phi(self, at_k):
        return np.array([1.0, self.c * self.x + self.d * at_k, self.g])

    def wejscie(self, at_k, ghi_k):
        if self.x is None:
            self.x = at_k
        self.x = self.a * self.x + self.b * at_k
        self.g = self.a_s * self.g + (1 - self.a_s) * ghi_k / 100.0

    def ucz(self, phi, y):
        Pp = self.P @ phi
        L = Pp / (LAMBDA_15 + phi @ Pp)
        self.th = self.th + L * (y - phi @ self.th)
        self.P = (self.P - np.outer(L, Pp)) / LAMBDA_15

    def prognoza(self, at_k, crt_k, at_fut, ghi_fut):
        bias = crt_k - self.phi(at_k) @ self.th
        x, g = self.x, self.g
        wyn = []
        for h in range(H):
            x = self.a * x + self.b * at_fut[h]
            g = self.a_s * g + (1 - self.a_s) * ghi_fut[h] / 100.0
            wyn.append(np.array([1.0, self.c * x + self.d * at_fut[h], g]) @ self.th + bias)
        return wyn


class RLSOgolny:
    def __init__(self, th0, lam=LAMBDA_15):
        self.th = np.array(th0, dtype=float); self.P = np.eye(len(th0)) * 100.0; self.lam = lam

    def ucz(self, phi, y):
        Pp = self.P @ phi
        L = Pp / (self.lam + phi @ Pp)
        self.th = self.th + L * (y - phi @ self.th)
        self.P = (self.P - np.outer(L, Pp)) / self.lam


class ModelE_CRT:
    """Model E z D:\\Pulpit\\Szyna dla CRT: CRT = AT_f + a + b*GHI_f/100 (tau_AT 100 min, tau_GHI 20 min),
    a, b uczone RLS; prognoza z poprawką offsetu."""
    def __init__(self):
        self.r = RLSOgolny([0.0, 0.0]); self.aa = np.exp(-D / 6000.0); self.ag = np.exp(-D / 1200.0)
        self.af = None; self.gf = 0.0

    def wejscie(self, at_k, ghi_k):
        self.af = at_k if self.af is None else self.aa * self.af + (1 - self.aa) * at_k
        self.gf = self.ag * self.gf + (1 - self.ag) * ghi_k / 100.0

    def ucz(self, crt_k):
        self.r.ucz(np.array([1.0, self.gf]), crt_k - self.af)

    def prognoza(self, crt_k, at_fut, ghi_fut):
        bias = crt_k - (self.af + self.r.th @ [1.0, self.gf])
        af, gf, wyn = self.af, self.gf, []
        for h in range(H):
            af = self.aa * af + (1 - self.aa) * at_fut[h]
            gf = self.ag * gf + (1 - self.ag) * ghi_fut[h] / 100.0
            wyn.append(af + self.r.th @ [1.0, gf] + bias)
        return wyn


class ModelD_CRT:
    """Model D (bilans cieplny) z D:\\Pulpit\\Szyna: dT = c + kg*GHI + k*(AT - T) na kroku 15 min, c/kg/k
    uczone RLS; prognoza iteruje od ZMIERZONEGO CRT (z natury bez offsetu)."""
    def __init__(self):
        self.r = RLSOgolny([0.0, 0.0, 1.0 - np.exp(-D / 4200.0)])   # start tau = 70 min (offline)
        self.ost = None

    def ucz_krok(self, crt_k, at_k, ghi_k):
        if self.ost is not None:
            t0, a0, g0 = self.ost
            self.r.ucz(np.array([1.0, g0 / 100.0, a0 - t0]), crt_k - t0)
        self.ost = (crt_k, at_k, ghi_k)

    def prognoza(self, crt_k, at_k, ghi_k, at_fut, ghi_fut):
        T, a, g, wyn = crt_k, at_k, ghi_k, []
        for h in range(H):
            T = T + self.r.th @ [1.0, g / 100.0, a - T]
            wyn.append(T)
            a, g = at_fut[h], ghi_fut[h]
        return wyn


def main():
    g = dane_900()
    at, crt, S, ghi, u, sel = (g[c].to_numpy() for c in ['at', 'crt', 'S', 'ghi', 'u', 'sin_el'])
    n = len(g)
    grz = pd.Series(u > 0).rolling(OKNO_PO_GRZANIU_KROKOW + 1, min_periods=1).max().to_numpy() > 0
    print(f'Dane: {n} kroków 900 s ({n * D / 86400:.1f} dni), grzanie (z 4 h po) w {grz.mean() * 100:.1f}% kroków')

    rls = RLSCRT()
    mE, mD = ModelE_CRT(), ModelD_CRT()
    rows, th_log = [], []
    for i in range(n - H - 1):
        rls.wejscie(at[i], ghi[i])
        mE.wejscie(at[i], ghi[i])
        phi = rls.phi(at[i])
        if not grz[i]:
            rls.ucz(phi, crt[i])
            mE.ucz(crt[i])
            mD.ucz_krok(crt[i], at[i], ghi[i])
        else:
            mD.ost = None
        th_log.append(rls.th.copy())
        if i < 2 * 96 or grz[i:i + H + 1].any():
            continue
        prawda = crt[i + 1:i + 1 + H]
        at_true = at[i + 1:i + 1 + H]
        at_kal = np.array(pk.prognoza_kalman_generyczny(at, at, i, H))
        # GHI z geometrii: ułamek usłonecznienia trzymany stały (ostatnia godzina z dodatnią wysokością słońca),
        # wysokość słońca w przyszłości znana z astronomii
        okno = slice(max(0, i - 3), i + 1)
        fr = float(np.sum(S[okno]) / np.sum(sel[okno])) if np.sum(sel[okno]) > 0.05 else 0.5
        ghi_geo = 490.0 * fr * sel[i + 1:i + 1 + H] + 363.0 * sel[i + 1:i + 1 + H]
        for nazwa_at, at_f in [('prawdziwe', at_true), ('Kalman', at_kal)]:
            wyn = {
                'A (obecny, bez słońca)': prognoza_A_B(at, crt, S, i, at_f, None, False),
                'B (+słońce stałe offline), S prawdziwe': prognoza_A_B(at, crt, S, i, at_f, S[i + 1:i + 1 + H], True),
                'B (+słońce stałe offline), S stałe': prognoza_A_B(at, crt, S, i, at_f, [S[i]] * H, True),
                'C (RLS online), GHI prawdziwe': rls.prognoza(at[i], crt[i], at_f, ghi[i + 1:i + 1 + H]),
                'C (RLS online), GHI stałe': rls.prognoza(at[i], crt[i], at_f, [ghi[i]] * H),
                'E_Szyna (RLS), GHI prawdziwe': mE.prognoza(crt[i], at_f, ghi[i + 1:i + 1 + H]),
                'E_Szyna (RLS), GHI stałe': mE.prognoza(crt[i], at_f, [ghi[i]] * H),
                'E_Szyna (RLS), GHI z geometrii': mE.prognoza(crt[i], at_f, ghi_geo),
                'C (RLS online), GHI z geometrii': rls.prognoza(at[i], crt[i], at_f, ghi_geo),
                'D_Szyna bilans (RLS), GHI z geometrii': mD.prognoza(crt[i], at[i], ghi[i], at_f, ghi_geo),
                'D_Szyna bilans (RLS), GHI prawdziwe': mD.prognoza(crt[i], at[i], ghi[i], at_f, ghi[i + 1:i + 1 + H]),
                'D_Szyna bilans (RLS), GHI stałe': mD.prognoza(crt[i], at[i], ghi[i], at_f, [ghi[i]] * H),
                'persystencja': [crt[i]] * H,
            }
            for m, p in wyn.items():
                e = np.array(p) - prawda
                rows.append({'AT_przyszle': nazwa_at, 'metoda': m, 'dzien': i * D / 86400,
                             'e1h': e[3], 'e2h': e[7], 'sq_all': float(np.mean(e ** 2))})
    r = pd.DataFrame(rows)
    tab = r.groupby(['AT_przyszle', 'metoda']).agg(
        n=('e2h', 'size'), RMSE_1h=('e1h', lambda v: np.sqrt(np.mean(v ** 2))),
        RMSE_2h=('e2h', lambda v: np.sqrt(np.mean(v ** 2))), bias_2h=('e2h', 'mean'),
        RMSE_sr_horyzont=('sq_all', lambda v: np.sqrt(np.mean(v)))).reset_index()
    tab.to_csv(os.path.join(OUT, 'blizniak_crt_rls_porownanie.csv'), index=False)
    pd.set_option('display.width', 220)
    print(tab.round(3).to_string(index=False))
    print(f'E_Szyna CRT na końcu: a {mE.r.th[0]:+.2f} °C, b {mE.r.th[1]:.2f} °C/100 W/m² (offline -0,49 / 1,51)')
    c_, kg_, k_ = mD.r.th
    print(f'D_Szyna CRT na końcu: tau {-D / np.log(1 - k_) / 60:.0f} min (offline 70), słońce w st. ustalonym '
          f'{kg_ / k_:.2f} °C/100 W/m² (offline 1,30), c {c_:+.3f}')
    th = np.array(th_log)
    print(f'\nRLS CRT na końcu: offset {th[-1, 0]:+.2f} °C, wzmocnienie AT {th[-1, 1]:.3f} (offline 0,987), '
          f'słońce {th[-1, 2]:.2f} °C/100 W/m²')
    for dz in [3, 7, 14]:
        k = min(int(dz * 96), len(th) - 1)
        print(f'  dzień {dz}: {th[k, 0]:+.2f}, {th[k, 1]:.3f}, {th[k, 2]:.2f}')
    # przesuwny RMSE 2 h po dniach (Kalman AT), żeby zobaczyć, czy C poprawia się w czasie
    rk = r[r.AT_przyszle == 'Kalman'].copy()
    rk['tydzien'] = (rk['dzien'] // 7).astype(int)
    print('\nRMSE 2 h wg tygodnia (AT z Kalmana):')
    print(rk.groupby(['tydzien', 'metoda'])['e2h'].apply(lambda v: np.sqrt(np.mean(v ** 2))).unstack().round(3)
          .to_string())


if __name__ == '__main__':
    main()
