# Parametry szyny i grzania – oszacowanie z danych i instrukcji Iet-1 (2026-12-04)

Notatka robocza (NIE do pracy – parametry szyny są opisane w innej części
artykułu). Źródła: log urządzenia `Identyfikacja/Identyfikacja/algo (4).log`,
`csv-skok-1.csv`, instrukcja PKP PLK Iet-1 (uchwała Nr 1091/2025 Zarządu PKP
PLK S.A. z 16.12.2025, tabela 1 i załącznik 7, tabele 7.1–7.3).

## Moc zmierzona (okna testu skokowego)

| Okno | PWRL1 mediana | PWRL2 mediana | Suma |
|---|---|---|---|
| 22.04.2026 06:40–08:00 | 3871 W | 3885 W | 7755 W |
| 30.04.2026 06:38–08:00 | 3839 W | 3855 W | 7693 W |

- Średnio ok. **7712 W** łącznie, **3856 W na fazę**. Wartości ~2,5 kW nie
  występują nigdzie w danych. Jedyna niższa próbka to pierwsza po
  załączeniu: 3242 W.
- PWRL rejestrowane jest tylko w oknach grzania (8746 linii).
- Iet-1, pkt 2.2.3.8: jeden transformator zasila grzejniki tylko jednej
  opornicy. Pkt 2.3.2.3 i 2.3.3.4: każdy transformator grzejników opornicowych
  ma osobną fazę.
- **Wniosek:** opornica z czujnikiem HRT dostaje ok. 3856 W. Obie fazy są prawie
  równe, więc ogrzewanie zamknięć nastawczych najpewniej nie jest wliczone.

## Grzejniki opornicowe (Iet-1, tabela 1)

- Wymiary i zasilanie: przekrój 12×6 mm, 230 V, ok. 330 W/m.
- Moce i długości:

  | Moc | Długość | Moc na metr |
  |---|---|---|
  | 900 W | 2800 ± 85 mm | 321 W/m |
  | 1050 W | 3300 ± 100 mm | 318 W/m |
  | 1250 W | 3800 ± 115 mm | 329 W/m |
  | 1600 W | 4800 ± 145 mm | 333 W/m |

- Tolerancja mocy wynosi ±5%.
- Transformatory występują w mocach 100, 250, 300, 1600, 1800, 2500, 3200 i
  3800 W.

## Rozjazdy pasujące do ~3,86 kW na opornicę (tabele 7.2/7.3)

| Rozjazd | Na półzwrotnicę | Moc / opornicę | Długość |
|---|---|---|---|
| Rz 49E1/60E1-300 1:9 ss | 1050+1250+1250 (lub 900+1050+1600) | 3550 W | 10,9 m |
| Rz 60E1-300 1:9 s | 1250+1250+1250 | 3750 W | 11,4 m |
| Rz 49E1-500 1:9/1:12 | 900+1050+1050+1050 | 4050 W | 12,7 m |

- Z samej mocy: 3856 W / ~325 W/m ≈ 11,9 m.
- Moc zmierzona jest wyższa od znamionowej. Możliwe przyczyny:
  - tolerancja ±5%;
  - napięcie: P ∝ U², więc +8% odpowiada ~240 V;
  - pomiar po stronie pierwotnej transformatora, czyli ze stratami.

## Przyjęte w modelu (decyzja użytkownika 2026-12-04)

- Długość grzanej opornicy: **L = 11,5 m**.
- Szerokość strefy oddającej ciepło śniegowi: **w = 0,2 m** (rząd stopki: 125 mm
  dla 49E1, 150 mm dla 60E1).
- Powierzchnia: **A = 2,3 m²**, możliwy zakres ok. 1,6–3,8 m².
- Moc odniesienia: **P_ref = 3856 W**.
- Moc do rozliczenia energii: **7,712 kW** (`MOC_ZAMIANOWA_GRZALKI_KW`); wcześniej
  14 kW.

## Pewność oszacowań

- **Długość grzanej opornicy 11–12,7 m:** wysoka, ok. 80%.
- **Konkretny typ rozjazdu:** niska, ok. 40%.
- **Szerokość strefy 0,2 m:** niska. Dominuje w niepewności A.

## Oszacowania fizyczne, niezweryfikowane

Na 1 m opornicy:

| Wielkość | Wzór | Wartość | Porównanie |
|---|---|---|---|
| Przewodność strat | G = 330 W/m / K_H (47,16) | ≈ 7,0 W/(m·K) | – |
| Pojemność efektywna | T1 · G | ≈ 17 kJ/(K·m) | stal: 49E1 ≈ 22,7, 60E1 ≈ 27,7 kJ/(K·m) przy 460–470 J/(kg·K) i masach 49,4 / 60,2 kg/m |

Pojemność efektywna wychodzi w realnym rzędzie wielkości.
