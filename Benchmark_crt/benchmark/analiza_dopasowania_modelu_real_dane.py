# ==============================================================================
# Benchmark_crt/benchmark/analiza_dopasowania_modelu_real_dane.py
#
# Ad-hoc analiza na życzenie użytkownika (poza 7-punktowym zadaniem, już
# zamkniętym w RAPORT_snieg_zaklocenie.md): ile zyskuje model PRZEWIDYWANIA
# HRT dzięki dodaniu stanu zakłócenia (ten branch), w porównaniu do modelu
# SPRZED tego zadania, na PRAWDZIWYCH danych z urządzenia (ten sam log co
# kalibracja punktu 4: Identyfikacja/Identyfikacja/algo (4).log).
#
# Metoda: oba warianty to TEN SAM filtr Kalmana (FiltrKalmanaZaklocenia) na
# TYM SAMYM modelu stanowym - różnica WYŁĄCZNIE w kanale zakłócenia:
#   - "poprzedni" (sprzed branchu): q_d≈0, a_zaniku=0 -> stan d jest zawsze
#     ~0, filtr zachowuje się jak zwykły 5-stanowy KF BEZ zakłócenia (model
#     sprzed tego zadania).
#   - "nowy" (ten branch): q_d=10000, a_zaniku=0.995 - finalne parametry z
#     kalibracji punktu 4.
# Oba liczą JEDNOKROKOWĄ predykcję HRT (innowacja = HRT_pomiar - HRT_pred)
# na KAŻDEJ próbce logu - R²/RMSE z tych innowacji, boxplot ich rozkładu.
# ==============================================================================

import os
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from kalibracja_estymatora_sniegu import WSPOLCZYNNIK_SLONCA, wczytaj_dane_suche  # noqa: E402
from estymator_zaklocenia_sniegu import FiltrKalmanaZaklocenia  # noqa: E402

DT_S = 60.0
FOLDER_WYKRESOW = os.path.join(BASE_DIR, 'wykresy_raportu_sniegu')
os.makedirs(FOLDER_WYKRESOW, exist_ok=True)


def uruchom_filtr(df, q_d, a_zaniku, r_hrt):
    kf = FiltrKalmanaZaklocenia(dt=DT_S, q_stany=1e-6, q_d=q_d, r_hrt=r_hrt,
                                a_zaniku=a_zaniku, wspolczynnik_slonca=WSPOLCZYNNIK_SLONCA)
    n = len(df)
    at = df['AT'].to_numpy()
    slonce = df['slonce_wejscie'].to_numpy()
    moc_u = df['moc_u'].to_numpy()
    hrt = df['HRT'].to_numpy()

    innowacje = np.empty(n)
    for k in range(n):
        u = np.array([at[k], slonce[k], moc_u[k]])
        _, innowacja, _ = kf.krok(u, hrt[k])
        innowacje[k] = innowacja[0]
    return innowacje


def r2_rmse(hrt_prawda, innowacje):
    ss_res = np.sum(innowacje ** 2)
    ss_tot = np.sum((hrt_prawda - hrt_prawda.mean()) ** 2)
    r2 = 1.0 - ss_res / ss_tot
    rmse = float(np.sqrt(np.mean(innowacje ** 2)))
    return r2, rmse


def main():
    print("Wczytywanie realnego logu urządzenia (ten sam co kalibracja punktu 4)...")
    df = wczytaj_dane_suche()
    poza_testem = df['moc_w'] == 0.0
    r_hrt = float(np.var(np.diff(df.loc[poza_testem, 'HRT'])) / 2.0)
    print(f"R_HRT = {r_hrt:.5f} °C², {len(df)} próbek co {DT_S:g}s "
          f"({len(df) * DT_S / 86400:.1f} dni, w tym 2 okna testu skokowego z realnym grzaniem)")

    print("\nModel SPRZED zadania śniegowego (bez stanu zakłócenia, q_d≈0, a_zaniku=0)...")
    innowacje_poprzedni = uruchom_filtr(df, q_d=1e-12, a_zaniku=0.0, r_hrt=r_hrt)
    print("Model NOWY (z kalibracji punktu 4: q_d=10000, a_zaniku=0.995)...")
    innowacje_nowy = uruchom_filtr(df, q_d=10000.0, a_zaniku=0.995, r_hrt=r_hrt)

    hrt_prawda = df['HRT'].to_numpy()
    r2_p, rmse_p = r2_rmse(hrt_prawda, innowacje_poprzedni)
    r2_n, rmse_n = r2_rmse(hrt_prawda, innowacje_nowy)

    print("\n=== WYNIKI (predykcja HRT o 1 krok naprzód, cały log) ===")
    print(f"{'Model':<30} {'R²':>10} {'RMSE [°C]':>12}")
    print(f"{'poprzedni (bez d)':<30} {r2_p:>10.5f} {rmse_p:>12.4f}")
    print(f"{'nowy (z d, pkt 4)':<30} {r2_n:>10.5f} {rmse_n:>12.4f}")
    print(f"\nPoprawa RMSE: {(1 - rmse_n / rmse_p) * 100:.1f}%  "
          f"(R² {r2_p:.5f} -> {r2_n:.5f})")

    # --- Boxplot błędów per próbka ---
    fig, ax = plt.subplots(figsize=(6, 5))
    etykiety = ['poprzedni\n(bez zakłócenia)', 'nowy\n(z d, pkt 4)']
    try:
        ax.boxplot([innowacje_poprzedni, innowacje_nowy], tick_labels=etykiety, showfliers=True, whis=1.5)
    except TypeError:
        ax.boxplot([innowacje_poprzedni, innowacje_nowy], labels=etykiety, showfliers=True, whis=1.5)
    ax.axhline(0, color='gray', lw=0.5)
    ax.set_ylabel('Błąd predykcji HRT (pomiar - predykcja) [°C]')
    ax.set_title(f'Rozkład błędów per próbka, {len(df)} próbek, realny log urządzenia\n'
                 f'RMSE: {rmse_p:.3f}°C -> {rmse_n:.3f}°C, R²: {r2_p:.4f} -> {r2_n:.4f}')
    fig.tight_layout()
    sciezka = os.path.join(FOLDER_WYKRESOW, 'boxplot_blad_predykcji_hrt_poprzedni_vs_nowy.png')
    fig.savefig(sciezka, dpi=110)
    plt.close(fig)
    print(f"\nZapisano: {sciezka}")

    df_wynik = pd.DataFrame({
        'Timestamp': df['Timestamp'], 'HRT': hrt_prawda,
        'blad_poprzedni': innowacje_poprzedni, 'blad_nowy': innowacje_nowy,
    })
    sciezka_csv = os.path.join(BASE_DIR, 'wyniki_dopasowania_modelu_real_dane.csv')
    df_wynik.to_csv(sciezka_csv, index=False)
    print(f"Zapisano: {sciezka_csv}")


if __name__ == '__main__':
    main()
