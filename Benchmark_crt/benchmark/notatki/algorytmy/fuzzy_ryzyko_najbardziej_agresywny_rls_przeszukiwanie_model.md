# fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model / ..._rls_c_przeszukiwanie_model

Plik: `Algorytmy/funkcja_fuzzy_ryzyko_najbardziej_agresywny_rls_przeszukiwanie_model.py` (2026-12-14).

Jak `..._rls_e_przeszukiwanie` / `..._rls_c_przeszukiwanie`, z jedną różnicą: **wybór momentu załączenia** (co 15 min,
gdy need_heat) używa predykcji HRT samego modelu E/C zamiast zastępczego FOPDT (K_pełna, T = 40 min) startującego od CRT.

- `model.predyktor(t, hrt_teraz)` -> kopia stanu modelu (filtry, bufor GHI, okno grzania, P_f); bias offset-free
  = HRT_zmierzone − wartość modelu w chwili startu.
- Horyzont 8 × 15 min (kroki po 3 × 300 s); AT z prognozy Kalmana sterownika, GHI = bieżąca wartość przybliżona (stała).
- Koszt i ścieżka mocy identyczne jak w `wybierz_moment_zalaczenia` (energia + deficyt²); funkcja
  `wybierz_moment_zalaczenia_z_modelu`. Gdy predyktor niedostępny (przed pierwszym blokiem) -> stare przeszukiwanie FOPDT.

Wyniki (30 najzimniejszych dni, `wyniki/ocena_rls/podsumowanie_sterowanie.csv`):

| lokalizacja | wariant | energia kWh | kara | blokady need_heat | K °C/kW (prawda 6,12) |
|---|---|---|---|---|---|
| Wrocław | E FOPDT / E model | 26 / 26 | 87 072 / 84 657 | 19,8% / 11,1% | 6,74 / 6,77 |
| Wrocław | C FOPDT / C model | 26 / 26 | 85 361 / 84 700 | 16,7% / 15,5% | 6,10 / 6,11 |
| Suwałki | E FOPDT / E model | 1534 / 1535 | 3 495 372 / 3 495 832 | 1,3% / 0,7% | 6,17 / 6,18 |
| Suwałki | C FOPDT / C model | 1532 / 1532 | 3 498 841 / 3 499 158 | 1,5% / 0,5% | 6,32 / 6,32 |
| Abisko | E FOPDT / E model | 1801 / 1804 | 12 192 134 / 12 190 091 | 2,4% / 1,0% | 6,13 / 6,13 |
| Abisko | C FOPDT / C model | 1801 / 1803 | 12 193 269 / 12 190 587 | 2,4% / 1,0% | 6,17 / 6,19 |

Predykcja 2 h z grzaniem: predyktor modelu 0,34 (C) / 0,50 (E) °C vs FOPDT 2,2 / 1,9 °C (Suwałki).
Wniosek: dokładniejsza predykcja, ale sterowanie zmienia się mało — w zimnych lokalizacjach need_heat jest prawie
zawsze i przeszukiwanie i tak rzadko blokuje; kara wynika z ograniczonej mocy grzałki, nie z momentu startu.
