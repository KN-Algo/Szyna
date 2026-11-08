# Algorytmy/fuzzy_logic_2v2.py
#
# ALGORYTM: wariant fuzzy_logic_2.py z własnym, 7-regułowym rdzeniem wnioskowania
# (dodatkowa reguła "śnieg + chłodno -> HIGH", próg "lodowato" zależny od
# intensywności opadu zamiast stały) - patrz silniki_fuzzy.wnioskowanie_fl2v2.
# Wyjście również twardo zbinaryzowane (próg 50%). UWAGA: próg deszczu tu to
# precip > 0.2 (nie > 0.0 jak w pozostałych trzech wariantach) - zgodnie z
# oryginałem.

from histereza_let1 import wylicz_poziom_ryzyka
from silniki_fuzzy import wnioskowanie_fl2v2, binaryzuj, wyznacz_trend_z_pamiacia


class KontrolerFuzzy2v2:

    def __init__(self, t_zadana=3.0, max_switches_per_day=12, **kwargs):
        self.T_ZADANA = t_zadana
        self.max_switches_per_day = max_switches_per_day
        self._flops_licznik = 0  # Licznik RZECZYWISTYCH FLOPs - patrz rdzen_kontrolera.KontrolerBazowy._dodaj_flopy.
        self._crt_temp = 0.0
        self._trend_poprzednia_temperatura = None
        self._trend_stan = 0.0
        self._ostatnia_moc = 0.0

    def compute_control(self, row_data):
        hrt = float(row_data['HRT_temp_grzana'])  # ZMIANA: jedyny wyznacznik, wszędzie zamiast HRT
        precip = float(row_data['PRECIP_opad'])
        snow = float(row_data['SNOW_snieg'])
        at_temp = float(row_data['AT_temp_powietrza'])

        jest_snieg = snow > 0.0
        jest_deszcz = precip > 0.2

        blad_T = self.T_ZADANA - hrt
        # ryzyko z wylicz_poziom_ryzyka(row_data) - liczone WYŁĄCZNIE z surowych
        # odczytów pogodowych (nie z funkcji ryzyka/pamięci), więc dostępne też
        # tutaj, mimo że ten algorytm ma cel STAŁY (T_ZADANA) i nie dziedziczy
        # po żadnej klasie funkcji ryzyka.
        ryzyko = wylicz_poziom_ryzyka(row_data)
        trend = wyznacz_trend_z_pamiacia(
            hrt,
            self._trend_poprzednia_temperatura,
            self._trend_stan,
        )
        self._trend_poprzednia_temperatura = hrt
        self._trend_stan = trend
        wynik = wnioskowanie_fl2v2(
            self._crt_temp, blad_T, hrt, ryzyko, jest_snieg, jest_deszcz, at_temp,
            trend_wynik=trend,
        )
        self._flops_licznik += 48  # Silnik FL2v2 (4 funkcje przynależności + 7 reguł Sugeno).
        # Diagnostyka (do IAE/ISE/ITAE) - cel STAŁY (T_ZADANA), silnik dąży do niego
        # cały czas, więc need_heat=True zawsze (patrz fuzzy_logic_1.py).
        diagnostics = {'target_temperature': self.T_ZADANA, 'need_heat': True}
        self._ostatnia_moc = binaryzuj(wynik, self._ostatnia_moc)
        return self._ostatnia_moc, diagnostics