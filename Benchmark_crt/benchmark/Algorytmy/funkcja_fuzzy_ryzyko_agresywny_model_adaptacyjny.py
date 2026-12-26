# Algorytmy/funkcja_fuzzy_ryzyko_agresywny_model_adaptacyjny.py
#
# ALGORYTM: jak fuzzy_ryzyko_agresywny.py (silnik FL1 AGRESYWNY, progi STAŁE), ale z
# adaptacją modelu obiektu (RLS, model_obiektu_rls.py - WSPÓLNY z
# funkcja_ryzyka_model_adaptacyjny.py i rodziną) - na życzenie użytkownika (2026-10-05,
# "pełna adaptacja" dla rodziny agresywnej FL1, OBIE adaptacje: progi I model).
#
# UWAGA ARCHITEKTONICZNA: silnik FL1 (w przeciwieństwie do PID/ADRC/MPC) nie ma prawa
# regulacji zbudowanego NA modelu obiektu - steruje progami rozmytymi, nie odwróceniem
# modelu. "Adaptacja modelu" jest więc tu zaimplementowana jako PRZESKALOWANIE sygnału
# błędu (blad_T) żywym estymatem wzmocnienia grzałki (a=K/T1 z RLS) względem wartości
# ZAŁOŻONEJ (A0_DOMYSLNE, ta sama co fallback ADRC): jeśli grzałka jest estymowana jako
# SŁABSZA niż założono, ten sam surowy błąd wygląda dla silnika jako WIĘKSZY (bardziej
# urgentny -> silniejsza reakcja); jeśli grzałka jest SILNIEJSZA niż założono - mniejszy
# (silnik "wie", że mniej mocy wystarczy, żeby zamknąć tę samą różnicę). Próg "lodowato"
# (bezwzględna podłoga bezpieczeństwa niezależna od setpointu) NIE jest skalowany - to
# twardy limit fizyczny, nie zależny od pewności modelu.
#
# fuzzy_ryzyko_agresywny.py ZOSTAJE bez zmian jako punkt odniesienia (progi stałe) - to
# OSOBNY, nowy algorytm.
#
# POPRAWKI (2026-10-06, przegląd implementacyjny, zakres ograniczony do rodziny "pełnej
# adaptacji"): 1) wnioskowanie_fl_parametryzowane() ignorowało moc_low/moc_med - przełączone
# na wnioskowanie_fl_parametryzowane_poprawiony(). 2) próg "lodowato" AGRESYWNY ma błędny
# kierunek (chłodniejszy niż domyślny - pełna moc ratunkowa PÓŹNIEJ, nie wcześniej) -
# zamieniony na PROG_LODOWATO_*_AGRESYWNY_POPRAWIONY (cieplejszy niż domyślny, jak w
# bardziej/najbardziej_agresywny). Oba WYŁĄCZNIE tutaj - fuzzy_ryzyko_agresywny nietknięty.
#
# NOWY MECHANIZM (2026-10-07, na życzenie użytkownika): ocena opłacalności
# energia/ryzyko (energia_ryzyko_wspolna.OcenaEnergiaRyzyko) - DRUGI, niezależny
# mnożnik mocy, oprócz już istniejącej korekty RLS (korekta_bledu, skaluje
# BŁĄD WEJŚCIOWY silnika fuzzy wg estymowanej słabości grzałki) - ta nowa ocena
# skaluje WYJŚCIE (finalną moc), wg narastającej wagi bezpieczeństwa, gdy
# poziom ryzyka funkcji ryzyka nie spada krok do kroku. Patrz nagłówek
# energia_ryzyko_wspolna.py dla pełnego wzoru.

from funkcja_ryzyka_wspolne import KontrolerRyzykaBazowy
from energia_ryzyko_wspolna import OcenaEnergiaRyzyko, WARIANT_MOCNY_PLUS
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

# Ograniczenie korekty błędu - RLS na starcie przebiegu (mało regresorów) bywa niestabilny;
# bez klamry jednorazowy wyrzut 'a' mógłby dać absurdalnie wzmocniony/wygaszony błąd.
#
# POPRAWKA (2026-10-05, po walidacji 15/45-dniowej na 7 lokalizacjach): dolna klamra 0.5
# pozwalała RLS-owi ROZLUŹNIAĆ reakcję (korekta<1, słabszy efektywny błąd), gdy estymowane
# 'a' (wzmocnienie grzałki) wychodziło WYŻSZE niż A0_DOMYSLNE - w każdej z 7 lokalizacji to
# systematycznie ZMNIEJSZAŁO energię ale ZWIĘKSZAŁO karę względem wariantu bez adaptacji
# modelu (odwrotnie niż chcemy - patrz dyrektywa użytkownika: "ryzyko nie może wzrosnąć, a
# energia musi spadać"). Teraz korekta tylko WZMACNIA reakcję (słabsza niż założona grzałka
# -> bardziej urgentny błąd), nigdy jej nie rozluźnia - bezpieczny kierunek jednostronny.
KOREKTA_MIN = 1.0
KOREKTA_MAX = 2.0


class KontrolerFuzzyRyzykoAgresywnyModelAdaptacyjny(KontrolerRyzykaBazowy):
    # BRAK override _autotest_startowy (2026-10-05, poprawka po walidacji) - w odróżnieniu
    # od risk_function_model_adaptacyjny (gdzie RLS ZASTĘPUJE autotest, bo prawo regulacji
    # jest na nim zbudowane), silnik FL1 nigdy nie konsumuje wyniku autotestu - wyłączenie
    # go tu tylko psuło porównanie z fuzzy_ryzyko_agresywny (ten DZIEDZICZY domyślny
    # autotest: wymuszone pełne grzanie na starcie okna), sztucznie zawyżając różnicę
    # energii/kary. RLS uczy się od momentu zakończenia autotestu, tak jak reszta logiki.

    def __init__(self, max_switches_per_day=12, lam_zapominania=LAMBDA_ZAPOMINANIA_DOMYSLNA):
        super().__init__()
        self.max_switches_per_day = max_switches_per_day  # spójność interfejsu - regulator ciągły, bez limitu przełączeń
        self._model = ModelObiektuRLS(lam=lam_zapominania)
        self._ocena_energia_ryzyko = OcenaEnergiaRyzyko(**WARIANT_MOCNY_PLUS)

    def fuzzy_ryzyko_agresywny_model_adaptacyjny(self, row_data):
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
                prog_chlodno=PROG_CHLODNO_AGRESYWNY, prog_mrozno=PROG_MROZNO_AGRESYWNY,
                prog_lodowato_dolny=PROG_LODOWATO_DOLNY_AGRESYWNY_POPRAWIONY,
                prog_lodowato_gorny=PROG_LODOWATO_GORNY_AGRESYWNY_POPRAWIONY,
                moc_low=MOC_LOW_AGRESYWNA, moc_med=MOC_MED_AGRESYWNA,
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
