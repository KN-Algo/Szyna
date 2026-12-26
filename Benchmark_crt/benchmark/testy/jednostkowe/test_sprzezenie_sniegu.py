"""
Sprzężenie zwrotne śnieg -> szyna (zadanie "śnieg jako zakłócenie",
RAPORT_snieg_zaklocenie.md, punkt 3).

Dwie grupy testów:
  1) WSTECZNA ZGODNOŚĆ - z SPRZEZENIE_SNIEGU_WLACZONE=False (domyślne) WSZYSTKO
     ma liczyć się dokładnie tak jak przed tą zmianą. To jest wymóg z briefu
     ("wszystkie dotychczasowe wyniki benchmarku mają wychodzić identycznie co
     do bitu"), zweryfikowany dwiema niezależnymi drogami: (a) bezpośrednio na
     rdzeniu modelu śniegu - gating kanału lodu musi się sprowadzać do STAREGO,
     bezwarunkowego zachowania; (b) na całej pętli symulacyjnej - HRT z
     uruchom_kontroler musi się zgadzać z NIEZALEŻNYM przeliczeniem przez
     model_stanowy_szyny (ten sam moduł zweryfikowany w test_model_stanowy.py),
     karmionym DOKŁADNIE tą samą, zwróconą tablicą mocy - to pokazuje, że
     sprzężenie fizycznie nie dotknęło toru grzania, gdy jest wyłączone.
  2) SENS FIZYCZNY PO WŁĄCZENIU - śnieg faktycznie chłodzi HRT (nie grzeje, nie
     jest obojętny), M >= 0 zawsze, brak śniegu/lodu => zero ciepła odebranego.
"""

import numpy as np
import pandas as pd
import pytest

import symulacja_fizyczna as sf
from model_stanowy_szyny import I_AT, I_HRT, I_MOC, I_SLONCE, zbuduj_model_stanowy
from snowclim_physical_model import (
    PROG_SWE_MIN_M, P_H_RAIL_CONTACT, P_NAPRAW_PODWOJNE_CIEPLO, P_Q_OPAD, PARAMS_SIZE,
    S_ICE_M, S_PACK_DENSITY, S_SWE_M, STATE_SIZE, _snowclim_update_core,
)


class _SterownikStaly:
    """Zwraca z góry zadany wzorzec mocy [%], cyklicznie - ignoruje row_data.
    Wystarczy do testów fizyki: nie testujemy tu logiki decyzyjnej żadnego
    algorytmu, tylko to, co fizyka robi z ZADANĄ mocą."""

    def __init__(self, wzorzec):
        self._wzorzec = list(wzorzec)
        self._i = 0

    def moc(self, row_data):
        p = self._wzorzec[self._i % len(self._wzorzec)]
        self._i += 1
        return p


def _zbuduj_df_pogodowy(n, dt, at_bazowe=-5.0, precip_mm_s=0.0):
    """Syntetyczna seria pogodowa - bez kolumny 'slonce_wejscie' (kanał
    słoneczny = 0), żeby krzyżowe porównanie z model_stanowy_szyny nie
    wymagało replikowania geometrii słońca (ta jest już osobno zweryfikowana
    w test_model_stanowy.py)."""
    t = np.arange(n) * dt
    at = at_bazowe + 3.0 * np.sin(2 * np.pi * t / 3600.0)
    return pd.DataFrame({
        'Timestamp': pd.date_range('2026-01-15 00:00', periods=n, freq=f'{dt}s'),
        'temperatura_powietrza_C': at,
        'punkt_rosy_C': at - 2.0,
        'wiatr_m_s': np.full(n, 2.0),
        'naslonecznienie_sekundy': np.zeros(n),
        'opad_mm': np.full(n, precip_mm_s),
    })


def _uruchom(df_1s, dt, wzorzec_mocy, flaga_sprzezenia):
    """Jedno pełne uruchomienie uruchom_kontroler z ustaloną flagą (monkeypatch
    modułowej stałej - czytana przy KAŻDYM wywołaniu uruchom_kontroler, więc
    podmiana atrybutu modułu przed wywołaniem wystarcza, bez przeładowania
    modułu czy zmiennych środowiskowych)."""
    stary = sf.SPRZEZENIE_SNIEGU_WLACZONE
    sf.SPRZEZENIE_SNIEGU_WLACZONE = flaga_sprzezenia
    try:
        A_wd, B_wd, C_wd, D_wd, A_hd, B_hd, C_hd, D_hd, punkty_opoznienia = sf.przygotuj_modele_stanowe(dt=dt)
        hrt_weather_all = sf.wylicz_skladowa_pogodowa(
            df_1s['temperatura_powietrza_C'].to_numpy(), A_wd, B_wd, C_wd, D_wd, dt)
        controller = _SterownikStaly(wzorzec_mocy)
        df_hist, stats, _, moc_pct = sf.uruchom_kontroler(
            'test_stub', controller, 'moc', df_1s, hrt_weather_all,
            A_hd, B_hd, C_hd, D_hd, punkty_opoznienia, dt=dt, print_progress=False,
        )
        return df_hist, stats, moc_pct
    finally:
        sf.SPRZEZENIE_SNIEGU_WLACZONE = stary


# ==========================================================================
# 1) WSTECZNA ZGODNOŚĆ
# ==========================================================================

def test_gating_lodu_sprowadza_sie_do_starego_zachowania_gdy_flaga_wylaczona():
    """
    Test bezpośrednio na rdzeniu modelu śniegu (bez przechodzenia przez całą
    symulację) - scenariusz zaprojektowany, żeby WYMUSIĆ współistnienie lodu i
    śniegu (ice_m>0 oraz swe_m>0 jednocześnie), bo to JEDYNY przypadek, w
    którym stara i nowa logika mogłyby się różnić.

    Z flagą WYŁĄCZONĄ oczekujemy: lód topi się TAK SAMO niezależnie od tego,
    czy jest już śnieg (stary, bezwarunkowy wzór). Z flagą WŁĄCZONĄ: lód
    przestaje topić się, gdy jest śnieg (poprawka aktywna).
    """
    params = np.zeros(PARAMS_SIZE)
    params[P_H_RAIL_CONTACT] = 0.01
    hrt_temp = 10.0
    dt = 10.0

    def krok(swe_poczatkowe, flaga_naprawy):
        state = np.zeros(STATE_SIZE)
        state[S_ICE_M] = 0.01  # 10 mm wody w lodzie na start
        state[S_SWE_M] = swe_poczatkowe
        state[S_PACK_DENSITY] = 250.0  # gęstość domyślna - inaczej dzielenie przez 0 w kaskadzie
        p = params.copy()
        p[P_NAPRAW_PODWOJNE_CIEPLO] = 1.0 if flaga_naprawy else 0.0
        _snowclim_update_core(state, p, 15, 12.0, -3.0, -5.0, 0.0, 1009.0,
                               0.0, 0.0, hrt_temp, dt)
        return state[S_ICE_M]

    ice_bez_sniegu_flaga_off = krok(0.0, False)
    ice_ze_sniegiem_flaga_off = krok(0.05, False)
    assert ice_bez_sniegu_flaga_off == pytest.approx(ice_ze_sniegiem_flaga_off, abs=1e-15), (
        "Z flagą wyłączoną lód musi topić się identycznie niezależnie od obecności "
        "śniegu - to jest stare, bezwarunkowe zachowanie sprzed poprawki."
    )
    assert ice_bez_sniegu_flaga_off < 0.01, "lód powinien się realnie topić w tym scenariuszu"

    ice_bez_sniegu_flaga_on = krok(0.0, True)
    ice_ze_sniegiem_flaga_on = krok(0.05, True)
    assert ice_bez_sniegu_flaga_on < 0.01, "bez śniegu poprawka nie powinna niczego zmieniać"
    assert ice_ze_sniegiem_flaga_on == pytest.approx(0.01), (
        "Z włączoną poprawką lód NIE powinien topić się, gdy leży pod nim śnieg "
        "(żeby nie liczyć tego samego h_rail_contact dwa razy)."
    )


def test_prog_pylu_sniezowego_odcina_g_rail_tylko_z_flaga():
    """
    Znalezisko podczas pisania testów: regresja Jenningsa (podział opadu na
    śnieg/deszcz) nigdy nie daje dokładnie zera, więc nawet śladowy opad w
    ciepłej pogodzie tworzy mikroskopijną warstewkę (swe_m > 0, rzędu 1e-9 m) -
    bez progu g_rail naliczałby się tak, jakby leżała gruba pokrywa. Test
    sprawdza, że próg PROG_SWE_MIN_M odcina g_rail dla takiego "pyłu" TYLKO
    gdy poprawka jest włączona; z flagą wyłączoną - stare zachowanie (g_rail
    nalicza się niezależnie od ilości śniegu, jak przed tym zadaniem).
    """
    params = np.zeros(PARAMS_SIZE)
    params[P_H_RAIL_CONTACT] = 0.01
    hrt_temp = 10.0
    dt = 10.0
    pyl_m = PROG_SWE_MIN_M / 10.0       # wyraźnie poniżej progu
    gruba_pokrywa_m = PROG_SWE_MIN_M * 50.0  # wyraźnie powyżej progu

    def cieplo_odebrane(swe_m, flaga_naprawy):
        state = np.zeros(STATE_SIZE)
        state[S_SWE_M] = swe_m
        state[S_PACK_DENSITY] = 250.0
        p = params.copy()
        p[P_NAPRAW_PODWOJNE_CIEPLO] = 1.0 if flaga_naprawy else 0.0
        _, _, cieplo = _snowclim_update_core(
            state, p, 15, 12.0, -3.0, -5.0, 0.0, 1009.0, 0.0, 0.0, hrt_temp, dt)
        return cieplo

    oczekiwane_g_rail = 0.01 * hrt_temp * dt  # h_rail_contact * HRT * dt

    assert cieplo_odebrane(pyl_m, flaga_naprawy=False) == pytest.approx(oczekiwane_g_rail), (
        "z flagą wyłączoną pył śnieżny MUSI nadal grzać pełnym strumieniem - stare zachowanie"
    )
    assert cieplo_odebrane(pyl_m, flaga_naprawy=True) == pytest.approx(0.0, abs=1e-15), (
        "z flagą włączoną pył poniżej progu nie powinien odbierać ciepła szynie"
    )
    assert cieplo_odebrane(gruba_pokrywa_m, flaga_naprawy=True) == pytest.approx(oczekiwane_g_rail), (
        "powyżej progu strumień ma działać normalnie nawet z włączoną flagą"
    )


def test_cieplo_odebrane_nie_przekracza_energii_gdy_pokrywa_znika_w_kroku():
    """
    Scenariusz pesymistyczny (duże h_rail_contact): strumień g_rail w jednym
    kroku jest większy niż energia potrzebna do stopienia całej cienkiej
    pokrywy. Z flagą: szyna oddaje tylko tyle, ile śnieg faktycznie przyjął
    (reszta nie ma czego topić). Bez flagi: stare zachowanie - cały g_rail.
    """
    params = np.zeros(PARAMS_SIZE)
    params[P_H_RAIL_CONTACT] = sf.SNIEG_H_KONTAKTU_PESYMISTYCZNY
    hrt_temp, dt = 20.0, 10.0
    g_rail = sf.SNIEG_H_KONTAKTU_PESYMISTYCZNY * hrt_temp * dt
    swe_cienka = PROG_SWE_MIN_M * 1.2  # ~40 kJ/m² do stopienia, g_rail = 80 kJ/m²

    def krok(flaga_naprawy):
        state = np.zeros(STATE_SIZE)
        state[S_SWE_M] = swe_cienka
        state[S_PACK_DENSITY] = 250.0
        p = params.copy()
        p[P_NAPRAW_PODWOJNE_CIEPLO] = 1.0 if flaga_naprawy else 0.0
        _, _, cieplo = _snowclim_update_core(
            state, p, 15, 12.0, -3.0, -5.0, 0.0, 1009.0, 0.0, 0.0, hrt_temp, dt)
        return cieplo, state[S_SWE_M]

    cieplo_off, _ = krok(False)
    cieplo_on, swe_po = krok(True)
    assert cieplo_off == pytest.approx(g_rail), "bez flagi - stare zachowanie, pełny g_rail"
    assert swe_po == 0.0, "scenariusz ma stopić całą pokrywę w jednym kroku"
    assert 0.0 < cieplo_on < 0.75 * g_rail, (
        "z flagą szyna nie może oddać więcej, niż śnieg przyjął przed zniknięciem"
    )


def test_zawartosc_zimna_ograniczona_temperatura_powietrza():
    """
    Audyt 2026-12-04: cienka pokrywa (1 mm w.e.) + długa, mroźna noc z
    ujemnym bilansem. Z flagą: implikowana temperatura pokrywy
    cc / (rho_w * c_i * SWE) nie może spaść poniżej temperatury powietrza
    (odpowiednik korekty niestabilności z pySnowClim). Bez flagi: stare
    zachowanie - cc rośnie bez ograniczenia (dokumentujemy, że błąd istniał).
    """
    import snowclim_physical_model as M
    at, dt = -6.0, 60.0

    def noc(flaga):
        m = M.SnowClimPhysicalModel(latitude_deg=51.1, h_rail_contact=0.01, napraw_podwojne_cieplo=flaga)
        s, p = m._state, m._params
        for k in range(60):  # 1 h opadu 1 mm/h
            M._snowclim_update_core(s, p, 15, 0.0, -2.0, -3.0, 2.0, 1009.0, 1.0 / 60.0, 0.0, 0.0, dt)
        for k in range(12 * 60):  # 12 h nocy bez opadu, szyna 0 °C
            M._snowclim_update_core(s, p, 15, 0.0, at, at - 2.0, 2.0, 1009.0, 0.0, 0.0, 0.0, dt)
        return s[M.S_PACK_CC] / (M.WATERDENS * M.CI * s[M.S_SWE_M])

    assert noc(True) >= at - 1e-9, "z flagą pokrywa nie może być zimniejsza od powietrza"
    assert noc(False) < -100.0, "bez flagi stare (niefizyczne) zachowanie - zostawione dla zgodności wstecznej"


def test_h_kontaktu_nominalne_bez_sprzezenia():
    """Zgodność wsteczna: bez sprzężenia (i bez nadpisania env) h_rail_contact
    musi zostać starą wartością domyślną modelu SnowClim."""
    import os
    if sf.SPRZEZENIE_SNIEGU_WLACZONE or os.environ.get('SZYNA_SNIEG_H_KONTAKTU', '').strip():
        pytest.skip("test dotyczy wyłącznie konfiguracji domyślnej")
    assert sf.SNIEG_H_KONTAKTU == sf.SNIEG_H_KONTAKTU_NOMINALNY == 0.01


@pytest.mark.parametrize('dt', [1.0, 10.0])
def test_hrt_bez_sprzezenia_zgadza_sie_z_modelem_stanowym(dt):
    """
    Pełna pętla uruchom_kontroler, flaga WYŁĄCZONA (domyślna) - HRT musi
    pokrywać się z niezależnym przeliczeniem przez model_stanowy_szyny
    (już zweryfikowany osobno w test_model_stanowy.py), karmionym DOKŁADNIE tą
    samą, zwróconą tablicą mocy. To dowód, że śnieg (mimo że fizycznie w tym
    scenariuszu aktywnie narasta i topnieje w tle) NIE dotyka toru grzania,
    gdy sprzężenie jest wyłączone - dokładnie wymóg wstecznej zgodności z briefu.
    """
    n = 1200
    df_1s = _zbuduj_df_pogodowy(n, dt, at_bazowe=-4.0, precip_mm_s=0.0005)
    wzorzec = [0.0, 20.0, 55.0, 100.0, 80.0, 0.0, 0.0, 40.0]

    df_hist, stats, moc_pct = _uruchom(df_1s, dt, wzorzec, flaga_sprzezenia=False)

    assert stats['sprzezenie_sniegu_aktywne'] == 0
    # Śnieg realnie narasta w tym oknie (sanity - scenariusz faktycznie testuje coś).
    assert df_hist['Snieg_mm'].max() > 0.0

    model = zbuduj_model_stanowy(dt=dt)
    u_seria = np.zeros((n, 3))
    u_seria[:, I_AT] = df_1s['temperatura_powietrza_C'].to_numpy()
    u_seria[:, I_SLONCE] = 0.0
    u_seria[:, I_MOC] = moc_pct / 100.0
    y_oczekiwane, _ = model.symuluj(u_seria)

    assert np.allclose(df_hist['HRT'].to_numpy(), y_oczekiwane[:, I_HRT], atol=1e-9), (
        "HRT z pełnej symulacji rozjechało się z niezależnym przeliczeniem "
        "przez model_stanowy_szyny - sprzężenie śniegu wyciekło na tor grzania "
        "mimo wyłączonej flagi."
    )


# ==========================================================================
# 2) SENS FIZYCZNY PO WŁĄCZENIU
# ==========================================================================

def test_sprzezenie_wlaczone_chlodzi_hrt_nie_grzeje():
    """Ten sam scenariusz śnieżny, z i bez sprzężenia - HRT ŚREDNIO musi być
    niższe (lub co najwyżej równe) z włączonym sprzężeniem, nigdy wyższe."""
    n = 2000
    dt = 10.0
    df_1s = _zbuduj_df_pogodowy(n, dt, at_bazowe=-6.0, precip_mm_s=0.001)
    wzorzec = [30.0, 60.0, 90.0, 60.0, 30.0, 0.0]

    df_wylaczone, _, _ = _uruchom(df_1s, dt, wzorzec, flaga_sprzezenia=False)
    df_wlaczone, stats_on, _ = _uruchom(df_1s, dt, wzorzec, flaga_sprzezenia=True)

    assert stats_on['sprzezenie_sniegu_aktywne'] == 1
    assert stats_on['energia_zabrana_sniegowi_kwh'] > 0.0
    assert df_wlaczone['HRT'].mean() <= df_wylaczone['HRT'].mean() + 1e-9, (
        "Sprzężenie włączone ociepliło HRT zamiast je chłodzić - fizycznie błędny kierunek."
    )
    # Efekt ma być REALNY, nie szum zaokrągleń.
    assert df_wylaczone['HRT'].mean() - df_wlaczone['HRT'].mean() > 1e-6


def test_brak_sniegu_i_lodu_zero_ciepla_odebranego():
    """BEZ opadu w ogóle (nie tylko ciepło) - precip_m zawsze dokładnie 0, więc
    swe_m zostaje dokładnie 0 (nie tylko "bliskie zeru": przy AT dodatnim
    ułamek śniegu z regresji Jenningsa jest bliski zeru, ale NIGDY dokładnie
    zero - z niezerowym opadem śladowy swe_m by powstał i g_rail i tak by się
    naliczał co krok, co właśnie tu chcemy wykluczyć). Zero śniegu i zero lodu
    => energia_zabrana_sniegowi_kwh musi wyjść dokładnie 0, nawet z włączonym
    sprzężeniem."""
    n = 500
    dt = 10.0
    df_1s = _zbuduj_df_pogodowy(n, dt, at_bazowe=12.0, precip_mm_s=0.0)
    _, stats, _ = _uruchom(df_1s, dt, [40.0, 60.0], flaga_sprzezenia=True)
    assert stats['energia_zabrana_sniegowi_kwh'] == pytest.approx(0.0, abs=1e-12)


def test_masa_sniegu_nigdy_ujemna():
    """Niezmiennik bilansu masy (brief C1): M >= 0 zawsze, z włączonym
    sprzężeniem, na dłuższym, zmiennym w czasie oknie (ocieplenia i ochłodzenia
    na przemian, żeby śnieg naprzemiennie rósł i topniał)."""
    n = 5000
    dt = 10.0
    df_1s = _zbuduj_df_pogodowy(n, dt, at_bazowe=-3.0, precip_mm_s=0.0008)
    # Naprzemienne fale ciepła/zimna ponad bazowy dobowy cykl z _zbuduj_df_pogodowy.
    fala = 6.0 * np.sin(2 * np.pi * np.arange(n) * dt / (6 * 3600.0))
    df_1s['temperatura_powietrza_C'] = df_1s['temperatura_powietrza_C'].to_numpy() + fala
    df_1s['punkt_rosy_C'] = df_1s['temperatura_powietrza_C'] - 2.0

    df_hist, _, _ = _uruchom(df_1s, dt, [0.0, 50.0, 100.0], flaga_sprzezenia=True)

    assert (df_hist['Snieg_mm'] >= -1e-9).all()
    assert (df_hist['Lod_mm'] >= -1e-9).all()


def test_model_opadu_100_w_m2_na_mm_h():
    """
    Model 'opad' (2026-12-04): spadający śnieg odbiera szynie dokładnie
    100 W/m² na każdy mm/h opadu śniegu (w.e.), gdy HRT > 0, i nic, gdy szyna
    jest zimna. Mroźne powietrze -> Jennings psnow ~ 1, więc opad = opad śniegu.
    h = 0, żeby izolować człon opadu.
    """
    dt = 3600.0
    params = np.zeros(PARAMS_SIZE)
    params[P_NAPRAW_PODWOJNE_CIEPLO] = 1.0
    params[P_Q_OPAD] = sf.SNIEG_Q_OPAD_W_M2_NA_MM_H * 3600.0 / 1e-3 / 1000.0
    opad_mm = 2.0  # 2 mm w.e. w godzinę = 2 mm/h

    def krok(hrt):
        state = np.zeros(STATE_SIZE)
        state[S_PACK_DENSITY] = 250.0
        _, _, cieplo = _snowclim_update_core(
            state, params, 15, 3.0, -8.0, -10.0, 0.0, 1009.0, opad_mm, 0.0, hrt, dt)
        return cieplo

    moc_w_m2 = krok(5.0) * 1000.0 / dt
    assert moc_w_m2 == pytest.approx(100.0 * opad_mm, rel=1e-3)
    assert krok(-1.0) == 0.0, "zimna szyna nie oddaje ciepła spadającemu śniegowi"


def test_model_opadu_tylko_przy_wlaczonym_sprzezeniu():
    """Bez sprzężenia (konfiguracja domyślna) model musi zostać stary ('h',
    q = 0, A = 0,8 m²) - stare wyniki bit-identyczne."""
    import os
    if sf.SPRZEZENIE_SNIEGU_WLACZONE or os.environ.get('SZYNA_SNIEG_MODEL', '').strip() \
            or os.environ.get('SZYNA_SNIEG_A_KONTAKTU_M2', '').strip():
        pytest.skip("test dotyczy wyłącznie konfiguracji domyślnej")
    assert sf.SNIEG_MODEL == 'h'
    assert sf.SNIEG_Q_OPAD_KJ_M2_NA_M == 0.0
    assert sf.SNIEG_POWIERZCHNIA_KONTAKTU_M2 == 0.8
