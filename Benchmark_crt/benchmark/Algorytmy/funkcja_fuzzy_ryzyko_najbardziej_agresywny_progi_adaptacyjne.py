# Algorytmy/funkcja_fuzzy_ryzyko_najbardziej_agresywny_progi_adaptacyjne.py
#
# Jak funkcja_fuzzy_ryzyko_agresywny_progi_adaptacyjne.py, ale cel interpolacji to progi
# NAJBARDZIEJ_AGRESYWNE - patrz nagłówek tamtego pliku i agresja_adaptacyjna_wspolna.py
# dla mechanizmu. fuzzy_ryzyko_najbardziej_agresywny.py zostaje bez zmian jako punkt
# odniesienia (stały) - to OSOBNY, nowy algorytm.
#
# POPRAWKA (2026-10-06, przegląd implementacyjny): wnioskowanie_fl_parametryzowane()
# ignorowało moc_low/moc_med - przełączone na wnioskowanie_fl_parametryzowane_poprawiony()
# (patrz komentarz w silniki_fuzzy.py). Próg "lodowato" tego tieru (NAJBARDZIEJ_AGRESYWNY)
# ma już poprawny kierunek (naprawiony 2026-10-05), więc nie wymaga korekty tutaj.
#
# NOWY MECHANIZM (2026-10-07, na życzenie użytkownika): ocena opłacalności
# energia/ryzyko (energia_ryzyko_wspolna.OcenaEnergiaRyzyko) - patrz nagłówek
# funkcja_fuzzy_ryzyko_agresywny_progi_adaptacyjne.py dla pełnego uzasadnienia.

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
    PROG_CHLODNO_NAJBARDZIEJ_AGRESYWNY,
    PROG_MROZNO_NAJBARDZIEJ_AGRESYWNY,
    PROG_LODOWATO_DOLNY_NAJBARDZIEJ_AGRESYWNY,
    PROG_LODOWATO_GORNY_NAJBARDZIEJ_AGRESYWNY,
    MOC_LOW_NAJBARDZIEJ_AGRESYWNA,
    MOC_MED_NAJBARDZIEJ_AGRESYWNA,
)
from agresja_adaptacyjna_wspolna import AdaptacjaPoziomuAgresji

PROGI_DOMYSLNE = dict(prog_chlodno=PROG_CHLODNO_DOMYSLNY, prog_mrozno=PROG_MROZNO_DOMYSLNY,
                      prog_lodowato_dolny=PROG_LODOWATO_DOLNY_DOMYSLNY,
                      prog_lodowato_gorny=PROG_LODOWATO_GORNY_DOMYSLNY,
                      moc_low=MOC_LOW, moc_med=MOC_MED)
PROGI_DOCELOWE = dict(prog_chlodno=PROG_CHLODNO_NAJBARDZIEJ_AGRESYWNY, prog_mrozno=PROG_MROZNO_NAJBARDZIEJ_AGRESYWNY,
                      prog_lodowato_dolny=PROG_LODOWATO_DOLNY_NAJBARDZIEJ_AGRESYWNY,
                      prog_lodowato_gorny=PROG_LODOWATO_GORNY_NAJBARDZIEJ_AGRESYWNY,
                      moc_low=MOC_LOW_NAJBARDZIEJ_AGRESYWNA, moc_med=MOC_MED_NAJBARDZIEJ_AGRESYWNA)


class KontrolerFuzzyRyzykoNajbardziejAgresywnyProgiAdaptacyjne(KontrolerRyzykaBazowy):

    def __init__(self, max_switches_per_day=12):
        super().__init__()
        self.max_switches_per_day = max_switches_per_day  # spójność interfejsu - regulator ciągły, bez limitu przełączeń
        self._adaptacja = AdaptacjaPoziomuAgresji(PROGI_DOMYSLNE, PROGI_DOCELOWE)
        self._ocena_energia_ryzyko = OcenaEnergiaRyzyko(**WARIANT_MOCNY_PLUS)

    def fuzzy_ryzyko_najbardziej_agresywny_progi_adaptacyjne(self, row_data):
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
