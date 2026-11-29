# ==============================================================================
# Benchmark_crt/benchmark/testy_syntetyczne_wrazliwosc_sniegu.py
#
# Punkt 5 briefu (RAPORT_snieg_zaklocenie.md, sekcja 6): testy syntetyczne na
# PRAWDZIWYM szumie + analiza wrażliwości estymatora Kalmana
# (estymator_zaklocenia_sniegu.py), skalibrowanego w kalibracja_estymatora_sniegu.py
# (q_d=10000, a_zaniku=0.995, wybrane tam i udokumentowane w RAPORCIE sekcja 7).
#
# METODA: HRT_syn = HRT_pomiar + G_P * d_true  (notacja z briefu, sekcja 9).
# HRT_pomiar = prawdziwy, zmierzony HRT z suchego okna urządzenia (ten sam log
# co kalibracja) - niesie ze sobą CAŁY prawdziwy szum/błąd modelu pogody, nie
# syntetyczny biały szum. G_P * d_true = efekt znanego, wstrzykniętego
# zakłócenia na HRT, policzony TYM SAMYM modelem stanowym, którym dysponuje
# filtr (model_stanowy_szyny.rozszerz_o_zaklocenie) - więc "prawda" i "model
# filtru" są z konstrukcji zgodne co do dynamiki G_P, a jedyna niezgodność to
# PRAWDZIWY szum/błąd pogodowy z realnych danych (dokładnie to, co baza sucha
# ma odseparować).
#
# Uruchomienie: python testy_syntetyczne_wrazliwosc_sniegu.py
# ==============================================================================

import os
import sys
import time

import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from kalibracja_estymatora_sniegu import DT_S, WSPOLCZYNNIK_SLONCA, wczytaj_dane_suche  # noqa: E402
from model_stanowy_szyny import MOC_ODNIESIENIA_W, rozszerz_o_zaklocenie, zbuduj_model_stanowy  # noqa: E402
from estymator_zaklocenia_sniegu import (  # noqa: E402
    baza_sucha, detektor_zdarzen, prog_z_kwantyla_bazy_suchej, uruchom_estymator,
)

# Wybrane finalnie w kalibracji (RAPORT sekcja 7) - te same wartości, nie
# przeliczane tu od zera (to już osobno zwalidowane w punkcie 4).
Q_D_WYBRANE = 10000.0
A_ZANIKU_WYBRANE = 0.995
Q_STANY = 1e-6

# Filtr startuje z x=0, P=I (żadnej wcześniejszej historii) - pierwsze ~10h
# dają gigantyczny, nieinteresujący transient zbiegania (zmierzone: quantile99
# |d_snow| ~20000W w 1. godzinie -> ~600W po 10h, zgodne z realną kalibracją
# punktu 4). Próg detektora i start zdarzenia MUSZĄ być liczone PO tym
# rozgrzaniu filtru, inaczej próg wychodzi absurdalnie wysoki.
ROZGRZANIE_PUNKTOW = int(round(10 * 3600 / DT_S))


def najdluzszy_suchy_odcinek(df):
    """Najdłuższy ciągły fragment z moc_w==0 (żeby test nie wchodził w okna
    testu skokowego, gdzie HRT jest zdominowany PRAWDZIWYM grzaniem)."""
    suchy = (df['moc_w'].to_numpy() == 0.0)
    najlepszy = (0, 0)
    start = None
    for i, v in enumerate(suchy):
        if v and start is None:
            start = i
        elif not v and start is not None:
            if i - start > najlepszy[1] - najlepszy[0]:
                najlepszy = (start, i)
            start = None
    if start is not None and len(suchy) - start > najlepszy[1] - najlepszy[0]:
        najlepszy = (start, len(suchy))
    return df.iloc[najlepszy[0]:najlepszy[1]].reset_index(drop=True)


def efekt_na_hrt_crt(d_true, dt, skala_wzmocnienia=1.0):
    """
    Symuluje PRZEJŚCIE d_true przez model_stanowy_szyny (ten sam, którego
    filtr zna wewnętrznie) - zwraca (delta_hrt, delta_crt) [°C], czyli
    G_P * d_true z notacji briefu.

    skala_wzmocnienia != 1.0 - do analizy wrażliwości "niezgodność modelu"
    (sekcja "mismatch" niżej): PRAWDA ma wzmocnienie K_H przeskalowane, filtr
    dalej zakłada nominalne - imitacja błędu identyfikacji K_H.
    """
    model = zbuduj_model_stanowy(dt=dt, wspolczynnik_slonca=WSPOLCZYNNIK_SLONCA)
    ext = rozszerz_o_zaklocenie(model, a_zaniku=1.0, tylko_hrt=True)
    A, C = ext.A.copy(), ext.C.copy()
    A[:-1, -1] *= skala_wzmocnienia
    C[:, -1] *= skala_wzmocnienia

    n = len(d_true)
    x = np.zeros(ext.n_stanow)
    out = np.empty((n, 2))
    for k in range(n):
        x[-1] = d_true[k]
        out[k] = C @ x
        x = A @ x
    return out[:, 0], out[:, 1]


# ------------------------------------------------------------------------------
# Generatory scenariuszy zakłócenia (d_true [W], ujemne = śnieg chłodzi szynę)
# ------------------------------------------------------------------------------

def scenariusz_skok(n, dt, amplituda_w, czas_startu_h, czas_trwania_h):
    d = np.zeros(n)
    i0 = int(czas_startu_h * 3600 / dt)
    i1 = i0 + int(czas_trwania_h * 3600 / dt)
    d[i0:min(i1, n)] = -abs(amplituda_w)
    return d, i0, min(i1, n)


def scenariusz_rampa(n, dt, amplituda_w, czas_startu_h, czas_narastania_h, czas_trwania_h):
    d = np.zeros(n)
    i0 = int(czas_startu_h * 3600 / dt)
    i_narost = i0 + int(czas_narastania_h * 3600 / dt)
    i1 = i0 + int(czas_trwania_h * 3600 / dt)
    i_narost, i1 = min(i_narost, n), min(i1, n)
    if i_narost > i0:
        d[i0:i_narost] = -abs(amplituda_w) * np.linspace(0, 1, i_narost - i0)
    d[i_narost:i1] = -abs(amplituda_w)
    return d, i0, i1


def scenariusz_sniezyca_fizyczna(n, dt, czas_startu_h, czas_trwania_h, at_c=-2.0,
                                  precip_mm_dt=None, a_kontaktu_m2=0.8):
    """
    Realistyczne zdarzenie śniegowe przepuszczone PRZEZ fizyczny model
    SnowClim (ten sam co symulacja_fizyczna.py), nie czysty skok/rampa -
    d_true(t) = -(cieplo_odebrane_kj_m2 * A_m2 * 1000 / dt) [W], dokładnie
    wzór z symulacja_fizyczna.uruchom_kontroler.
    """
    import datetime
    from Model_sniegu_SnowClim.snowclim_physical_model import SnowClimPhysicalModel

    model_sniegu = SnowClimPhysicalModel(h_rail_contact=0.01, napraw_podwojne_cieplo=True)
    i0 = int(czas_startu_h * 3600 / dt)
    i1 = min(i0 + int(czas_trwania_h * 3600 / dt), n)
    if precip_mm_dt is None:
        precip_mm_dt = 2.0 / 3600.0 * dt  # 2 mm/h przeliczone na krok dt

    # hrt_temp: szyna MUSI być dodatnia (ogrzewana) - g_rail w SnowClim jest
    # bramkowane przez max(0, hrt_temp) (brak wymiany ciepła z nieogrzewaną,
    # zmarzniętą szyną - nic do stopienia). Zdarzenie ma sens fizyczny
    # WYŁĄCZNIE jako "śnieg kradnie ciepło z GRZANEJ szyny" - stąd typowa
    # temperatura celu grzania (+5°C), nie 0.
    hrt_temp_grzana = 5.0
    d = np.zeros(n)
    t0 = datetime.datetime(2026, 1, 15, 0, 0, 0)
    for k in range(i0, i1):
        t = t0 + datetime.timedelta(seconds=k * dt)
        precip = precip_mm_dt if (i0 <= k < i1) else 0.0
        _, _, cieplo_kj_m2 = model_sniegu.update(
            t, at_temp=at_c, dew_point=at_c - 1.0, wind_speed=2.0, pressure_hpa=1013.0,
            precip_mm=precip, sunshine_seconds_per_900s=0.0, hrt_temp=hrt_temp_grzana, dt=dt)
        d[k] = -(cieplo_kj_m2 * a_kontaktu_m2 * 1000.0 / dt)
    # śnieg topi się jeszcze chwilę po ustaniu opadu - pozwól modelowi dogasić
    for k in range(i1, min(i1 + int(3600 * 3 / dt), n)):
        t = t0 + datetime.timedelta(seconds=k * dt)
        _, _, cieplo_kj_m2 = model_sniegu.update(
            t, at_temp=at_c, dew_point=at_c - 1.0, wind_speed=2.0, pressure_hpa=1013.0,
            precip_mm=0.0, sunshine_seconds_per_900s=0.0, hrt_temp=hrt_temp_grzana, dt=dt)
        d[k] = -(cieplo_kj_m2 * a_kontaktu_m2 * 1000.0 / dt)
    return d, i0, i1


# ------------------------------------------------------------------------------
# Metryki
# ------------------------------------------------------------------------------

def policz_metryki(d_true, d_snow_hat, i0, i1, prog, histereza=0.5, dt=DT_S):
    """RMSE/bias na oknie zdarzenia, opóźnienie detekcji, czas powrotu do
    zera, precision/recall detektora na CAŁEJ serii (zdarzenie vs tło)."""
    maska_zdarzenie = (d_true != 0.0)
    rmse = float(np.sqrt(np.mean((d_snow_hat[maska_zdarzenie] - d_true[maska_zdarzenie]) ** 2))) \
        if maska_zdarzenie.any() else float('nan')
    bias = float(np.mean(d_snow_hat[maska_zdarzenie] - d_true[maska_zdarzenie])) \
        if maska_zdarzenie.any() else float('nan')

    stan = detektor_zdarzen(d_snow_hat, prog=prog, histereza_wzgledna=histereza)

    opoznienie_s = float('nan')
    for k in range(i0, min(i1, len(stan))):
        if stan[k]:
            opoznienie_s = (k - i0) * dt
            break

    powrot_s = float('nan')
    if not np.isnan(opoznienie_s):
        for k in range(i1, len(stan)):
            if not stan[k]:
                powrot_s = (k - i1) * dt
                break

    tp = int(np.sum(stan & maska_zdarzenie))
    fp = int(np.sum(stan & ~maska_zdarzenie))
    fn = int(np.sum(~stan & maska_zdarzenie))
    precision = tp / (tp + fp) if (tp + fp) > 0 else float('nan')
    recall = tp / (tp + fn) if (tp + fn) > 0 else float('nan')

    return {
        'rmse_w': rmse, 'bias_w': bias, 'opoznienie_detekcji_s': opoznienie_s,
        'czas_powrotu_s': powrot_s, 'precision': precision, 'recall': recall,
        'wykryto': bool(not np.isnan(opoznienie_s)),
    }


def uruchom_scenariusz(df_tlo, d_true, i0, i1, a_zaniku=A_ZANIKU_WYBRANE, q_d=Q_D_WYBRANE,
                        r_hrt=None, r_mult=1.0, skala_wzmocnienia=1.0, a_kontaktu_mult=1.0):
    dt = DT_S
    delta_hrt, delta_crt = efekt_na_hrt_crt(d_true * a_kontaktu_mult, dt, skala_wzmocnienia=skala_wzmocnienia)

    df = df_tlo.copy()
    szum_dodatkowy = 0.0
    if r_mult != 1.0:
        szum_dodatkowy = np.random.default_rng(42).normal(
            0.0, np.sqrt(max(r_mult - 1.0, 0.0) * r_hrt), size=len(df))
    df['HRT'] = df['HRT'].to_numpy() + delta_hrt + szum_dodatkowy
    df['CRT'] = df['CRT'].to_numpy() + delta_crt

    wynik = uruchom_estymator(df, dt, q_stany=Q_STANY, q_d=q_d, r_hrt=r_hrt, a_zaniku=a_zaniku,
                               wspolczynnik_slonca=WSPOLCZYNNIK_SLONCA)
    okno_bazy = int(round(24 * 3600 / dt))
    baza = baza_sucha(wynik['d_hat'].to_numpy(), okno_bazy)
    d_snow_hat = wynik['d_hat'].to_numpy() - baza

    # próg z fragmentu PRZED zdarzeniem, PO rozgrzaniu filtru (czysta baza
    # sucha ustabilizowanego filtru, jak w kalibracji) - inaczej transient
    # startowy (x0=0, P0=I) zawyża próg absurdalnie (zmierzone: ~20000W vs
    # ~600W po ustaleniu).
    poczatek_bazy = min(ROZGRZANIE_PUNKTOW, max(i0 - 1, 0))
    prog = prog_z_kwantyla_bazy_suchej(d_snow_hat[poczatek_bazy:max(i0, poczatek_bazy + 1)], kwantyl=0.99)
    metryki = policz_metryki(d_true, d_snow_hat, i0, i1, prog, dt=dt)
    metryki['prog_w'] = prog
    return metryki


def main():
    print("Wczytywanie tła (suche dane urządzenia, ten sam log co kalibracja)...")
    df_pelne = wczytaj_dane_suche()
    df_tlo = najdluzszy_suchy_odcinek(df_pelne)
    print(f"Najdłuższy suchy odcinek: {len(df_tlo)} próbek "
          f"({len(df_tlo) * DT_S / 3600:.1f} h).")

    poza_testem = df_tlo['moc_w'] == 0.0
    r_hrt = float(np.var(np.diff(df_tlo.loc[poza_testem, 'HRT'])) / 2.0)
    print(f"R_HRT (ten odcinek) = {r_hrt:.5f} °C² (std={np.sqrt(r_hrt):.4f} °C)")

    n = len(df_tlo)
    wyniki = []

    # --- A) Skoki o różnej amplitudzie - minimalna wykrywalna amplituda ---
    print("\n=== A) Skoki (różne amplitudy) ===")
    amplitudy = [50, 100, 150, 200, 300, 500, 1000, 2000]
    for amp in amplitudy:
        d_true, i0, i1 = scenariusz_skok(n, DT_S, amp, czas_startu_h=30, czas_trwania_h=4)
        m = uruchom_scenariusz(df_tlo, d_true, i0, i1, r_hrt=r_hrt)
        m.update({'scenariusz': 'skok', 'amplituda_w': amp})
        wyniki.append(m)
        print(f"  amp={amp:5.0f}W: RMSE={m['rmse_w']:.1f}W bias={m['bias_w']:+.1f}W "
              f"wykryto={m['wykryto']} opoznienie={m['opoznienie_detekcji_s']}s "
              f"powrot={m['czas_powrotu_s']}s precyzja={m['precision']:.3f} recall={m['recall']:.3f}")

    # minimalna wykrywalna amplituda: najmniejsza z wykryto=True
    wykryte = [w for w in wyniki if w['scenariusz'] == 'skok' and w['wykryto']]
    min_wykrywalna = min((w['amplituda_w'] for w in wykryte), default=None)
    print(f"\nMinimalna wykrywalna amplituda skoku (4h, próg kwantyl 99% bazy): "
          f"{min_wykrywalna} W" if min_wykrywalna else "\nNIC nie wykryto nawet przy 2000W!")

    # --- B) Rampa ---
    print("\n=== B) Rampa (narastające zakłócenie) ===")
    d_true, i0, i1 = scenariusz_rampa(n, DT_S, amplituda_w=500, czas_startu_h=30,
                                       czas_narastania_h=6, czas_trwania_h=10)
    m = uruchom_scenariusz(df_tlo, d_true, i0, i1, r_hrt=r_hrt)
    m.update({'scenariusz': 'rampa', 'amplituda_w': 500})
    wyniki.append(m)
    print(f"  RMSE={m['rmse_w']:.1f}W bias={m['bias_w']:+.1f}W wykryto={m['wykryto']} "
          f"opoznienie={m['opoznienie_detekcji_s']}s")

    # --- C) Realistyczna śnieżyca (fizyczny model SnowClim) - słaba i silna ---
    for etykieta, precip_mmh, godziny in [('slaba_2mmh_3h', 2.0, 3), ('silna_8mmh_6h', 8.0, 6)]:
        print(f"\n=== C) Realistyczna śnieżyca SnowClim ({etykieta}, AT=-2°C) ===")
        t0 = time.time()
        precip_dt = precip_mmh / 3600.0 * DT_S
        d_true, i0, i1 = scenariusz_sniezyca_fizyczna(n, DT_S, czas_startu_h=30, czas_trwania_h=godziny,
                                                        precip_mm_dt=precip_dt)
        print(f"  (symulacja SnowClim: {time.time() - t0:.1f}s, "
              f"max|d_true|={np.max(np.abs(d_true)):.1f}W)")
        m = uruchom_scenariusz(df_tlo, d_true, i0, i1, r_hrt=r_hrt)
        m.update({'scenariusz': f'sniezyca_fizyczna_{etykieta}', 'amplituda_w': float(np.max(np.abs(d_true)))})
        wyniki.append(m)
        print(f"  RMSE={m['rmse_w']:.1f}W bias={m['bias_w']:+.1f}W wykryto={m['wykryto']} "
              f"precyzja={m['precision']:.3f} recall={m['recall']:.3f} "
              f"opoznienie={m['opoznienie_detekcji_s']}s powrot={m['czas_powrotu_s']}s")

    # --- D) Wrażliwość: niezgodność modelu (K_H błąd ±10/20%) ---
    print("\n=== D) Wrażliwość - niezgodność modelu (K_H prawdy vs filtru) ===")
    for skala in [0.8, 0.9, 1.0, 1.1, 1.2]:
        d_true, i0, i1 = scenariusz_skok(n, DT_S, 500, czas_startu_h=30, czas_trwania_h=4)
        m = uruchom_scenariusz(df_tlo, d_true, i0, i1, r_hrt=r_hrt, skala_wzmocnienia=skala)
        m.update({'scenariusz': f'mismatch_K_H_{skala:g}', 'amplituda_w': 500})
        wyniki.append(m)
        print(f"  K_H_prawda/K_H_filtr={skala:.1f}: RMSE={m['rmse_w']:.1f}W bias={m['bias_w']:+.1f}W "
              f"wykryto={m['wykryto']}")

    # --- E) Wrażliwość: poziom szumu pomiaru ---
    print("\n=== E) Wrażliwość - dodatkowy szum pomiaru HRT ===")
    for r_mult in [1.0, 2.0, 4.0, 8.0]:
        d_true, i0, i1 = scenariusz_skok(n, DT_S, 500, czas_startu_h=30, czas_trwania_h=4)
        m = uruchom_scenariusz(df_tlo, d_true, i0, i1, r_hrt=r_hrt, r_mult=r_mult)
        m.update({'scenariusz': f'szum_r_mult_{r_mult:g}', 'amplituda_w': 500})
        wyniki.append(m)
        print(f"  R_mult={r_mult:.1f}x: RMSE={m['rmse_w']:.1f}W bias={m['bias_w']:+.1f}W "
              f"wykryto={m['wykryto']}")

    # --- F) Wrażliwość: parametr śniegu (A_eff kontaktu ±20%) ---
    print("\n=== F) Wrażliwość - A_eff powierzchni kontaktu śniegu ±20% ===")
    for a_mult in [0.8, 1.0, 1.2]:
        d_true, i0, i1 = scenariusz_skok(n, DT_S, 500, czas_startu_h=30, czas_trwania_h=4)
        m = uruchom_scenariusz(df_tlo, d_true, i0, i1, r_hrt=r_hrt, a_kontaktu_mult=a_mult)
        m.update({'scenariusz': f'A_eff_mult_{a_mult:g}', 'amplituda_w': 500 * a_mult})
        wyniki.append(m)
        print(f"  A_eff x{a_mult:.1f} (efektywna amplituda {500 * a_mult:.0f}W): "
              f"RMSE={m['rmse_w']:.1f}W wykryto={m['wykryto']}")

    # --- G) Random walk (a=1.0) vs Gauss-Markov (a=0.995) ---
    print("\n=== G) Random walk vs Gauss-Markov, na wszystkich amplitudach skoku ===")
    for amp in amplitudy:
        d_true, i0, i1 = scenariusz_skok(n, DT_S, amp, czas_startu_h=30, czas_trwania_h=4)
        m_rw = uruchom_scenariusz(df_tlo, d_true, i0, i1, r_hrt=r_hrt, a_zaniku=1.0)
        m_gm = uruchom_scenariusz(df_tlo, d_true, i0, i1, r_hrt=r_hrt, a_zaniku=0.995)
        m_rw.update({'scenariusz': f'randomwalk_amp_{amp}', 'amplituda_w': amp})
        m_gm.update({'scenariusz': f'gaussmarkov_amp_{amp}', 'amplituda_w': amp})
        wyniki.append(m_rw)
        wyniki.append(m_gm)
        print(f"  amp={amp:5.0f}W: RW(a=1.0) RMSE={m_rw['rmse_w']:.1f}W wykryto={m_rw['wykryto']} | "
              f"GM(a=0.995) RMSE={m_gm['rmse_w']:.1f}W wykryto={m_gm['wykryto']}")

    tabela = pd.DataFrame(wyniki)
    sciezka = os.path.join(BASE_DIR, 'wyniki_testy_syntetyczne_sniegu.csv')
    tabela.to_csv(sciezka, index=False)
    print(f"\nZapisano: {sciezka}")


if __name__ == '__main__':
    main()
