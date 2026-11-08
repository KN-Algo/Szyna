# Algorytmy/funkcja_fuzzy_normy_2v2.py
#
# Jak funkcja_fuzzy_normy_2.py, ale regulator wykonawczy to silnik FL2v2
# (7 reguł, próg deszczu precip>0.2 jak w oryginale FL2v2). Cel z normy LET-1 -
# patrz funkcja_normy_wspolne.py.

from funkcja_normy_wspolne import KontrolerNormyCiaglaBazowy
from histereza_let1 import wylicz_poziom_ryzyka
from silniki_fuzzy import wnioskowanie_fl2v2, binaryzuj


class KontrolerFuzzyNormy2v2(KontrolerNormyCiaglaBazowy):

    def __init__(self, max_switches_per_day=12):
        super().__init__()
        self.max_switches_per_day = max_switches_per_day

    def fuzzy_normy(self, row_data):
        hrt_temp = float(row_data['HRT_temp_grzana'])  # ZMIANA: jedyny wyznacznik, wszędzie zamiast HRT
        precip = float(row_data['PRECIP_opad'])
        snow = float(row_data['SNOW_snieg'])
        at_temp = float(row_data['AT_temp_powietrza'])
        crt_temp = float(row_data['CRT_temp_niegrzana'])  # ZMIANA: jedyny wyznacznik, wszędzie zamiast HRT
        target_temperature, need_heat, reason = self._evaluate_norm_setpoint(row_data)

        if hrt_temp < -10.0:
            power_percent = 100.0
        else:
            jest_snieg = snow > 0.0
            jest_deszcz = precip > 0.2
            blad_T = target_temperature - hrt_temp
            ryzyko = wylicz_poziom_ryzyka(row_data)
            trend = self._wyznacz_trend(hrt_temp)
            wynik = wnioskowanie_fl2v2(
                crt_temp, blad_T, hrt_temp, ryzyko, jest_snieg, jest_deszcz, at_temp,
                trend_wynik=trend,
            )
            power_percent = self._binaryzuj_z_pamiecia(wynik)
            self._dodaj_flopy(48)  # Silnik FL2v2 (7 reguł).

        diagnostics = {
            'target_temperature': target_temperature,
            'need_heat': need_heat,
            'reason': reason,
        }
        return power_percent, diagnostics