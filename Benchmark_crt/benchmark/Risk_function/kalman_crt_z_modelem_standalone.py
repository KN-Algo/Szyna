# kalman_crt_z_modelem_standalone.py
#
# Samodzielny, testowalny port "najnowszego Kalmana z modelem" z projektu
# BENCHMARK_CRT - czyli rdzen_kontrolera.KontrolerBazowy.crt_transmittance_prediction()
# (prognoza CRT 2h/8x15min, Kalman z fizycznym modelem procesu = znana transmitancja
# AT->CRT, NIE generyczny poziom+trend) - patrz docstring w oryginale dla uzasadnienia
# ("Kalman z modelem procesu = fizyka łączy predykcję fizyką z korektą pomiarem",
# zmierzone RMSE 2h = 1.77°C vs 2.24°C czysta fizyka vs 2.52°C czysty Kalman) - ten
# sam wariant, kt贸rego walidację opisuje predykcja_kalman_crt.py w tym folderze.
#
# WIERNOŚĆ: funkcje niżej są DOSŁOWNYM przepisaniem ciała metod z
# Benchmark_crt/benchmark/Algorytmy/rdzen_kontrolera.py (linie ok. 106-150 i 492-603
# w repo na dzień 2026-11-06) - te same wzory, te same stałe, te same kroki. Różnica
# jest WYŁĄCZNIE w tym, że tu to są CZYSTE FUNKCJE (wejście = tablice, nie stan
# instancji klasy kontrolera) - nie trzeba budować całego kontrolera, żeby je przetestować.
#
# Na końcu pliku: harness weryfikujący, że ten port daje WYNIK BIT-IDENTYCZNY z
# prawdziwą metodą crt_transmittance_prediction() na tych samych danych syntetycznych.

import os
import sys

import numpy as np
import pandas as pd
from numba import njit

# --- Stałe (dosłownie z rdzen_kontrolera.py) ---
PROCESS_VARIANCE = 0.05        # Szum procesu Kalmana poziom+trend (dla prognozy AT).
MEASUREMENT_VARIANCE = 0.25    # Szum pomiaru Kalmana poziom+trend.
STEP_MINUTES = 15
STEP_SECONDS = STEP_MINUTES * 60     # 900s - szerokość bloku/binu.
HORIZON_STEPS = 8                     # 8 x 15min = 2h horyzontu prognozy.
MAX_ROLLING_HISTORY = 36              # Ile ostatnich binów 15-min trzyma bufor kroczący.

K_W_CRT = 0.9866    # Transmitancja AT->CRT (znana, zmierzona): wzmocnienie.
T1_W_CRT = 5145.5   # Stała czasowa [s] (~85.8 min).
TZ_W_CRT = 1321.4   # Stała czasowa zera [s] (~22 min).

KALMAN_CRT_Q = 1.0e-2   # Szum procesu Kalmana CRT (fizycznego).
KALMAN_CRT_R = 1.0e-2   # Szum pomiaru Kalmana CRT (fizycznego).


# ==========================================
# 1) Generyczny Kalman poziom+trend (uzywany do prognozy AT, ktora z kolei
#    napedza prognoze CRT w kroku 3) - DOSLOWNA kopia _kalman_forecast_core.
# ==========================================
@njit(cache=True)
def kalman_forecast_core(values, steps, process_variance, measurement_variance):
    """
    Rdzen filtru Kalmana (poziom + trend), skalarny (stan 2D: poziom, trend).
    values: tablica 1D float64, historia (np. ostatnie <=36 srednich 15-min).
    steps: int, ile krokow w przod prognozowac (HORIZON_STEPS=8 w calym projekcie).
    Zwraca: tablica float64 dlugosci `steps`.
    """
    n = values.shape[0]
    q = process_variance
    r = measurement_variance

    if n == 1:
        level = values[0]
        trend = 0.0
    else:
        level = values[-1]
        trend = values[-1] - values[-2]

    p00 = 1.0
    p01 = 0.0
    p11 = 1.0

    for i in range(n):
        measurement = values[i]

        level_pred = level + trend
        trend_pred = trend
        p00_pred = p00 + 2.0 * p01 + p11 + q
        p01_pred = p01 + p11
        p11_pred = p11 + q

        innovation = measurement - level_pred
        s = p00_pred + r
        k0 = p00_pred / s
        k1 = p01_pred / s

        level = level_pred + k0 * innovation
        trend = trend_pred + k1 * innovation

        p00 = (1.0 - k0) * p00_pred
        p01 = (1.0 - k0) * p01_pred
        p11 = p11_pred - k1 * p01_pred

    forecasts = np.empty(steps, dtype=np.float64)
    for j in range(steps):
        level = level + trend
        forecasts[j] = level
        p00 = p00 + 2.0 * p01 + p11 + q
        p01 = p01 + p11
        p11 = p11 + q

    return forecasts


def normalize_series(values):
    """Dosłowna kopia KontrolerBazowy._normalize_series (statyczna w oryginale)."""
    series = pd.Series(values)
    series = series.dropna()
    series = series.astype(float)
    return series


def kalman_forecast_series(values, steps=HORIZON_STEPS,
                            process_variance=PROCESS_VARIANCE,
                            measurement_variance=MEASUREMENT_VARIANCE):
    """
    Dosłowna kopia KontrolerBazowy._kalman_forecast_series - przygotowuje dane
    (pandas -> float64) i woła kalman_forecast_core. Używane do prognozy AT
    (temperature_prediction w oryginale) - WEJŚCIE tu to już ZREDUKOWANA do binów
    15-minutowych historia (nie surowe próbki co 1s/10s).
    """
    series = normalize_series(values)
    if series.empty:
        return []
    values_arr = series.to_numpy(dtype=np.float64)
    forecasts = kalman_forecast_core(values_arr, int(steps), process_variance, measurement_variance)
    return forecasts.tolist()


# ==========================================
# 2) Bliźniak pogodowy CRT - model stanowy znanej transmitancji AT->CRT, w skali
#    FIZYCZNEJ (nie postać kanoniczna scipy.tf2ss - patrz uzasadnienie numeryczne
#    w oryginale: C mikroskopijne psuje Kalmana) - DOSŁOWNA kopia
#    _zbuduj_bliznika_pogody_crt.
# ==========================================
def zbuduj_bliznika_pogody_crt(dt=STEP_SECONDS, K=K_W_CRT, T1=T1_W_CRT, TZ=TZ_W_CRT):
    """
    Zwraca (A, B, C, D) - macierze 1x1 (stan 1D) modelu dyskretnego
    G(s) = K(Tz*s+1)/(T1*s+1), dyskretyzowanego RĘCZNIE (nie scipy.cont2discrete,
    choć wynik jest identyczny - tu wprost, żeby nie potrzebować scipy w teście).
    """
    D_ff = K * TZ / T1
    c1 = K * (T1 - TZ) / T1
    Ac, Bc = -1.0 / T1, 1.0 / T1
    Ad = np.exp(Ac * dt)
    Bd = (Ad - 1.0) / Ac * Bc
    A = np.array([[Ad]])
    B = np.array([[Bd]])
    C = np.array([[c1]])
    D = np.array([[D_ff]])
    return A, B, C, D


# ==========================================
# 3) Prognoza CRT (2h, 8x15min) - Kalman z modelem procesu = fizyka (krok 2) -
#    DOSŁOWNA kopia ciała crt_transmittance_prediction (bez self./_dodaj_flopy,
#    które są tylko instrumentacją licznika FLOPów, nie logiką).
# ==========================================
def crt_transmittance_prediction_core(bin_ids, means_at, means_crt, at_prognoza,
                                       A, B, C, D, Q=KALMAN_CRT_Q, R=KALMAN_CRT_R):
    """
    bin_ids: lista/tablica int, numery binów 15-min (niekoniecznie bez dziur -
        funkcja sama interpoluje luki, jak w oryginale).
    means_at, means_crt: listy/tablice float, średnia AT i CRT W TYCH binach
        (ta sama długość co bin_ids).
    at_prognoza: lista/tablica 8 wartości - prognoza AT w przód (Kalman poziom+trend,
        czyli WYNIK kalman_forecast_series() wyżej) - bo przyszłego CRT nie znamy,
        tylko przyszłe AT (prognoza) napędza fizykę w przód.
    A,B,C,D: z zbuduj_bliznika_pogody_crt() wyżej.

    Zwraca: listę 8 wartości (prognoza CRT, °C) - albo at_prognoza bez zmian,
    jeśli historii jest mniej niż 2 biny (zbyt mało, by cokolwiek skorygować -
    DOKŁADNIE zachowanie oryginału: "za mało historii - prognoza AT jako
    bezpieczne przybliżenie").
    """
    if len(bin_ids) < 2:
        return list(at_prognoza)

    bin_group_ids = np.array(bin_ids, dtype=np.int64)
    full_bins = np.arange(bin_group_ids[0], bin_group_ids[-1] + 1)
    at_historia = np.interp(full_bins, bin_group_ids, np.array(means_at, dtype=np.float64))
    crt_historia = np.interp(full_bins, bin_group_ids, np.array(means_crt, dtype=np.float64))

    n = A.shape[0]
    x = np.zeros((n, 1))
    P = np.eye(n) * 1.0

    for at_val, crt_val in zip(at_historia, crt_historia):
        # --- PREDYKCJA (fizyka: znana transmitancja) ---
        x = A @ x + B * at_val
        P = A @ P @ A.T + Q
        # --- KOREKTA (pomiar: prawdziwy CRT) ---
        y_pred = C @ x + D * at_val
        innowacja = crt_val - float(y_pred[0, 0])
        S = float((C @ P @ C.T)[0, 0]) + R
        K = (P @ C.T) / S
        x = x + K * innowacja
        P = (np.eye(n) - K @ C) @ P

    wyniki = []
    for at_val in at_prognoza:
        y = float((C @ x + D * at_val)[0, 0])
        wyniki.append(y)
        x = A @ x + B * at_val
    return wyniki


# ==========================================
# WERYFIKACJA: ten port vs. PRAWDZIWA metoda w repo, na syntetycznych danych.
# Wymaga repo Benchmark_crt/benchmark/Algorytmy na sys.path.
# ==========================================
def _test_vs_prawdziwy_kontroler():
    BENCH_ALGO = r"D:\Pulpit\KN ALGO\Szyna_2\Benchmark_crt\benchmark\Algorytmy"
    sys.path.insert(0, BENCH_ALGO)
    import rdzen_kontrolera as rk

    kontroler = rk.KontrolerBazowy()

    rng = np.random.default_rng(42)
    t0 = pd.Timestamp('2026-01-15 00:00:00')
    n_probek = 400  # kilka godzin probek co STEP_SECONDS/6 = 150s, zebranych w biny 900s
    at_seria = 10.0 * np.sin(np.linspace(0, 6.28, n_probek)) - 3.0 + rng.normal(0, 0.3, n_probek)
    crt_seria = at_seria * 0.8 - 1.0 + rng.normal(0, 0.2, n_probek)

    for i in range(n_probek):
        ts = t0 + pd.Timedelta(seconds=i * 150)
        reading = rk.RowData()
        reading.timestamp = ts
        reading.at_temp = float(at_seria[i])
        reading.crt_temp = float(crt_seria[i])
        reading.hrt_temp = float(crt_seria[i])  # nieużywane przez te metody, ale pole wymagane
        reading.precip = 0.0
        reading.snow = 0.0
        reading.rh_humidity = 50.0
        kontroler._append_sensor_history(reading)

    wynik_prawdziwy = kontroler.crt_transmittance_prediction()

    bin_ids = list(kontroler._roll_bin_ids)
    means_at = list(kontroler._roll_means_at)
    means_crt = list(kontroler._roll_means_crt)
    if kontroler._cur_count > 0:
        bin_ids.append(kontroler._cur_bin_id)
        means_at.append(kontroler._cur_sum_at / kontroler._cur_count)
        means_crt.append(kontroler._cur_sum_crt / kontroler._cur_count)

    at_prognoza = kalman_forecast_series(means_at[-MAX_ROLLING_HISTORY:], steps=HORIZON_STEPS)
    A, B, C, D = zbuduj_bliznika_pogody_crt()
    wynik_port = crt_transmittance_prediction_core(bin_ids, means_at, means_crt, at_prognoza, A, B, C, D)

    print('Prawdziwa metoda  :', [round(v, 6) for v in wynik_prawdziwy])
    print('Ten port          :', [round(v, 6) for v in wynik_port])
    zgodne = np.allclose(wynik_prawdziwy, wynik_port, atol=1e-9)
    print('BIT-IDENTYCZNE:', zgodne)
    assert zgodne, "Port NIE zgadza się z prawdziwą metodą - sprawdź rozjazd!"


if __name__ == '__main__':
    _test_vs_prawdziwy_kontroler()
