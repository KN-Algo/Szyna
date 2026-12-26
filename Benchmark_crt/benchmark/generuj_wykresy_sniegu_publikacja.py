# ==============================================================================
# Benchmark_crt/benchmark/generuj_wykresy_sniegu_publikacja.py
#
# Wykresy i tabela do publikacji: sprzężenie zwrotne śnieg <-> szyna grzana.
# Wszystko liczone TĄ SAMĄ fizyką co benchmark (symulacja_fizyczna.uruchom_kontroler
# + SnowClim), z włączonymi poprawkami modelu śniegu (flaga sprzężenia).
#
#   Model (2026-12-04): spadający śnieg odbiera szynie q = 100 W/m² na mm/h
#   opadu śniegu (w.e.), gdy HRT > 0; śnieg zalegający - słaby kontakt
#   h0 = 10 W/(m²K). A = 2,3 m², P_ref = 3856 W (moc jednej opornicy).
#   1) snow_coupling_verification_{EN,PL}.png - weryfikacja ilościowa: na
#      ustaloną, grzaną szynę pada stały śnieg P_s; HRT musi zbiec do
#      T0 - K_H * q * psi * P_s * A / P_ref (psi - udział śniegu w opadzie).
#   2) snow_event_{EN,PL}.png - prawdziwe zdarzenie śnieżne (Wrocław,
#      zima 2024/25, algorytm_z_normy): bez sprzężenia vs ze sprzężeniem.
#   3) snow_season.csv + .tex - tabela sezonowa (+ stary model h=400
#      tylko w CSV, do porównania).
#
# Uruchomienie (ok. 6-7 min, trzy pełne sezony co 10 s):
#   python generuj_wykresy_sniegu_publikacja.py
# ==============================================================================

import os
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, 'Algorytmy'))

import symulacja_fizyczna as sf  # noqa: E402
import snowclim_physical_model as M  # noqa: E402  (ścieżka dodana przez symulacja_fizyczna)
from rejestr_algorytmow import stworz_kontroler  # noqa: E402

OUT = os.path.join(BASE_DIR, 'wykresy_raportu_sniegu', 'publikacja')
POGODA = os.path.join(BASE_DIR, 'Pogoda_pomiary_15_minut', 'wroclaw_15min_2024.csv')
DT = 10.0
Q_W = 100.0                      # [W/m² na mm/h]
Q_KJ = Q_W * 3600.0 / 1e-3 / 1000.0  # [kJ/m² na m w.e.]
H0_W = 10.0                      # [W/(m²K)] kontakt ze śniegiem zalegającym
A_M2 = 2.3                       # [m²] 11,5 m grzanej opornicy x 0,2 m (decyzja użytkownika 2026-12-04)
P_REF_W = sf.SNIEG_MOC_ODNIESIENIA_W

# wariant: (q [kJ/m² na m], h [W/(m²K)], A [m²], sprzężenie)
WARIANTY = {
    'ref': (Q_KJ, H0_W, A_M2, False),
    'opad': (Q_KJ, H0_W, A_M2, True),
    'h400': (0.0, 400.0, 0.8, True),   # stary model (scenariusz pesymistyczny) - tylko CSV
}

# Kolory: paleta kategoryczna zwalidowana (dataviz validate_palette, light) +
# neutralna szarość dla wariantu odniesienia. Styl linii = drugi kanał (druk/CVD).
KOLOR = {'ref': '#7a7a7a', 'opad': '#257de0', 0.5: '#00b894', 1.0: '#257de0', 2.0: '#f47230'}
STYL = {'ref': '--', 'opad': '-', 0.5: '-', 1.0: '-.', 2.0: '-'}

TXT = {
    'EN': {
        'time_h': 'Time since snowfall onset [h]',
        'hrt': 'HRT [°C]', 'd': 'Heat drawn by snow, $-D$ [W]',
        'nosnow': 'no snow', 'ps': '$P_s$ = {p:g} mm/h', 'analytic': 'analytic steady state',
        'at': 'Air temp. [°C]', 'precip': 'Precip. [mm/h w.e.]', 'depth': 'Snow depth [mm]',
        'ref': 'without feedback', 'opad': 'with feedback', 'date': 'Date',
    },
    'PL': {
        'time_h': 'Czas od początku opadu śniegu [h]',
        'hrt': 'HRT [°C]', 'd': 'Ciepło odbierane przez śnieg, $-D$ [W]',
        'nosnow': 'bez śniegu', 'ps': '$P_s$ = {p:g} mm/h', 'analytic': 'stan ustalony (analitycznie)',
        'at': 'Temp. powietrza [°C]', 'precip': 'Opad [mm/h w.e.]', 'depth': 'Grubość śniegu [mm]',
        'ref': 'bez sprzężenia', 'opad': 'ze sprzężeniem', 'date': 'Data',
    },
}


class _SterownikStaly:
    def __init__(self, moc):
        self._moc = moc

    def moc(self, row_data):
        return self._moc


def _symuluj(df_1s, kontroler, metoda, wariant):
    """Jeden przebieg uruchom_kontroler dla wariantu (q, h, A, sprzężenie).
    sprzężenie=False -> szyna oddaje ciepło śniegowi (model śniegu je dostaje),
    ale go NIE traci (jednokierunkowo); poprawki modelu śniegu włączone zawsze."""
    q_kj, h_w, a_m2, sprzezenie = wariant
    zapis = []

    class Model(M.SnowClimPhysicalModel):
        def update(self, *a, **k):
            r = M.SnowClimPhysicalModel.update(self, *a, **k)
            zapis.append(r[2])
            return r

    nazwy = ('SnowClimPhysicalModel', 'SPRZEZENIE_SNIEGU_WLACZONE', 'SNIEG_H_KONTAKTU', 'SNIEG_MOC_ODNIESIENIA_W',
             'SNIEG_Q_OPAD_KJ_M2_NA_M', 'SNIEG_POWIERZCHNIA_KONTAKTU_M2')
    stare = {n: getattr(sf, n) for n in nazwy}
    sf.SnowClimPhysicalModel = Model
    sf.SPRZEZENIE_SNIEGU_WLACZONE = True          # poprawki modelu śniegu ON
    sf.SNIEG_H_KONTAKTU = h_w / 1000.0            # [kJ/m²/s/°C]
    sf.SNIEG_Q_OPAD_KJ_M2_NA_M = q_kj
    sf.SNIEG_POWIERZCHNIA_KONTAKTU_M2 = a_m2
    sf.SNIEG_MOC_ODNIESIENIA_W = P_REF_W if sprzezenie else float('inf')
    try:
        A_wd, B_wd, C_wd, D_wd, A_hd, B_hd, C_hd, D_hd, po = sf.przygotuj_modele_stanowe(dt=DT)
        hw = sf.wylicz_skladowa_pogodowa(df_1s['temperatura_powietrza_C'].to_numpy(), A_wd, B_wd, C_wd, D_wd, DT)
        df_hist, stats, _, _ = sf.uruchom_kontroler('pub', kontroler, metoda, df_1s, hw, A_hd, B_hd, C_hd, D_hd,
                                                     po, dt=DT, print_progress=False)
    finally:
        for n, v in stare.items():
            setattr(sf, n, v)
    df_hist['d_w'] = -np.asarray(zapis) * a_m2 * 1000.0 / DT
    return df_hist, stats


def _psnow(at, dew):
    """Udział śniegu w opadzie (Jennings i in. 2018) - ta sama formuła co w modelu."""
    es = lambda t: 6.112 * np.exp(17.67 * t / (t + 243.5))  # noqa: E731
    rh = min(max(100.0 * es(dew) / es(at), 0.0), 100.0)
    return 1.0 / (1.0 + np.exp(-10.04 + 1.41 * at + 0.09 * rh))


# ------------------------------------------------------------------------------
# 1) Weryfikacja ilościowa sprzężenia
# ------------------------------------------------------------------------------

def weryfikacja():
    n = int(24 * 3600 / DT)
    t0_h = 8.0
    k0 = int(t0_h * 3600 / DT)
    at, dew = -2.0, -4.0
    moc_pct = 30.0
    psi = _psnow(at, dew)
    natezenia = (0.5, 1.0, 2.0)  # [mm/h w.e.]

    def df_pogody(ps_mm_h):
        opad = np.zeros(n)
        opad[k0:] = ps_mm_h / 3600.0  # [mm/s]
        return pd.DataFrame({
            'Timestamp': pd.date_range('2025-01-15 00:00', periods=n, freq=f'{DT:g}s'),
            'temperatura_powietrza_C': np.full(n, at), 'punkt_rosy_C': np.full(n, dew),
            'wiatr_m_s': np.full(n, 2.0), 'naslonecznienie_sekundy': np.zeros(n), 'opad_mm': opad,
        })

    wyniki = {}
    wyniki['ref'], _ = _symuluj(df_pogody(0.0), _SterownikStaly(moc_pct), 'moc', WARIANTY['opad'])
    for ps in natezenia:
        wyniki[ps], _ = _symuluj(df_pogody(ps), _SterownikStaly(moc_pct), 'moc', WARIANTY['opad'])

    T0 = float(wyniki['ref']['HRT'].iloc[k0 - 1])
    k6 = k0 + int(6 * 3600 / DT)
    tabela = []
    for ps in natezenia:
        d_an = -Q_W * psi * ps * A_M2
        T_an = T0 + sf.K_H * d_an / P_REF_W
        T_sim = float(wyniki[ps]['HRT'].iloc[k6])
        tabela.append({'P_s_mm_h': ps, 'psi': psi, 'T0_C': T0, 'HRT_analityczne_C': T_an, 'HRT_symulacja_C': T_sim,
                       'blad_C': T_sim - T_an, 'D_analityczne_W': d_an,
                       'D_symulacja_W': float(wyniki[ps]['d_w'].iloc[k6]),
                       'snieg_po_6h_mm': float(wyniki[ps]['Snieg_mm'].iloc[k6]),
                       'snieg_max_mm': float(wyniki[ps]['Snieg_mm'].max())})
    tab = pd.DataFrame(tabela)
    tab.to_csv(os.path.join(OUT, 'snow_coupling_verification.csv'), index=False)
    print(tab.round(4).to_string(index=False))

    t_h = np.arange(n) * DT / 3600.0 - t0_h
    for jez, T in TXT.items():
        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.0, 5.6), sharex=True,
                                       gridspec_kw={'height_ratios': [3, 2]})
        ax1.plot(t_h, wyniki['ref']['HRT'], STYL['ref'], color=KOLOR['ref'], lw=2, label=T['nosnow'])
        for ps in natezenia:
            ax1.plot(t_h, wyniki[ps]['HRT'], STYL[ps], color=KOLOR[ps], lw=2, label=T['ps'].format(p=ps))
            ax2.plot(t_h, -wyniki[ps]['d_w'], STYL[ps], color=KOLOR[ps], lw=2, label=T['ps'].format(p=ps))
        for _, w in tab.iterrows():
            ax1.axhline(w['HRT_analityczne_C'], color='#222222', lw=0.8, ls=':', zorder=0)
        ax1.plot([], [], ls=':', color='#222222', lw=0.8, label=T['analytic'])
        ax1.set_ylabel(T['hrt'])
        ax1.set_xlim(-2, 8)
        ax1.legend(loc='lower left', fontsize=8, frameon=False)
        ax2.set_ylabel(T['d'])
        ax2.set_xlabel(T['time_h'])
        for ax in (ax1, ax2):
            ax.grid(True, color='#e6e6e6', lw=0.6)
            ax.axvline(0, color='#9c9c9c', lw=0.8)
            for sp in ('top', 'right'):
                ax.spines[sp].set_visible(False)
        fig.tight_layout()
        fig.savefig(os.path.join(OUT, f'snow_coupling_verification_{jez}.png'), dpi=200)
        plt.close(fig)
    return tab


# ------------------------------------------------------------------------------
# 2+3) Sezon Wrocław 2024/25: trzy warianty, tabela + wybrane zdarzenie
# ------------------------------------------------------------------------------

def sezon():
    df_1s = sf.wczytaj_pogode_1s(POGODA, dt=DT)
    wyniki, wiersze = {}, []
    for klucz, war in WARIANTY.items():
        k, met = stworz_kontroler('algorytm_z_normy')
        print(f'Sezon: wariant {klucz} {war}...')
        df_hist, st = _symuluj(df_1s, k, met, war)
        wyniki[klucz] = df_hist
        d = df_hist['d_w'].to_numpy()
        wiersze.append({
            'wariant': klucz, 'q_W_m2_na_mm_h': war[0] / 3600.0, 'h_W_m2K': war[1], 'A_m2': war[2],
            'sprzezenie': war[3],
            'energia_grzania_kWh': st['energia_kwh'],
            'cieplo_odebrane_przez_snieg_kWh': float(-d.sum() * DT / 3.6e6),
            'godziny_snieg_na_szynie_h': st['godziny_ze_sniegiem'],
            'godziny_snieg_odbiera_cieplo_h': float((d < -1.0).sum() * DT / 3600.0),
            'max_cieplo_odebrane_W': float(-d.min()),
            'max_grubosc_sniegu_mm': st['max_snieg_mm'],
            'min_HRT_C': st['min_hrt'], 'przelaczenia': st['przelaczenia'],
        })
    tab = pd.DataFrame(wiersze)
    tab.to_csv(os.path.join(OUT, 'snow_season.csv'), index=False)
    print(tab.round(3).to_string(index=False))
    # Wiersze tabeli LaTeX (bez jinja2) - wklejane do tabeli w tekście pracy.
    with open(os.path.join(OUT, 'snow_season.tex'), 'w', encoding='utf-8') as f:
        for _, w in tab[tab['wariant'] != 'h400'].iterrows():
            f.write(f"{w['wariant']} & {w['energia_grzania_kWh']:.1f} & {w['cieplo_odebrane_przez_snieg_kWh']:.2f} & "
                    f"{w['godziny_snieg_odbiera_cieplo_h']:.1f} & {w['max_grubosc_sniegu_mm']:.1f} & "
                    f"{w['min_HRT_C']:.1f} \\\\\n")

    # Zdarzenie: 48 h z największym opadem przy AT <= 0.5 °C (opad w postaci śniegu).
    ref = wyniki['ref']
    sniegowy = ref['PRECIP_opad_1s'].to_numpy() * (ref['AT'].to_numpy() <= 0.5) * DT
    godz = pd.Series(sniegowy, index=ref['Timestamp']).resample('1h').sum()
    koniec = godz.rolling(48).sum().idxmax()
    t_a, t_b = koniec - pd.Timedelta(hours=60), koniec + pd.Timedelta(hours=24)
    print(f'Zdarzenie: {t_a} -> {t_b}')

    for jez, T in TXT.items():
        fig, ax = plt.subplots(5, 1, figsize=(8.0, 10.0), sharex=True,
                               gridspec_kw={'height_ratios': [1.2, 1.2, 2, 2, 2]})
        m = (ref['Timestamp'] >= t_a) & (ref['Timestamp'] <= t_b)
        ts = ref['Timestamp'][m]
        ax[0].plot(ts, ref['AT'][m], color='#222222', lw=1.5)
        ax[0].axhline(0, color='#9c9c9c', lw=0.8)
        ax[0].set_ylabel(T['at'])
        opad_h = pd.Series(ref['PRECIP_opad_1s'][m].to_numpy() * 3600.0, index=ts).resample('1h').mean()
        ax[1].bar(opad_h.index, opad_h.values, width=1 / 24 * 0.9, color='#257de0', align='edge')
        ax[1].set_ylabel(T['precip'])
        etyk = {'ref': T['ref'], 'opad': T['opad']}
        for klucz in ('ref', 'opad'):
            w = wyniki[klucz][m]
            ax[2].plot(ts, w['Snieg_mm'], STYL[klucz], color=KOLOR[klucz], lw=1.8, label=etyk[klucz])
            ax[4].plot(ts, w['HRT'], STYL[klucz], color=KOLOR[klucz], lw=1.2, label=etyk[klucz])
            if klucz != 'ref':
                qd = pd.Series(-w['d_w'].to_numpy(), index=ts).resample('5min').mean()
                ax[3].plot(qd.index, qd.values, STYL[klucz], color=KOLOR[klucz], lw=1.5,
                           label=etyk[klucz])
        ax[2].set_ylabel(T['depth'])
        ax[3].set_ylabel(T['d'])
        ax[4].set_ylabel(T['hrt'])
        ax[4].set_xlabel(T['date'])
        ax[2].legend(fontsize=8, frameon=False, loc='upper left')
        ax[3].legend(fontsize=8, frameon=False, loc='upper left')
        for a in ax:
            a.grid(True, color='#e6e6e6', lw=0.6)
            for s in ('top', 'right'):
                a.spines[s].set_visible(False)
        fig.autofmt_xdate()
        fig.tight_layout()
        fig.savefig(os.path.join(OUT, f'snow_event_{jez}.png'), dpi=200)
        plt.close(fig)
    return tab


class _SterownikOdtworz:
    """Odtwarza zapisany przebieg mocy [%] krok po kroku (ten sam sygnał
    grzania w obu wariantach - różnica HRT wynika wtedy wyłącznie ze śniegu)."""

    def __init__(self, moce):
        self._moce = list(moce)
        self._i = 0

    def moc(self, row_data):
        p = self._moce[min(self._i, len(self._moce) - 1)]
        self._i += 1
        return p


TXT_TYDZ = {
    'EN': {'snow': 'Snowfall [mm/h w.e.]', 'without': 'model without snow', 'with': 'model with snow',
           'hrt': 'HRT, same heating [°C]', 'e': 'Heating energy,\nLET-1 control [kWh]'},
    'PL': {'snow': 'Opad śniegu [mm/h w.e.]', 'without': 'model bez śniegu', 'with': 'model ze śniegiem',
           'hrt': 'HRT, to samo grzanie [°C]', 'e': 'Energia grzania,\nsterowanie LET-1 [kWh]'},
}


def tydzien():
    """Przykładowy tydzień (7 dni z największym opadem przy AT <= 1 °C):
    (a) HRT przy TYM SAMYM przebiegu grzania (zapisanym z wariantu bez śniegu)
        - model bez śniegu vs model ze śniegiem; różnica = wpływ śniegu;
    (b) energia grzania przy sterowaniu automatem LET-1 w obu modelach."""
    df_1s = sf.wczytaj_pogode_1s(POGODA, dt=DT)
    ts = pd.to_datetime(df_1s['Timestamp'])
    waga = pd.Series(df_1s['opad_mm'].to_numpy() * (df_1s['temperatura_powietrza_C'].to_numpy() <= 1.0),
                     index=ts).resample('1h').sum()
    koniec = waga.rolling(7 * 24).sum().idxmax().floor('D') + pd.Timedelta(days=1)
    t_a = koniec - pd.Timedelta(days=7)
    t_0 = t_a - pd.Timedelta(days=2)  # rozbieg modelu (stan początkowy szyny i śniegu)
    sub = df_1s[(ts >= t_0) & (ts < koniec)].reset_index(drop=True)
    print(f'Tydzień: {t_a} -> {koniec}')

    k, met = stworz_kontroler('algorytm_z_normy')
    ref_cl, st_ref = _symuluj(sub, k, met, WARIANTY['ref'])
    k, met = stworz_kontroler('algorytm_z_normy')
    sn_cl, st_sn = _symuluj(sub, k, met, WARIANTY['opad'])
    moce = ref_cl['Moc_procent'].to_numpy()
    kontrola, _ = _symuluj(sub, _SterownikOdtworz(moce), 'moc', WARIANTY['ref'])
    sn_ol, _ = _symuluj(sub, _SterownikOdtworz(moce), 'moc', WARIANTY['opad'])
    blad = float(np.max(np.abs(kontrola['HRT'].to_numpy() - ref_cl['HRT'].to_numpy())))
    print(f'Kontrola odtworzenia mocy: max |dHRT| = {blad:.2e} °C (musi być ~0)')

    m = pd.to_datetime(ref_cl['Timestamp']) >= t_a
    t = pd.to_datetime(ref_cl['Timestamp'])[m]
    dh = (sn_ol['HRT'] - ref_cl['HRT'])[m]
    e_ref = ref_cl['Energia_kWh_1s'][m].cumsum()
    e_sn = sn_cl['Energia_kWh_1s'][m].cumsum()
    psi = np.array([_psnow(a, d) for a, d in zip(sub['temperatura_powietrza_C'], sub['punkt_rosy_C'])])
    opad_sn = pd.Series(sub['opad_mm'].to_numpy() * psi * 3600.0, index=pd.to_datetime(sub['Timestamp']))  # [mm/s] -> [mm/h]
    opad_sn = opad_sn[opad_sn.index >= t_a].resample('1h').mean()
    podsum = {'tydzien_od': t_a, 'tydzien_do': koniec,
              'max_spadek_HRT_C': float(-dh.min()), 'sredni_spadek_HRT_gdy_snieg_C': float(-dh[sn_ol['d_w'][m] < -1].mean()),
              'energia_bez_sniegu_kWh': float(e_ref.iloc[-1]), 'energia_ze_sniegiem_kWh': float(e_sn.iloc[-1]),
              'cieplo_odebrane_kWh': float(-sn_cl['d_w'][m].sum() * DT / 3.6e6),
              'opad_sniegu_suma_mm': float(opad_sn.sum())}
    pd.DataFrame([podsum]).to_csv(os.path.join(OUT, 'snow_week.csv'), index=False)
    print(pd.Series(podsum).to_string())

    for jez in ('EN', 'PL'):
        T, U = TXT[jez], TXT_TYDZ[jez]
        fig, ax = plt.subplots(5, 1, figsize=(8.0, 10.0), sharex=True,
                               gridspec_kw={'height_ratios': [1.2, 1.2, 2.4, 1.6, 1.6]})
        ax[0].plot(t, sub['temperatura_powietrza_C'][m.to_numpy()].to_numpy(), color='#222222', lw=1.3)
        ax[0].axhline(0, color='#9c9c9c', lw=0.8)
        ax[0].set_ylabel(T['at'])
        ax[1].bar(opad_sn.index, opad_sn.values, width=1 / 24 * 0.9, color='#257de0', align='edge')
        ax[1].set_ylabel(U['snow'])
        ax[2].plot(t, ref_cl['HRT'][m], '--', color=KOLOR['ref'], lw=1.4, label=U['without'])
        ax[2].plot(t, sn_ol['HRT'][m], '-', color=KOLOR['opad'], lw=1.2, label=U['with'])
        ax[2].set_ylabel(U['hrt'])
        ax[2].legend(fontsize=8, frameon=False, loc='upper right')
        qd = pd.Series(-sn_ol['d_w'][m].to_numpy(), index=t).resample('5min').mean()
        ax[3].plot(qd.index, qd.values, color=KOLOR['opad'], lw=1.2)
        ax[3].set_ylabel(T['d'])
        ax[4].plot(t, e_ref, '--', color=KOLOR['ref'], lw=1.6, label=f"{U['without']}: {e_ref.iloc[-1]:.1f} kWh")
        ax[4].plot(t, e_sn, '-', color=KOLOR['opad'], lw=1.6, label=f"{U['with']}: {e_sn.iloc[-1]:.1f} kWh")
        ax[4].set_ylabel(U['e'])
        ax[4].set_xlabel(T['date'])
        ax[4].legend(fontsize=8, frameon=False, loc='upper left')
        for a in ax:
            a.grid(True, color='#e6e6e6', lw=0.6)
            for s in ('top', 'right'):
                a.spines[s].set_visible(False)
        fig.autofmt_xdate()
        fig.tight_layout()
        fig.savefig(os.path.join(OUT, f'snow_week_{jez}.png'), dpi=200)
        plt.close(fig)
    return podsum


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    weryfikacja()
    sezon()
    tydzien()
    print(f'Zapisano w: {OUT}')
