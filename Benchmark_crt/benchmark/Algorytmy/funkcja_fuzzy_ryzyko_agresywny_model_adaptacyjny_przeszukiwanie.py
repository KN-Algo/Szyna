# Algorytmy/funkcja_fuzzy_ryzyko_agresywny_model_adaptacyjny_przeszukiwanie.py
#
# ALGORYTM: jak funkcja_fuzzy_ryzyko_agresywny_model_adaptacyjny.py (silnik FL1 AGRESYWNY +
# korekta RLS błędu + mnożnik energia/ryzyko - patrz tamten plik dla pełnego mechanizmu), ale
# DOKŁADA przeszukiwanie momentu załączenia w horyzoncie 2h (na życzenie użytkownika,
# 2026-10-19, "połącz całość... przeszukuj zanim zaczniemy najlepsze rozwiązanie").
#
# MECHANIZM (patrz przeszukiwanie_momentu_zalaczenia.py dla pełnego uzasadnienia): fuzzy
# WCIĄŻ decyduje ILE grzać (z całą adaptacją RLS/energia-ryzyko, nietknięte) - nowością jest,
# że gdy _evaluate_risk_setpoint zgłosi need_heat=True, PRZED grzaniem sprawdzamy (raz na
# blok 15-min, nie co krok) 9 kandydatów "zacznij grzać od bloku i" (i=0..7) lub "wcale w tym
# horyzoncie" (i=8), symulując każdego FOPDT modelem blokowym zbudowanym z ŻYWEGO (a,b) RLS,
# i wybieramy najniższy koszt (energia + kara bezpieczeństwa, jak w mpc_wspolne._koszt_mpc).
# Jeśli najlepszy kandydat to i=0 - grzejemy TERAZ (normalna ścieżka fuzzy). Jeśli i>0 -
# CAŁY bieżący blok zostaje OFF (moc=0), a przeszukiwanie odświeża się na następnym bloku.
#
# BEZPIECZEŃSTWO: brak hardkodowanego wyjątku dla priorytetu 1 (marznący deszcz) - ryzyko
# wchodzi do kosztu przez target_temperature (wyższy/ostrzejszy dla marznącego deszczu) i
# przez prognozę opadu per blok - algorytm "sam się reguluje" (życzenie użytkownika), bez
# specjalnej reguły. Jeśli prognoza (Kalman+bliźniak CRT) nie jest jeszcze gotowa (mało
# historii na starcie okna), przeszukiwanie jest POMIJANE i algorytm grzeje DOKŁADNIE jak
# funkcja_fuzzy_ryzyko_agresywny_model_adaptacyjny.py (bezpieczny fallback, zero regresji).
#
# funkcja_fuzzy_ryzyko_agresywny_model_adaptacyjny.py ZOSTAJE bez zmian jako punkt
# odniesienia (już zwalidowany 30-dniowym sweepem) - to OSOBNY, nowy algorytm.

from funkcja_ryzyka_wspolne import KontrolerRyzykaBazowy
from rdzen_kontrolera import NANOS_PER_BIN, HORIZON_STEPS
from energia_ryzyko_wspolna import OcenaEnergiaRyzyko, WARIANT_MOCNY_PLUS
from przeszukiwanie_momentu_zalaczenia import wybierz_moment_zalaczenia
from silniki_fuzzy import (
    wnioskowanie_fl_parametryzowane_poprawiony,
    klamra_fl1,
    PROG_CHLODNO_AGRESYWNY,
    PROG_MROZNO_AGRESYWNY,
    PROG_LODOWATO_DOLNY_AGRESYWNY_POPRAWIONY,
    PROG_LODOWATO_GORNY_AGRESYWNY_POPRAWIONY,
    MOC_LOW_AGRESYWNA,
    MOC_MED_AGRESYWNA,
)
from model_obiektu_rls import ModelObiektuRLS, A0_DOMYSLNE, A_MIN, LAMBDA_ZAPOMINANIA_DOMYSLNA

# Patrz funkcja_fuzzy_ryzyko_agresywny_model_adaptacyjny.py - identyczna klamra, identyczne
# uzasadnienie (korekta tylko WZMACNIA, nigdy nie rozluźnia).
KOREKTA_MIN = 1.0
KOREKTA_MAX = 2.0


def _fuzzy_agresywny(blad_T, hrt, jest_snieg, jest_deszcz):
    """Zamknięcie tierowych progów AGRESYWNYCH w sygnaturę oczekiwaną przez
    przeszukiwanie_momentu_zalaczenia.wybierz_moment_zalaczenia (fuzzy_fn(blad_T, hrt, snieg, deszcz))."""
    return wnioskowanie_fl_parametryzowane_poprawiony(
        blad_T, hrt, jest_snieg, jest_deszcz,
        prog_chlodno=PROG_CHLODNO_AGRESYWNY, prog_mrozno=PROG_MROZNO_AGRESYWNY,
        prog_lodowato_dolny=PROG_LODOWATO_DOLNY_AGRESYWNY_POPRAWIONY,
        prog_lodowato_gorny=PROG_LODOWATO_GORNY_AGRESYWNY_POPRAWIONY,
        moc_low=MOC_LOW_AGRESYWNA, moc_med=MOC_MED_AGRESYWNA,
    )


class KontrolerFuzzyRyzykoAgresywnyModelAdaptacyjnyPrzeszukiwanie(KontrolerRyzykaBazowy):
    # BRAK override _autotest_startowy - patrz uzasadnienie w
    # funkcja_fuzzy_ryzyko_agresywny_model_adaptacyjny.py (poprawka 2026-10-05).

    def __init__(self, max_switches_per_day=12, lam_zapominania=LAMBDA_ZAPOMINANIA_DOMYSLNA):
        super().__init__()
        self.max_switches_per_day = max_switches_per_day  # spójność interfejsu - regulator ciągły, bez limitu przełączeń
        self._model = ModelObiektuRLS(lam=lam_zapominania)
        self._ocena_energia_ryzyko = OcenaEnergiaRyzyko(**WARIANT_MOCNY_PLUS)

        self._ostatni_bin_przeszukania = None
        self._dozwolone_grzanie_w_bloku = True
        self._ostatnia_moc_rzeczywista = 0.0

    def fuzzy_ryzyko_agresywny_model_adaptacyjny_przeszukiwanie(self, row_data):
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

        przeszukiwanie_wynik = None
        if need_heat:
            bin_id = czas_teraz.value // NANOS_PER_BIN
            if bin_id != self._ostatni_bin_przeszukania:
                self._ostatni_bin_przeszukania = bin_id
                forecast_crt_pelna = self._prognoza_crt_pelna(czas_teraz)
                if len(forecast_crt_pelna) >= 1:
                    intensywnosc_opadu = self._prognoza_intensywnosci_opadu(row_data, precip + snow)
                    # Dopasowanie długości, gdyby prognoza (na starcie okna) była krótsza
                    # niż pełny horyzont - przeszukiwanie_momentu_zalaczenia indeksuje po
                    # HORIZON_STEPS, więc dopełniamy ostatnią wartością (persystencja).
                    while len(forecast_crt_pelna) < HORIZON_STEPS:
                        forecast_crt_pelna.append(forecast_crt_pelna[-1])
                    while len(intensywnosc_opadu) < HORIZON_STEPS:
                        intensywnosc_opadu = list(intensywnosc_opadu) + [intensywnosc_opadu[-1]]
                    najlepszy, przeszukiwanie_wynik = wybierz_moment_zalaczenia(
                        a, b, hrt_temp, crt_temp, self._ostatnia_moc_rzeczywista,
                        forecast_crt_pelna[:HORIZON_STEPS], target_temperature,
                        intensywnosc_opadu[:HORIZON_STEPS], korekta, poziom_ryzyka,
                        self._ocena_energia_ryzyko, _fuzzy_agresywny,
                    )
                    self._dozwolone_grzanie_w_bloku = (najlepszy == 0)
                else:
                    # Prognoza jeszcze niegotowa (mało historii) - bezpieczny fallback:
                    # zachowanie DOKŁADNIE jak funkcja_fuzzy_ryzyko_agresywny_model_adaptacyjny.py.
                    self._dozwolone_grzanie_w_bloku = True

        if not need_heat:
            power_percent = 0.0
            mnoznik_er = self._ocena_energia_ryzyko.krok_oceny(poziom_ryzyka, deficyt_prognozy_c, 0.0)
        elif not self._dozwolone_grzanie_w_bloku:
            # Przeszukiwanie uznało, że lepiej odłożyć grzanie na później w tym horyzoncie.
            power_percent = 0.0
            mnoznik_er = self._ocena_energia_ryzyko.krok_oceny(poziom_ryzyka, deficyt_prognozy_c, 0.0)
        else:
            jest_snieg = snow > 0.0
            jest_deszcz = precip > 0.0
            blad_T = target_temperature - hrt_temp
            blad_T_efektywny = blad_T * korekta
            wynik = _fuzzy_agresywny(blad_T_efektywny, hrt_temp, jest_snieg, jest_deszcz)
            mnoznik_er = self._ocena_energia_ryzyko.krok_oceny(poziom_ryzyka, deficyt_prognozy_c, wynik)
            power_percent = klamra_fl1(wynik * mnoznik_er)
            self._dodaj_flopy(40 + 9 + 5)  # Silnik FL1 (40) + RLS (3x3, ~9 FLOPów) + ocena energia/ryzyko.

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
