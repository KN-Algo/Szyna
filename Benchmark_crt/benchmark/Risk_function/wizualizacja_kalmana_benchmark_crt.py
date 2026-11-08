"""Wizualizacja filtru Kalmana używanego w Benchmark_crt.

Skrypt nie implementuje osobnego algorytmu sterowania. Importuje i wywołuje
rdzen_kontrolera._kalman_forecast_core, czyli ten sam rdzeń JIT, który jest
używany przez KontrolerBazowy.temperature_prediction() i
KontrolerBazowy.rail_temperature_prediction().

Uruchomienie z katalogu benchmark:

    python Risk_function/wizualizacja_kalmana_benchmark_crt.py

Wyniki są zapisywane jako pliki PNG w katalogu wyniki/wizualizacja_kalmana.
Dodatkowo skrypt tworzy interaktywny plik HTML z przybliżaniem, suwakiem zakresu
i dokładnymi wartościami po najechaniu kursorem.
Można wskazać inny plik wejściowy:

    python Risk_function/wizualizacja_kalmana_benchmark_crt.py ^
        --file Pogoda_pomiary_15_minut/wroclaw_15min_2024.csv ^
        --horizon-steps 4
"""

import argparse
import os
import sys

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BENCHMARK_DIR = os.path.dirname(SCRIPT_DIR)
ALGORITHMS_DIR = os.path.join(BENCHMARK_DIR, "Algorytmy")
DEFAULT_FILE = os.path.join(
    BENCHMARK_DIR, "Pogoda_pomiary_15_minut", "sodankyla_60min_2025.csv"
)
DEFAULT_OUTPUT_DIR = os.path.join(
    BENCHMARK_DIR, "wyniki", "wizualizacja_kalmana"
)

if ALGORITHMS_DIR not in sys.path:
    sys.path.insert(0, ALGORITHMS_DIR)

from rdzen_kontrolera import (  # noqa: E402
    HORIZON_STEPS,
    MAX_ROLLING_HISTORY,
    MEASUREMENT_VARIANCE,
    PROCESS_VARIANCE,
    RowData,
    _kalman_forecast_core,
    KontrolerBazowy,
)


STEP_MINUTES = 15
FIGURE_DPI = 220


def load_weather_file(file_path, horizon_steps=HORIZON_STEPS):
    """Wczytuje te same kolumny AT i czasu, które są używane przez benchmark."""
    data = pd.read_csv(file_path)
    if "data_czas" in data.columns:
        data = data.rename(columns={"data_czas": "Timestamp"})
    required = {"Timestamp", "temperatura_powietrza_C"}
    missing = required - set(data.columns)
    if missing:
        raise ValueError(f"Brak kolumn w pliku wejściowym: {sorted(missing)}")

    data["Timestamp"] = pd.to_datetime(data["Timestamp"])
    data["temperatura_powietrza_C"] = pd.to_numeric(
        data["temperatura_powietrza_C"], errors="coerce"
    )
    data = data.dropna(subset=["Timestamp", "temperatura_powietrza_C"]).reset_index(drop=True)
    if len(data) < MAX_ROLLING_HISTORY + horizon_steps + 2:
        raise ValueError(
            f"Plik musi zawierać co najmniej {MAX_ROLLING_HISTORY + horizon_steps + 2} "
            "poprawnych pomiarów."
        )
    return data


def kalman_trace(values):
    """Odtwarza kroki obliczeń rdzenia wyłącznie na potrzeby wykresów diagnostycznych.

    Równania są takie same jak w _kalman_forecast_core: stan ma poziom i trend,
    każda obserwacja przechodzi przez predykcję, innowację i korektę.
    """
    values = np.asarray(values, dtype=np.float64)
    if len(values) == 1:
        level, trend = values[0], 0.0
    else:
        level, trend = values[-1], values[-1] - values[-2]

    covariance = np.eye(2)
    transition = np.array([[1.0, 1.0], [0.0, 1.0]])
    observation = np.array([[1.0, 0.0]])
    process_noise = np.eye(2) * PROCESS_VARIANCE
    trace = {
        "predicted_level": [],
        "filtered_level": [],
        "innovation": [],
        "gain_level": [],
        "uncertainty_level": [],
    }

    for measurement in values:
        state = np.array([[level], [trend]])
        predicted_state = transition @ state
        predicted_covariance = (
            transition @ covariance @ transition.T + process_noise
        )
        innovation = float(
            measurement - (observation @ predicted_state)[0, 0]
        )
        innovation_covariance = float(
            (observation @ predicted_covariance @ observation.T)[0, 0]
            + MEASUREMENT_VARIANCE
        )
        kalman_gain = predicted_covariance @ observation.T / innovation_covariance
        corrected_state = predicted_state + kalman_gain * innovation
        covariance = (
            np.eye(2) - kalman_gain @ observation
        ) @ predicted_covariance
        level, trend = corrected_state[:, 0]

        trace["predicted_level"].append(float(predicted_state[0, 0]))
        trace["filtered_level"].append(float(level))
        trace["innovation"].append(innovation)
        trace["gain_level"].append(float(kalman_gain[0, 0]))
        trace["uncertainty_level"].append(float(covariance[0, 0]))

    return trace


def controller_prediction_series(data, horizon_steps=HORIZON_STEPS):
    """Liczy predykcje przez publiczny przepływ KontrolerBazowy benchmarka."""
    controller = KontrolerBazowy(horizon_steps=horizon_steps)
    predictions = []
    actual_times = []
    actual_values = []

    for index in range(len(data) - 1):
        row = data.iloc[index]
        next_row = data.iloc[index + 1]
        reading = RowData()
        reading.timestamp = row["Timestamp"]
        reading.at_temp = float(row["temperatura_powietrza_C"])
        controller._append_sensor_history(reading)

        forecast = controller.temperature_prediction()
        if forecast and len(forecast) == horizon_steps:
            predictions.append(float(forecast[0]))
            actual_times.append(next_row["Timestamp"])
            actual_values.append(float(next_row["temperatura_powietrza_C"]))

    return pd.DataFrame(
        {
            "Timestamp": actual_times,
            "pomiar": actual_values,
            "prognoza_1_krok": predictions,
        }
    )


def plot_forecast_snapshot(data, output_dir, horizon_steps=HORIZON_STEPS):
    """Rysuje historię, prognozę i rzeczywiste wartości po punkcie prognozy."""
    cutoff = len(data) - horizon_steps - 1
    history = data.iloc[max(0, cutoff - MAX_ROLLING_HISTORY + 1):cutoff + 1]
    values = history["temperatura_powietrza_C"].to_numpy(dtype=np.float64)
    forecast = _kalman_forecast_core(
        values, horizon_steps, PROCESS_VARIANCE, MEASUREMENT_VARIANCE
    )
    future = data.iloc[cutoff + 1:cutoff + 1 + horizon_steps]
    history_time = history["Timestamp"]
    future_time = future["Timestamp"]

    fig, ax = plt.subplots(figsize=(10, 5.5))
    ax.plot(history_time, values, "o-", label="Historia pomiarów AT")
    ax.plot(
        future_time,
        forecast,
        "o--",
        color="tab:red",
        label=f"Prognoza Kalmana ({horizon_steps} × {STEP_MINUTES} min)",
    )
    ax.plot(
        future_time,
        future["temperatura_powietrza_C"],
        "o-",
        color="tab:green",
        alpha=0.75,
        label="Późniejsze pomiary AT (porównanie)",
    )
    ax.axvline(history_time.iloc[-1], color="black", linestyle=":", label="Chwila prognozy")
    ax.set_title(
        f"Filtr Kalmana Benchmark_crt: horyzont "
        f"{horizon_steps * STEP_MINUTES} minut"
    )
    ax.set_ylabel("Temperatura [°C]")
    ax.set_xlabel("Czas")
    ax.grid(True, alpha=0.25)
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(os.path.join(output_dir, "01_historia_i_prognoza.png"), dpi=FIGURE_DPI)
    plt.close(fig)


def plot_filter_steps(data, output_dir):
    """Rysuje predykcję, innowację, wzmocnienie i niepewność filtra."""
    values = data["temperatura_powietrza_C"].to_numpy(dtype=np.float64)
    times = data["Timestamp"]
    trace = kalman_trace(values[-MAX_ROLLING_HISTORY:])
    _, innovation, _ = rolling_filter_differences(data)

    fig, axes = plt.subplots(3, 1, figsize=(10, 8), sharex=False)
    history_values = values[-MAX_ROLLING_HISTORY:]
    history_times = times.iloc[-len(history_values):]
    marker_step = max(1, int(np.ceil(len(values) / 80)))
    axes[0].plot(history_times, history_values, "o-", label="Pomiar")
    axes[0].plot(
        history_times,
        trace["predicted_level"],
        "--",
        label="Predykcja przed korektą",
    )
    axes[0].plot(
        history_times,
        trace["filtered_level"],
        "o-",
        label="Stan po korekcie",
    )
    axes[0].set_ylabel("Temperatura [°C]")
    axes[0].set_title("Kolejne kroki predykcji i korekty Kalmana")
    axes[0].legend()

    axes[1].axhline(0.0, color="black", linewidth=0.8)
    axes[1].plot(
        times,
        innovation,
        "-",
        color="tab:orange",
        linewidth=1.0,
        marker="o",
        markersize=3,
        markevery=marker_step,
        label="Pomiar AT - predykcja przed korektą",
    )
    axes[1].set_ylabel("Innowacja [°C]")
    axes[1].set_title("Różnica: pomiar AT - predykcja przed korektą")
    axes[1].legend()

    axes[2].plot(
        history_times,
        trace["gain_level"],
        "o-",
        label="Wzmocnienie poziomu",
    )
    axes[2].plot(
        history_times,
        trace["uncertainty_level"],
        "o-",
        label="Wariancja poziomu",
    )
    axes[2].set_ylabel("Wartość")
    axes[2].set_title("Wzmocnienie Kalmana i niepewność stanu")
    axes[2].legend()
    for axis in axes:
        axis.grid(True, alpha=0.25)
    axes[-1].set_xlabel("Czas")
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(os.path.join(output_dir, "02_kroki_filtru.png"), dpi=FIGURE_DPI)
    plt.close(fig)


def rolling_filter_differences(data):
    """Liczy innowację i różnicę względem stanu po korekcie dla całej serii."""
    values = data["temperatura_powietrza_C"].to_numpy(dtype=np.float64)
    innovation = np.empty(len(values), dtype=np.float64)
    corrected = np.empty(len(values), dtype=np.float64)

    for index in range(len(values)):
        start = max(0, index - MAX_ROLLING_HISTORY + 1)
        window_trace = kalman_trace(values[start:index + 1])
        innovation[index] = window_trace["innovation"][-1]
        corrected[index] = window_trace["filtered_level"][-1]

    return data["Timestamp"], innovation, values - corrected


def plot_measurement_minus_corrected(data, output_dir):
    """Rysuje różnicę pomiaru AT i stanu po korekcie Kalmana."""
    times, _, error = rolling_filter_differences(data)

    marker_step = max(1, int(np.ceil(len(times) / 80)))
    fig, ax = plt.subplots(figsize=(10, 5.5))
    ax.axhline(0.0, color="black", linewidth=0.8)
    ax.plot(
        times,
        error,
        "-",
        color="tab:purple",
        linewidth=1.0,
        marker="o",
        markersize=3,
        markevery=marker_step,
        label="Pomiar AT - stan po korekcie",
    )
    ax.set_title("Różnica: pomiar AT - stan po korekcie Kalmana")
    ax.set_ylabel("Pomiar - po korekcie [°C]")
    ax.set_xlabel("Czas")
    ax.grid(True, alpha=0.25)
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(
        os.path.join(output_dir, "05_pomiar_minus_po_korekcie.png"),
        dpi=FIGURE_DPI,
    )
    plt.close(fig)


def plot_innovation_and_corrected_error(data, output_dir):
    """Porównuje innowację filtra z różnicą po korekcie dla pomiaru AT."""
    times, innovation, corrected_error = rolling_filter_differences(data)
    marker_step = max(1, int(np.ceil(len(times) / 80)))

    fig, ax = plt.subplots(figsize=(10, 5.5))
    ax.axhline(0.0, color="black", linewidth=0.8)
    ax.plot(
        times,
        innovation,
        "-",
        color="tab:orange",
        linewidth=1.0,
        marker="o",
        markersize=3,
        markevery=marker_step,
        label="AT - predykcja przed korektą",
    )
    ax.plot(
        times,
        corrected_error,
        "-",
        color="tab:purple",
        linewidth=1.0,
        marker="o",
        markersize=3,
        markevery=marker_step,
        label="AT - stan po korekcie",
    )
    ax.set_title("Porównanie różnicy przed i po korekcie Kalmana")
    ax.set_ylabel("Różnica [°C]")
    ax.set_xlabel("Czas")
    ax.grid(True, alpha=0.25)
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(
        os.path.join(output_dir, "06_innowacja_i_roznica_po_korekcie.png"),
        dpi=FIGURE_DPI,
    )
    plt.close(fig)


def plot_rolling_one_step(data, output_dir, horizon_steps=HORIZON_STEPS):
    """Porównuje każdą jednokrokową prognozę z następnym pomiarem."""
    series = controller_prediction_series(data, horizon_steps)
    if len(series) < 2:
        raise ValueError("Za mało prognoz do narysowania wykresu kroczącego.")

    fig, ax = plt.subplots(figsize=(10, 5.5))
    ax.plot(series["Timestamp"], series["pomiar"], label="Pomiar AT")
    ax.plot(
        series["Timestamp"],
        series["prognoza_1_krok"],
        "--",
        label="Prognoza Kalmana 1 krok naprzód",
    )
    ax.set_title("Działanie predykcji kroczącej w przepływie KontrolerBazowy")
    ax.set_ylabel("Temperatura [°C]")
    ax.set_xlabel("Czas")
    ax.grid(True, alpha=0.25)
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(os.path.join(output_dir, "03_predykcja_kroczaca.png"), dpi=FIGURE_DPI)
    plt.close(fig)


def plot_interactive_rolling_one_step(
    data, output_dir, horizon_steps=HORIZON_STEPS
):
    """Tworzy interaktywny wykres predykcji i pomiaru dla każdego kroku.

    To ten sam przepływ co na wykresie PNG, ale zapisany jako HTML. Plotly
    pokazuje dokładne współrzędne po najechaniu, pozwala zaznaczyć fragment
    wykresu myszką i ma suwak zakresu czasu na dole.
    """
    try:
        import plotly.graph_objects as go
        from plotly.offline import plot
    except ImportError as error:
        raise RuntimeError(
            "Interaktywny wykres wymaga pakietu plotly. "
            "Zainstaluj zależności z benchmark/requirements.txt."
        ) from error

    series = controller_prediction_series(data, horizon_steps)
    if len(series) < 2:
        raise ValueError("Za mało prognoz do narysowania wykresu interaktywnego.")

    error_c = series["pomiar"] - series["prognoza_1_krok"]
    figure = go.Figure()
    figure.add_trace(
        go.Scatter(
            x=series["Timestamp"],
            y=series["pomiar"],
            mode="lines+markers",
            name="Temperatura aktualna (pomiar AT)",
            hovertemplate="czas: %{x}<br>pomiar: %{y:.3f} °C<extra></extra>",
        )
    )
    figure.add_trace(
        go.Scatter(
            x=series["Timestamp"],
            y=series["prognoza_1_krok"],
            mode="lines+markers",
            name="Temperatura przewidywana (Kalman, +15 min)",
            hovertemplate="czas: %{x}<br>prognoza: %{y:.3f} °C<extra></extra>",
        )
    )
    figure.add_trace(
        go.Scatter(
            x=series["Timestamp"],
            y=error_c,
            mode="lines",
            name="Błąd: pomiar - prognoza",
            yaxis="y2",
            hovertemplate="czas: %{x}<br>błąd: %{y:.3f} °C<extra></extra>",
        )
    )
    figure.update_layout(
        title="Benchmark_crt: interaktywna predykcja Kalmana",
        xaxis={
            "title": "Czas",
            "rangeslider": {"visible": True},
            "type": "date",
        },
        yaxis={"title": "Temperatura [°C]"},
        yaxis2={
            "title": "Błąd predykcji [°C]",
            "overlaying": "y",
            "side": "right",
            "showgrid": False,
        },
        hovermode="x unified",
        template="plotly_white",
        legend={"orientation": "h", "y": 1.12},
    )
    output_file = os.path.join(output_dir, "04_predykcja_interaktywna.html")
    plot(
        figure,
        filename=output_file,
        auto_open=False,
        include_plotlyjs=True,
    )
    return output_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", default=DEFAULT_FILE, help="CSV z danymi benchmarka.")
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR, help="Katalog PNG.")
    parser.add_argument(
        "--horizon-steps",
        type=int,
        default=HORIZON_STEPS,
        help=(
            "Liczba punktów prognozy do przodu "
            f"(domyślnie: {HORIZON_STEPS})."
        ),
    )
    args = parser.parse_args()

    if args.horizon_steps < 1:
        parser.error("--horizon-steps musi być dodatnią liczbą całkowitą.")

    data = load_weather_file(os.path.abspath(args.file), args.horizon_steps)
    os.makedirs(args.output_dir, exist_ok=True)
    plot_forecast_snapshot(data, args.output_dir, args.horizon_steps)
    plot_filter_steps(data, args.output_dir)
    plot_measurement_minus_corrected(data, args.output_dir)
    plot_innovation_and_corrected_error(data, args.output_dir)
    plot_rolling_one_step(data, args.output_dir, args.horizon_steps)
    interactive_file = plot_interactive_rolling_one_step(
        data, args.output_dir, args.horizon_steps
    )
    print(f"Zapisano wizualizacje Kalmana w: {os.path.abspath(args.output_dir)}")
    print(f"Zapisano wykres interaktywny: {os.path.abspath(interactive_file)}")


if __name__ == "__main__":
    main()
