# Algorytmy/funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_przeszukiwanie_model.py
#
# (2026-12-13) Warianty algorytmów *_rls_e_przeszukiwanie / *_rls_c_przeszukiwanie, w których przeszukiwanie momentu
# załączenia przewiduje HRT na 2 h WPROST modelem obiektu (E albo C, z korektą biasu pomiarem HRT), zamiast
# "prognoza CRT + FOPDT(K*P_nom, T = 40 min) od y0 = HRT - CRT". Wejścia przyszłe: AT z prognozy Kalmana
# (temperature_prediction), GHI = wartość bieżąca trzymana stała (sterownik nie dostaje prognozy nasłonecznienia).
# Gdy predyktor jeszcze niedostępny (brak zamkniętego bloku modelu / brak prognozy AT) - stara ścieżka FOPDT.
# Wszystko poza tym bez zmian (funkcja ryzyka, fuzzy, korekta, mnożnik energia/ryzyko).

from funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie import \
    KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSEPrzeszukiwanie
from funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_c_przeszukiwanie import \
    KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSCPrzeszukiwanie


class KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSEPrzeszukiwanieModel(KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSEPrzeszukiwanie):
    PRZESZUKIWANIE_Z_MODELU = True

    def fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model(self, row_data):
        return self.fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie(row_data)


class KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSCPrzeszukiwanieModel(KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSCPrzeszukiwanie):
    PRZESZUKIWANIE_Z_MODELU = True

    def fuzzy_ryzyko_najbardziej_agresywny_rls_c_przeszukiwanie_model(self, row_data):
        return self.fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie(row_data)
