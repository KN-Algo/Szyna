# Algorytmy/funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie.py
#
# (2026-12-12) Jak funkcja_fuzzy_ryzyko_najbardziej_agresywny_model_adaptacyjny_przeszukiwanie.py - ta sama
# funkcja ryzyka, ten sam silnik fuzzy (progi NAJBARDZIEJ_AGRESYWNE), ten sam mnożnik energia/ryzyko
# (MOCNY_PLUS) i to samo przeszukiwanie momentu załączenia - JEDYNA różnica: model obiektu.
#   stary: model_obiektu_rls.ModelObiektuRLS (jeden RLS a,b,c; przeszukiwanie dostaje K=a/b, T=1/b)
#   nowy:  model_obiektu_rls_e.ModelObiektuRLS_E (model E z dwoma RLS: pogoda / grzanie;
#          przeszukiwanie dostaje K = K[°C/kW] * P_nom, T = 40 min; korekta = clamp(K0/K, 1, 2))
# Stary algorytm zostaje bez zmian jako punkt odniesienia.

from funkcja_ryzyka_wspolne import KontrolerRyzykaBazowy
from rdzen_kontrolera import NANOS_PER_BIN, HORIZON_STEPS
from energia_ryzyko_wspolna import OcenaEnergiaRyzyko, WARIANT_MOCNY_PLUS
from przeszukiwanie_momentu_zalaczenia import wybierz_moment_zalaczenia, wybierz_moment_zalaczenia_z_modelu
from silniki_fuzzy import klamra_fl1
from funkcja_fuzzy_ryzyko_najbardziej_agresywny_model_adaptacyjny_przeszukiwanie import _fuzzy_najbardziej_agresywny
from model_obiektu_rls_e import ModelObiektuRLS_E, LAMBDA_POGODA


class KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSEPrzeszukiwanie(KontrolerRyzykaBazowy):
    MODEL_KLASA = ModelObiektuRLS_E     # wariant z modelem C: funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_c_przeszukiwanie.py
    # 2026-12-13: True -> przeszukiwanie przewiduje HRT wprost modelem (E/C) zamiast CRT + FOPDT(K, T)
    # (warianty *_przeszukiwanie_model, plik funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_przeszukiwanie_model.py).
    PRZESZUKIWANIE_Z_MODELU = False

    def __init__(self, max_switches_per_day=12, lam_pogoda=LAMBDA_POGODA):
        super().__init__()
        self.max_switches_per_day = max_switches_per_day
        self._model = self.MODEL_KLASA(lam_pogoda=lam_pogoda)
        self._ocena_energia_ryzyko = OcenaEnergiaRyzyko(**WARIANT_MOCNY_PLUS)

        self._ostatni_bin_przeszukania = None
        self._dozwolone_grzanie_w_bloku = True
        self._ostatnia_moc_rzeczywista = 0.0
        self._przeszukan_z_modelu = 0
        self._przeszukan_fopdt = 0

    def _krok_modelu_rls_e(self, row_data, hrt_temp, at_temp):
        ghi = float(row_data.get('GHI_PRZYBLIZONE_W_M2', 0.0))
        self._model.krok(row_data['Timestamp'], hrt_temp, at_temp, ghi, self._ostatnia_moc_rzeczywista / 100.0)
        self._dodaj_flopy(30)

    def fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie(self, row_data):
        hrt_temp = float(row_data['HRT_temp_grzana'])
        at_temp = float(row_data['AT_temp_powietrza'])

        if self._autotest_startowy(row_data):
            # Model E uczy się także w trakcie autotestu (pełna moc = okno grzania).
            self._krok_modelu_rls_e(row_data, hrt_temp, at_temp)
            self._ostatnia_moc_rzeczywista = self._ostatnia_moc_autotestu
            return self._ostatnia_moc_autotestu, {'faza': 'autotest', 'autotest_wynik': self.autotest_result}

        czas_teraz = row_data['Timestamp']
        crt_temp = float(row_data['CRT_temp_niegrzana'])
        precip = float(row_data['PRECIP_opad'])
        snow = float(row_data['SNOW_snieg'])

        self._krok_modelu_rls_e(row_data, hrt_temp, at_temp)
        a, b = self._model.a_b_dla_przeszukiwania()
        korekta = self._model.korekta()

        target_temperature, need_heat, reason, forecast_min_c, warmup_soon = \
            self._evaluate_risk_setpoint(row_data)

        poziom_ryzyka = self._poziom_ryzyka_funkcji(reason)
        deficyt_prognozy_c = max(0.0, target_temperature - forecast_min_c)

        if need_heat:
            bin_id = czas_teraz.value // NANOS_PER_BIN
            if bin_id != self._ostatni_bin_przeszukania:
                self._ostatni_bin_przeszukania = bin_id
                forecast_crt_pelna = self._prognoza_crt_pelna(czas_teraz)
                if len(forecast_crt_pelna) >= 1:
                    intensywnosc_opadu = self._prognoza_intensywnosci_opadu(row_data, precip + snow)
                    while len(forecast_crt_pelna) < HORIZON_STEPS:
                        forecast_crt_pelna.append(forecast_crt_pelna[-1])
                    while len(intensywnosc_opadu) < HORIZON_STEPS:
                        intensywnosc_opadu = list(intensywnosc_opadu) + [intensywnosc_opadu[-1]]
                    predyktor = self._model.predyktor(czas_teraz, hrt_temp) if self.PRZESZUKIWANIE_Z_MODELU else None
                    at_prognoza = list(self.temperature_prediction() or []) if predyktor is not None else []
                    if predyktor is not None and at_prognoza:
                        while len(at_prognoza) < HORIZON_STEPS:
                            at_prognoza.append(at_prognoza[-1])
                        ghi_teraz = float(row_data.get('GHI_PRZYBLIZONE_W_M2', 0.0))
                        najlepszy, _ = wybierz_moment_zalaczenia_z_modelu(
                            predyktor, at_prognoza[:HORIZON_STEPS], [ghi_teraz] * HORIZON_STEPS, target_temperature,
                            intensywnosc_opadu[:HORIZON_STEPS], korekta, poziom_ryzyka,
                            self._ocena_energia_ryzyko, _fuzzy_najbardziej_agresywny,
                        )
                        self._przeszukan_z_modelu += 1
                    else:
                        najlepszy, _ = wybierz_moment_zalaczenia(
                            a, b, hrt_temp, crt_temp, self._ostatnia_moc_rzeczywista,
                            forecast_crt_pelna[:HORIZON_STEPS], target_temperature,
                            intensywnosc_opadu[:HORIZON_STEPS], korekta, poziom_ryzyka,
                            self._ocena_energia_ryzyko, _fuzzy_najbardziej_agresywny,
                        )
                        self._przeszukan_fopdt += 1
                    self._dozwolone_grzanie_w_bloku = (najlepszy == 0)
                else:
                    self._dozwolone_grzanie_w_bloku = True

        if not need_heat or not self._dozwolone_grzanie_w_bloku:
            power_percent = 0.0
            mnoznik_er = self._ocena_energia_ryzyko.krok_oceny(poziom_ryzyka, deficyt_prognozy_c, 0.0)
        else:
            jest_snieg = snow > 0.0
            jest_deszcz = precip > 0.0
            blad_T_efektywny = (target_temperature - hrt_temp) * korekta
            wynik = _fuzzy_najbardziej_agresywny(blad_T_efektywny, hrt_temp, jest_snieg, jest_deszcz)
            mnoznik_er = self._ocena_energia_ryzyko.krok_oceny(poziom_ryzyka, deficyt_prognozy_c, wynik)
            power_percent = klamra_fl1(wynik * mnoznik_er)
            self._dodaj_flopy(40 + 9 + 5)

        self._ostatnia_moc_rzeczywista = power_percent
        self._krok_modelu(power_percent)

        par = self._model.parametry()
        diagnostics = {
            'target_temperature': target_temperature,
            'need_heat': need_heat,
            'reason': reason,
            'forecast_min_c': forecast_min_c,
            'warmup_soon': warmup_soon,
            'model_K_C_na_kW': float(par['K_C_na_kW']),
            'model_K_pelna_moc_C': float(self._model.K_pelna_moc()),
            'korekta_bledu': float(korekta),
            'mnoznik_energia_ryzyko': float(mnoznik_er),
            'waga_ryzyka': float(self._ocena_energia_ryzyko.waga_ryzyka),
            'dozwolone_grzanie_w_bloku': bool(self._dozwolone_grzanie_w_bloku),
        }
        return power_percent, diagnostics
