# Algorytmy/funkcja_fuzzy_ryzyko_bardziej_agresywny.py
#
# ALGORYTM: jak funkcja_fuzzy_ryzyko_agresywny.py, ale KOLEJNY KROK w tym samym
# kierunku (silniki_fuzzy.wnioskowanie_fl_bardziej_agresywne) - na życzenie
# użytkownika (2026-10-05): fuzzy_ryzyko_agresywny daje śr. -35,7% energii /
# +11,3% kary bezpieczeństwa vs norma (44 lokalizacje, pełny sezon) - "ciut
# częściej grzał", żeby zredukować karę, kosztem części (nie całości)
# oszczędności energii. fuzzy_ryzyko_agresywny ZOSTAJE bez zmian jako punkt
# odniesienia (jak zawsze w tym projekcie) - to OSOBNY, nowy algorytm.
#
# Zmiana jest UMIARKOWANA (patrz komentarz w silniki_fuzzy.py nad
# PROG_CHLODNO_BARDZIEJ_AGRESYWNY) - ok. 40-60% wielkości poprzedniego kroku
# DOMYŚLNY->AGRESYWNY, nie jego powtórzenie - zgodnie z "ciut częściej", nie
# "znacznie częściej".

from funkcja_ryzyka_wspolne import KontrolerRyzykaBazowy
from silniki_fuzzy import wnioskowanie_fl_bardziej_agresywne, klamra_fl1


class KontrolerFuzzyRyzykoBardziejAgresywny(KontrolerRyzykaBazowy):

    def __init__(self, max_switches_per_day=12):
        super().__init__()
        self.max_switches_per_day = max_switches_per_day  # spójność interfejsu - regulator ciągły, bez limitu przełączeń

    def fuzzy_ryzyko_bardziej_agresywny(self, row_data):
        if self._autotest_startowy(row_data):
            return self._ostatnia_moc_autotestu, {'faza': 'autotest', 'autotest_wynik': self.autotest_result}

        hrt_temp = float(row_data['HRT_temp_grzana'])
        precip = float(row_data['PRECIP_opad'])
        snow = float(row_data['SNOW_snieg'])
        target_temperature, need_heat, reason, forecast_min_c, warmup_soon = \
            self._evaluate_risk_setpoint(row_data)

        if not need_heat:
            power_percent = 0.0
        else:
            jest_snieg = snow > 0.0
            jest_deszcz = precip > 0.0
            blad_T = target_temperature - hrt_temp
            wynik = wnioskowanie_fl_bardziej_agresywne(blad_T, hrt_temp, jest_snieg, jest_deszcz)
            power_percent = klamra_fl1(wynik)
            self._dodaj_flopy(40)  # Silnik FL1 bardziej agresywny - te same 6 reguł Sugeno co FL1, inne stałe.

        self._krok_modelu(power_percent)

        diagnostics = {
            'target_temperature': target_temperature,
            'need_heat': need_heat,
            'reason': reason,
            'forecast_min_c': forecast_min_c,
            'warmup_soon': warmup_soon,
        }
        return power_percent, diagnostics
