# fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie

- **Plik:** `Algorytmy/funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie.py`
- **Klasa / metoda:** `KontrolerFuzzyRyzykoNajbardziejAgresywnyRLSEPrzeszukiwanie` / `fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie`
- **Typ:** Fuzzy logic (FL1, najbardziej agresywny) + model E uczony RLS + przeszukiwanie momentu załączenia
- **Cel:** funkcja ryzyka (Kalman) · **adaptacyjny:** tak · **bezpiecznik:** tak
- **Dodany:** 2026-12-12

## Jak działa

Identyczny z `fuzzy_ryzyko_najbardziej_agresywny_model_adaptacyjny_przeszukiwanie` (autotest na starcie,
funkcja ryzyka, przeszukiwanie 9 kandydatów co 15 min, fuzzy FL1 z progami najbardziej agresywnymi,
mnożnik energia/ryzyko MOCNY_PLUS). **Jedyna różnica: model obiektu.**

Model obiektu = model E z projektu analizy danych `D:\Pulpit\Szyna` (`17_model_rls.py`), plik
`Algorytmy/model_obiektu_rls_e.py`:

    HRT = AT_f + a + b·GHI_f/100   [+ c0 + K·P_f  w oknie grzania]

- AT_f, GHI_f, P_f – filtry 1. rzędu: τ = 130 / 10 / 40 min (wartości z modelu E dla HRT); P w kW.
- Okno grzania = moc > 0 teraz albo w ciągu ostatnich 4 h.
- Uczenie co 5 min (średnie 5-min), dwa osobne RLS:
  - pogodowy (a, b), λ = 0,999 – tylko poza oknem grzania;
  - grzania (c0, K), λ = 1 – tylko w oknie grzania, na reszcie po odjęciu pogody (pogoda zamrożona).
- Start: pogoda θ = 0; grzanie c0 = 0, K = K0 = ADRC_FALLBACK_K / 7,712 = 6,63 °C/kW (ten sam prior, z którego
  startował stary RLS); P = 100·I. Grzanie uczy się dopiero po 1 dobie uczenia pogody (inaczej autotest na
  starcie wpisałby w c0 brak modelu pogody, a λ = 1 nigdy by tego nie zapomniało).
- GHI: pole `GHI_PRZYBLIZONE_W_M2` – w symulatorze GHI ≈ 490·S + 363·sin(wys. słońca) (dopasowane do
  Open-Meteo, Wrocław IV–V 2026, R² = 0,75); w terenie prognoza/analiza z serwisu pogodowego.

Użycie w sterowaniu:
- przeszukiwanie: FOPDT z K·7,712 [°C przy 100 %] i T = 40 min (zamiast K = a/b, T = 1/b starego RLS);
- korekta błędu fuzzy = clamp(K0/K, 1, 2) (grzałka słabsza niż prior → mocniej).

## Dlaczego (ocena 2026-12-12)

Stary RLS (jeden RLS a, b, c) dawał K = a/b rzędu 100–2000 zamiast ~47 °C (a nie uczy się bez grzania,
b uczy się z pogody), więc predykcja z grzaniem była gorsza niż ze stałymi priorami, a korekta była stale
1,0 (symulacja) albo 2,0 (dane). Model E rozdziela uczenie pogody i grzania. Na prawdziwym logu: K po
pierwszym teście 5,74 °C/kW (44,2 °C przy pełnej mocy), RMSE predykcji HRT z grzaniem 2,4–2,9 °C (stary RLS
25–55 °C). Skrypty: `testy/ocena_rls_e_symulacja.py`, `Identyfikacja/Identyfikacja/ocena_rls_e_dane_rzeczywiste.py`.

## Ograniczenia

- Model E nie korzysta z bieżącego pomiaru HRT (wzór algebraiczny na wejściach) – na 15 min bez grzania
  persystencja jest lepsza; przeszukiwanie i tak startuje od zmierzonego y0 = HRT − CRT.
- Przy bardzo częstym grzaniu (okno 4 h prawie ciągłe) część pogodowa prawie się nie uczy.
- T grzania (40 min) jest stałe, nie uczone.

## FLOPs

~70 na krok (fuzzy 40 + filtry/akumulatory ~30); RLS 2×2 raz na 5 min; przeszukiwanie jak w rodzeństwie.

## Powiązania

- [fuzzy_ryzyko_najbardziej_agresywny_model_adaptacyjny_przeszukiwanie] – ten sam algorytm ze starym RLS (punkt odniesienia)
