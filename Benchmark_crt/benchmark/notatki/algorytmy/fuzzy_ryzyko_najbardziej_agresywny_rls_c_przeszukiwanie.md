# fuzzy_ryzyko_najbardziej_agresywny_rls_c_przeszukiwanie

- **Plik:** `Algorytmy/funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_c_przeszukiwanie.py`
- **Klasa / metoda:** `KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSCPrzeszukiwanie` / `fuzzy_ryzyko_najbardziej_agresywny_rls_c_przeszukiwanie`
- **Typ:** Fuzzy logic (FL1, najbardziej agresywny) + model C (stałe opóźnienie) uczony RLS + przeszukiwanie momentu załączenia
- **Cel:** funkcja ryzyka (Kalman) · **adaptacyjny:** tak · **bezpiecznik:** tak
- **Dodany:** 2026-12-13

## Jak działa

Cała logika sterowania jak w [fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie](fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie.md)
(podklasa, zmienia tylko `MODEL_KLASA`). Model obiektu `Algorytmy/model_obiektu_rls_c.py` = model C dla HRT z
projektu `D:\Pulpit\Szyna` (12_porownanie_tygodniowe.py, wzory w analiza_danych_wyciętych/5_model_grzania/wzory.md):

    HRT = c + α·AT_lp + β·GHI_lp(t − 25 min)/100   [+ c0 + K·P_f w oknie grzania]

- AT_lp, GHI_lp – filtr dolnoprzepustowy 1. rzędu τ = 60 min; opóźnienie GHI 85 min (mediana dzienna dla HRT)
  minus τ = 25 min; AT bez opóźnienia; P_f – τ = 40 min, bez opóźnienia.
- Uczenie jak w E: RLS pogody (c, α, β) poza oknem grzania (λ = 0,999), RLS grzania (c0, K) w oknie (λ = 1).
- Start: c = 0, **α = 1**, β = 0 (nie α = 0 – przy ciągłym grzaniu pogoda się nie uczy, a z α = 0 model nie
  wiedziałby, że szyna idzie za powietrzem); K0 = 6,63 °C/kW jak w E.

## Wyniki

Na prawdziwym logu: K = 6,0 °C/kW (46,3 °C przy 100 %), α ≈ 0,96–1,0 (offline w raporcie 0,955).
Pełne wyniki symulacji: AGENTS.md (wpis 2026-12-13) i `wyniki/ocena_rls/`.

## FLOPs

~70 na krok; RLS 3×3 raz na 5 min.

## Powiązania

- [fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie](fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie.md) – ten sam mechanizm z modelem E
- fuzzy_ryzyko_najbardziej_agresywny_model_adaptacyjny_przeszukiwanie – stary RLS (punkt odniesienia)
