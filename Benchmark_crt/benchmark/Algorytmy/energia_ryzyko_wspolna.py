# Algorytmy/energia_ryzyko_wspolna.py
#
# NOWY mechanizm (na życzenie użytkownika, 2026-10-07): dotąd żadna wersja
# funkcji ryzyka/silnika fuzzy nie miała pojęcia o koszcie energii - decyzja
# "ile grzać" szła wyłącznie z błędu temperatury + progów. Ten moduł dokłada
# DRUGĄ, równoległą ocenę opłacalności: prognozowane ryzyko (w horyzoncie 2h,
# z już istniejącej fizycznej prognozy forecast_min_c - patrz
# funkcja_ryzyka_wspolne._evaluate_risk_setpoint) kontra koszt energii (proxy =
# moc, którą silnik fuzzy właśnie proponuje) - z WAGAMI, które ZMIENIAJĄ SIĘ w
# czasie: jeśli poziom ryzyka (funkcja_ryzyka_wspolne._poziom_ryzyka_funkcji,
# już istniejące 0-4) pogarsza się względem najlepszego punktu osiągniętego W
# BIEŻĄCYM EPIZODZIE, waga_ryzyka narasta; jeśli się poprawia - zanika; jeśli
# jest PŁASKI (ten sam poziom co najlepszy dotąd w epizodzie) - waga STOI.
#
# POPRAWKA PRZECIW "ZAPŁOTOWANIU" (2026-10-07, po empirycznym teście na
# Ojmiakoniu): pierwsza wersja porównywała poziom_ryzyka WYŁĄCZNIE z krokiem
# POPRZEDNIM (co 10s fizyki) - "płaski" (nie spadający) poziom ciągle liczył
# się jako "nie poprawia się", więc przy trwałym mrozie (normalna, wielogodzinna
# pogoda, nie oznaka nieskuteczności grzania) waga doganiała limit w ~400s i tam
# utykała przez resztę epizodu (zmierzone: średnia waga 2.998/3.0, mnożnik
# 1.498/1.5 przez niemal całe 3-dniowe okno). Teraz odniesieniem jest
# `_poziom_min_epizodu` (najlepszy/najniższy poziom w TRWAJĄCYM epizodzie, nie
# poprzedni krok) - eskalacja następuje TYLKO na faktycznym pogorszeniu
# względem tego punktu, płaskie trwanie na tym samym poziomie nie podbija
# wagi dalej. Zanik przy braku ryzyka (poziom=0) zostaje BEZWARUNKOWY
# (niezależny od epizodu) - to jedyne miejsce, gdzie "płasko" nadal oznacza
# ciągłą zmianę (łagodny powrót do WAGA_START).
#
# Działa WYŁĄCZNIE na zakresie zakresu "pełnej adaptacji" (6 plików
# fuzzy_ryzyko_*_progi_adaptacyjne / *_model_adaptacyjny) - osobna, NOWA
# instancja per kontroler (jak ModelObiektuRLS/AdaptacjaPoziomuAgresji), żeby
# nie dotykać żadnego innego, już zwalidowanego/odpalonego na klastrze algorytmu.
#
# UWAGA O KOTWICZENIU: zamiast czystego stosunku (waga_ryzyko*ryzyko)/
# (waga_energia*energia) - który przy startowych wagach 1.0/1.0 mógłby
# nieprzewidywalnie przyciąć moc (°C deficytu i % mocy to różne skale, nic
# nie gwarantuje że są "wyrównane" na starcie) - mnożnik jest ZAKOTWICZONY na
# 1.0 (bez zmiany zachowania), a wpływ ryzyka/energii liczony jako znormalizowana
# RÓŻNICA, nie iloczyn. Patrz krok_oceny() po pełny wzór.
#
# RYZYKO_SKALA_C jest ZAŁOŻENIEM (nie pomiarem) - rząd wielkości progów
# "mrozno" tej rodziny (patrz PROG_MROZNO_* w silniki_fuzzy.py) - do korekty,
# gdy pojawią się lepsze dane/walidacja.

RYZYKO_SKALA_C = 10.0   # °C prognozowanego deficytu (target - forecast_min_c w horyzoncie 2h) uznawane za "maksymalnie poważne" (ryzyko_norm=1.0).

WAGA_START = 1.0        # "równoważnie" energia/ryzyko - stan startowy i punkt powrotu przy zaniku.

# Warianty tempa do porównania walidacją (patrz AGENTS.md/notatki sesji 2026-10-07)
# - użytkownik poprosił o sprawdzenie obu krańców (LEKKI/MOCNY), a potem o pełniejszy
# przegląd nastaw na dłuższym (30-dniowym) oknie - stąd dwa dodatkowe punkty pośrednie/
# bardziej ekstremalne (SREDNI, MOCNY_PLUS), zamiast zgadywania jednej stałej.
WARIANT_LEKKI = dict(krok=0.05, limit_wagi=3.0, mnoznik_min=0.5, mnoznik_max=1.5)
WARIANT_SREDNI = dict(krok=0.10, limit_wagi=4.0, mnoznik_min=0.4, mnoznik_max=1.75)
WARIANT_MOCNY = dict(krok=0.20, limit_wagi=5.0, mnoznik_min=0.3, mnoznik_max=2.0)
WARIANT_MOCNY_PLUS = dict(krok=0.30, limit_wagi=6.0, mnoznik_min=0.2, mnoznik_max=2.5)


class OcenaEnergiaRyzyko:
    """
    Stan (per instancja/kontroler): waga_ryzyka, waga_energii (druga obecnie
    NIE narasta - symetryczny wzrost obu wag wzajemnie by się skracał w ilorazie
    różnicowym; tu zmienna jest wyłącznie waga_ryzyka, waga_energii pozostaje
    kotwicą = WAGA_START) i _poziom_min_epizodu (najlepszy/najniższy poziom
    ryzyka widziany od startu BIEŻĄCEGO epizodu - patrz nagłówek modułu,
    poprawka przeciw "zapłotowaniu").
    """

    def __init__(self, krok=0.05, limit_wagi=3.0, mnoznik_min=0.5, mnoznik_max=1.5):
        self.waga_ryzyka = WAGA_START
        self.waga_energii = WAGA_START
        self._poziom_min_epizodu = 0
        self._krok = krok
        self._limit_wagi = limit_wagi
        self._mnoznik_min = mnoznik_min
        self._mnoznik_max = mnoznik_max

    def krok_oceny(self, poziom_ryzyka, deficyt_prognozy_c, wynik_fuzzy_pct):
        """
        poziom_ryzyka: 0-4, z self._poziom_ryzyka_funkcji(reason) (kontroler
            dziedziczy to z KontrolerRyzykaBazowy, funkcja_ryzyka_wspolne.py).
        deficyt_prognozy_c: max(0, target_temperature - forecast_min_c) - jak
            bardzo (w °C) prognoza fizyczna (2h) pokazuje gorzej niż cel.
        wynik_fuzzy_pct: surowy wynik silnika fuzzy (0-100, przed klamrą) - 0.0
            gdy need_heat=False (brak decyzji grzania, ale wagi i tak się
            aktualizują - łagodny zanik nawet bez ryzyka).

        Zwraca mnoznik do przemnożenia wynik_fuzzy_pct (1.0 = bez zmiany).
        """
        if poziom_ryzyka == 0:
            # Brak ryzyka - BEZWARUNKOWY łagodny zanik do WAGA_START (nie "stoi"
            # nawet gdy płasko) + reset odniesienia dla NASTĘPNEGO epizodu.
            self.waga_ryzyka = max(WAGA_START, self.waga_ryzyka - self._krok)
            self._poziom_min_epizodu = 0
        elif poziom_ryzyka > self._poziom_min_epizodu:
            # Pogorszenie względem najlepszego punktu TEGO epizodu (obejmuje
            # też start nowego epizodu, bo poziom_min_epizodu=0 po poprzednim
            # resecie) - eskaluj i przesuń odniesienie na ten (gorszy) poziom.
            self.waga_ryzyka = min(self._limit_wagi, self.waga_ryzyka + self._krok)
            self._poziom_min_epizodu = poziom_ryzyka
        elif poziom_ryzyka < self._poziom_min_epizodu:
            # Faktyczna poprawa w trakcie epizodu - zanikaj i obniż odniesienie.
            self.waga_ryzyka = max(WAGA_START, self.waga_ryzyka - self._krok)
            self._poziom_min_epizodu = poziom_ryzyka
        # else: poziom_ryzyka == _poziom_min_epizodu (płasko w trakcie epizodu) -
        # waga BEZ ZMIAN - to jest poprawka przeciw zapłotowaniu.

        ryzyko_norm = min(1.0, max(0.0, deficyt_prognozy_c / RYZYKO_SKALA_C))
        energia_norm = min(1.0, max(0.0, wynik_fuzzy_pct / 100.0))

        suma_wag = self.waga_ryzyka + self.waga_energii
        wplyw = (self.waga_ryzyka * ryzyko_norm - self.waga_energii * energia_norm) / suma_wag
        mnoznik = 1.0 + wplyw
        return max(self._mnoznik_min, min(self._mnoznik_max, mnoznik))
