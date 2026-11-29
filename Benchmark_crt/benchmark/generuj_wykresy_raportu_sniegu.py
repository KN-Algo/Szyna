# ==============================================================================
# Benchmark_crt/benchmark/generuj_wykresy_raportu_sniegu.py
#
# Punkt 7 briefu - 2 wykresy diagnostyczne do RAPORT_snieg_zaklocenie.md, z
# już zapisanych wyników (żadnej nowej symulacji):
#   1. d_hat/d_snow na danych kalibracyjnych (punkt 4) - pokazuje rezydualny
#      cykl dobowy (błąd modelu pogody) opisany w sekcji 6 raportu.
#   2. RMSE/recall vs amplituda skoku (punkt 5) - minimalna wykrywalna
#      amplituda d, wprost z wyniki_testy_syntetyczne_sniegu.csv.
# ==============================================================================

import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FOLDER_WYKRESOW = os.path.join(BASE_DIR, 'wykresy_raportu_sniegu')
os.makedirs(FOLDER_WYKRESOW, exist_ok=True)


def wykres_kalibracji():
    df = pd.read_csv(os.path.join(BASE_DIR, 'wyniki_estymatora_sniegu_baza_sucha.csv'), parse_dates=['Timestamp'])
    okno_bazy = int(round(24 * 3600 / 60))  # 24h, krok kalibracji 60s
    baza = pd.Series(df['d_hat']).rolling(okno_bazy, min_periods=1).median()

    # pierwsze 10h to transient startowy filtru (x0=0,P0=I, patrz pkt 5,
    # szczyt ~15000W) - obcięte z WYKRESU dla czytelności, OPISANE w raporcie
    # osobno, nie ukryte.
    poczatek = int(round(10 * 3600 / 60))
    df_plot, baza_plot = df.iloc[poczatek:], baza.iloc[poczatek:]

    fig, ax = plt.subplots(figsize=(11, 4))
    ax.plot(df_plot['Timestamp'], df_plot['d_hat'], lw=0.6, color='#4477AA', label='d̂ (surowe)')
    ax.plot(df_plot['Timestamp'], baza_plot, lw=1.5, color='#EE6677', label='baza sucha (mediana krocząca 24h)')
    ax.axhline(0, color='gray', lw=0.5)
    ax.set_ylabel('d̂ [W]')
    ax.set_title('Punkt 4: d̂ na danych kalibracyjnych (po 10h rozgrzania filtru) — rezydualny cykl dobowy')
    ax.legend(loc='upper right')
    fig.tight_layout()
    sciezka = os.path.join(FOLDER_WYKRESOW, 'kalibracja_d_hat.png')
    fig.savefig(sciezka, dpi=110)
    plt.close(fig)
    print(f"Zapisano: {sciezka}")


def wykres_syntetyczny():
    df = pd.read_csv(os.path.join(BASE_DIR, 'wyniki_testy_syntetyczne_sniegu.csv'))
    skoki = df[df['scenariusz'] == 'skok'].sort_values('amplituda_w')

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4))
    ax1.plot(skoki['amplituda_w'], skoki['rmse_w'], 'o-', color='#4477AA')
    ax1.set_xlabel('Amplituda skoku d_true [W]')
    ax1.set_ylabel('RMSE d̂ [W]')
    ax1.set_title('RMSE vs amplituda (podłoga ~300W = szum modelu pogody)')
    ax1.set_xscale('log')

    ax2.plot(skoki['amplituda_w'], skoki['recall'], 'o-', color='#EE6677')
    ax2.axhline(0.9, color='gray', lw=0.8, ls='--', label='recall=90%')
    ax2.set_xlabel('Amplituda skoku d_true [W]')
    ax2.set_ylabel('Recall detektora')
    ax2.set_title('Minimalna wiarygodnie wykrywalna amplituda ≈1000W')
    ax2.set_xscale('log')
    ax2.legend()

    fig.tight_layout()
    sciezka = os.path.join(FOLDER_WYKRESOW, 'synteza_rmse_recall_vs_amplituda.png')
    fig.savefig(sciezka, dpi=110)
    plt.close(fig)
    print(f"Zapisano: {sciezka}")


if __name__ == '__main__':
    wykres_kalibracji()
    wykres_syntetyczny()
