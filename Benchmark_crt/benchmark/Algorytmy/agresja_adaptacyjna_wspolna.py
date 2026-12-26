# Algorytmy/agresja_adaptacyjna_wspolna.py
#
# WSPÓLNY mechanizm "adaptacji progów" dla rodziny fuzzy_ryzyko_*_agresywny (2026-10-05,
# na życzenie użytkownika: dać rodzinie agresywnej FL1 TĘ SAMĄ ideę co
# funkcja_fuzzy_ryzyko_2v2_opad_wagi_adaptacyjne.py - epizod/fałszywy alarm/opóźniona
# nagroda - ale adaptowany obiekt jest inny: tam 10 WAG kategorii ryzyka (liczby
# wejściowe do silnika FL2v2), tutaj JEDEN skalar "poziom agresji" PER KATEGORIA (0..1),
# który liniowo interpoluje 6 progów silnika FL1 między wartościami DOMYŚLNYMI (poziom=0)
# i docelowymi AGRESYWNYMI/BARDZIEJ/NAJBARDZIEJ (poziom=1).
#
# Kategoryzacja warunków i detekcja "czy to było realne zagrożenie" są IDENTYCZNE z
# funkcja_fuzzy_ryzyko_2v2_opad_wagi_adaptacyjne.py (import, nie duplikacja) - te funkcje
# są ogólne (liczą tylko z row_data), niezależne od tego, jaki silnik rozmyty konsumuje
# wynik.
#
# Mechanizm (patrz też nagłówek funkcja_fuzzy_ryzyko_2v2_opad_wagi_adaptacyjne.py):
#   1) Gdy kategoria staje się aktywna PIERWSZY RAZ (zbocze narastające) - rejestrujemy
#      epizod z terminem rozliczenia PROGNOZA_OKNO_H godzin później.
#   2) W KAŻDYM kroku do rozliczenia sprawdzamy czy WYSTĄPIŁO realne zagrożenie.
#   3) Przy rozliczeniu: fałszywy alarm (brak zagrożenia I CRT wróciło nad próg
#      bezpieczny) -> poziom_agresji tej kategorii MALEJE o KROK_SPADKU (podłoga
#      PODLOGA_WZGLEDNA). Realne zagrożenie -> poziom WZRASTA o KROK_WZROSTU (szybciej -
#      asymetria celowa, ostrożność ma rosnąć szybko a maleć powoli), capowany na 1.0.
#
# Poziom startuje od 1.0 (pełna agresywność = identyczne zachowanie jak bazowy,
# nieadaptacyjny wariant agresywny/bardziej/najbardziej) i adaptuje się WYŁĄCZNIE w
# obrębie jednego przebiegu (jak cała rodzina *_wagi_adaptacyjne/*_nauka_kary* w tym
# projekcie) - bez zapisu między uruchomieniami.

from collections import deque
from datetime import timedelta

from funkcja_fuzzy_ryzyko_2v2_opad_wagi_adaptacyjne import _kategoria_ryzyka, _niebezpiecznie_teraz

PROGNOZA_OKNO_H_DOMYSLNE = 10.0
PROG_BEZPIECZNY_CRT_C_DOMYSLNY = 0.0
KROK_SPADKU_DOMYSLNY = 0.01
KROK_WZROSTU_DOMYSLNY = 0.05
PODLOGA_POZIOMU_DOMYSLNA = 0.5   # poziom_agresji nie spada poniżej tego ułamka (1.0 = pełna agresja)

# 6 progów silnika FL1 adaptowanych liniowo między DOMYŚLNYMI (poziom=0) i docelowymi
# (poziom=1) - te same nazwy argumentów co wnioskowanie_fl_parametryzowane().
NAZWY_PROGOW = ('prog_chlodno', 'prog_mrozno', 'prog_lodowato_dolny', 'prog_lodowato_gorny',
                'moc_low', 'moc_med')


class _ZdarzenieOczekujace:
    __slots__ = ('kategoria', 'termin', 'bylo_niebezpiecznie')

    def __init__(self, kategoria, termin):
        self.kategoria = kategoria
        self.termin = termin
        self.bylo_niebezpiecznie = False


class AdaptacjaPoziomuAgresji:
    """Trzyma i adaptuje `poziom_agresji[kategoria]` (0..1 per kategoria ryzyka) - patrz
    nagłówek modułu. `oblicz_progi(kategoria)` zwraca gotowy dict progów FL1 zinterpolowany
    między `progi_domyslne` i `progi_docelowe` na podstawie aktualnego poziomu tej kategorii."""

    def __init__(self, progi_domyslne, progi_docelowe,
                 prognoza_okno_h=PROGNOZA_OKNO_H_DOMYSLNE,
                 prog_bezpieczny_crt_c=PROG_BEZPIECZNY_CRT_C_DOMYSLNY,
                 krok_spadku=KROK_SPADKU_DOMYSLNY,
                 krok_wzrostu=KROK_WZROSTU_DOMYSLNY,
                 podloga_poziomu=PODLOGA_POZIOMU_DOMYSLNA):
        self.progi_domyslne = dict(progi_domyslne)
        self.progi_docelowe = dict(progi_docelowe)
        self.prognoza_okno_h = prognoza_okno_h
        self.prog_bezpieczny_crt_c = prog_bezpieczny_crt_c
        self.krok_spadku = krok_spadku
        self.krok_wzrostu = krok_wzrostu
        self.podloga_poziomu = podloga_poziomu

        self._poziom = {}  # kategoria -> poziom_agresji (0..1), leniwie inicjalizowane na 1.0
        self._kategoria_poprzednia = None
        self._zdarzenia_oczekujace = deque()

    def _poziom_dla(self, kategoria):
        return self._poziom.setdefault(kategoria, 1.0)

    def krok(self, row_data):
        """Wywołaj RAZ na krok symulacji - aktualizuje epizody i zwraca (kategoria, dict progów)."""
        timestamp = row_data['Timestamp']
        kategoria = _kategoria_ryzyka(row_data)

        if kategoria is not None and kategoria != self._kategoria_poprzednia:
            self._zdarzenia_oczekujace.append(
                _ZdarzenieOczekujace(kategoria, timestamp + timedelta(hours=self.prognoza_okno_h)))
        self._kategoria_poprzednia = kategoria

        if self._zdarzenia_oczekujace:
            if _niebezpiecznie_teraz(row_data):
                for zdarzenie in self._zdarzenia_oczekujace:
                    zdarzenie.bylo_niebezpiecznie = True

            crt_teraz = float(row_data['CRT_temp_niegrzana'])
            while self._zdarzenia_oczekujace and self._zdarzenia_oczekujace[0].termin <= timestamp:
                zdarzenie = self._zdarzenia_oczekujace.popleft()
                poziom_teraz = self._poziom_dla(zdarzenie.kategoria)
                if not zdarzenie.bylo_niebezpiecznie and crt_teraz > self.prog_bezpieczny_crt_c:
                    self._poziom[zdarzenie.kategoria] = max(self.podloga_poziomu, poziom_teraz - self.krok_spadku)
                else:
                    self._poziom[zdarzenie.kategoria] = min(1.0, poziom_teraz + self.krok_wzrostu)

        if kategoria is None:
            return kategoria, dict(self.progi_docelowe)  # brak kategorii ryzyka - zachowanie bazowe (pełna agresja)

        poziom = self._poziom_dla(kategoria)
        progi = {
            nazwa: self.progi_domyslne[nazwa] + poziom * (self.progi_docelowe[nazwa] - self.progi_domyslne[nazwa])
            for nazwa in NAZWY_PROGOW
        }
        return kategoria, progi
