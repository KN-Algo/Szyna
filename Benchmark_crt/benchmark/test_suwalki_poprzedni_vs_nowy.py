# ==============================================================================
# Benchmark_crt/benchmark/test_suwalki_poprzedni_vs_nowy.py
#
# Ad-hoc na życzenie użytkownika: jak zachowuje się `algorytm_z_normy` (obecny
# algorytm referencyjny) z NOWYM modelem śniegu (sprzężenie zwrotne śnieg->HRT,
# ten branch) względem modelu SPRZED tego zadania (jednokierunkowy), na
# lokalizacji "pośrodku" skali zimna - Suwałki (nie ekstremum jak Ojmiakon
# -40°C, ale realna polska zima, cel projektu to PKP PLK).
#
# Uruchomienie:
#   SZYNA_SPRZEZENIE_SNIEGU=0 python test_suwalki_poprzedni_vs_nowy.py
#   SZYNA_SPRZEZENIE_SNIEGU=1 python test_suwalki_poprzedni_vs_nowy.py
# ==============================================================================

import os
import sys
import time

import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, 'Algorytmy'))

import symulacja_fizyczna as fiz  # noqa: E402
from rejestr_algorytmow import stworz_kontroler  # noqa: E402
from funkcja_ryzyka_wspolne import RISK_HRT_ABSOLUTE_FLOOR_C  # noqa: E402

SCIEZKA_POGODA = os.path.join(BASE_DIR, 'Pogoda_pomiary_15_minut', 'suwalki_60min_2025.csv')
DT_SYMULACJI_S = 10.0


def main():
    sprzezenie = fiz.SPRZEZENIE_SNIEGU_WLACZONE
    print(f"SPRZEZENIE_SNIEGU_WLACZONE = {sprzezenie} (env SZYNA_SPRZEZENIE_SNIEGU)")
    print(f"Lokalizacja: Suwałki (2025) - {SCIEZKA_POGODA}")

    df_1s = fiz.wczytaj_pogode_1s(SCIEZKA_POGODA, dt=DT_SYMULACJI_S)
    print(f"  {len(df_1s)} próbek co {DT_SYMULACJI_S:g}s "
          f"({df_1s['Timestamp'].min()} -> {df_1s['Timestamp'].max()}, "
          f"{len(df_1s) * DT_SYMULACJI_S / 86400:.1f} dni)")

    A_wd, B_wd, C_wd, D_wd, A_hd, B_hd, C_hd, D_hd, punkty_opoznienia = fiz.przygotuj_modele_stanowe(DT_SYMULACJI_S)
    at_array = df_1s['temperatura_powietrza_C'].to_numpy()
    hrt_weather_all = fiz.wylicz_skladowa_pogodowa(at_array, A_wd, B_wd, C_wd, D_wd, DT_SYMULACJI_S)

    kontroler, metoda = stworz_kontroler('algorytm_z_normy')
    t0 = time.time()
    df_hist, stats, _, _ = fiz.uruchom_kontroler(
        'algorytm_z_normy', kontroler, metoda, df_1s, hrt_weather_all,
        A_hd, B_hd, C_hd, D_hd, punkty_opoznienia, dt=DT_SYMULACJI_S, print_progress=True)
    print(f"\nSymulacja: {time.time() - t0:.1f}s")

    czas_ponizej_floor_s = float((df_hist['HRT'] < RISK_HRT_ABSOLUTE_FLOOR_C).sum() * DT_SYMULACJI_S)

    print("\n=== WYNIKI (algorytm_z_normy, Suwałki 2025) ===")
    print(f"Sprzężenie śnieg->HRT: {'WŁĄCZONE (nowy model)' if sprzezenie else 'wyłączone (model sprzed zadania)'}")
    print(f"Energia: {stats['energia_kwh']:.1f} kWh")
    print(f"Energia zabrana szynie przez śnieg (ground truth modelu): {stats['energia_zabrana_sniegowi_kwh']:.2f} kWh")
    print(f"Godziny ze śniegiem na szynie (Snieg_mm>0): {stats['godziny_ze_sniegiem']:.1f} h")
    print(f"Max grubość śniegu: {stats['max_snieg_mm']:.1f} mm, max lodu: {stats['max_lod_mm']:.1f} mm")
    print(f"Min HRT: {stats['min_hrt']:.1f}°C, max HRT: {stats['max_hrt']:.1f}°C")
    print(f"Czas HRT < {RISK_HRT_ABSOLUTE_FLOOR_C}°C (próg bezpieczeństwa): {czas_ponizej_floor_s / 3600:.2f} h")
    print(f"Przełączenia: {stats['przelaczenia']}")

    print(f"h_rail_contact = {fiz.SNIEG_H_KONTAKTU:g} kJ/m2/s/C")
    sufiks = ('ON_nowy' if sprzezenie else 'OFF_poprzedni') + f'_h{fiz.SNIEG_H_KONTAKTU:g}'
    sciezka = os.path.join(BASE_DIR, f'wyniki_suwalki_{sufiks}.csv')
    pd.DataFrame([stats | {'czas_ponizej_floor_s': czas_ponizej_floor_s}]).to_csv(sciezka, index=False)
    print(f"\nZapisano: {sciezka}")


if __name__ == '__main__':
    main()
