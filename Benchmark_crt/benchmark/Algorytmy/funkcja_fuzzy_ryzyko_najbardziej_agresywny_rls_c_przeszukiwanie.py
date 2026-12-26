# Algorytmy/funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_c_przeszukiwanie.py
#
# (2026-12-13) Jak funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie.py (cała logika sterowania
# identyczna), ale model obiektu = model C dla HRT ze stałym opóźnieniem nasłonecznienia (model_obiektu_rls_c.py,
# struktura z projektu D:\Pulpit\Szyna), uczony tym samym mechanizmem dwóch RLS.

from funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie import \
    KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSEPrzeszukiwanie
from model_obiektu_rls_c import ModelObiektuRLS_C


class KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSCPrzeszukiwanie(KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSEPrzeszukiwanie):
    MODEL_KLASA = ModelObiektuRLS_C

    def fuzzy_ryzyko_najbardziej_agresywny_rls_c_przeszukiwanie(self, row_data):
        return self.fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie(row_data)
