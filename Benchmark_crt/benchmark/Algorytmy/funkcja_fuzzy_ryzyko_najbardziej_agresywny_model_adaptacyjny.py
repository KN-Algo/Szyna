# Algorytmy/funkcja_fuzzy_ryzyko_najbardziej_agresywny_model_adaptacyjny.py
#
# Jak funkcja_fuzzy_ryzyko_agresywny_model_adaptacyjny.py, ale progi FL1 to NAJBARDZIEJ
# AGRESYWNE - patrz nagłówek tamtego pliku dla mechanizmu i uwagi architektonicznej o
# skalowaniu błędu przez RLS. fuzzy_ryzyko_najbardziej_agresywny.py zostaje bez zmian
# jako punkt odniesienia (progi stałe) - to OSOBNY, nowy algorytm.
#
# POPRAWKA (2026-10-06, przegląd implementacyjny): wnioskowanie_fl_parametryzowane()
# ignorowało moc_low/moc_med - przełączone na wnioskowanie_fl_parametryzowane_poprawiony().
# Próg "lodowato" tego tieru ma już poprawny kierunek (naprawiony 2026-10-05).
#
# NOWY MECHANIZM (2026-10-07, na życzenie użytkownika): ocena opłacalności
# energia/ryzyko (energia_ryzyko_wspolna.OcenaEnergiaRyzyko) - patrz nagłówek
# funkcja_fuzzy_ryzyko_agresywny_model_adaptacyjny.py dla pełnego uzasadnienia.

from funkcja_ryzyka_wspolne import KontrolerRyzykaBazowy
from energia_ryzyko_wspolna import OcenaEnergiaRyzyko, WARIANT_MOCNY_PLUS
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

# POPRAWKA (2026-10-05) - patrz funkcja_fuzzy_ryzyko_agresywny_model_adaptacyjny.py: dolna
# klamra 0.5 pozwalała korekcie ROZLUŹNIAĆ reakcję, co systematycznie zwiększało karę.
# Teraz korekta tylko wzmacnia, nigdy nie rozluźnia.
KOREKTA_MIN = 1.0
KOREKTA_MAX = 2.0


class KontrolerFuzzyRyzykoNajbardziejAgresywnyModelAdaptacyjny(KontrolerRyzykaBazowy):
    # BRAK override _autotest_startowy - patrz komentarz w
    # funkcja_fuzzy_ryzyko_agresywny_model_adaptacyjny.py (poprawka 2026-10-05).

    def __init__(self, max_switches_per_day=12, lam_zapominania=LAMBDA_ZAPOMINANIA_DOMYSLNA):
        super().__init__()
        self.max_switches_per_day = max_switches_per_day  # spójność interfejsu - regulator ciągły, bez limitu przełączeń
        self._model = ModelObiektuRLS(lam=lam_zapominania)
        self._ocena_energia_ryzyko = OcenaEnergiaRyzyko(**WARIANT_MOCNY_PLUS)

    def fuzzy_ryzyko_najbardziej_agresywny_model_adaptacyjny(self, row_data):
        if self._autotest_startowy(row_data):
            return self._ostatnia_moc_autotestu, {'faza': 'autotest', 'autotest_wynik': self.autotest_result}

        czas_teraz = row_data['Timestamp']
        hrt_temp = float(row_data['HRT_temp_grzana'])
        at_temp = float(row_data['AT_temp_powietrza'])
        precip = float(row_data['PRECIP_opad'])
        snow = float(row_data['SNOW_snieg'])

        a, b, c, proxy = self._model.aktualizuj_i_pobierz(czas_teraz, hrt_temp, at_temp)

        target_temperature, need_heat, reason, forecast_min_c, warmup_soon = \
            self._evaluate_risk_setpoint(row_data)

        poziom_ryzyka = self._poziom_ryzyka_funkcji(reason)
        deficyt_prognozy_c = max(0.0, target_temperature - forecast_min_c)

        if not need_heat:
            power_percent = 0.0
            korekta = 1.0
            mnoznik_er = self._ocena_energia_ryzyko.krok_oceny(poziom_ryzyka, deficyt_prognozy_c, 0.0)
        else:
            jest_snieg = snow > 0.0
            jest_deszcz = precip > 0.0
            blad_T = target_temperature - hrt_temp
            korekta = min(KOREKTA_MAX, max(KOREKTA_MIN, A0_DOMYSLNE / max(a, A_MIN)))
            blad_T_efektywny = blad_T * korekta
            wynik = wnioskowanie_fl_parametryzowane_poprawiony(
                blad_T_efektywny, hrt_temp, jest_snieg, jest_deszcz,
                prog_chlodno=PROG_CHLODNO_NAJBARDZIEJ_AGRESYWNY, prog_mrozno=PROG_MROZNO_NAJBARDZIEJ_AGRESYWNY,
                prog_lodowato_dolny=PROG_LODOWATO_DOLNY_NAJBARDZIEJ_AGRESYWNY,
                prog_lodowato_gorny=PROG_LODOWATO_GORNY_NAJBARDZIEJ_AGRESYWNY,
                moc_low=MOC_LOW_NAJBARDZIEJ_AGRESYWNA, moc_med=MOC_MED_NAJBARDZIEJ_AGRESYWNA,
            )
            mnoznik_er = self._ocena_energia_ryzyko.krok_oceny(poziom_ryzyka, deficyt_prognozy_c, wynik)
            power_percent = klamra_fl1(wynik * mnoznik_er)
            self._dodaj_flopy(40 + 9 + 5)  # Silnik FL1 (40) + RLS (3x3, ~9 FLOPów) + ocena energia/ryzyko.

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
        }
        return power_percent, diagnostics
