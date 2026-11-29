"""
Czy model stanowy liczy TO SAMO co symulator?

To jest warunek wstępny całego zadania o śniegu jako zakłóceniu: estymator
Kalmana ma pracować na modelu identycznym z "rośliną". Gdyby model stanowy
różnił się od symulatora choćby systematycznie o ułamek stopnia, estymator
zinterpretowałby tę różnicę jako zakłócenie - czyli jako "śnieg", którego nie
ma. Dlatego tolerancje są tu zaciśnięte do poziomu błędu maszynowego, a nie
"inżynierskiego".
"""

import numpy as np
import pytest

import symulacja_fizyczna as sf
from model_stanowy_szyny import (
    I_AT, I_CRT, I_HRT, I_MOC, I_SLONCE, MOC_ODNIESIENIA_W,
    rozszerz_o_zaklocenie, rzad_obserwowalnosci, zbuduj_model_stanowy,
)

KROKI_DT = [1.0, 10.0]


def _wejscia_testowe(n=4000, dt=10.0):
    """
    Deterministyczna, ale bogata seria wejść: dobowy przebieg temperatury,
    dzienny przebieg słońca i moc włączana/wyłączana skokami o różnej długości.
    Chodzi o pobudzenie wszystkich stałych czasowych, nie o realizm pogody.
    """
    t = np.arange(n) * dt
    at = -8.0 + 9.0 * np.sin(2 * np.pi * t / 86400.0) + 1.5 * np.sin(2 * np.pi * t / 3600.0)
    slonce = np.clip(np.sin(2 * np.pi * (t - 21600.0) / 86400.0), 0.0, 1.0)

    moc = np.zeros(n)
    moc[int(0.05 * n):int(0.25 * n)] = 1.0      # długi skok - stała czasowa wolna
    moc[int(0.35 * n):int(0.37 * n)] = 1.0      # krótki impuls - dynamika szybka
    moc[int(0.50 * n):int(0.80 * n)] = 0.6      # moc pośrednia

    u_seria = np.empty((n, 3))
    u_seria[:, I_AT] = at
    u_seria[:, I_SLONCE] = slonce
    u_seria[:, I_MOC] = moc
    return u_seria


def _odpowiedz_symulatora(u_seria, dt):
    """
    Liczy HRT i CRT DOKŁADNIE tą drogą co symulacja_fizyczna.uruchom_kontroler:
    pogoda i słońce wektorowo (dlsim), grzanie rekurencyjnie w pętli, z wyjściem
    z JUŻ zaktualizowanego stanu.
    """
    at = u_seria[:, I_AT]
    slonce = u_seria[:, I_SLONCE]
    moc_u = u_seria[:, I_MOC]

    A_wd, B_wd, C_wd, D_wd, A_hd, B_hd, C_hd, D_hd, _ = sf.przygotuj_modele_stanowe(dt=dt)
    pogoda = sf.wylicz_skladowa_pogodowa(at, A_wd, B_wd, C_wd, D_wd, dt)

    slonce_h, slonce_c = sf.wylicz_skladowe_slonca(slonce, dt)
    slonce_h = slonce_h * sf.WSPOLCZYNNIK_SLONCA_ZIMA
    slonce_c = slonce_c * sf.WSPOLCZYNNIK_SLONCA_ZIMA

    from scipy import signal
    sys_ch = signal.tf2ss(sf.TF_CRT_HEATING.num, sf.TF_CRT_HEATING.den)
    A_chd, B_chd, C_chd, D_chd, _ = signal.cont2discrete(sys_ch, dt, method='zoh')

    x_h = np.zeros((A_hd.shape[0], 1))
    x_ch = np.zeros((A_chd.shape[0], 1))
    hrt = np.empty(len(u_seria))
    crt = np.empty(len(u_seria))

    for k, u in enumerate(moc_u):
        x_h = A_hd @ x_h + B_hd * u
        grzanie_hrt = float((C_hd @ x_h + D_hd * u)[0, 0])
        x_ch = A_chd @ x_ch + B_chd * u
        grzanie_crt = float((C_chd @ x_ch + D_chd * u)[0, 0])
        hrt[k] = pogoda[k] + slonce_h[k] + grzanie_hrt
        crt[k] = pogoda[k] + slonce_c[k] + grzanie_crt

    return np.column_stack([hrt, crt])


@pytest.mark.parametrize('dt', KROKI_DT)
def test_model_stanowy_odtwarza_symulator(dt):
    """Oba zapisy tego samego modelu muszą dać ten sam przebieg HRT i CRT."""
    u_seria = _wejscia_testowe(n=4000, dt=dt)

    y_ss, _ = zbuduj_model_stanowy(dt=dt).symuluj(u_seria)
    y_sym = _odpowiedz_symulatora(u_seria, dt)

    # Tolerancja na poziomie błędu zaokrągleń, nie "inżynierskim" - patrz docstring modułu.
    assert np.allclose(y_ss, y_sym, rtol=0, atol=1e-9), (
        f"Największa różnica HRT: {np.max(np.abs(y_ss[:, I_HRT] - y_sym[:, I_HRT])):.3e} °C, "
        f"CRT: {np.max(np.abs(y_ss[:, I_CRT] - y_sym[:, I_CRT])):.3e} °C"
    )


def test_wzmocnienia_statyczne_zgodne_z_transmitancjami():
    """
    Sanity check na wartościach, nie na strukturze: wzmocnienie statyczne modelu
    stanowego musi wyjść równe K z transmitancji. To łapie pomyłki w składaniu
    macierzy (zły odczep, zgubiony mnożnik słońca), których test równoważności
    sam by nie wychwycił, gdyby oba zapisy były pomylone tak samo.
    """
    model = zbuduj_model_stanowy(dt=10.0)
    n = model.n_stanow
    wzm = model.C @ np.linalg.solve(np.eye(n) - model.A, model.B) + model.D

    assert wzm[I_HRT, I_AT] == pytest.approx(sf.K_W, rel=1e-9)
    assert wzm[I_CRT, I_AT] == pytest.approx(sf.K_W, rel=1e-9)
    assert wzm[I_HRT, I_MOC] == pytest.approx(sf.K_H, rel=1e-9)
    assert wzm[I_CRT, I_MOC] == pytest.approx(sf.K_H_CRT, rel=1e-9)
    assert wzm[I_HRT, I_SLONCE] == pytest.approx(sf.K_S_HRT * sf.WSPOLCZYNNIK_SLONCA_ZIMA, rel=1e-9)
    assert wzm[I_CRT, I_SLONCE] == pytest.approx(sf.K_S_CRT * sf.WSPOLCZYNNIK_SLONCA_ZIMA, rel=1e-9)


def test_wzmocnienie_mocy_niezerowe():
    """G_P(z=1) != 0 - warunek konieczny obserwowalności zakłócenia wejściowego."""
    model = zbuduj_model_stanowy(dt=10.0)
    n = model.n_stanow
    wzm = model.C @ np.linalg.solve(np.eye(n) - model.A, model.B) + model.D
    assert abs(wzm[I_HRT, I_MOC]) > 1.0


def test_model_rozszerzony_z_zerowym_zaklocenim_rowna_sie_bazowemu():
    """
    Z d = 0 model rozszerzony musi dać dokładnie to samo co bazowy. Gdyby nie
    dawał, to znaczyłoby, że samo dołożenie stanu zakłócenia zmienia fizykę -
    czyli że wsteczna zgodność jest złamana u źródła.
    """
    dt = 10.0
    u_seria = _wejscia_testowe(n=2000, dt=dt)
    bazowy = zbuduj_model_stanowy(dt=dt)
    rozszerzony = rozszerz_o_zaklocenie(bazowy)

    y_baz, _ = bazowy.symuluj(u_seria)
    y_roz, _ = rozszerzony.symuluj(u_seria, x0=np.zeros(rozszerzony.n_stanow))

    assert np.allclose(y_baz, y_roz, rtol=0, atol=1e-12)


def test_zaklocenie_dziala_jak_ujemna_moc_i_tylko_na_hrt():
    """
    Sens fizyczny: d = -X W ma dać ten sam skutek na HRT co zmniejszenie mocy
    grzania o X W. I - zgodnie z ustaleniem - nie ma ruszać CRT.
    """
    dt = 10.0
    n = 3000
    u_seria = _wejscia_testowe(n=n, dt=dt)
    u_seria[:, I_MOC] = 0.0  # izolujemy sam efekt zakłócenia

    model = rozszerz_o_zaklocenie(zbuduj_model_stanowy(dt=dt))
    d_waty = -400.0
    x0 = np.zeros(model.n_stanow)
    x0[-1] = d_waty
    # d jest stanem o dynamice błądzenia losowego (a=1), więc bez szumu trzyma wartość.
    y_d, _ = model.symuluj(u_seria, x0=x0)
    y_bez_d, _ = model.symuluj(u_seria, x0=np.zeros(model.n_stanow))

    # Odpowiednik przez moc: u = d / MOC_ODNIESIENIA_W na modelu bazowym.
    bazowy = zbuduj_model_stanowy(dt=dt)
    y_bez_mocy, _ = bazowy.symuluj(u_seria)
    u_rown = u_seria.copy()
    u_rown[:, I_MOC] = d_waty / MOC_ODNIESIENIA_W
    y_u, _ = bazowy.symuluj(u_rown)

    # Porównujemy PRZYROSTY względem wariantu bez pobudzenia - samo CRT jest
    # niezerowe od pogody i słońca, więc jego wartość bezwzględna nic nie mówi.
    efekt_d = y_d - y_bez_d
    efekt_mocy = y_u - y_bez_mocy

    assert np.allclose(efekt_d[:, I_HRT], efekt_mocy[:, I_HRT], rtol=0, atol=1e-9)
    assert np.max(np.abs(efekt_d[:, I_HRT])) > 1.0, "zakłócenie -400 W powinno realnie ruszyć HRT"
    # CRT: przez moc by się ruszyło (kanał G_HC), przez d nie.
    assert np.max(np.abs(efekt_d[:, I_CRT])) < 1e-12
    assert np.max(np.abs(efekt_mocy[:, I_CRT])) > 1e-3


def test_obserwowalnosc_modelu_rozszerzonego():
    """
    Przy pomiarze samego HRT model rozszerzony musi być obserwowalny - inaczej
    filtr Kalmana nie rozdzieli zakłócenia od stanu. Sprawdzamy też, czy
    dołożenie CRT jako drugiego pomiaru coś zmienia.
    """
    model = rozszerz_o_zaklocenie(zbuduj_model_stanowy(dt=10.0))

    rzad_hrt = rzad_obserwowalnosci(model, wiersze_wyjsc=[I_HRT])
    rzad_oba = rzad_obserwowalnosci(model, wiersze_wyjsc=None)

    # Z samego HRT nie widać kanału słonecznego CRT ani kanału grzania CRT -
    # one nie wpływają na HRT. To jest OCZEKIWANE, nie błąd: te stany są
    # nieobserwowalne, ale i nieistotne dla estymacji d.
    assert rzad_oba > rzad_hrt, (
        f"CRT nic nie wnosi do obserwowalności (rząd {rzad_hrt} -> {rzad_oba}) "
        f"- sprawdź, czy kanały CRT są poprawnie podpięte."
    )
    assert rzad_oba == model.n_stanow, (
        f"Model rozszerzony nieobserwowalny nawet z obu pomiarów: "
        f"rząd {rzad_oba} < {model.n_stanow} stanów."
    )
