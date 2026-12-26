# ==============================================================================
# Benchmark_crt/benchmark/kalibracja_estymatora_sniegu.py
#
# Kalibracja filtru Kalmana (estymator_zaklocenia_sniegu.py) na REALNYCH
# danych suchych (brief, zadanie C2): log urządzenia 2026-04-15..05-06
# (Identyfikacja/Identyfikacja/algo (4).log), gdzie - POTWIERDZONE przez
# użytkownika - moc grzania POZA dwoma oknami testu skokowego była ZAWSZE
# zero. d̂ na tych danych to więc CZYSTY błąd modelu (pogoda/słońce/brak
# wiatru w modelu szyny), nie ukryte grzanie - dokładnie to, co baza sucha ma
# reprezentować.
#
# Źródła danych (OBA z tego samego okna czasowego, żeby się zgadzały):
#   - CRT/HRT/AT/moc: Identyfikacja/Identyfikacja/algo (4).log (identyfikacja_miso.wczytaj_log)
#   - słońce/wiatr: Identyfikacja/Identyfikacja/pogoda_wroclaw_popowice_15min.csv
#     (TEN SAM plik, którym dopasowano G_S w dopasowanie_nasloneczenia.py -
#     spójność z tym, jak w ogóle powstały stałe K_S_HRT/K_S_CRT)
#
# POZA mocą (resampling WŁASNY, nie identyfikacja_miso.resampluj - ta funkcja
# dla kanałów "dyskretnych" robi merge_asof na NAJBLIŻSZYM WIERSZU wstecz,
# który w >95% przypadków sam ma NaN, więc NIE forward-filluje realnie -
# dałoby to prawie wszędzie NaN zamiast potwierdzonego zera) moc jest budowana
# WPROST z potwierdzonego faktu: zero wszędzie poza dwoma oknami testu, w
# oknach - prawdziwy pomiar PWRL1+PWRL2 zresamplowany liniowo.
#
# Uruchomienie: python kalibracja_estymatora_sniegu.py
# ==============================================================================

import os
import sys
import time

import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
IDENTYFIKACJA_DIR = os.path.normpath(os.path.join(BASE_DIR, '..', '..', 'Identyfikacja', 'Identyfikacja'))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, IDENTYFIKACJA_DIR)

import identyfikacja_miso as im  # noqa: E402  (parser surowego logu urządzenia)
import wejscie_slonca  # noqa: E402

from estymator_zaklocenia_sniegu import (  # noqa: E402
    baza_sucha, detektor_zdarzen, prog_z_kwantyla_bazy_suchej, strojenie_grid,
    uruchom_estymator,
)
from model_stanowy_szyny import MOC_ODNIESIENIA_W  # noqa: E402

DT_S = 60.0  # krok kalibracji - celowo grubszy niż produkcyjny (10s), żeby
             # przeglądy siatki (q_d x a_zaniku) liczyły się w rozsądnym czasie;
             # dt=60s dalej jest >>mniejsze niż najszybsza stała czasowa (TZ_H≈204s).
LAT, LON = 51.121933, 17.005006  # Wrocław Popowice - patrz wejscie_slonca.LOKALIZACJE['wroclaw']

# WAŻNE: to są TE SAME dane (Wrocław, wiosna 2026), na których w ogóle
# dopasowano G_S,HRT/G_S,CRT (Identyfikacja/Identyfikacja/dopasowanie_nasloneczenia.py)
# - czyli BEZ zimowego tłumienia 0.5 (to tłumienie dotyczy ekstrapolacji na
# ZIMĘ ze śniegiem/lodem, nie okresu, na którym dopasowanie faktycznie
# powstało). Pominięcie tego (domyślne 0.5 z symulacja_fizyczna.py) w
# PIERWSZEJ wersji tego skryptu dawało systematyczne niedoszacowanie
# nasłonecznienia i w konsekwencji ogromny, fałszywy cykl dobowy w d̂
# (54 W w nocy -> 478 W po południu) oraz skrajnie złe NIS/Ljung-Box -
# znalezisko opisane w RAPORT_snieg_zaklocenie.md.
WSPOLCZYNNIK_SLONCA = 1.0


def wczytaj_dane_suche():
    print("Wczytywanie surowego logu urządzenia...")
    df_log, okna = im.wczytaj_log(im.LOG_PATH)  # 2026-12-03: log z poprawionym znakiem

    siatka = pd.date_range(df_log['Timestamp'].min(), df_log['Timestamp'].max(), freq=f'{DT_S}s')
    t_num = df_log['Timestamp'].to_numpy().astype('int64')
    siatka_num = siatka.to_numpy().astype('int64')

    df = pd.DataFrame({'Timestamp': siatka})
    for kol in ('CRT', 'HRT', 'AT'):
        df[kol] = np.interp(siatka_num, t_num, df_log[kol].to_numpy())

    # --- Moc: ZERO wszędzie poza oknami testu (potwierdzony fakt użytkownika),
    # w oknach - prawdziwy pomiar, interpolowany liniowo z jego własnej
    # (rzadszej, nieregularnej) siatki czasowej ALGOp3. ---
    df['moc_w'] = 0.0
    df_moc = df_log.dropna(subset=['PWRL1']).copy()
    moc_suma = (df_moc['PWRL1'].to_numpy() + df_moc['PWRL2'].to_numpy())
    moc_t_num = df_moc['Timestamp'].to_numpy().astype('int64')
    for poczatek, koniec in okna:
        w_oknie = (siatka >= poczatek) & (siatka <= koniec)
        if not w_oknie.any():
            continue
        w_oknie_zrodlo = (df_moc['Timestamp'] >= poczatek) & (df_moc['Timestamp'] <= koniec)
        if w_oknie_zrodlo.sum() < 2:
            continue
        df.loc[w_oknie, 'moc_w'] = np.interp(
            siatka_num[w_oknie], moc_t_num[w_oknie_zrodlo.to_numpy()],
            moc_suma[w_oknie_zrodlo.to_numpy()])
    df['moc_u'] = df['moc_w'] / MOC_ODNIESIENIA_W

    # --- Słońce: ten sam plik/geometria co dopasowanie_nasloneczenia.py ---
    print("Wczytywanie danych słonecznych (ten sam zakres dat, Wrocław Popowice)...")
    df_pog = pd.read_csv(os.path.join(IDENTYFIKACJA_DIR, 'pogoda_wroclaw_popowice_15min.csv'))
    df_pog['Timestamp'] = pd.to_datetime(df_pog['Timestamp'])
    utc_zrodlo = wejscie_slonca.na_utc(df_pog['Timestamp'], 'Europe/Warsaw')
    utc_siatka = wejscie_slonca.na_utc(siatka, 'Europe/Warsaw')
    krok_zrodlowy_s = float(df_pog['Timestamp'].diff().dropna().dt.total_seconds().median())
    _, _, wejscie = wejscie_slonca.wejscie_slonca(
        utc_zrodlo, df_pog['naslonecznienie_sekundy'].to_numpy(), krok_zrodlowy_s, utc_siatka, LAT, LON)
    df['slonce_wejscie'] = wejscie

    print(f"Siatka kalibracyjna: {len(df)} próbek co {DT_S:g}s "
          f"({df['Timestamp'].min()} -> {df['Timestamp'].max()}), "
          f"moc > 0 w {(df['moc_w'] > 0).sum()} próbkach ({len(okna)} okien testu).")
    return df


def main():
    df = wczytaj_dane_suche()

    # --- Podział strojenie/walidacja wg brief C2: pierwsze 2/3 do strojenia,
    # ostatnia 1/3 do testu - CHRONOLOGICZNIE, nie losowo (unika przecieku
    # informacji z przyszłości do przeszłości przy dobieraniu Q/R). ---
    n = len(df)
    granica = int(n * 2 / 3)
    df_strojenie, df_walidacja = df.iloc[:granica].copy(), df.iloc[granica:].copy()
    print(f"\nPodział: {len(df_strojenie)} próbek strojenie, {len(df_walidacja)} próbek walidacja.")

    # --- R z danych: metoda pierwszych różnic (patrz docstring w module) na
    # CAŁEJ serii strojenia poza oknami testu (gdzie HRT realnie, szybko się
    # zmienia - różnice tam mierzyłyby DYNAMIKĘ, nie szum czujnika). ---
    poza_testem = df_strojenie['moc_w'] == 0.0
    r_hrt = float(np.var(np.diff(df_strojenie.loc[poza_testem, 'HRT'])) / 2.0)
    r_crt = float(np.var(np.diff(df_strojenie.loc[poza_testem, 'CRT'])) / 2.0)
    print(f"\nR z danych (metoda pierwszych różnic, poza oknami testu): "
          f"R_HRT={r_hrt:.5f} °C² (std={np.sqrt(r_hrt):.4f} °C), "
          f"R_CRT={r_crt:.5f} °C² (std={np.sqrt(r_crt):.4f} °C)")

    # --- Strojenie siatki Q_d / a_zaniku na danych strojenia ---
    print("\nPrzeszukiwanie siatki (q_d, a_zaniku) - tylko HRT jako pomiar...")
    t0 = time.time()
    kandydaci_q_d = [100.0, 1000.0, 10000.0, 100000.0]
    kandydaci_a = [1.0, 0.999, 0.995]
    tabela = strojenie_grid(df_strojenie, DT_S, kandydaci_q_d, kandydaci_a, r_hrt=r_hrt,
                             wspolczynnik_slonca=WSPOLCZYNNIK_SLONCA)
    print(tabela.to_string(index=False))
    print(f"(czas: {time.time() - t0:.1f}s)")

    najlepszy = tabela.iloc[0]
    q_d, a_zaniku = float(najlepszy['q_d']), float(najlepszy['a_zaniku'])
    print(f"\nWybrane: q_d={q_d}, a_zaniku={a_zaniku} "
          f"(NIS={najlepszy['nis_sredni']:.3f}, Ljung-Box={najlepszy['ljung_box']:.1f})")

    # --- Baza sucha na CAŁEJ serii (strojenie+walidacja) - ten sam filtr,
    # dobrany na strojeniu, uruchomiony przyczynowo na całości. ---
    print("\nUruchamianie finalnego filtru na całej serii (strojenie+walidacja)...")
    wynik = uruchom_estymator(df, DT_S, q_stany=1e-6, q_d=q_d, r_hrt=r_hrt, a_zaniku=a_zaniku,
                               wspolczynnik_slonca=WSPOLCZYNNIK_SLONCA)
    okno_bazy = int(round(24 * 3600 / DT_S))  # 24h, przyczynowo
    baza = baza_sucha(wynik['d_hat'].to_numpy(), okno_bazy)
    d_snow = wynik['d_hat'].to_numpy() - baza

    print(f"\nRozkład d̂ [W] na całej serii: "
          f"średnia={wynik['d_hat'].mean():.1f}, std={wynik['d_hat'].std():.1f}, "
          f"min={wynik['d_hat'].min():.1f}, max={wynik['d_hat'].max():.1f}")
    print(f"Rozkład d̂_snow (po odjęciu bazy suchej): "
          f"średnia={d_snow.mean():.1f}, std={d_snow.std():.1f}")

    prog = prog_z_kwantyla_bazy_suchej(d_snow, kwantyl=0.99)
    stan_detektora = detektor_zdarzen(d_snow, prog=prog, histereza_wzgledna=0.5)
    odsetek_alarmow = stan_detektora.mean()
    print(f"\nPróg detektora (kwantyl 99%): {prog:.1f} W")
    print(f"Odsetek czasu z aktywnym alarmem na DANYCH SUCHYCH (fałszywe alarmy, "
          f"bo wiadomo że to nie śnieg): {odsetek_alarmow * 100:.2f}% "
          f"(oczekiwane rzędu 1%, jeśli próg jest sensowny)")

    # --- Zależność d̂ od pory doby (systematyczny błąd modelu, np. słońce) ---
    df_wynik = df.copy()
    df_wynik['d_hat'] = wynik['d_hat'].to_numpy()
    df_wynik['godzina'] = df_wynik['Timestamp'].dt.hour
    po_godzinach = df_wynik.groupby('godzina')['d_hat'].mean()
    print("\nŚrednie d̂ wg godziny doby (cykl dobowy = błąd systematyczny, np. modelu słonecznego):")
    print(po_godzinach.round(1).to_string())

    df_wynik.to_csv(os.path.join(BASE_DIR, 'wyniki_estymatora_sniegu_baza_sucha.csv'), index=False)
    print(f"\nZapisano: {os.path.join(BASE_DIR, 'wyniki_estymatora_sniegu_baza_sucha.csv')}")


if __name__ == '__main__':
    main()
