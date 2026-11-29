# ==============================================================================
# Benchmark_crt/benchmark/test_zima_reprezentatywna_sniegu.py
#
# Punkt 6 briefu (RAPORT_snieg_zaklocenie.md): reprezentatywna zima dla
# PRAWDZIWYCH współrzędnych szyny (Wrocław Popowice - te same co kalibracja
# estymatora w punkcie 4/5), `algorytm_z_normy` jako referencja, SPRZĘŻENIE
# ŚNIEG->HRT WŁĄCZONE (SZYNA_SPRZEZENIE_SNIEGU=1). Dane: Pogoda_pomiary_15_minut/
# wroclaw_15min_2024.csv (listopad 2024 - marzec 2025, PRAWDZIWY pomiar, nie
# syntetyka) - jedyny plik pogodowy w repo z realnej lokalizacji urządzenia,
# więc "wybór zimy" tu nie jest wyborem Z WIELU kandydatów (żadnych innych
# zim z Wrocławia nie mamy) - jest wprost tą jedną dostępną, prawdziwą zimą.
#
# Metryki (brief sekcja 9, punkt 6): energia, czas trwania śniegu, czas HRT
# poniżej bezpiecznego progu (RISK_HRT_ABSOLUTE_FLOOR_C=-10°C, limit już
# używany gdzie indziej w projekcie - konsekwentne, nie nowa liczba), jakość
# detekcji estymatora Kalmana (punkt 4/5) na WYNIKU tej symulacji, względem
# PRAWDZIWEJ grubości śniegu z modelu fizycznego (ground truth z symulacji,
# nie dostępne realnemu kontrolerowi - to jest PO CO estymator).
#
# Uruchomienie (DWA przebiegi, sprzężenie OFF i ON, do porównania):
#   SZYNA_SPRZEZENIE_SNIEGU=0 python test_zima_reprezentatywna_sniegu.py
#   SZYNA_SPRZEZENIE_SNIEGU=1 python test_zima_reprezentatywna_sniegu.py
# ==============================================================================

import os
import sys
import time

import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, 'Algorytmy'))

import symulacja_fizyczna as fiz  # noqa: E402
from rejestr_algorytmow import stworz_kontroler  # noqa: E402
from funkcja_ryzyka_wspolne import RISK_HRT_ABSOLUTE_FLOOR_C  # noqa: E402

IDENTYFIKACJA_DIR = os.path.normpath(os.path.join(BASE_DIR, '..', '..', 'Identyfikacja', 'Identyfikacja'))
sys.path.insert(0, IDENTYFIKACJA_DIR)
import wejscie_slonca  # noqa: E402

from estymator_zaklocenia_sniegu import (  # noqa: E402
    baza_sucha, detektor_zdarzen, prog_z_kwantyla_bazy_suchej, uruchom_estymator,
)
from model_stanowy_szyny import MOC_ODNIESIENIA_W  # noqa: E402

SCIEZKA_POGODA = os.path.join(BASE_DIR, 'Pogoda_pomiary_15_minut', 'wroclaw_15min_2024.csv')
LAT, LON = 51.121933, 17.005006  # Wrocław Popowice - jak w kalibracji
DT_SYMULACJI_S = 10.0  # krok symulacji fizyki (SZYNA_KROK_S konwencja projektu)
DT_ESTYMATORA_S = 60.0  # krok estymatora - jak w kalibracji punktu 4/5
Q_D_WYBRANE, A_ZANIKU_WYBRANE, Q_STANY = 10000.0, 0.995, 1e-6
ROZGRZANIE_PUNKTOW_EST = int(round(10 * 3600 / DT_ESTYMATORA_S))


def uruchom_norme():
    print(f"Wczytywanie pogody: {SCIEZKA_POGODA}")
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
    return df_hist, stats


def jakosc_detekcji(df_hist):
    """Przepuszcza wynik symulacji (HRT/CRT/moc/AT) przez estymator Kalmana
    (punkt 4/5) na siatce 60s i porównuje wykryte epizody śniegu z PRAWDZIWĄ
    grubością śniegu z modelu fizycznego (Snieg_mm w df_hist, ground truth
    niedostępne realnemu kontrolerowi - dokładnie to, czego estymator ma się
    domyślić WYŁĄCZNIE z HRT/CRT)."""
    krok = int(round(DT_ESTYMATORA_S / DT_SYMULACJI_S))
    df60 = df_hist.iloc[::krok].reset_index(drop=True).copy()
    n = len(df60)

    print(f"\nPrzeliczanie słońca (Wrocław Popowice) na siatkę estymatora ({n} próbek co 60s)...")
    df_pog = pd.read_csv(SCIEZKA_POGODA)
    df_pog['Timestamp'] = pd.to_datetime(df_pog['data_czas'])
    utc_zrodlo = wejscie_slonca.na_utc(df_pog['Timestamp'], 'Europe/Warsaw')
    utc_siatka = wejscie_slonca.na_utc(df60['Timestamp'], 'Europe/Warsaw')
    krok_zrodlowy_s = float(df_pog['Timestamp'].diff().dropna().dt.total_seconds().median())
    _, _, wejscie = wejscie_slonca.wejscie_slonca(
        utc_zrodlo, df_pog['naslonecznienie_sekundy'].to_numpy(), krok_zrodlowy_s, utc_siatka, LAT, LON)

    df60['AT'] = df60['AT'].to_numpy()
    df60['HRT'] = df60['HRT'].to_numpy()
    df60['CRT'] = df60['CRT'].to_numpy()
    df60['slonce_wejscie'] = wejscie
    df60['moc_u'] = df60['Moc_procent'].to_numpy() / 100.0

    # UWAGA (RAPORT sekcja 7): wspolczynnik_slonca=1.0 jest właściwe TYLKO dla
    # okna kalibracyjnego (wiosna, na którym dopasowano G_S bez tłumienia) -
    # dla prawdziwej zimy ze śniegiem używamy domyślnego tłumienia zimowego
    # (None -> 0,5 z symulacja_fizyczna.WSPOLCZYNNIK_SLONCA_ZIMA), inaczej
    # powtarzamy DOKŁADNIE błąd znaleziony w punkcie 4 (fałszywy cykl dobowy).
    wynik = uruchom_estymator(df60, DT_ESTYMATORA_S, q_stany=Q_STANY, q_d=Q_D_WYBRANE,
                               r_hrt=0.0498, a_zaniku=A_ZANIKU_WYBRANE, wspolczynnik_slonca=None)
    okno_bazy = int(round(24 * 3600 / DT_ESTYMATORA_S))
    baza = baza_sucha(wynik['d_hat'].to_numpy(), okno_bazy)
    d_snow = wynik['d_hat'].to_numpy() - baza

    poczatek = ROZGRZANIE_PUNKTOW_EST
    prog = prog_z_kwantyla_bazy_suchej(d_snow[poczatek:], kwantyl=0.99)
    stan_wykryty = detektor_zdarzen(d_snow, prog=prog, histereza_wzgledna=0.5)

    prawda_snieg = (df60['Snieg_mm'].to_numpy() > 0.0)
    # pomijamy transient startowy filtru w ocenie jakości (nie jest to wina
    # modelu zakłócenia, tylko inicjalizacji x0=0/P0=I - patrz punkt 5)
    maska_oceny = np.zeros(n, dtype=bool)
    maska_oceny[poczatek:] = True

    tp = int(np.sum(stan_wykryty & prawda_snieg & maska_oceny))
    fp = int(np.sum(stan_wykryty & ~prawda_snieg & maska_oceny))
    fn = int(np.sum(~stan_wykryty & prawda_snieg & maska_oceny))
    tn = int(np.sum(~stan_wykryty & ~prawda_snieg & maska_oceny))
    precision = tp / (tp + fp) if (tp + fp) > 0 else float('nan')
    recall = tp / (tp + fn) if (tp + fn) > 0 else float('nan')

    return {
        'prog_detektora_w': prog, 'tp': tp, 'fp': fp, 'fn': fn, 'tn': tn,
        'precision': precision, 'recall': recall,
        'godziny_sniegu_prawda': float(prawda_snieg[poczatek:].sum() * DT_ESTYMATORA_S / 3600.0),
        'godziny_sniegu_wykryte': float((stan_wykryty & maska_oceny).sum() * DT_ESTYMATORA_S / 3600.0),
    }


def main():
    sprzezenie = fiz.SPRZEZENIE_SNIEGU_WLACZONE
    print(f"SPRZEZENIE_SNIEGU_WLACZONE = {sprzezenie} (env SZYNA_SPRZEZENIE_SNIEGU)")

    df_hist, stats = uruchom_norme()

    czas_ponizej_floor_s = float((df_hist['HRT'] < RISK_HRT_ABSOLUTE_FLOOR_C).sum() * DT_SYMULACJI_S)

    print("\n=== WYNIKI SYMULACJI (algorytm_z_normy, zima Wrocław 2024/2025) ===")
    print(f"Sprzężenie śnieg->HRT: {'WŁĄCZONE' if sprzezenie else 'wyłączone'}")
    print(f"Energia: {stats['energia_kwh']:.1f} kWh")
    print(f"Energia zabrana szynie przez śnieg (ground truth modelu): {stats['energia_zabrana_sniegowi_kwh']:.2f} kWh")
    print(f"Godziny ze śniegiem na szynie (Snieg_mm>0): {stats['godziny_ze_sniegiem']:.1f} h")
    print(f"Max grubość śniegu: {stats['max_snieg_mm']:.1f} mm, max lodu: {stats['max_lod_mm']:.1f} mm")
    print(f"Min HRT: {stats['min_hrt']:.1f}°C, max HRT: {stats['max_hrt']:.1f}°C")
    print(f"Czas HRT < {RISK_HRT_ABSOLUTE_FLOOR_C}°C (próg bezpieczeństwa): "
          f"{czas_ponizej_floor_s / 3600:.2f} h")
    print(f"Przełączenia: {stats['przelaczenia']}")

    jakosc = jakosc_detekcji(df_hist)
    print("\n=== JAKOŚĆ DETEKCJI ESTYMATORA (na wyniku tej symulacji) ===")
    print(f"Próg detektora: {jakosc['prog_detektora_w']:.1f} W")
    print(f"Godziny śniegu (prawda fizyczna): {jakosc['godziny_sniegu_prawda']:.1f} h")
    print(f"Godziny śniegu (wykryte estymatorem): {jakosc['godziny_sniegu_wykryte']:.1f} h")
    print(f"TP={jakosc['tp']} FP={jakosc['fp']} FN={jakosc['fn']} TN={jakosc['tn']}")
    print(f"Precision={jakosc['precision']:.3f} Recall={jakosc['recall']:.3f}")

    wiersz = {**stats, 'czas_ponizej_floor_s': czas_ponizej_floor_s, **{f'detekcja_{k}': v for k, v in jakosc.items()}}
    print(f"h_rail_contact = {fiz.SNIEG_H_KONTAKTU:g} kJ/m2/s/C")
    sufiks = ('ON' if sprzezenie else 'OFF') + f'_h{fiz.SNIEG_H_KONTAKTU:g}'
    sciezka = os.path.join(BASE_DIR, f'wyniki_zima_reprezentatywna_sprzezenie_{sufiks}.csv')
    pd.DataFrame([wiersz]).to_csv(sciezka, index=False)
    print(f"\nZapisano: {sciezka}")


if __name__ == '__main__':
    main()
