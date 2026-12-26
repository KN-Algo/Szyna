# Algorytmy/funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model_crt_zjawiska.py
#
# (2026-12-20, koncepcja użytkownika) Jak fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model_crt
# (model E HRT + przeszukiwanie z predykcji modelu + bliźniak CRT model E z geometrią słońca), plus:
#
#   1. WYKRYCIE ZJAWISKA - te same flagi, które widzi funkcja ryzyka (kolejność jak w kaskadzie priorytetów):
#        'lod'    marznący deszcz: opad i (CRT <= 1 °C albo AT <= 1 °C),
#        'snieg'  opad śniegu (PADAJĄCY),
#        'deszcz' pozostały opad deszczu.
#      POPRAWKA 2026-12-20: pierwsza wersja liczyła do 'snieg' też zalegającą pokrywę z estymatora (> 5 mm, jak
#      priorytet 2 funkcji ryzyka). Estymator topi pokrywę dopiero przy CRT > 0, więc w mroźnym klimacie flaga stała
#      90% czasu (Suwałki: 7764 z 8640 bloków) - "zjawisko" stawało się drugim modelem bazowym, a jego człony uciekały
#      w granice projekcji. Teraz zjawisko = faktyczny opad (to on odbiera szynie ciepło, także w symulatorze).
#   2. MODEL Z CZŁONAMI ZJAWISK (model_obiektu_rls_e_zjawiska.ModelObiektuRLS_EZjawiska): w czasie zjawiska model
#      dostaje uczone opóźnienie grzania, zmianę wzmocnienia i przesunięcie temperatury - osobno dla śniegu,
#      deszczu i lodu; model bazowy się wtedy nie uczy.
#   3. FUNKCJA RYZYKA BEZ ZMIAN - dalej mówi, czy grzać i do jakiej temperatury (teraz). Zmienia się przeszukiwanie
#      (UWAGA: domyślnie BEZ rozkładania celu na bloki - patrz WARIANT DOMYŚLNY niżej; opis poniżej = 'cel_blokowy'):
#      cel rozkładany na bloki horyzontu - w blokach, w których zjawisko wg prognozy trwa (intensywność opadu > 0,
#      dla śniegu też dopóki rzutowana pokrywa > progu), cel funkcji ryzyka; po końcu zjawiska cel bez opadu
#      (ochrona CRT / suchy mróz z tej samej kaskady, albo brak wymagania). Kandydaci (start, stop) - jeśli
#      inercja szyny (wg modelu z członami zjawiska) utrzyma cel do końca zjawiska, grzanie wyłącza się wcześniej.
#      Dla priorytetów bez zjawiska (suchy mróz, ochrona CRT) cel stały - jak dotąd, tylko z kandydatami stop.
# Wszystko inne bez zmian (fuzzy, korekta, mnożnik energia/ryzyko, bliźniak CRT).

from funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model_crt import \
    KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSEPrzeszukiwanieModelCRT
from funkcja_fuzzy_ryzyko_najbardziej_agresywny_model_adaptacyjny_przeszukiwanie import _fuzzy_najbardziej_agresywny
from funkcja_ryzyka_wspolne import (RISK_SNOW_LINGER_THRESHOLD_MM, RISK_HRT_FLOOR_TRIGGER_C, RISK_HRT_FLOOR_TARGET_C,
                                    RISK_FORECAST_COLD_TRIGGER_C)
from rdzen_kontrolera import NANOS_PER_BIN, HORIZON_STEPS, STEP_SECONDS, SNIEG_TOPNIENIE_MM_S_NA_C
from przeszukiwanie_momentu_zalaczenia import (wybierz_moment_zalaczenia, wybierz_okno_grzania_z_modelu,
                                               wybierz_moment_zalaczenia_z_modelu)
from silniki_fuzzy import klamra_fl1
from model_obiektu_rls_e_zjawiska import ModelObiektuRLS_EZjawiska

import os

# WARIANT DOMYŚLNY (wybrany 2026-12-20 po ablacji, pętla zamknięta ze sprzężeniem śniegu, Wrocław): człony zjawisk +
# kandydaci (start, stop) + cel STAŁY na całym horyzoncie: kara 27 547 vs 28 015 algorytmu bazowego (-1,7 %).
# Obniżanie celu po prognozowanym końcu opadu ('cel_blokowy') dawało 30 585 (+9 %) - prognoza opadu zbyt wcześnie
# przewiduje koniec opadu, więc przeszukiwanie wyłączało grzanie, a opad trwał dalej. Zostaje jako opcja badawcza.
# Ablacje (env SZYNA_ZJ_ABLACJA): 'cel_blokowy' - jak wyżej; 'czlony' - człony, ale stare przeszukiwanie samego startu;
# 'okno' - cel na blok + kandydaci (start, stop), predykcja bez członów zjawisk.
ABLACJA = os.environ.get('SZYNA_ZJ_ABLACJA', '').strip().lower()

PROG_MARZNIECIA_C = 1.0      # jak is_freezing_rain w _evaluate_risk_setpoint
PROG_OPADU = 0.0001          # jak is_raining / is_snowing w _evaluate_risk_setpoint


class KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSEPrzeszukiwanieModelCRTZjawiska(
        KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSEPrzeszukiwanieModelCRT):
    MODEL_KLASA = ModelObiektuRLS_EZjawiska

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._przeszukan_okna = 0
        self._wylaczen_przed_koncem_zjawiska = 0
        self._ostatnio_dozwolone = False

    # ---------- 1. wykrycie zjawiska ----------
    def _zjawisko_z_wiersza(self, row_data):
        precip = float(row_data['PRECIP_opad'])
        snow = float(row_data['SNOW_snieg'])
        if precip > PROG_OPADU and (float(row_data['CRT_temp_niegrzana']) <= PROG_MARZNIECIA_C
                                    or float(row_data['AT_temp_powietrza']) <= PROG_MARZNIECIA_C):
            return 'lod'
        if snow > PROG_OPADU:
            return 'snieg'
        if precip > PROG_OPADU:
            return 'deszcz'
        return None

    def _krok_modelu_rls_e(self, row_data, hrt_temp, at_temp):
        self._model.ustaw_zjawisko(self._zjawisko_z_wiersza(row_data))
        super()._krok_modelu_rls_e(row_data, hrt_temp, at_temp)
        self._dodaj_flopy(8)

    # ---------- 3. cel na bloki horyzontu + plan zjawiska ----------
    def _plan_i_cele(self, row_data, target, poziom_ryzyka, intensywnosc, forecast_crt, at_prognoza, forecast_min_c):
        zj = self._model.zjawisko_teraz()
        if zj is None:
            at = float(row_data['AT_temp_powietrza'])
            zj = 'snieg' if at <= 0.0 else ('lod' if at <= PROG_MARZNIECIA_C else 'deszcz')   # front nadchodzi
        snieg_rzut = self._snieg_estymowany_mm
        tempo_sniegu = float(row_data['SNOW_snieg'])
        plan = []
        for k in range(HORIZON_STEPS + 1):
            kk = min(k, HORIZON_STEPS - 1)
            pada = intensywnosc[kk] > 0
            plan.append(bool(pada or (zj == 'snieg' and snieg_rzut > RISK_SNOW_LINGER_THRESHOLD_MM)))
            snieg_rzut = max(0.0, snieg_rzut + ((tempo_sniegu if pada else 0.0)
                                                - SNIEG_TOPNIENIE_MM_S_NA_C * max(forecast_crt[kk], 0.0)) * STEP_SECONDS)
        if poziom_ryzyka < 3:
            return plan, zj, [target] * HORIZON_STEPS
        cele = []
        for k in range(HORIZON_STEPS):
            if k == 0 or plan[k]:
                cele.append(target)
            elif forecast_crt[k] <= RISK_HRT_FLOOR_TRIGGER_C or forecast_min_c <= RISK_FORECAST_COLD_TRIGGER_C:
                cele.append(RISK_HRT_FLOOR_TARGET_C)
            elif at_prognoza[k] <= self.at_low_freeze:
                cele.append(self.hrt_on_dry)
            else:
                cele.append(None)
        self._dodaj_flopy(12 * HORIZON_STEPS)
        return plan, zj, cele

    def fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model_crt_zjawiska(self, row_data):
        hrt_temp = float(row_data['HRT_temp_grzana'])
        at_temp = float(row_data['AT_temp_powietrza'])

        if self._autotest_startowy(row_data):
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
                    intensywnosc_opadu = list(self._prognoza_intensywnosci_opadu(row_data, precip + snow))
                    while len(forecast_crt_pelna) < HORIZON_STEPS:
                        forecast_crt_pelna.append(forecast_crt_pelna[-1])
                    while len(intensywnosc_opadu) < HORIZON_STEPS:
                        intensywnosc_opadu.append(intensywnosc_opadu[-1])
                    at_prognoza = list(self.temperature_prediction() or [])
                    predyktor = None
                    if at_prognoza:
                        while len(at_prognoza) < HORIZON_STEPS:
                            at_prognoza.append(at_prognoza[-1])
                        plan, typ, cele = self._plan_i_cele(row_data, target_temperature, poziom_ryzyka,
                                                            intensywnosc_opadu, forecast_crt_pelna, at_prognoza,
                                                            forecast_min_c)
                        if ABLACJA == 'okno':
                            plan, typ = None, None
                        if ABLACJA not in ('cel_blokowy', 'okno'):
                            cele = [target_temperature] * HORIZON_STEPS     # domyślnie cel stały (patrz nagłówek)
                        predyktor = self._model.predyktor(czas_teraz, hrt_temp, plan, typ)
                    if predyktor is not None and ABLACJA == 'czlony':
                        ghi_teraz = float(row_data.get('GHI_PRZYBLIZONE_W_M2', 0.0))
                        start, _ = wybierz_moment_zalaczenia_z_modelu(
                            predyktor, at_prognoza[:HORIZON_STEPS], [ghi_teraz] * HORIZON_STEPS, target_temperature,
                            intensywnosc_opadu[:HORIZON_STEPS], korekta, poziom_ryzyka,
                            self._ocena_energia_ryzyko, _fuzzy_najbardziej_agresywny,
                        )
                        dozwolone = (start == 0)
                        self._przeszukan_okna += 1
                    elif predyktor is not None:
                        ghi_teraz = float(row_data.get('GHI_PRZYBLIZONE_W_M2', 0.0))
                        (start, _), _ = wybierz_okno_grzania_z_modelu(
                            predyktor, at_prognoza[:HORIZON_STEPS], [ghi_teraz] * HORIZON_STEPS, cele,
                            intensywnosc_opadu[:HORIZON_STEPS], korekta, poziom_ryzyka,
                            self._ocena_energia_ryzyko, _fuzzy_najbardziej_agresywny,
                        )
                        dozwolone = (start == 0)
                        if self._ostatnio_dozwolone and not dozwolone and poziom_ryzyka >= 3 \
                                and any(c != target_temperature for c in cele):
                            self._wylaczen_przed_koncem_zjawiska += 1
                        self._przeszukan_okna += 1
                    else:
                        najlepszy, _ = wybierz_moment_zalaczenia(
                            a, b, hrt_temp, crt_temp, self._ostatnia_moc_rzeczywista,
                            forecast_crt_pelna[:HORIZON_STEPS], target_temperature,
                            intensywnosc_opadu[:HORIZON_STEPS], korekta, poziom_ryzyka,
                            self._ocena_energia_ryzyko, _fuzzy_najbardziej_agresywny,
                        )
                        dozwolone = (najlepszy == 0)
                        self._przeszukan_fopdt += 1
                    self._dozwolone_grzanie_w_bloku = dozwolone
                    self._ostatnio_dozwolone = dozwolone
                else:
                    self._dozwolone_grzanie_w_bloku = True
        else:
            self._ostatnio_dozwolone = False

        if not need_heat or not self._dozwolone_grzanie_w_bloku:
            power_percent = 0.0
            mnoznik_er = self._ocena_energia_ryzyko.krok_oceny(poziom_ryzyka, deficyt_prognozy_c, 0.0)
        else:
            blad_T_efektywny = (target_temperature - hrt_temp) * korekta
            wynik = _fuzzy_najbardziej_agresywny(blad_T_efektywny, hrt_temp, snow > 0.0, precip > 0.0)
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
            'zjawisko': self._model.zjawisko_teraz() or '',
        }
        return power_percent, diagnostics
