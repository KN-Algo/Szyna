# Algorytmy/funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model_crt.py
#
# (2026-12-20) Jak fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model (model E HRT + przeszukiwanie
# z predykcji modelu), ale prognoza CRT dla funkcji ryzyka pochodzi z bliźniaka CRT = model E dla CRT uczony RLS-em,
# z GHI w horyzoncie z geometrii słońca (model_obiektu_crt_e.BliznakCRT_E; 2026-12-20 zamiast pierwszej wersji
# model_obiektu_crt_rls.BliznakCRT_RLS, która ze stałym GHI dawała 3,48 °C vs 2,67 °C) zamiast stałej transmitancji
# AT->CRT bez słońca
# (rdzen_kontrolera.crt_transmittance_prediction). Ślad grzania w CRT (bliźniak grzanie->CRT) jest
# odejmowany przed uczeniem i dodawany z powrotem w _prognoza_crt_pelna - bez zmian.
# Wszystko inne bez zmian (funkcja ryzyka, fuzzy, korekta, mnożnik energia/ryzyko, przeszukiwanie).

from funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_przeszukiwanie_model import \
    KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSEPrzeszukiwanieModel
from model_obiektu_crt_e import BliznakCRT_E


class KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSEPrzeszukiwanieModelCRT(
        KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSEPrzeszukiwanieModel):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._bliznak_crt = BliznakCRT_E()
        self._sin_h_prognoza = None

    def _slad_grzania_crt(self):
        if not getattr(self, '_model_crt_zbudowany', False):
            return 0.0
        return float((self._model_crt_C @ self._model_crt_x)[0, 0])

    def _krok_modelu_rls_e(self, row_data, hrt_temp, at_temp):
        super()._krok_modelu_rls_e(row_data, hrt_temp, at_temp)
        ghi = float(row_data.get('GHI_PRZYBLIZONE_W_M2', 0.0))
        prog = row_data.get('SIN_WYS_SLONCA_PROGNOZA')
        self._sin_h_prognoza = list(prog) if prog is not None else None
        sin_h = 0.0 if self._sin_h_prognoza is None else self._sin_h_teraz(row_data)
        crt = float(row_data['CRT_temp_niegrzana'])
        self._bliznak_crt.krok(row_data['Timestamp'], crt - self._slad_grzania_crt(), at_temp, ghi,
                               float(row_data.get('SLONCE_FRAKCJA', 0.0)), sin_h)
        self._dodaj_flopy(12)

    @staticmethod
    def _sin_h_teraz(row_data):
        # GHI = (490 f + 363) sin h  ->  sin h z bieżącego GHI i ułamka usłonecznienia
        f = float(row_data.get('SLONCE_FRAKCJA', 0.0))
        return float(row_data.get('GHI_PRZYBLIZONE_W_M2', 0.0)) / (490.0 * f + 363.0)

    def crt_transmittance_prediction(self):
        if not self._bliznak_crt.gotowy() or self._sin_h_prognoza is None:
            return super().crt_transmittance_prediction()
        at_prognoza = list(self.temperature_prediction() or [])
        if not at_prognoza:
            return super().crt_transmittance_prediction()
        self._dodaj_flopy(8 * 14)
        while len(at_prognoza) < len(self._sin_h_prognoza):
            at_prognoza.append(at_prognoza[-1])
        return self._bliznak_crt.prognoza(at_prognoza[:len(self._sin_h_prognoza)], self._sin_h_prognoza)

    def fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model_crt(self, row_data):
        return self.fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie(row_data)
