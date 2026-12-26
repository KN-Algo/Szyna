# Algorytmy/funkcja_fuzzy_ryzyko_agresywny_progi_adaptacyjne.py
#
# ALGORYTM: jak fuzzy_ryzyko_agresywny.py (cel z funkcji ryzyka, silnik FL1 AGRESYWNY), ale
# te 6 progów AGRESYWNYCH (prog_chlodno/mrozno/lodowato_dolny/gorny/moc_low/moc_med) nie są
# już stałe - są PŁYNNIE adaptowane między wartościami DOMYŚLNYMI (łagodne) i AGRESYWNYMI
# (ostre) per kategoria pogodowa, tą samą mechaniką epizod/fałszywy-alarm/opóźniona-nagroda
# co fuzzy_ryzyko_2v2_opad_wagi_adaptacyjne.py - patrz agresja_adaptacyjna_wspolna.py
# (WSPÓLNY moduł dla całej rodziny *_progi_adaptacyjne, 2026-10-05, na życzenie
# użytkownika: dać rodzinie agresywnej FL1 "pełną adaptację").
#
# fuzzy_ryzyko_agresywny.py ZOSTAJE bez zmian jako punkt odniesienia (stały, nieadaptacyjny)
# - to OSOBNY, nowy algorytm.
#
# POPRAWKI (2026-10-06, przegląd implementacyjny, zakres ograniczony do rodziny "pełnej
# adaptacji" na życzenie użytkownika):
#   1) wnioskowanie_fl_parametryzowane() ignorowało moc_low/moc_med (używało globalnych
#      MOC_LOW/MOC_MED) - przełączone na wnioskowanie_fl_parametryzowane_poprawiony().
#   2) Cel progu "lodowato" (PROG_LODOWATO_DOLNY/GORNY_AGRESYWNY) ma błędny kierunek
#      (chłodniejszy niż domyślny - pełna moc ratunkowa włącza się PÓŹNIEJ, nie wcześniej).
#      Przy adaptacji to szczególnie szkodliwe: fałszywy alarm (poziom -> 0) przesuwał próg
#      w stronę CIEPLEJSZĄ (bezpieczniej), a realne zagrożenie (poziom -> 1) w stronę
#      ZIMNIEJSZĄ (mniej bezpiecznie) - odwrotnie niż "ostrożność rośnie przy zagrożeniu".
#      Cel zamieniony na PROG_LODOWATO_*_AGRESYWNY_POPRAWIONY (cieplejszy niż domyślny,
#      konsekwentnie z bardziej/najbardziej_agresywny) - używany WYŁĄCZNIE tutaj, NIE w
#      bazowym fuzzy_ryzyko_agresywny (ten zostaje nietknięty).
#
# NOWY MECHANIZM (2026-10-07, na życzenie użytkownika): ocena opłacalności
# energia/ryzyko (energia_ryzyko_wspolna.OcenaEnergiaRyzyko) - mnożnik na
# finalnej mocy, z wagą ryzyka narastającą, gdy poziom ryzyka funkcji ryzyka
# (self._poziom_ryzyka_funkcji) nie spada krok do kroku - patrz nagłówek tego
# modułu dla pełnego wzoru i uzasadnienia kotwiczenia na 1.0.

from funkcja_ryzyka_wspolne import KontrolerRyzykaBazowy
from energia_ryzyko_wspolna import OcenaEnergiaRyzyko, WARIANT_MOCNY_PLUS
from silniki_fuzzy import (
    wnioskowanie_fl_parametryzowane_poprawiony,
    klamra_fl1,
    PROG_CHLODNO_DOMYSLNY,
    PROG_MROZNO_DOMYSLNY,
    PROG_LODOWATO_DOLNY_DOMYSLNY,
    PROG_LODOWATO_GORNY_DOMYSLNY,
    MOC_LOW,
    MOC_MED,
    PROG_CHLODNO_AGRESYWNY,
    PROG_MROZNO_AGRESYWNY,
    PROG_LODOWATO_DOLNY_AGRESYWNY_POPRAWIONY,
    PROG_LODOWATO_GORNY_AGRESYWNY_POPRAWIONY,
    MOC_LOW_AGRESYWNA,
    MOC_MED_AGRESYWNA,
)
from agresja_adaptacyjna_wspolna import AdaptacjaPoziomuAgresji

PROGI_DOMYSLNE = dict(prog_chlodno=PROG_CHLODNO_DOMYSLNY, prog_mrozno=PROG_MROZNO_DOMYSLNY,
                      prog_lodowato_dolny=PROG_LODOWATO_DOLNY_DOMYSLNY,
                      prog_lodowato_gorny=PROG_LODOWATO_GORNY_DOMYSLNY,
                      moc_low=MOC_LOW, moc_med=MOC_MED)
PROGI_DOCELOWE = dict(prog_chlodno=PROG_CHLODNO_AGRESYWNY, prog_mrozno=PROG_MROZNO_AGRESYWNY,
                      prog_lodowato_dolny=PROG_LODOWATO_DOLNY_AGRESYWNY_POPRAWIONY,
                      prog_lodowato_gorny=PROG_LODOWATO_GORNY_AGRESYWNY_POPRAWIONY,
                      moc_low=MOC_LOW_AGRESYWNA, moc_med=MOC_MED_AGRESYWNA)


class KontrolerFuzzyRyzykoAgresywnyProgiAdaptacyjne(KontrolerRyzykaBazowy):

    def __init__(self, max_switches_per_day=12):
        super().__init__()
        self.max_switches_per_day = max_switches_per_day  # spójność interfejsu - regulator ciągły, bez limitu przełączeń
        self._adaptacja = AdaptacjaPoziomuAgresji(PROGI_DOMYSLNE, PROGI_DOCELOWE)
        self._ocena_energia_ryzyko = OcenaEnergiaRyzyko(**WARIANT_MOCNY_PLUS)

    def fuzzy_ryzyko_agresywny_progi_adaptacyjne(self, row_data):
        if self._autotest_startowy(row_data):
            return self._ostatnia_moc_autotestu, {'faza': 'autotest', 'autotest_wynik': self.autotest_result}

        hrt_temp = float(row_data['HRT_temp_grzana'])
        precip = float(row_data['PRECIP_opad'])
        snow = float(row_data['SNOW_snieg'])
        target_temperature, need_heat, reason, forecast_min_c, warmup_soon = \
            self._evaluate_risk_setpoint(row_data)

        kategoria, progi = self._adaptacja.krok(row_data)
        poziom_ryzyka = self._poziom_ryzyka_funkcji(reason)
        deficyt_prognozy_c = max(0.0, target_temperature - forecast_min_c)

        if not need_heat:
            power_percent = 0.0
            mnoznik_er = self._ocena_energia_ryzyko.krok_oceny(poziom_ryzyka, deficyt_prognozy_c, 0.0)
        else:
            jest_snieg = snow > 0.0
            jest_deszcz = precip > 0.0
            blad_T = target_temperature - hrt_temp
            wynik = wnioskowanie_fl_parametryzowane_poprawiony(blad_T, hrt_temp, jest_snieg, jest_deszcz, **progi)
            mnoznik_er = self._ocena_energia_ryzyko.krok_oceny(poziom_ryzyka, deficyt_prognozy_c, wynik)
            power_percent = klamra_fl1(wynik * mnoznik_er)
            self._dodaj_flopy(40 + 6 + 5)  # Silnik FL1 (40) + narzut adaptacji progów + ocena energia/ryzyko.

        self._krok_modelu(power_percent)

        diagnostics = {
            'target_temperature': target_temperature,
            'need_heat': need_heat,
            'reason': reason,
            'forecast_min_c': forecast_min_c,
            'warmup_soon': warmup_soon,
            'kategoria_ryzyka': kategoria,
            'poziomy_agresji': dict(self._adaptacja._poziom),
            'mnoznik_energia_ryzyko': float(mnoznik_er),
            'waga_ryzyka': float(self._ocena_energia_ryzyko.waga_ryzyka),
        }
        return power_percent, diagnostics
