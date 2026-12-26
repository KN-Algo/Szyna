# Algorytmy/funkcja_fuzzy_ryzyko_najbardziej_agresywny_model_adaptacyjny_przeszukiwanie.py
#
# Jak funkcja_fuzzy_ryzyko_agresywny_model_adaptacyjny_przeszukiwanie.py, ale progi FL1 to
# NAJBARDZIEJ_AGRESYWNE - patrz nagłówek tamtego pliku dla mechanizmu przeszukiwania momentu
# załączenia. funkcja_fuzzy_ryzyko_najbardziej_agresywny_model_adaptacyjny.py zostaje bez
# zmian jako punkt odniesienia - to OSOBNY, nowy algorytm.

from funkcja_ryzyka_wspolne import KontrolerRyzykaBazowy
from rdzen_kontrolera import NANOS_PER_BIN, HORIZON_STEPS
from energia_ryzyko_wspolna import OcenaEnergiaRyzyko, WARIANT_MOCNY_PLUS
from przeszukiwanie_momentu_zalaczenia import wybierz_moment_zalaczenia
from silniki_fuzzy import (
    wnioskowanie_fl_parametryzowane_poprawiony,
    klamra_fl1,
    PROG_CHLODNO_NAJBARDZIEJ_AGRESYWNY,
    PROG_MROZNO_NAJBARDZIEJ_AGRESYWNY,
    PROG_LODOWATO_DOLNY_NAJBARDZIEJ_AGRESYWNY,
    PROG_LODOWATO_GORNY_NAJBARDZIEJ_AGRESYWNY,
    MOC_LOW_NAJBARDZIEJ_AGRESYWNA,
    MOC_MED_NAJBARDZIEJ_AGRESYWNA,
)
from model_obiektu_rls import ModelObiektuRLS, A0_DOMYSLNE, A_MIN, LAMBDA_ZAPOMINANIA_DOMYSLNA

KOREKTA_MIN = 1.0
KOREKTA_MAX = 2.0


def _fuzzy_najbardziej_agresywny(blad_T, hrt, jest_snieg, jest_deszcz):
    return wnioskowanie_fl_parametryzowane_poprawiony(
        blad_T, hrt, jest_snieg, jest_deszcz,
        prog_chlodno=PROG_CHLODNO_NAJBARDZIEJ_AGRESYWNY, prog_mrozno=PROG_MROZNO_NAJBARDZIEJ_AGRESYWNY,
        prog_lodowato_dolny=PROG_LODOWATO_DOLNY_NAJBARDZIEJ_AGRESYWNY,
        prog_lodowato_gorny=PROG_LODOWATO_GORNY_NAJBARDZIEJ_AGRESYWNY,
        moc_low=MOC_LOW_NAJBARDZIEJ_AGRESYWNA, moc_med=MOC_MED_NAJBARDZIEJ_AGRESYWNA,
    )


class KontrolerFuzzyRyzykoNajbardziejAgresywnyModelAdaptacyjnyPrzeszukiwanie(KontrolerRyzykaBazowy):

    def __init__(self, max_switches_per_day=12, lam_zapominania=LAMBDA_ZAPOMINANIA_DOMYSLNA):
        super().__init__()
        self.max_switches_per_day = max_switches_per_day
        self._model = ModelObiektuRLS(lam=lam_zapominania)
        self._ocena_energia_ryzyko = OcenaEnergiaRyzyko(**WARIANT_MOCNY_PLUS)

        self._ostatni_bin_przeszukania = None
        self._dozwolone_grzanie_w_bloku = True
        self._ostatnia_moc_rzeczywista = 0.0

    def fuzzy_ryzyko_najbardziej_agresywny_model_adaptacyjny_przeszukiwanie(self, row_data):
        if self._autotest_startowy(row_data):
            return self._ostatnia_moc_autotestu, {'faza': 'autotest', 'autotest_wynik': self.autotest_result}

        czas_teraz = row_data['Timestamp']
        hrt_temp = float(row_data['HRT_temp_grzana'])
        crt_temp = float(row_data['CRT_temp_niegrzana'])
        at_temp = float(row_data['AT_temp_powietrza'])
        precip = float(row_data['PRECIP_opad'])
        snow = float(row_data['SNOW_snieg'])

        a, b, c, proxy = self._model.aktualizuj_i_pobierz(czas_teraz, hrt_temp, at_temp)

        target_temperature, need_heat, reason, forecast_min_c, warmup_soon = \
            self._evaluate_risk_setpoint(row_data)

        poziom_ryzyka = self._poziom_ryzyka_funkcji(reason)
        deficyt_prognozy_c = max(0.0, target_temperature - forecast_min_c)
        korekta = min(KOREKTA_MAX, max(KOREKTA_MIN, A0_DOMYSLNE / max(a, A_MIN)))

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
                    najlepszy, _ = wybierz_moment_zalaczenia(
                        a, b, hrt_temp, crt_temp, self._ostatnia_moc_rzeczywista,
                        forecast_crt_pelna[:HORIZON_STEPS], target_temperature,
                        intensywnosc_opadu[:HORIZON_STEPS], korekta, poziom_ryzyka,
                        self._ocena_energia_ryzyko, _fuzzy_najbardziej_agresywny,
                    )
                    self._dozwolone_grzanie_w_bloku = (najlepszy == 0)
                else:
                    self._dozwolone_grzanie_w_bloku = True

        if not need_heat:
            power_percent = 0.0
            mnoznik_er = self._ocena_energia_ryzyko.krok_oceny(poziom_ryzyka, deficyt_prognozy_c, 0.0)
        elif not self._dozwolone_grzanie_w_bloku:
            power_percent = 0.0
            mnoznik_er = self._ocena_energia_ryzyko.krok_oceny(poziom_ryzyka, deficyt_prognozy_c, 0.0)
        else:
            jest_snieg = snow > 0.0
            jest_deszcz = precip > 0.0
            blad_T = target_temperature - hrt_temp
            blad_T_efektywny = blad_T * korekta
            wynik = _fuzzy_najbardziej_agresywny(blad_T_efektywny, hrt_temp, jest_snieg, jest_deszcz)
            mnoznik_er = self._ocena_energia_ryzyko.krok_oceny(poziom_ryzyka, deficyt_prognozy_c, wynik)
            power_percent = klamra_fl1(wynik * mnoznik_er)
            self._dodaj_flopy(40 + 9 + 5)

        self._ostatnia_moc_rzeczywista = power_percent
        self._model.zapamietaj_regresor(czas_teraz, hrt_temp, at_temp, power_percent / 100.0, proxy)
        self._krok_modelu(power_percent)

        diagnostics = {
            'target_temperature': target_temperature,
            'need_heat': need_heat,
            'reason': reason,
            'forecast_min_c': forecast_min_c,
            'warmup_soon': warmup_soon,
            'model_a_grzalka': float(a),
            'korekta_bledu': float(korekta),
            'mnoznik_energia_ryzyko': float(mnoznik_er),
            'waga_ryzyka': float(self._ocena_energia_ryzyko.waga_ryzyka),
            'dozwolone_grzanie_w_bloku': bool(self._dozwolone_grzanie_w_bloku),
        }
        return power_percent, diagnostics
