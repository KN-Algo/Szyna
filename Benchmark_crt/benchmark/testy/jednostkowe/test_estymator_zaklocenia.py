"""
Filtr Kalmana na modelu rozszerzonym (zadanie B, RAPORT_snieg_zaklocenie.md).

Testy na SYNTETYCZNYCH danych (znane d_true wstrzyknięte ręcznie) - sprawdzają
samą MATEMATYKĘ filtru (czy odzyskuje zadane zakłócenie, czy nie halucynuje go
tam gdzie go nie ma, czy RTS spełnia swój podstawowy warunek brzegowy), nie
kalibrację na realnych danych (to osobny skrypt, kalibracja_estymatora_sniegu.py,
bo wymaga prawdziwego logu urządzenia i nie jest czymś, co ma biec przy każdym
`pytest`).
"""

import numpy as np
import pandas as pd
import pytest

from estymator_zaklocenia_sniegu import (
    autokorelacja, baza_sucha, detektor_zdarzen, prog_z_kwantyla_bazy_suchej,
    statystyka_ljung_box, uruchom_estymator, wygladzanie_rts_OFFLINE,
)
from model_stanowy_szyny import I_AT, I_MOC, I_SLONCE, MOC_ODNIESIENIA_W, zbuduj_model_stanowy


def _syntetyczny_df(n, dt, rng, d_true_w=None, szum_hrt_std=0.05, szum_crt_std=0.05):
    """
    Buduje syntetyczny df (AT/HRT/CRT/slonce_wejscie/moc_u) przepuszczając
    znane wejścia PRZEZ model bazowy (zbuduj_model_stanowy) + opcjonalne
    zakłócenie d_true_w [W] (tablica, jedna wartość na krok) dodane ręcznie do
    kanału grzania HRT - DOKŁADNIE jak robi to symulacja_fizyczna.py (patrz
    u_h_eff tam), tylko tu robimy to jawnie, bez przechodzenia przez cały
    SnowClim - test ma sprawdzać filtr, nie fizykę śniegu.
    """
    t = np.arange(n) * dt
    at = -5.0 + 4.0 * np.sin(2 * np.pi * t / 86400.0)
    slonce = np.clip(np.sin(2 * np.pi * (t - 21600.0) / 86400.0), 0.0, 1.0) * 0.3
    moc_u = np.where((np.arange(n) % 400) < 150, 0.6, 0.0)  # cykle grzania/przerwy

    model = zbuduj_model_stanowy(dt=dt)
    u_seria = np.column_stack([at, slonce, moc_u])
    if d_true_w is not None:
        u_h_eff = moc_u + np.asarray(d_true_w) / MOC_ODNIESIENIA_W
        u_seria_hrt = u_seria.copy()
        u_seria_hrt[:, I_MOC] = u_h_eff
        y_hrt, _ = model.symuluj(u_seria_hrt)
        y_crt, _ = model.symuluj(u_seria)  # d NIE dotyka CRT - osobna symulacja z czystym moc_u
        hrt_prawdziwe = y_hrt[:, 0]
        crt_prawdziwe = y_crt[:, 1]
    else:
        y, _ = model.symuluj(u_seria)
        hrt_prawdziwe = y[:, 0]
        crt_prawdziwe = y[:, 1]

    hrt = hrt_prawdziwe + rng.normal(0, szum_hrt_std, n)
    crt = crt_prawdziwe + rng.normal(0, szum_crt_std, n)
    return pd.DataFrame({'AT': at, 'slonce_wejscie': slonce, 'moc_u': moc_u,
                          'HRT': hrt, 'CRT': crt})


def test_filtr_bez_zaklocenia_nie_halucynuje_d():
    """Brak prawdziwego zakłócenia - d̂ ma oscylować blisko zera, nie dryfować."""
    rng = np.random.default_rng(42)
    dt = 10.0
    df = _syntetyczny_df(2000, dt, rng, d_true_w=None, szum_hrt_std=0.05)

    wynik = uruchom_estymator(df, dt, q_stany=1e-6, q_d=0.05, r_hrt=0.05 ** 2)

    # Po okresie przejściowym (filtr "rozgrzewa się") - sprawdzamy drugą połowę.
    druga_polowa = wynik['d_hat'].iloc[1000:]
    assert abs(druga_polowa.mean()) < 15.0, f"d̂ dryfuje bez przyczyny: średnia={druga_polowa.mean():.2f} W"


def test_filtr_odzyskuje_skokowe_zaklocenie():
    """
    Wstrzykujemy znany skok d_true = -300 W (połowa serii) - filtr MUSI go
    wykryć (ujemny, w okolicy prawdziwej wartości), nie przegapić.
    """
    rng = np.random.default_rng(7)
    dt = 10.0
    n = 3000
    d_true = np.zeros(n)
    d_true[1500:] = -300.0

    df = _syntetyczny_df(n, dt, rng, d_true_w=d_true, szum_hrt_std=0.05)
    wynik = uruchom_estymator(df, dt, q_stany=1e-6, q_d=0.3, r_hrt=0.05 ** 2)

    przed = wynik['d_hat'].iloc[1200:1500].mean()
    # "Po" - z pominięciem pierwszych ~200 kroków tuż po skoku (czas narastania filtru).
    po = wynik['d_hat'].iloc[1700:2000].mean()

    assert abs(przed) < 30.0, f"d̂ przed skokiem powinno być blisko zera, wyszło {przed:.1f} W"
    assert po < -150.0, f"d̂ po skoku powinno wykryć silne ujemne zakłócenie, wyszło {po:.1f} W"


def test_pomiar_crt_nie_psuje_estymacji_d():
    """Dodanie CRT jako drugiego pomiaru (mierz_crt=True) nie powinno istotnie
    pogorszyć wykrycia tego samego skoku d (d nie wpływa na CRT, ale CRT niesie
    informację o wspólnym stanie pogodowym - patrz test_obserwowalnosc w
    test_model_stanowy.py)."""
    rng = np.random.default_rng(7)
    dt = 10.0
    n = 3000
    d_true = np.zeros(n)
    d_true[1500:] = -300.0
    df = _syntetyczny_df(n, dt, rng, d_true_w=d_true, szum_hrt_std=0.05, szum_crt_std=0.05)

    wynik_hrt = uruchom_estymator(df, dt, q_stany=1e-6, q_d=0.3, r_hrt=0.05 ** 2)
    wynik_oba = uruchom_estymator(df, dt, q_stany=1e-6, q_d=0.3, r_hrt=0.05 ** 2,
                                   r_crt=0.05 ** 2, mierz_crt=True)

    po_hrt = wynik_hrt['d_hat'].iloc[1700:2000].mean()
    po_oba = wynik_oba['d_hat'].iloc[1700:2000].mean()
    assert po_oba < -150.0
    assert abs(po_oba - po_hrt) < 100.0, "dodanie CRT nie powinno drastycznie zmieniać estymaty d"


def test_autokorelacja_bialego_szumu_bliska_zera():
    rng = np.random.default_rng(1)
    bialy_szum = rng.normal(0, 1, 5000)
    r = autokorelacja(bialy_szum, np.arange(1, 11))
    assert np.all(np.abs(r) < 0.1), f"biały szum nie powinien mieć autokorelacji, wyszło max={np.max(np.abs(r)):.3f}"


def test_ljung_box_wykrywa_autokorelacje():
    """Seria z silną autokorelacją (AR(1), a=0.9) musi dać DUŻO wyższą
    statystykę Ljunga-Boxa niż biały szum tej samej długości."""
    rng = np.random.default_rng(2)
    n = 2000
    bialy = rng.normal(0, 1, n)
    ar1 = np.empty(n)
    ar1[0] = 0.0
    for k in range(1, n):
        ar1[k] = 0.9 * ar1[k - 1] + rng.normal(0, 1)

    lb_bialy, _ = statystyka_ljung_box(bialy, max_opoznienie=10)
    lb_ar1, _ = statystyka_ljung_box(ar1, max_opoznienie=10)
    assert lb_ar1 > lb_bialy * 10, "Ljung-Box powinien wyraźnie odróżnić AR(1) od białego szumu"


def test_baza_sucha_mediana_krocząca_jest_przyczynowa():
    """Baza w punkcie k nie może zależeć od wartości PO k - sprawdzone wprost:
    zmiana wartości daleko w przyszłości nie zmienia bazy we wcześniejszym punkcie."""
    d = np.zeros(100)
    d[50:] = 1000.0  # ogromna zmiana od połowy serii
    baza = baza_sucha(d, okno_punktow=20)
    assert baza[10] == 0.0, "baza na początku serii nie może 'widzieć' skoku z przyszłości"


def test_prog_z_kwantyla_monotoniczny():
    rng = np.random.default_rng(3)
    d_snow = rng.normal(0, 10, 5000)
    prog_luzny = prog_z_kwantyla_bazy_suchej(d_snow, kwantyl=0.90)
    prog_ostry = prog_z_kwantyla_bazy_suchej(d_snow, kwantyl=0.999)
    assert prog_ostry > prog_luzny, "wyższy kwantyl musi dać wyższy (bardziej konserwatywny) próg"


def test_detektor_histereza_nie_miga_na_granicy():
    """Wartość oscylująca TUŻ przy progu (bez histerezy włączałaby/wyłączała
    się co krok) - z histerezą ma zostać w jednym stanie dłużej."""
    prog = 100.0
    # Oscyluje między -105 i -95 - bez histerezy przełączałoby się co krok.
    d_snow = np.array([-105.0, -95.0, -105.0, -95.0, -105.0, -95.0] * 5)
    stan = detektor_zdarzen(d_snow, prog=prog, histereza_wzgledna=0.5)
    przelaczenia = np.sum(np.diff(stan.astype(int)) != 0)
    assert przelaczenia <= 2, f"histereza nie zadziałała, {przelaczenia} przełączeń na oscylującym sygnale"


def test_rts_rowny_filtrowi_na_koncu_serii():
    """
    Własność brzegowa RTS: w OSTATNIM kroku serii wygładzona estymata musi być
    DOKŁADNIE równa filtrowanej (nie ma niczego "w przyszłości" do wykorzystania
    jeszcze) - to jest matematyczna tożsamość wygładzania RTS, dobry test
    poprawności implementacji.
    """
    rng = np.random.default_rng(11)
    dt = 10.0
    n = 500
    df = _syntetyczny_df(n, dt, rng, d_true_w=None, szum_hrt_std=0.05)

    wynik_online = uruchom_estymator(df, dt, q_stany=1e-6, q_d=0.1, r_hrt=0.05 ** 2)
    wynik_rts = wygladzanie_rts_OFFLINE(df, dt, q_stany=1e-6, q_d=0.1, r_hrt=0.05 ** 2)

    assert wynik_rts['d_hat_rts'].iloc[-1] == pytest.approx(
        wynik_online['d_hat'].iloc[-1], abs=1e-9)
