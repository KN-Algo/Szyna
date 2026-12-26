# ==============================================================================
# Benchmark_crt/benchmark/symulacja_fizyczna.py
#
# KOPIA CAŁEGO PROJEKTU Benchmark/benchmark (2026-09-26, na życzenie
# użytkownika: "nowy folder do całości tylko na testy z tym CRT") - dedykowana
# WYŁĄCZNIE badaniu obiektu z transmitancjami zidentyfikowanymi z REALNYCH
# danych urządzenia z Wrocławia Popowice (Identyfikacja/Identyfikacja/
# identyfikacja_crt.py + identyfikacja_miso.py, patrz Identyfikacja/
# notatki_identyfikacja/wyniki.md), zamiast dotychczasowych stałych z
# main_test.py/Identyfikacja_obiektu/ (inny, wcześniejszy pomiar) używanych w
# ORYGINALNYM Benchmark/benchmark/symulacja_fizyczna.py (nietknięty, osobny
# projekt - żadne testy tam nie wskazują na ten folder ani odwrotnie).
#
# CO SIĘ ZMIENIŁO WZGLĘDEM ORYGINAŁU (Benchmark/benchmark/symulacja_fizyczna.py):
#   1) Transmitancja POGODOWA (AT -> CRT): forma taka sama jak wcześniej
#      (pierwszy rząd + zero, FO_Z), TYLKO nowe stałe K/T1/Tz - patrz
#      identyfikacja_crt.py (AT -> CRT, adj R²=0,9583, RMSE=2,261°C).
#   2) Transmitancja GRZANIA (moc -> ΔHRT): forma się ZMIENIŁA - był SOPDT
#      (drugi rząd + osobne opóźnienie transportowe L), jest FOLP_Z
#      (PIERWSZY rząd + zero, BEZ opóźnienia - sprawdzone iteracyjnie z kilku
#      punktów startowych, L*=0 wychodzi zawsze optymalne na tych danych,
#      patrz identyfikacja_miso.py, kanał PWR, adj R²=0,9976, RMSE=0,564°C).
#      Stąd `punkty_opoznienia` niżej zawsze wychodzi 0, a `t2_h_pct`
#      (zaburzenie drugiej stałej czasowej) jest bez efektu - nowy model
#      grzania nie ma drugiej stałej czasowej.
#
#   3) Monitoring HRT>45°C (2026-09-27, na życzenie użytkownika, próg
#      poprawiony z 50°C na 45°C tego samego dnia - "coś mi się pokićkało"):
#      realne urządzenie ma zabezpieczenie termiczne HRT, które załącza się
#      przy 45°C - HRT_LIMIT_OSTRZEGAWCZY_C=45°C niżej to WPROST ten próg
#      (nie margines przed nim). Każdy przebieg w tym folderze liczy
#      teraz dodatkowo 'epizody_powyzej_45c_hrt' (ile RAZY - zboczy narastające,
#      jak epizody_ponizej_floor) i 'czas_powyzej_45c_hrt_s' (ile sekund ŁĄCZNIE) -
#      WYŁĄCZNIE monitoring/statystyka wyniku, NIE twardy clamp mocy (to nie
#      jest symulowane jako rzeczywiste zadziałanie zabezpieczenia - kontroler
#      nadal grzeje tak, jak by chciał, tylko mierzymy, jak często i jak długo
#      przekraczałby ten próg w prawdziwym urządzeniu).
#
#   4) Sprzężenie grzania -> CRT (2026-09-28, POPRAWKA na życzenie
#      użytkownika): CRT NIE jest już modelowane jako całkowicie niezależne
#      od grzania - patrz K_H_CRT/T1_H_CRT/TF_CRT_HEATING niżej i komentarz
#      przy current_crt w uruchom_kontroler. Słaby, wolny trzeci kanał
#      transmitancji (moc -> ΔCRT), ZAŁOŻONY (nie zidentyfikowany - patrz
#      uzasadnienie przy stałych).
#
#   5) NASŁONECZNIENIE (2026-09-28, na życzenie użytkownika - "dodaj słońce do
#      całości obiektu"): trzeci składnik temperatury OBU szyn, oprócz pogody
#      (powietrza) i grzania:
#          HRT = G_W(AT) + G_S,HRT(słońce) + G_H(moc)
#          CRT = G_W(AT) + G_S,CRT(słońce) + G_HC(moc)
#      Wejście słońca = ułamek_słońca * sin(wysokość słońca) - patrz wejscie_slonca.py
#      (współrzędne każdej lokalizacji, średnia godzinowa interpolowana liniowo).
#      Parametry G_W, G_S i G_H PRZELICZONE RAZEM na realnych danych z Wrocławia
#      (Identyfikacja/Identyfikacja/dopasowanie_nasloneczenia.py): stary G_W (K=1,217)
#      wchłonął średnie nagrzewanie słoneczne słonecznej wiosny, więc samo dołożenie
#      słońca do niego nic nie dawało - trzeba było przeliczyć G_W (K spadło do ~0,99).
#      Efekt na danych z Wrocławia (21 dni): RMSE CRT 2,23 -> 1,22 °C, HRT 2,72 -> 1,15 °C.
#      ZIMĄ wkład słońca jest dodatkowo TŁUMIONY (WSPOLCZYNNIK_SLONCA_ZIMA, domyślnie 0.5 - założenie po ostrożnej stronie: śnieg odbija
#      promieniowanie, a dopasowanie jest z wiosny bez śniegu).
#      UWAGA: zmienia to fizykę WSZYSTKICH przebiegów (wyniki sprzed tej zmiany nie są
#      porównywalne); kontroler NIE widzi słońca (urządzenie go nie mierzy) - odczuwa je
#      tylko przez zmierzone CRT/HRT. Dane z jednej wiosny (bez zimy), słońce z reanalizy.
#
#   6) SPRZĘŻENIE ŚNIEG -> SZYNA (2026-11-29, zadanie "śnieg jako niemierzone
#      zakłócenie", patrz RAPORT_snieg_zaklocenie.md): do tej pory model
#      śniegu (SnowClim, Model_sniegu_SnowClim/) miał sprzężenie WYŁĄCZNIE
#      jednokierunkowe - szyna topi śnieg, ale śnieg nigdy nie chłodzi szyny z
#      powrotem. Domyślnie WYŁĄCZONE (SPRZEZENIE_SNIEGU_WLACZONE=False,
#      env SZYNA_SPRZEZENIE_SNIEGU) - wymóg wstecznej zgodności, zweryfikowany
#      testem regresyjnym (testy/jednostkowe/test_sprzezenie_sniegu.py). Gdy
#      włączone: ciepło faktycznie pobrane z szyny przez śnieg/lód w kroku k
#      (zwracane teraz przez SnowClimPhysicalModel.update jako 3. wartość,
#      cieplo_odebrane_kj_m2) trafia na tor mocy grzania HRT (NIE CRT - patrz
#      decyzja w raporcie) w kroku k+1 jako ujemne zakłócenie - 1 krok
#      opóźnienia jest celowy, unika pętli algebraicznej. Przeliczenie
#      [kJ/m²] -> [W] przez SNIEG_POWIERZCHNIA_KONTAKTU_M2 i z powrotem na
#      ułamek mocy przez SNIEG_MOC_ODNIESIENIA_W (moc JEDNEJ opornicy przy
#      u = 1, ~3856 W). Od 2026-12-04 domyślny model przy włączonym
#      sprzężeniu = 'opad' (100 W/m² na mm/h opadu śniegu, A = 2,2 m²) -
#      patrz SNIEG_MODEL niżej. Przy okazji naprawiony drobny
#      błąd podwójnego liczenia ciepła w SnowClim (kanał gołoledzi i kanał
#      śniegu mogły niezależnie zabierać to samo ciepło szyny, gdy śnieg spadł
#      na już istniejący lód) - TA poprawka też jest pod tą samą flagą, z tego
#      samego powodu wstecznej zgodności.
#
# Reszta (model śniegu SnowClim, kara bezpieczeństwa, IAE/ISE/ITAE,
# bezpiecznik parytetu, zapis wyników) jest, na razie, IDENTYCZNA jak w
# oryginale.
#
# UWAGA: dzięki temu, że KAŻDY skrypt testowy w tym folderze importuje po
# prostu "symulacja_fizyczna" (jak wszędzie w projekcie), WSZYSTKIE testy w
# TYM folderze (także test_wszystkie_rownolegle.py - kopia oryginału, 45
# algorytmów x wszystkie lokalizacje) automatycznie liczą na TYM nowym
# obiekcie, bez żadnej dodatkowej zmiany kodu.
# ==============================================================================

import os
import sys
import time
import pandas as pd
import numpy as np
from scipy import signal

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE_DIR, 'Algorytmy'))
sys.path.insert(0, os.path.join(BASE_DIR, 'Model_sniegu_SnowClim'))

from snowclim_physical_model import SnowClimPhysicalModel  # noqa: E402
import wejscie_slonca  # noqa: E402  (wejście nasłonecznienia: współrzędne lokalizacji + geometria słońca)
# Progi bezpieczeństwa normy LET-1 - używane WYŁĄCZNIE do liczenia
# 'kara_bezpieczenstwa'/'epizody_ponizej_floor' (patrz niżej w uruchom_kontroler
# i notatki/kara_bezpieczenstwa.md) - reeksport z funkcja_ryzyka_wspolne.py,
# żeby nie duplikować tych samych liczb w dwóch miejscach (jedno źródło prawdy).
from funkcja_ryzyka_wspolne import (  # noqa: E402
    RISK_SNOW_LINGER_THRESHOLD_MM, RISK_HRT_ABSOLUTE_FLOOR_C,
    KARA_WAGA_SNIEG_C_PER_MM, KARA_WAGA_MROZ_DESZCZ, KARA_WAGA_FLOOR, KARA_WAGI_SCENARIUSZE,
)

SUWALKI_LATITUDE_DEG = 54.1
# Moc grzania całego urządzenia przy u = 1 (100%), używana do rozliczenia
# energii [kWh]. 2026-12-04 (decyzja użytkownika): ZMIERZONA, nie znamionowa -
# mediana PWRL1 + PWRL2 w oknach testu skokowego 22.04 i 30.04.2026
# (log urządzenia: 3871+3885 / 3839+3855 W, średnio ~7712 W). Ta sama moc,
# przy której zidentyfikowano transmitancję grzania G_H, więc energia i fizyka
# są teraz spójne. Do 2026-12-04 było tu 14.0 kW (moc znamionowa) - WSZYSTKIE
# wcześniejsze wyniki energii (klaster, Excele) przelicza się na nową wartość
# mnożąc przez 7.712/14 = 0.5509 (energia jest liniowa w tej stałej; rankingi
# i różnice procentowe się nie zmieniają).
MOC_ZAMIANOWA_GRZALKI_KW = 7.712

# BENCHMARK_CRT (2026-11-29, zadanie "śnieg jako zakłócenie" - patrz
# RAPORT_snieg_zaklocenie.md): dotąd model śniegu (SnowClim) miał sprzężenie
# WYŁĄCZNIE jednokierunkowe - szyna topiła śnieg, ale śnieg nigdy nie chłodził
# szyny z powrotem. Ta flaga domyka pętlę: ciepło faktycznie pobrane przez
# śnieg/lód (patrz snowclim_physical_model._snowclim_update_core,
# cieplo_odebrane_kj_m2) trafia z powrotem na tor mocy grzania jako ujemne
# zakłócenie, z opóźnieniem JEDNEGO kroku (patrz komentarz przy u_h_eff w
# uruchom_kontroler - unika pętli algebraicznej HRT↔śnieg w tym samym kroku).
# Domyślnie WYŁĄCZONA - wymóg wstecznej zgodności z briefu, zweryfikowany
# testem regresyjnym (testy/jednostkowe/test_sprzezenie_sniegu.py).
SPRZEZENIE_SNIEGU_WLACZONE = os.environ.get('SZYNA_SPRZEZENIE_SNIEGU', '0').strip().lower() not in ('0', '', 'false')

# Model odbioru ciepła szyny przez śnieg (2026-12-04, decyzja użytkownika do
# publikacji). Env SZYNA_SNIEG_MODEL nadpisuje:
#   'opad' (domyślny przy WŁĄCZONYM sprzężeniu) - spadający śnieg odbiera szynie
#          100 W/m² na każdy mm/h opadu śniegu (w.e.), gdy HRT > 0 °C:
#          D = -SNIEG_Q_OPAD_W_M2_NA_MM_H * P_s[mm/h] * A. To klasyczne
#          zapotrzebowanie na ciepło topnienia opadu (rho_w*L_f = 92,8 W/m² na
#          mm/h + ok. 8% na ogrzanie i straty). Śnieg, który mimo to zalega
#          (spadł na zimną szynę), dalej topi słaby kontakt h = 10 W/(m²K)
#          (SNIEG_H_KONTAKTU_NOMINALNY - dotychczasowa wartość modelu).
#   'h'    (domyślny przy WYŁĄCZONYM sprzężeniu = stare zachowanie bit-identyczne;
#          przy włączonym - stary scenariusz porównawczy) - przewodzenie
#          D = -h * A * max(0, HRT) dopóki leży śnieg, h = 400 W/(m²K) przy
#          włączonym sprzężeniu (Williams 1974, scenariusz pesymistyczny).
_model_env = os.environ.get('SZYNA_SNIEG_MODEL', '').strip().lower()
SNIEG_MODEL = _model_env if _model_env in ('opad', 'h') else ('opad' if SPRZEZENIE_SNIEGU_WLACZONE else 'h')

SNIEG_Q_OPAD_W_M2_NA_MM_H = 100.0
# [W/m² na mm/h] -> [kJ/m² na m w.e.] (jednostka P_Q_OPAD w modelu SnowClim):
# 100 J/s/m² * 3600 s / 0,001 m / 1000 J/kJ = 3,6e5.
SNIEG_Q_OPAD_KJ_M2_NA_M = (SNIEG_Q_OPAD_W_M2_NA_MM_H * 3600.0 / 1e-3 / 1000.0) if SNIEG_MODEL == 'opad' else 0.0

# 2026-12-21 (diagnoza Abisko): pamięć zachmurzenia nocą w modelu śniegu
# aktualizowana w KAŻDYM dziennym kroku, nie tylko gdy na szynie leży śnieg
# (patrz P_CHMURY_ZAWSZE w snowclim_physical_model.py). Domyślnie wyłączone -
# stare wyniki bit-identyczne.
SNIEG_CHMURY_ZAWSZE = os.environ.get('SZYNA_SNIEG_CHMURY_ZAWSZE', '0').strip() == '1'
# 2026-12-24 (analiza przebiegów norma vs obecny): noc z opadem = pełne zachmurzenie w modelu śniegu (P_PADA_CHMURY).
# Cała kara 'śnieg na HRT > 5 mm' w Quebec i Garmisch - u nas i u normy - pochodziła z nocnych śnieżyc liczonych pod
# bezchmurnym niebem. Domyślnie wyłączone - stare wyniki bit-identyczne.
SNIEG_PADA_CHMURY = os.environ.get('SZYNA_SNIEG_PADA_CHMURY', '0').strip() == '1'
# 2026-12-21 (decyzja użytkownika): kara bezpieczeństwa liczona WYŁĄCZNIE na szynie zimnej (CRT): marznący deszcz
# przy CRT < 2 °C, CRT < -10 °C ORAZ śnieg zalegający na CRT > 5 mm. Śnieg na CRT liczy DRUGI, osobny model
# SnowClim (te same parametry), w którym śnieg topi temperatura CRT zamiast HRT. Pierwszy model (śnieg topiony HRT)
# zostaje bez zmian: daje zakłócenie śniegowe na kanał grzania i SNIEG_GRUBOSC_MM. Drugi model nie oddziałuje
# zwrotnie na CRT (CRT jest w tym modelu głównie pogodowe). Domyślnie wyłączone: stara kara HRT+CRT, wyniki
# bit-identyczne.
KARA_TYLKO_CRT = os.environ.get('SZYNA_KARA_TYLKO_CRT', '0').strip() == '1'
# 2026-12-22 (decyzja użytkownika, "kara A"): marznący deszcz i mróz liczone TYLKO na CRT, śnieg liczony na szynie
# grzanej (pierwszy model SnowClim, topiony HRT - tam, gdzie grzałka może go stopić). Uzasadnienie: śnieg na CRT
# (tryb SZYNA_KARA_TYLKO_CRT) to 90-99 % kary u wszystkich algorytmów i jest praktycznie niesterowalny (patrz
# notatki/algorytmy/zjawiska_postep_2026-12-20.md). Gdy obie flagi = 1, wygrywa TYLKO_CRT.
KARA_CRT_SNIEG_HRT = os.environ.get('SZYNA_KARA_CRT_SNIEG_HRT', '0').strip() == '1' and not KARA_TYLKO_CRT

# Powierzchnia, z której szyna oddaje ciepło śniegowi [m²]. Env
# SZYNA_SNIEG_A_KONTAKTU_M2 nadpisuje.
#   model 'opad': 2,3 m² = grzana długość JEDNEJ opornicy (z której mierzy HRT)
#       ~11,5 m x szerokość strefy ~0,2 m (decyzja użytkownika 2026-12-04). Długość z normy Iet-1 (PKP PLK 2025,
#       grzejniki szynowe ~330 W/m, np. 1050+1250+1250 W = 3,3+3,8+3,8 m na
#       opornicę rozjazdu 1:9) i spójna ze zmierzoną mocą jednej fazy
#       (~3,86 kW / 330 W/m = 11,7 m). Szerokość = rząd stopki 49E1/60E1
#       (125/150 mm) + główka. Niepewność ok. +/-40%.
#   model 'h': 0,8 m² (4 m x 0,2 m, wcześniejsze założenie - bez zmian, żeby
#       stary scenariusz dawał stare liczby).
SNIEG_POWIERZCHNIA_KONTAKTU_M2 = float(os.environ.get('SZYNA_SNIEG_A_KONTAKTU_M2',
                                                      '2.3' if SNIEG_MODEL == 'opad' else '0.8'))

# Moc grzania, jaką przy u = 1 dostaje SZYNA Z CZUJNIKIEM HRT [W]. Zmierzone w
# oknach testu skokowego (22.04 i 30.04.2026, log urządzenia): PWRL1 mediana
# 3871/3839 W, PWRL2 3885/3855 W, suma ~7712 W. Wg Iet-1 każdy transformator
# zasila grzejniki JEDNEJ opornicy i każda opornica jest na osobnej fazie, więc
# HRT (pod stopką opornicy) widzi moc jednej fazy ~3856 W = 7712/2, NIE sumę.
# Wcześniej (do 2026-12-04) było tu 7712 W - zaniżało to wpływ śniegu na HRT
# 2x. u = 1 w transmitancji grzania to nadal całe urządzenie (obie fazy,
# model_stanowy_szyny.MOC_ODNIESIENIA_W = 7712 W - tam to poprawne, bo
# przelicza moc całkowitą z logu na u); tu przeliczamy ciepło odebrane JEDNEJ
# opornicy na ułamek u, więc dzielimy przez moc tej opornicy.
SNIEG_MOC_ODNIESIENIA_W = 3856.0

# Współczynnik przewodności kontaktu szyna<->śnieg h [kJ/m²/s/°C] (1 kJ/m²/s/°C
# = 1000 W/m²K) w SnowClimPhysicalModel - strumień g_rail = h * max(0, HRT)
# dopóki leży śnieg. Uzasadnienie: notatki/literatura_wymiana_ciepla_szyna_snieg.md.
#   NOMINALNY  = 0.01 (10 W/m²K) - dotychczasowa wartość domyślna modelu.
#   PESYMISTYCZNY = 0.4 (400 W/m²K) - Williams 1974 (NRC CBD-160).
# Model 'opad': zawsze NOMINALNY (tylko śnieg zalegający). Model 'h':
# PESYMISTYCZNY przy włączonym sprzężeniu, NOMINALNY przy wyłączonym (stare
# wyniki klastra bit-identyczne). Env SZYNA_SNIEG_H_KONTAKTU nadpisuje.
SNIEG_H_KONTAKTU_NOMINALNY = 0.01
SNIEG_H_KONTAKTU_PESYMISTYCZNY = 0.4
_h_env = os.environ.get('SZYNA_SNIEG_H_KONTAKTU', '').strip()
SNIEG_H_KONTAKTU = (float(_h_env) if _h_env else
                    (SNIEG_H_KONTAKTU_PESYMISTYCZNY if (SPRZEZENIE_SNIEGU_WLACZONE and SNIEG_MODEL == 'h')
                     else SNIEG_H_KONTAKTU_NOMINALNY))

# BENCHMARK_CRT (2026-09-27): realne urządzenie ma zabezpieczenie termiczne HRT
# załączające się przy 45°C - monitorowane (NIE egzekwowane jako clamp mocy)
# w uruchom_kontroler niżej - patrz nagłówek pliku po pełne uzasadnienie.
HRT_LIMIT_OSTRZEGAWCZY_C = 45.0

# BENCHMARK_CRT (2026-09-28, na życzenie użytkownika - "DO KAŻDEGO ALGORYTMU
# nie licząc fuzzy dodać zabezpieczenie termiczne max 45 stopni"): od teraz
# 45°C to nie tylko monitoring, ale ENFORCED odcięcie mocy (jak zabezpieczenie
# realnego urządzenia) dla wszystkich algorytmów OPRÓCZ fuzzy (nazwa zawiera
# 'fuzzy' - te dalej tylko monitorowane, jak dotąd). Zabezpieczenie zatrzaskuje
# się przy HRT >= 45°C i puszcza dopiero po ostygnięciu poniżej
# 45 - HRT_ZABEZP_HISTEREZA_C - bez histerezy moc migałaby co krok wokół 45°C
# (skok D*u modelu grzania to ~2,3°C na pełną moc), zawyżając licznik
# przełączeń. UWAGA: wartość histerezy (5°C) to ZAŁOŻENIE - nie znamy
# rzeczywistego progu powrotu zabezpieczenia w urządzeniu.
HRT_ZABEZP_HISTEREZA_C = 5.0

# --- PARAMETRY MODELU OBIEKTU (z realnych danych Wrocław Popowice, 2026-09-25 -
# patrz Identyfikacja/notatki_identyfikacja/wyniki.md, sekcje "Model AT -> CRT"
# i "Ranking modeli" kanału PWR) - ZASTĘPUJE dotychczasowe main_test.py. ---
# Pogoda: AT -> szyna, FO_Z (pierwszy rząd + zero) - ta sama FORMA co wcześniej.
# 2026-09-28: PRZELICZONE razem ze słońcem (patrz punkt 5 nagłówka). Poprzednie
# wartości (bez słońca, dopasowane tylko do CRT): K_W=1.217, T1_W=2482.3, TZ_W=690.8.
K_W = 0.9866; T1_W = 5145.5; TZ_W = 1321.4
# Słońce: wejście (ułamek*sin wysokości, 0..1) -> ΔT szyny, pierwszy rząd K/(T1 s+1);
# K = ΔT przy słońcu w zenicie i czystym niebie. Osobno dla HRT i CRT (HRT: bardzo
# wolna stała ~10 h, słabo zidentyfikowana - dane z jednej wiosny).
K_S_CRT = 12.773; T1_S_CRT = 5650.6
K_S_HRT = 9.629; T1_S_HRT = 35062.2
# ZIMOWE TŁUMIENIE słońca (2026-09-28, na życzenie użytkownika: zimą przyjąć niedoszacowanie wkładu słońca, "żeby błąd był na minus"): parametry G_S
# pochodzą z wiosennych danych (bez śniegu), a zimą śnieg odbija większość promieniowania (albedo) - model nie ma albedo, więc wkład słońca w
# symulacji jest mnożony przez ten współczynnik. Wszystkie pliki pogodowe są oknami zimowymi (XI-III / V-IX na południu), więc stosowany zawsze.
# WARTOŚĆ 0.5 to ZAŁOŻENIE (nie pomiar) - świadomie po ostrożnej stronie (szyny chłodniejsze niż przy pełnym słońcu). 1.0 = bez tłumienia
# (tak jak w dopasowaniu). Nadpisywalne: SZYNA_SLONCE_WSPOLCZYNNIK_ZIMA.
WSPOLCZYNNIK_SLONCA_ZIMA = float(os.environ.get('SZYNA_SLONCE_WSPOLCZYNNIK_ZIMA', '0.5'))
# Grzanie: moc -> ΔHRT, FOLP_Z (pierwszy rząd + zero, BEZ opóźnienia - L*=0
# potwierdzone iteracyjnie, patrz nagłówek pliku). T2_H NIE ISTNIEJE w tym
# modelu (nowy model jest pierwszego rzędu) - zostaje tu jako 0.0 WYŁĄCZNIE,
# żeby przygotuj_modele_stanowe() niżej mogło zachować ten sam sygnaturę
# (k_h_pct/t1_h_pct/t2_h_pct/l_h_pct) co w symulacja_fizyczna.py.
# 2026-09-28: G_H dopasowane PONOWNIE w oknach testu skokowego po uwzględnieniu słońca
# (test przypadł na słoneczny poranek). Poprzednio: K_H=48.07, T1_H=1901.2, TZ_H=90.36.
GHI_Z_S_WSP = 490.0     # przybliżone GHI dla sterownika (patrz uruchom_kontroler, 'GHI_PRZYBLIZONE_W_M2')
GHI_Z_SIN_WSP = 363.0
K_H = 47.17; T1_H = 2462.4; TZ_H = 203.9; T2_H = 0.0; L_H = 0.0

# BENCHMARK_CRT (2026-09-28, POPRAWKA na życzenie użytkownika): CRT NIE jest
# całkowicie odcięte od grzania - to duży obiekt o dużej bezwładności, więc
# grzanie HRT dociera do niego, tylko BARDZO SŁABO i WOLNO (nie "wcale", jak
# zakładała wcześniejsza wersja tego pliku - patrz komentarz przy
# current_crt niżej i funkcja_ryzyka_wspolne.py). Trzeci kanał transmitancji,
# moc -> ΔCRT, tej samej formy FOLP (pierwszy rząd, bez zera/opóźnienia) co
# TF_HEATING powyżej, ale z:
#   - dużo mniejszym wzmocnieniem: K_H_CRT = 0,10 * K_H (~4,8°C przy CIĄGŁEJ
#     pełnej mocy, wobec ~48°C na HRT),
#   - dużo dłuższą stałą czasową: T1_H_CRT = 14400s (4h) wobec T1_H≈1901s
#     (32 min) na HRT.
# UWAGA: to jest ZAŁOŻENIE, NIE pomiar. Identyfikacja MISO na realnych danych
# (Identyfikacja/Identyfikacja/identyfikacja_crt_miso.py, sesja 2026-09-28)
# NIE dała czystego, wiarygodnego dodatniego sygnału - wpływ HRT na CRT
# wyszedł bliski zeru/lekko ujemny w trzech niezależnych metodach, ale
# poprzednie okna skokowe są zbyt krótkie i zbyt skolinearne z AT, żeby to
# rozstrzygnąć pewnie w żadną stronę. Powyższe K_H_CRT/T1_H_CRT są więc
# świadomie przyjętą, konserwatywną wartością "słabo i wolno" (na wyraźne
# życzenie użytkownika), DO SKORYGOWANIA, gdy pojawią się lepsze dane
# identyfikacyjne (dłuższe okna skokowe, więcej cykli grzania).
K_H_CRT = K_H * 0.10; T1_H_CRT = 14400.0

TF_WEATHER = signal.TransferFunction([K_W * TZ_W, K_W], [T1_W, 1])
TF_HEATING = signal.TransferFunction([K_H * TZ_H, K_H], [T1_H, 1])
# Zwykłe pierwszy rząd (bez zera - TZ=0 zawsze w tym modelu, patrz nagłówek
# pliku), zapisane wprost jako [K_H_CRT] (nie [K_H_CRT*0, K_H_CRT]) - inaczej
# scipy.signal.normalize ostrzega o "badly conditioned filter coefficients"
# przy wiodącym zerze w liczniku (nieszkodliwe, ale niepotrzebny szum w logach).
TF_CRT_HEATING = signal.TransferFunction([K_H_CRT], [T1_H_CRT, 1])
TF_SUN_HRT = signal.TransferFunction([K_S_HRT], [T1_S_HRT, 1])
TF_SUN_CRT = signal.TransferFunction([K_S_CRT], [T1_S_CRT, 1])


# SnowClimPhysicalModel.update() oczekuje "sekund słońca w oknie 900s" jako wewnętrznej,
# stałej skali (patrz Model_sniegu_SnowClim/snowclim_physical_model.py) - niezależnej od
# natywnej rozdzielczości źródła danych. Dlatego naslonecznienie_sekundy jest tu zawsze
# przeskalowywane do tego okna, niezależnie czy źródło jest 15-minutowe czy godzinowe.
REFERENCYJNY_KROK_NASLONECZNIENIA_S = 900.0


def wykryj_krok_natywny_s(df, kolumna_czasu='Timestamp'):
    """
    Wykrywa natywny krok czasowy danych [s] jako medianę odstępów między kolejnymi
    znacznikami czasu. Mediana (a nie np. pierwsza różnica) jest odporna na
    pojedyncze braki/duplikaty w danych źródłowych.
    """
    roznice_s = df[kolumna_czasu].diff().dropna().dt.total_seconds()
    krok_s = float(roznice_s.median())
    if not krok_s or krok_s <= 0:
        raise ValueError("Nie udało się wykryć natywnego kroku czasowego danych pogodowych (krok <= 0).")
    return krok_s


def wybierz_najzimniejsze_okno(sciezka_csv, dni):
    """
    Wyszukuje w RAW pliku (bez interpolacji do 1s - szybko, bo to tylko kilka
    tysięcy wierszy niezależnie od rozdzielczości) okno `dni` dni z najniższą
    średnią temperaturą powietrza. Pliki pogodowe są już wycięte do sezonu
    zimowego (XI-III), ale ten sezon nie jest jednorodnie zimny - np. początek
    listopada bywa jeszcze ciepły (kilka/kilkanaście °C) - branie okna "od
    początku pliku" przy skróconym przeglądzie mogłoby więc trafić na fragment,
    w którym ŻADEN algorytm nigdy nie musiał grzać, co czyni porównanie
    bezwartościowym. Szukanie najzimniejszego okna gwarantuje, że testujemy
    algorytmy w warunkach, w których faktycznie muszą podjąć decyzję.

    Zwraca (poczatek_ts, koniec_ts).
    """
    df = pd.read_csv(sciezka_csv, sep=',', usecols=lambda c: c in ('Timestamp', 'data_czas', 'temperatura_powietrza_C'))
    if 'data_czas' in df.columns:
        df = df.rename(columns={'data_czas': 'Timestamp'})
    df['Timestamp'] = pd.to_datetime(df['Timestamp'])
    df = df.sort_values('Timestamp').drop_duplicates(subset='Timestamp').set_index('Timestamp')

    srednia_kroczaca = df['temperatura_powietrza_C'].rolling(f'{dni}D').mean()
    koniec = srednia_kroczaca.idxmin()
    poczatek = koniec - pd.Timedelta(days=dni)
    return poczatek, koniec


def wczytaj_pogode_1s(sciezka_csv, max_dni=None, zakres_dat=None, dt=1.0):
    """
    Wczytuje DOWOLNY plik CSV z danymi pogodowymi (kolumny: data_czas/Timestamp,
    temperatura_powietrza_C, punkt_rosy_C, opad_mm, wiatr_m_s[, naslonecznienie_sekundy])
    i sprowadza go do wspólnego kroku `dt` sekund (domyślnie 1s, stąd nazwa
    funkcji/zmiennych - historyczna, ale zachowana dla zgodności wstecznej z
    resztą kodu) - niezależnie od tego, czy dane wejściowe są natywnie
    15-minutowe, godzinowe, czy jakiekolwiek inne. Rozdzielczość źródła jest
    wykrywana automatycznie (mediana odstępów między znacznikami czasu), więc
    ta sama funkcja obsługuje dowolne nowe dane pogodowe bez zmian.

    dt: krok docelowy siatki czasowej [s] - PRZEKAZYWANY DALEJ jako `dt` do
    symulacja_fizyczna.uruchom_kontroler/przygotuj_modele_stanowe (muszą być
    ZGODNE, inaczej indeksowanie opóźnienia transportowego i inne przeliczenia
    zależne od dt się rozjadą). Domyślnie 1.0 = DOKŁADNIE zachowanie sprzed
    dodania tego parametru.

    zakres_dat: opcjonalnie krotka (poczatek_ts, koniec_ts) ograniczająca dane do
    konkretnego okna czasowego (obcięcie PRZED interpolacją do 1s) - patrz
    wybierz_najzimniejsze_okno(). Ma pierwszeństwo przed max_dni.

    max_dni: opcjonalnie ogranicza dane do PIERWSZYCH N dni pliku źródłowego.
    UWAGA: pliki sezonowe (XI-III) nie są jednorodnie zimne (początek listopada
    bywa jeszcze ciepły) - "pierwsze N dni" może więc trafić na fragment bez
    realnego mrozu/śniegu, w którym żaden algorytm nigdy nie musiał grzać. Do
    reprezentatywnego skrócenia okresu użyj raczej zakres_dat z
    wybierz_najzimniejsze_okno() - max_dni zostaje jako prosty, szybki wariant
    tam, gdzie ta reprezentatywność nie ma znaczenia (np. szybki smoke test).

    Przeliczenia zależne od wykrytego kroku źródłowego (żeby wynik był poprawny
    fizycznie niezależnie od rozdzielczości wejścia):
      - opad_mm: to SUMA opadu w oknie źródłowym (np. 15 min albo 1h) - dzielimy przez
        długość tego okna w sekundach, żeby dostać poprawną chwilową intensywność [mm/s].
      - naslonecznienie_sekundy: to liczba sekund słońca W OKNIE ŹRÓDŁOWYM (do 900 dla
        danych 15-minutowych, do 3600 dla godzinowych z Open-Meteo/ERA5-Land) -
        przeskalowujemy ją na wspólną skalę REFERENCYJNY_KROK_NASLONECZNIENIA_S, na
        której pracuje SnowClimPhysicalModel - bez tego dane godzinowe dawałyby
        ułamek nasłonecznienia nawet 4x za duży (i błędnie przycinany do 100% w modelu).
    """
    print(f"Wczytywanie danych pogodowych: {sciezka_csv}")
    df_zrodlo = pd.read_csv(sciezka_csv, sep=',')
    if 'data_czas' in df_zrodlo.columns:
        df_zrodlo.rename(columns={'data_czas': 'Timestamp'}, inplace=True)
    df_zrodlo['Timestamp'] = pd.to_datetime(df_zrodlo['Timestamp'])
    df_zrodlo = df_zrodlo.sort_values('Timestamp').drop_duplicates(subset='Timestamp')

    if zakres_dat is not None:
        poczatek, koniec = zakres_dat
        df_zrodlo = df_zrodlo[(df_zrodlo['Timestamp'] >= poczatek) & (df_zrodlo['Timestamp'] <= koniec)]
        print(f"Ograniczono do okna {poczatek} -> {koniec}.")
    elif max_dni is not None:
        granica = df_zrodlo['Timestamp'].iloc[0] + pd.Timedelta(days=max_dni)
        df_zrodlo = df_zrodlo[df_zrodlo['Timestamp'] < granica]
        print(f"Ograniczono do pierwszych {max_dni} dni pliku źródłowego.")

    krok_zrodlowy_s = wykryj_krok_natywny_s(df_zrodlo)
    print(f"Wykryty natywny krok danych źródłowych: {krok_zrodlowy_s:.0f} s "
          f"({krok_zrodlowy_s / 60:.1f} min) - interpolacja do {dt:g} s...")

    df_zrodlo = df_zrodlo.set_index('Timestamp')
    df_1s = df_zrodlo.resample(f'{dt}s').asfreq()
    for col in ['temperatura_powietrza_C', 'punkt_rosy_C', 'wiatr_m_s']:
        df_1s[col] = df_1s[col].interpolate(method='linear')

    df_1s['opad_mm'] = df_1s['opad_mm'].ffill() / krok_zrodlowy_s

    if 'naslonecznienie_sekundy' in df_1s.columns:
        df_1s['naslonecznienie_sekundy'] = (
            df_1s['naslonecznienie_sekundy'].interpolate(method='linear')
            * (REFERENCYJNY_KROK_NASLONECZNIENIA_S / krok_zrodlowy_s)
        )

    # WEJŚCIE SŁOŃCA dla cieplnego kanału słonecznego (punkt 5 nagłówka): osobne kolumny, kolumna
    # 'naslonecznienie_sekundy' (skala 900 s dla modelu śniegu) zostaje bez zmian. Bez współrzędnych
    # lokalizacji (plik spoza wejscie_slonca.LOKALIZACJE) albo bez kolumny słońca: wejście = 0.
    wsp = wejscie_slonca.wspolrzedne(sciezka_csv)
    if wsp is not None and 'naslonecznienie_sekundy' in df_zrodlo.columns:
        lat, lon, strefa = wsp
        frakcja, sin_wys, wejscie = wejscie_slonca.wejscie_slonca(
            wejscie_slonca.na_utc(df_zrodlo.index, strefa), df_zrodlo['naslonecznienie_sekundy'].to_numpy(),
            krok_zrodlowy_s, wejscie_slonca.na_utc(df_1s.index, strefa), lat, lon)
        df_1s['slonce_frakcja'] = frakcja
        df_1s['slonce_wejscie'] = wejscie
        df_1s['slonce_sin_wysokosci'] = sin_wys
    else:
        print("UWAGA: brak współrzędnych lokalizacji albo kolumny nasłonecznienia - kanał słoneczny wyłączony (wejście = 0).")
        df_1s['slonce_frakcja'] = 0.0
        df_1s['slonce_wejscie'] = 0.0
        df_1s['slonce_sin_wysokosci'] = 0.0

    df_1s.reset_index(inplace=True)
    print(f"Zagęszczono bazę. Liczba próbek 1-sekundowych: {len(df_1s)}\n")
    return df_1s


def przygotuj_modele_stanowe(dt=1.0, k_h_pct=0.0, t1_h_pct=0.0, t2_h_pct=0.0, l_h_pct=0.0):
    """
    Zwraca (A_wd,B_wd,C_wd,D_wd, A_hd,B_hd,C_hd,D_hd, punkty_opoznienia).

    k_h_pct/t1_h_pct/l_h_pct: procentowe ZABURZENIE nominalnych parametrów
    transmitancji GRZANIA (FOLP_Z: K_H, T1_H, TZ_H, bez opóźnienia - patrz
    nagłówek pliku) - np. k_h_pct=10.0 oznacza K_H_efektywne = K_H * 1.10.
    Domyślnie 0.0 (brak zaburzenia). t2_h_pct/l_h_pct przyjmowane WYŁĄCZNIE
    dla zgodności sygnatury z symulacja_fizyczna.py (ten model nie ma drugiej
    stałej czasowej ani opóźnienia transportowego - L_H=0.0 na stałe, więc
    l_h_pct zawsze mnoży zero i nie ma efektu).
    """
    sys_w = signal.tf2ss(TF_WEATHER.num, TF_WEATHER.den)
    A_wd, B_wd, C_wd, D_wd, _ = signal.cont2discrete(sys_w, dt, method='zoh')

    k_h_eff = K_H * (1.0 + k_h_pct / 100.0)
    t1_h_eff = T1_H * (1.0 + t1_h_pct / 100.0)
    tz_h_eff = TZ_H
    l_h_eff = L_H * (1.0 + l_h_pct / 100.0)
    tf_heating_eff = signal.TransferFunction([k_h_eff * tz_h_eff, k_h_eff], [t1_h_eff, 1])
    sys_h = signal.tf2ss(tf_heating_eff.num, tf_heating_eff.den)
    A_hd, B_hd, C_hd, D_hd, _ = signal.cont2discrete(sys_h, dt, method='zoh')
    # Opóźnienie transportowe w PRÓBKACH siatki - zawsze 0 dla tego modelu
    # (L_H=0.0, patrz nagłówek pliku), niezależnie od dt/l_h_pct.
    punkty_opoznienia = int(round(l_h_eff / dt))
    return A_wd, B_wd, C_wd, D_wd, A_hd, B_hd, C_hd, D_hd, punkty_opoznienia


def wylicz_skladowa_pogodowa(at_array, A_wd, B_wd, C_wd, D_wd, dt=1.0):
    """CRT (składowa czysto pogodowa, niezależna od grzania) dla całej serii AT naraz."""
    _, hrt_weather_all, _ = signal.dlsim((A_wd, B_wd, C_wd, D_wd, dt), at_array)
    return hrt_weather_all.flatten()


def wylicz_skladowe_slonca(wejscie_slonca_array, dt=1.0):
    """Składowe słoneczne (ΔHRT, ΔCRT) dla całej serii wejścia słońca naraz (0..1, patrz wejscie_slonca.py):
    dwa niezależne filtry pierwszego rzędu, tą samą metodą co składowa pogodowa (tf2ss + zoh + dlsim)."""
    wynik = []
    for tf in (TF_SUN_HRT, TF_SUN_CRT):
        A, B, C, D, _ = signal.cont2discrete(signal.tf2ss(tf.num, tf.den), dt, method='zoh')
        _, y, _ = signal.dlsim((A, B, C, D, dt), np.asarray(wejscie_slonca_array, dtype=float))
        wynik.append(y.flatten())
    return wynik[0], wynik[1]


def _get_power(controller, row, method_name):
    result = getattr(controller, method_name)(row)
    if isinstance(result, tuple):
        return result[0], result[1] if len(result) > 1 else None
    return result, None


def uruchom_kontroler(name, controller, method_name, df_1s, hrt_weather_all,
                       A_hd, B_hd, C_hd, D_hd, punkty_opoznienia, dt=1.0,
                       snow_reference_mm=None, power_reference_pct=None, print_progress=True,
                       fault_injector=None, zabezpieczenie_termiczne_45c=None):
    """
    Uruchamia pełną symulację (transmitancja grzania + SnowClimPhysicalModel)
    sterowaną przez podany kontroler, krok po kroku (1 s).

    Sprzężenie śnieg -> HRT (SPRZEZENIE_SNIEGU_WLACZONE, domyślnie wyłączone):
    patrz RAPORT_snieg_zaklocenie.md. Model śniegu dotąd był jednokierunkowy
    (szyna grzeje/topi śnieg, śnieg nigdy nie chłodzi szyny z powrotem) - przy
    włączonej fladze ciepło pobrane przez śnieg/lód w kroku k trafia na tor
    mocy grzania HRT (NIE CRT) w kroku k+1.

    fault_injector: opcjonalny callable(row: dict, index: int) -> dict, wołany
    TUŻ PRZED przekazaniem odczytu do kontrolera (patrz test_awarie_czujnikow.py) -
    pozwala symulować AWARIĘ CZUJNIKA (bias, szum, rozłączenie) w tym, co widzi
    kontroler, bez wpływu na PRAWDZIWĄ fizykę (current_hrt/current_crt/model
    śniegu nadal liczone z NIEZAFAŁSZOWANYCH wartości - dokładnie tak, jak
    prawdziwa awaria czujnika: rzeczywistość dalej się dzieje poprawnie, tylko
    sterownik o niej nie wie). Domyślnie None = zero zmian w zachowaniu.

    snow_reference_mm / power_reference_pct: opcjonalne tablice (jeden element
    na krok symulacji) z grubością śniegu [mm] i mocą grzania [%] wyznaczonymi
    WCZEŚNIEJ przez algorytm_z_normy dla tych samych danych pogodowych. Jeśli
    podane, działają jako BEZPIECZNIK ("envelope protection", typowy wzorzec
    nadzoru bezpieczeństwa nad optymalizującym algorytmem): w każdym kroku, w
    którym istnieje śnieg (u nas LUB u normy), wymuszamy
    moc = max(moc_z_kontrolera, moc_normy_w_tym_kroku).

    Dlaczego "lustrzanie mocy", a nie prostsze "wymuś 100%, gdy dogonimy normę"?
    Obiekt ma bezwładność (FOLP_Z, patrz nagłówek pliku: T1≈1901s, BEZ
    opóźnienia transportowego w tym modelu, w odróżnieniu od SOPDT w
    symulacja_fizyczna.py) - reagowanie DOPIERO po zrównaniu się grubości
    śniegu z normą oznacza, że nasza szyna jest już "w tyle" cieplnie i przez
    pewien czas fizycznie nie da się dogonić normy, co prowadzi do
    przejściowego przekroczenia. Odpowiedź obiektu na moc grzania jest
    liniowa i monotoniczna (nieujemna odpowiedź impulsowa układu FOLP_Z),
    więc pilnowanie mocy >= moc_normy przez CAŁY
    czas trwania śniegu (a nie dopiero po przekroczeniu) gwarantuje - przy identycznej
    pogodzie/opadzie po obu stronach - że nasza grubość śniegu nie wyprzedzi normy.
    Kosztem jest to, że w okresach śniegu zużycie energii jest RÓWNE normie (nie
    gorsze, ale i niekoniecznie lepsze) - oszczędności zostają w pełni zachowane
    poza śniegiem (suchy mróz, ochrona przed -10°C).

    Zwraca: (df_historia, statystyki_dict, tablica_grubosci_sniegu_mm, tablica_mocy_pct)
    """
    if print_progress:
        print(f"--- Symulacja wariantu: {name} ---")
    # BENCHMARK_CRT (2026-09-28): zabezpieczenie termiczne 45°C ENFORCED dla
    # wszystkich algorytmów oprócz fuzzy (patrz HRT_ZABEZP_HISTEREZA_C). None =
    # auto wg nazwy ('fuzzy' w nazwie -> bez zabezpieczenia), True/False =
    # wymuszenie ręczne.
    if zabezpieczenie_termiczne_45c is None:
        zabezpieczenie_termiczne_45c = 'fuzzy' not in str(name).lower()
    zabezp_zatrzasniete = False
    czas_zabezp_termicznego_s = 0.0
    kroki_zabezp_termicznego = 0
    ice_model = SnowClimPhysicalModel(latitude_deg=SUWALKI_LATITUDE_DEG,
                                       h_rail_contact=SNIEG_H_KONTAKTU,
                                       napraw_podwojne_cieplo=SPRZEZENIE_SNIEGU_WLACZONE,
                                       q_opad_kj_m2_na_m=SNIEG_Q_OPAD_KJ_M2_NA_M,
                                       chmury_zawsze=SNIEG_CHMURY_ZAWSZE, pada_chmury=SNIEG_PADA_CHMURY)
    snow_model_crt = (SnowClimPhysicalModel(latitude_deg=SUWALKI_LATITUDE_DEG, h_rail_contact=SNIEG_H_KONTAKTU,
                                            napraw_podwojne_cieplo=SPRZEZENIE_SNIEGU_WLACZONE,
                                            q_opad_kj_m2_na_m=SNIEG_Q_OPAD_KJ_M2_NA_M,
                                            chmury_zawsze=SNIEG_CHMURY_ZAWSZE, pada_chmury=SNIEG_PADA_CHMURY) if KARA_TYLKO_CRT else None)

    # Informujemy kontroler o RZECZYWISTYM kroku, w jakim będzie odpytywany -
    # patrz rdzen_kontrolera.KontrolerBazowy._dt_sterowania (potrzebne do
    # poprawnego przeskalowania cyfrowego bliźniaka przy kroku != 1s).
    # setattr (nie controller.dt=...) celowo - działa dla KAŻDEGO kontrolera,
    # nawet tych bez tego atrybutu w ogóle (np. algorytm_z_normy.py, standalone,
    # nie dziedziczy KontrolerBazowy) - po prostu dokłada atrybut, którego
    # taki kontroler i tak nigdy nie odczyta.
    controller._dt_sterowania = dt

    # BENCHMARK_CRT (2026-09-28): stan trzeciego kanału (moc -> ΔCRT, słaby i
    # wolny - patrz K_H_CRT/T1_H_CRT/TF_CRT_HEATING w nagłówku pliku) budowany
    # TU, lokalnie (a nie w przygotuj_modele_stanowe, żeby nie zmieniać
    # sygnatury tej funkcji i nie dotykać kilkunastu skryptów testowych, które
    # ją wołają pozycyjnie) - dokładnie tą samą metodą (tf2ss + cont2discrete,
    # zoh) co A_hd/B_hd/C_hd/D_hd dla TF_HEATING.
    sys_ch = signal.tf2ss(TF_CRT_HEATING.num, TF_CRT_HEATING.den)
    A_chd, B_chd, C_chd, D_chd, _ = signal.cont2discrete(sys_ch, dt, method='zoh')

    at_array = df_1s['temperatura_powietrza_C'].to_numpy()
    dew_array = df_1s['punkt_rosy_C'].to_numpy()
    wind_array = df_1s['wiatr_m_s'].to_numpy()
    solar_array = df_1s['naslonecznienie_sekundy'].to_numpy()
    precip_values = df_1s['opad_mm'].to_numpy()
    timestamps = df_1s['Timestamp'].tolist()
    # 2026-12-12: GHI ≈ 490·S + 363·sin(wysokość słońca) [W/m²], S = ułamek słońca × sin(wysokość) - przelicznik
    # dopasowany na Open-Meteo GHI vs nasłonecznienie, Wrocław 15.04-06.05.2026 (R² = 0,75). Bez zimowego
    # tłumienia (to pomiar/prognoza promieniowania, nie jego skutek cieplny na szynie).
    if 'slonce_sin_wysokosci' in df_1s.columns:
        ghi_przyblizone_all = (GHI_Z_S_WSP * df_1s['slonce_wejscie'].to_numpy()
                               + GHI_Z_SIN_WSP * df_1s['slonce_sin_wysokosci'].to_numpy())
    else:
        ghi_przyblizone_all = np.zeros(len(df_1s))
    # 2026-12-20: geometria słońca (wysokość) na 8 x 15 min naprzód - wartość ASTRONOMICZNA, którą prawdziwy
    # sterownik liczy sam ze współrzędnych i zegara (nie prognoza pogody), + bieżący ułamek usłonecznienia.
    # Czyta je TYLKO bliźniak CRT (model_obiektu_crt_e.py); pozostałe algorytmy je ignorują.
    sin_wys_all = (df_1s['slonce_sin_wysokosci'].to_numpy() if 'slonce_sin_wysokosci' in df_1s.columns
                   else np.zeros(len(df_1s)))
    frakcja_all = df_1s['slonce_frakcja'].to_numpy() if 'slonce_frakcja' in df_1s.columns else np.zeros(len(df_1s))
    _krok_15 = max(int(round(900.0 / dt)), 1)

    x_h = np.zeros((A_hd.shape[0], 1))
    x_ch = np.zeros((A_chd.shape[0], 1))  # BENCHMARK_CRT (2026-09-28): stan kanału moc -> ΔCRT.
    current_hrt = 0.7
    crt_heating_comp = 0.0  # wkład grzania w CRT z POPRZEDNIEGO kroku - czytany przez czujnik CRT kontrolera (patrz row niżej).
    # BENCHMARK_CRT (zadanie "śnieg jako zakłócenie"): ciepło odebrane szynie
    # przez śnieg/lód w POPRZEDNIM kroku [W], zawsze <= 0 (ujemne = chłodzenie).
    # 0.0 na starcie (brak historii) i zawsze 0.0, gdy SPRZEZENIE_SNIEGU_WLACZONE
    # jest False - patrz u_h_eff niżej.
    d_prev_w = 0.0
    energia_zabrana_sniegowi_kwh_suma = 0.0  # diagnostyka - patrz stats niżej
    # Składowe słoneczne (punkt 5 nagłówka) nie zależą od mocy ani od kontrolera - liczone z góry dla całej serii.
    if 'slonce_wejscie' in df_1s.columns:
        slonce_h_all, slonce_c_all = wylicz_skladowe_slonca(df_1s['slonce_wejscie'].to_numpy(), dt)
        slonce_h_all = slonce_h_all * WSPOLCZYNNIK_SLONCA_ZIMA   # zimowe tłumienie (albedo śniegu) - patrz stała
        slonce_c_all = slonce_c_all * WSPOLCZYNNIK_SLONCA_ZIMA
    else:
        slonce_h_all = slonce_c_all = np.zeros(len(df_1s))
    snow_depth_history = np.zeros(len(df_1s))
    power_history = np.zeros(len(df_1s))

    # Wyniki per krok jako PREALOKOWANE tablice numpy - NIE lista słowników
    # Pythona jak poprzednio. Na pełnym zakresie dat (~13 mln kroków/lokalizację)
    # lista słowników (9 pól, boxed floaty) mierzyła realnie ~9.4GB szczytowo NA
    # JEDNO zadanie (zmierzone bezpośrednio - stąd OOM na klastrze przy 48
    # równoległych procesach i za ciasno dobranym --mem). Tablice numpy dają
    # dokładnie te same wartości przy ułamku tej pamięci (8 tablic float64 x
    # 13M x 8B ≈ 830MB zamiast ~9GB).
    hist_at = np.empty(len(df_1s))
    hist_hrt = np.empty(len(df_1s))
    hist_crt = np.empty(len(df_1s))
    hist_moc = np.empty(len(df_1s))
    hist_snieg = np.empty(len(df_1s))
    hist_lod = np.empty(len(df_1s))
    hist_snieg_crt = np.zeros(len(df_1s))
    hist_precip_1s = np.empty(len(df_1s))
    hist_snow_1s = np.empty(len(df_1s))
    # Cel (target_temperature)/need_heat z diagnostyki kontrolera (patrz
    # _get_power) - NaN, gdy dany krok/algorytm nie zwrócił diagnostyki z
    # jawnym celem (np. compute_control*, algorytm_z_normy, fuzzy_logic_*).
    # Osobno od IAE/ISE/ITAE (te całkują błąd) - to surowy ślad do wykresów
    # diagnostycznych (patrz test_diagnostyka_funkcji_ryzyka.py).
    hist_target = np.full(len(df_1s), np.nan)
    hist_need_heat = np.full(len(df_1s), np.nan)

    total_steps = len(df_1s)
    t0 = time.time()
    last_print_time = t0
    PROGRESS_BAR_WIDTH = 30
    PROGRESS_MIN_INTERVAL_S = 0.2  # Odświeżamy pasek maks. 5x/s - płynnie, ale bez zalewania terminala.
    switches = 0
    prev_power = None
    zabezpieczen_uzytych = 0

    # --- KARA BEZPIECZEŃSTWA - patrz notatki/kara_bezpieczenstwa.md po pełny
    # opis. W ODRÓŻNIENIU od IAE/ISE/ITAE (mierzą jak DOBRZE algorytm trzyma
    # się WŁASNEGO, wyznaczonego celu) to jest miara WYNIKU fizycznego wobec
    # BEZWZGLĘDNYCH progów bezpieczeństwa normy - liczona dla KAŻDEGO
    # algorytmu na KAŻDYM kroku, niezależnie od diagnostyki/need_heat (miara
    # SKUTKU, nie intencji), z PRAWDZIWYCH odczytów (sprzed fault_injectora,
    # tak jak min_hrt/max_snieg_mm/zabezpieczen_normy_uzytych - to statystyki
    # WYNIKU symulacji, nie tego, co widział/czym kierował się kontroler). ---
    kara_bezpieczenstwa_suma = 0.0
    kara_bezpieczenstwa_crt_suma = 0.0
    epizody_ponizej_floor = 0
    byl_ponizej_floor = False
    epizody_ponizej_floor_crt = 0
    byl_ponizej_floor_crt = False
    # BENCHMARK_CRT (2026-09-27): monitoring HRT>45°C - patrz HRT_LIMIT_OSTRZEGAWCZY_C w nagłówku pliku.
    epizody_powyzej_45c_hrt = 0
    byl_powyzej_45c_hrt = False
    czas_powyzej_45c_hrt_s = 0.0
    # Analiza wrażliwości wag kary bezpieczeństwa (patrz KARA_WAGI_SCENARIUSZE w
    # funkcja_ryzyka_wspolne.py) - te same trzy składowe (snow_excess_mm/
    # marznacy_deszcz_deficyt_c/floor_deficyt_c), tylko z innymi mnożnikami -
    # liczone RÓWNOLEGLE z wariantem nominalnym w tej samej pętli, więc bez
    # żadnego dodatkowego kosztu ponownej symulacji fizyki.
    kara_bezpieczenstwa_scenariusze = {etykieta: 0.0 for etykieta in KARA_WAGI_SCENARIUSZE}

    # --- JAKOŚĆ REGULACJI (IAE/ISE/ITAE) - patrz notatki/IAE_ISE_ITAE.md po
    # pełny opis z przykładami. Liczone TYLKO na krokach, w których kontroler
    # zwrócił diagnostykę z 'target_temperature' ORAZ 'need_heat' True (czyli
    # faktycznie DĄŻY do jakiegoś celu) - WSZYSTKIE 42 algorytmy mają teraz
    # taką diagnostykę (2026-09-02: nawet compute_control*/algorytm_z_normy -
    # cel = próg wyłączenia aktywnej gałęzi gdy grzeją; fuzzy_logic_* -
    # cel = ich stały T_ZADANA), więc pola te są None w stats TYLKO gdyby
    # kontroler był w fazie autotestu przez CAŁY przebieg (fit_ok=False przez
    # cały czas, skrajny/testowy przypadek). 'episode_time_s'
    # to czas OD POCZĄTKU BIEŻĄCEGO epizodu grzania (resetowany za każdym
    # przejściem need_heat False->True) - ITAE liczone względem NIEGO, nie
    # względem absolutnego czasu symulacji, żeby długie przebiegi (miesiące)
    # nie były zdominowane przez wagę z samej długości symulacji, tylko
    # faktycznie karały POWOLNE dochodzenie do celu w KAŻDYM epizodzie z osobna. ---
    iae_suma = 0.0
    ise_suma = 0.0
    itae_suma = 0.0
    iae_liczba_krokow = 0
    episode_time_s = 0.0
    need_heat_poprzednio = False

    # Maska "ochrona aktywna": nie tylko GDY jest już śnieg (u nas lub u normy),
    # ale też z WYPRZEDZENIEM o punkty_opoznienia kroków przed nadejściem śniegu
    # u normy. W TYM modelu punkty_opoznienia jest zawsze 0 (brak opóźnienia
    # transportowego - patrz nagłówek pliku), więc to wyprzedzenie w praktyce
    # nic nie robi (maska ochronna = dokładnie ma_snieg_normy) - zostawione dla
    # spójności kodu z symulacja_fizyczna.py, gdzie punkty_opoznienia > 0.
    ochrona_aktywna = None
    if snow_reference_mm is not None:
        ma_snieg_normy = snow_reference_mm > 0.01
        ochrona_aktywna = ma_snieg_normy.copy()
        if punkty_opoznienia > 0:
            ochrona_aktywna[:-punkty_opoznienia] |= ma_snieg_normy[punkty_opoznienia:]

    for index in range(total_steps):
        ts = timestamps[index]
        at_temp = at_array[index]
        dew_point = dew_array[index]
        precip_1s = precip_values[index]

        hrt_weather_comp = hrt_weather_all[index]
        calculated_rh = max(0.0, min(100.0, 100.0 - 5.0 * (at_temp - dew_point)))

        snow_val = precip_1s if at_temp <= 0.0 else 0.0
        rain_val = precip_1s if at_temp > 0.0 else 0.0

        # Grubość śniegu SPRZED tego kroku (ta sama wartość, która trafia do
        # kontrolera jako 'SNIEG_GRUBOSC_MM' i - dla algorytmu z normy - jest
        # zapisywana jako przyszła wartość referencyjna dla innych algorytmów).
        snow_depth_mm_pre = ice_model.snow_depth_m * 1000.0
        snow_depth_history[index] = snow_depth_mm_pre

        row = {
            'Timestamp': ts,
            # BENCHMARK_CRT (2026-09-28, na życzenie użytkownika): kontroler czyta PRAWDZIWE CRT
            # (pogoda + słaby/wolny wkład grzania z poprzedniego kroku, tak jak HRT niżej jest
            # z poprzedniego kroku), NIE samą składową pogodową - CRT jest głównym wyznacznikiem
            # i ma "mówić" kontrolerowi też, ile śniegu zostało (patrz _estymuj_grubosc_sniegu_mm).
            'CRT_temp_niegrzana': hrt_weather_comp + slonce_c_all[index] + crt_heating_comp,
            'HRT_temp_grzana': current_hrt,
            'AT_temp_powietrza': at_temp,
            'RH_wilgotnosc_wzgledna': round(calculated_rh, 1),
            'PRES_cisnienie': 1009.0,
            'PRECIP_opad': rain_val,
            'SNOW_snieg': snow_val,
            'PWR_L1': 0.0,
            'PWR_L2': 0.0,
            'SNIEG_GRUBOSC_MM': snow_depth_mm_pre,
            'PUNKT_ROSY_C': float(dew_point),
            'WIATR_M_S': float(wind_array[index]),
            # 2026-12-12: przybliżone nasłonecznienie GHI [W/m²] "z serwisu pogodowego" - czyta je TYLKO
            # model RLS-E (model_obiektu_rls_e.py); pozostałe algorytmy go ignorują (zero zmian w ich wynikach).
            'GHI_PRZYBLIZONE_W_M2': float(ghi_przyblizone_all[index]),
            'SLONCE_FRAKCJA': float(frakcja_all[index]),
            'SIN_WYS_SLONCA_PROGNOZA': tuple(float(sin_wys_all[min(index + _krok_15 * j, total_steps - 1)])
                                             for j in range(1, 9)),
        }

        row_dla_kontrolera = fault_injector(row, index) if fault_injector is not None else row
        power_percent, diagnostics = _get_power(controller, row_dla_kontrolera, method_name)

        if snow_reference_mm is not None and (snow_depth_mm_pre > 0.01 or ochrona_aktywna[index]):
            moc_normy = power_reference_pct[index]
            if moc_normy > power_percent:
                power_percent = moc_normy
                zabezpieczen_uzytych += 1

        # BENCHMARK_CRT (2026-09-28): zabezpieczenie termiczne 45°C - działa
        # OSTATNIE (po bezpieczniku normy, który mógłby podnieść moc), na HRT z
        # POPRZEDNIEGO kroku (current_hrt jeszcze nieaktualizowane w tej iteracji).
        if zabezpieczenie_termiczne_45c:
            if current_hrt >= HRT_LIMIT_OSTRZEGAWCZY_C:
                zabezp_zatrzasniete = True
            elif current_hrt < HRT_LIMIT_OSTRZEGAWCZY_C - HRT_ZABEZP_HISTEREZA_C:
                zabezp_zatrzasniete = False
            if zabezp_zatrzasniete:
                czas_zabezp_termicznego_s += dt
                if power_percent > 0.0:
                    kroki_zabezp_termicznego += 1
                power_percent = 0.0

        power_history[index] = power_percent

        # u_delayed czytany wstecz z power_history zamiast osobnej listy
        # u_history - power_history[index] jest już zapisane (linia wyżej), a
        # index - punkty_opoznienia < index był zapisany we wcześniejszym
        # obiegu pętli, więc odczyt jest bezpieczny i identyczny co do wartości.
        if index >= punkty_opoznienia:
            u_delayed = power_history[index - punkty_opoznienia] / 100.0
        else:
            u_delayed = 0.0

        # BENCHMARK_CRT (zadanie "śnieg jako zakłócenie"): d_prev_w (ciepło
        # odebrane szynie przez śnieg/lód w POPRZEDNIM kroku) dokładane TYLKO
        # na kanał grzania HRT (nie CRT - ustalone z użytkownikiem, patrz
        # RAPORT_snieg_zaklocenie.md decyzja 7). Jeden krok opóźnienia jest
        # CELOWY: g_rail w modelu śniegu zależy od current_hrt TEGO kroku, a
        # current_hrt zależy od mocy grzania TEGO kroku - podanie zakłócenia
        # z TEGO SAMEGO kroku stworzyłoby pętlę algebraiczną. Gdy flaga
        # wyłączona (domyślnie), u_h_eff == u_delayed bez żadnej dodatkowej
        # operacji zmiennoprzecinkowej - wynik bit-identyczny ze starym kodem.
        if SPRZEZENIE_SNIEGU_WLACZONE:
            u_h_eff = u_delayed + d_prev_w / SNIEG_MOC_ODNIESIENIA_W
        else:
            u_h_eff = u_delayed

        x_h = A_hd @ x_h + B_hd * u_h_eff
        hrt_heating_comp = float((C_hd @ x_h + D_hd * u_h_eff)[0, 0])

        # BENCHMARK_CRT (2026-09-28, POPRAWKA): CRT dostaje teraz też słaby i
        # wolny wkład z grzania (crt_heating_comp, patrz TF_CRT_HEATING w
        # nagłówku pliku) - NIE jest już czysto pogodowe. Ten sam u_delayed co
        # kanał HRT (oba mają L=0 w tym modelu - patrz nagłówek pliku).
        x_ch = A_chd @ x_ch + B_chd * u_delayed
        crt_heating_comp = float((C_chd @ x_ch + D_chd * u_delayed)[0, 0])

        current_hrt = hrt_weather_comp + slonce_h_all[index] + hrt_heating_comp
        current_crt = hrt_weather_comp + slonce_c_all[index] + crt_heating_comp

        if diagnostics is not None:
            need_heat_flag = bool(diagnostics.get('need_heat'))
            hist_need_heat[index] = 1.0 if need_heat_flag else 0.0
            target_temperature = diagnostics.get('target_temperature')
            if target_temperature is not None:
                hist_target[index] = float(target_temperature)
            if need_heat_flag:
                episode_time_s = episode_time_s + dt if need_heat_poprzednio else dt
                need_heat_poprzednio = True
                if target_temperature is not None:
                    error = float(target_temperature) - current_hrt  # cel vs RZECZYWISTA (fizyczna) HRT
                    iae_suma += abs(error) * dt
                    ise_suma += (error * error) * dt
                    itae_suma += episode_time_s * abs(error) * dt
                    iae_liczba_krokow += 1
            else:
                need_heat_poprzednio = False
                episode_time_s = 0.0
        else:
            need_heat_poprzednio = False
            episode_time_s = 0.0

        snow_mm, ice_mm, cieplo_odebrane_kj_m2 = ice_model.update(
            ts, at_temp, dew_point, wind_array[index], 1009.0,
            precip_1s * dt, solar_array[index], current_hrt, dt=dt,
        )
        # BENCHMARK_CRT (zadanie "śnieg jako zakłócenie"): zamiana gęstości
        # energii [kJ/m²] odebranej TERAZ (zależnej od current_hrt TEGO kroku)
        # na moc [W] - trafia na kanał grzania w NASTĘPNYM kroku (patrz
        # u_h_eff wyżej). Diagnostyka (energia_zabrana_sniegowi_kwh_suma)
        # liczona ZAWSZE (niezależnie od flagi) - to surowa wielkość fizyczna
        # modelu śniegu, nie zależy od tego, czy ją komukolwiek oddajemy.
        d_prev_w = -(cieplo_odebrane_kj_m2 * SNIEG_POWIERZCHNIA_KONTAKTU_M2 * 1000.0 / dt)
        energia_zabrana_sniegowi_kwh_suma += cieplo_odebrane_kj_m2 * SNIEG_POWIERZCHNIA_KONTAKTU_M2 / 3600.0

        if prev_power is not None and (power_percent > 0) != (prev_power > 0):
            switches += 1
        prev_power = power_percent

        hist_at[index] = at_temp
        hist_hrt[index] = current_hrt
        hist_crt[index] = current_crt
        hist_moc[index] = power_percent
        hist_snieg[index] = snow_mm
        if snow_model_crt is not None:
            snow_crt_mm, _, _ = snow_model_crt.update(
                ts, at_temp, dew_point, wind_array[index], 1009.0,
                precip_1s * dt, solar_array[index], current_crt, dt=dt,
            )
            hist_snieg_crt[index] = snow_crt_mm
        hist_lod[index] = ice_mm
        hist_precip_1s[index] = precip_1s
        hist_snow_1s[index] = snow_val

        # Trzy składowe kary bezpieczeństwa (aktywna tylko gdy przekroczony
        # odpowiedni próg), każda przeliczona na °C-ekwiwalent, WAŻONA przez
        # KARA_WAGA_* (patrz funkcja_ryzyka_wspolne.py - CELOWO niezależne od
        # stałych sterujących funkcji ryzyka) i CAŁKOWANA po czasie (jak IAE) -
        # dłuższe/głębsze naruszenie waży więcej:
        #   1) Zalegający śnieg powyżej RISK_SNOW_LINGER_THRESHOLD_MM (próg
        #      WSPÓLNY z funkcja_ryzyka_wspolne.py) - nadmiar w mm przeliczony
        #      na °C-ekwiwalent przez KARA_WAGA_SNIEG_C_PER_MM (nominalnie ta
        #      sama wartość co RISK_SNOW_PENALTY_PER_MM_C, ale osobna stała).
        #   2) Marznący deszcz (opad + CRT lub AT <= 1°C, definicja jak w
        #      _evaluate_risk_setpoint) PODCZAS gdy HRT wciąż < +2°C - deficyt.
        #   3) HRT poniżej bezwzględnego dolnego limitu normy (-10°C) - deficyt.
        #
        # Poniżej liczymy RÓWNOLEGLE wariant nominalny + KARA_WAGI_SCENARIUSZE
        # (analiza wrażliwości na dobór wag +/-50% - patrz notatki/kara_bezpieczenstwa.md) -
        # to działa BEZ ponownej symulacji fizyki, bo kara bezpieczeństwa jest
        # metryką post-hoc z ground-truth trajektorii, nie wejściem sterowania.
        snow_excess_mm = max(0.0, snow_mm - RISK_SNOW_LINGER_THRESHOLD_MM)
        is_raining_prawdziwy = rain_val > 0.0001
        is_freezing_rain_prawdziwy = is_raining_prawdziwy and (current_crt <= 1.0 or at_temp <= 1.0)
        marznacy_deszcz_deficyt_c = (2.0 - current_hrt) if (is_freezing_rain_prawdziwy and current_hrt < 2.0) else 0.0
        floor_deficyt_c = max(0.0, RISK_HRT_ABSOLUTE_FLOOR_C - current_hrt)
        # BENCHMARK_CRT (2026-09-28, na życzenie użytkownika - kara ma liczyć też
        # to, co dzieje się na CRT): te same dwa deficyty (marznący deszcz przy
        # szynie wciąż < 2°C, poniżej floora -10°C) liczone ADDITIONALNIE dla CRT,
        # z tymi samymi wagami. UWAGA: CRT jest głównie napędzane pogodą (słabe
        # sprzężenie z grzaniem), więc ta składowa różnicuje algorytmy słabo -
        # jest raportowana też osobno ('kara_bezpieczenstwa_crt'), żeby było widać
        # ile z sumy to CRT.
        marznacy_deszcz_deficyt_crt_c = (2.0 - current_crt) if (is_freezing_rain_prawdziwy and current_crt < 2.0) else 0.0
        floor_deficyt_crt_c = max(0.0, RISK_HRT_ABSOLUTE_FLOOR_C - current_crt)

        kara_crt_krok = dt * (
            marznacy_deszcz_deficyt_crt_c * KARA_WAGA_MROZ_DESZCZ
            + floor_deficyt_crt_c * KARA_WAGA_FLOOR
        )
        if KARA_TYLKO_CRT:
            # snieg na CRT wchodzi do kary CRT; człony HRT zerowane (także w scenariuszach wag niżej)
            kara_crt_krok += dt * max(0.0, hist_snieg_crt[index] - RISK_SNOW_LINGER_THRESHOLD_MM) * KARA_WAGA_SNIEG_C_PER_MM
            snow_excess_mm = max(0.0, hist_snieg_crt[index] - RISK_SNOW_LINGER_THRESHOLD_MM)
            marznacy_deszcz_deficyt_c = 0.0
            floor_deficyt_c = 0.0
        elif KARA_CRT_SNIEG_HRT:
            # kara A: śnieg z modelu HRT zostaje (snow_excess_mm), człony HRT marznącego deszczu i mrozu zerowane
            marznacy_deszcz_deficyt_c = 0.0
            floor_deficyt_c = 0.0
        kara_bezpieczenstwa_crt_suma += kara_crt_krok
        kara_bezpieczenstwa_suma += (0.0 if KARA_TYLKO_CRT else dt * (
            snow_excess_mm * KARA_WAGA_SNIEG_C_PER_MM
            + marznacy_deszcz_deficyt_c * KARA_WAGA_MROZ_DESZCZ
            + floor_deficyt_c * KARA_WAGA_FLOOR
        )) + kara_crt_krok
        for etykieta, (m_snieg, m_mroz, m_floor) in KARA_WAGI_SCENARIUSZE.items():
            kara_bezpieczenstwa_scenariusze[etykieta] += dt * (
                snow_excess_mm * KARA_WAGA_SNIEG_C_PER_MM * m_snieg
                + marznacy_deszcz_deficyt_c * KARA_WAGA_MROZ_DESZCZ * m_mroz
                + floor_deficyt_c * KARA_WAGA_FLOOR * m_floor
                + marznacy_deszcz_deficyt_crt_c * KARA_WAGA_MROZ_DESZCZ * m_mroz
                + floor_deficyt_crt_c * KARA_WAGA_FLOOR * m_floor
            )
        ponizej_floor_teraz = current_hrt < RISK_HRT_ABSOLUTE_FLOOR_C
        if ponizej_floor_teraz and not byl_ponizej_floor:
            epizody_ponizej_floor += 1
        byl_ponizej_floor = ponizej_floor_teraz
        ponizej_floor_crt_teraz = current_crt < RISK_HRT_ABSOLUTE_FLOOR_C
        if ponizej_floor_crt_teraz and not byl_ponizej_floor_crt:
            epizody_ponizej_floor_crt += 1
        byl_ponizej_floor_crt = ponizej_floor_crt_teraz

        # BENCHMARK_CRT (2026-09-27): monitoring HRT>45°C - patrz HRT_LIMIT_OSTRZEGAWCZY_C.
        powyzej_45c_teraz = current_hrt > HRT_LIMIT_OSTRZEGAWCZY_C
        if powyzej_45c_teraz:
            czas_powyzej_45c_hrt_s += dt
            if not byl_powyzej_45c_hrt:
                epizody_powyzej_45c_hrt += 1
        byl_powyzej_45c_hrt = powyzej_45c_teraz

        if print_progress:
            is_last = index == total_steps - 1
            now = time.time()
            if is_last or (now - last_print_time) >= PROGRESS_MIN_INTERVAL_S:
                last_print_time = now
                pct = (index + 1) / total_steps * 100
                elapsed = now - t0
                eta = elapsed / pct * (100 - pct) if pct > 0 else 0
                filled = int(PROGRESS_BAR_WIDTH * pct / 100)
                bar = '#' * filled + '-' * (PROGRESS_BAR_WIDTH - filled)
                print(f"\r  [{name}] [{bar}] {pct:6.2f}% | upłynęło {elapsed:7.1f}s | ETA {eta:7.1f}s",
                      end='\n' if is_last else '', flush=True)

    df_hist = pd.DataFrame({
        'Timestamp': timestamps,
        'AT': hist_at,
        'HRT': hist_hrt,
        'CRT': hist_crt,
        'Moc_procent': hist_moc,
        'Snieg_mm': hist_snieg,
        'Snieg_CRT_mm': hist_snieg_crt,
        'Lod_mm': hist_lod,
        'PRECIP_opad_1s': hist_precip_1s,
        'SNOW_snieg_1s': hist_snow_1s,
        'Target_temperature': hist_target,
        'Need_heat': hist_need_heat,
    })
    df_hist['Energia_kWh_1s'] = (df_hist['Moc_procent'] / 100.0) * MOC_ZAMIANOWA_GRZALKI_KW * (dt / 3600.0)
    df_hist['Energia_kWh_skumulowana'] = df_hist['Energia_kWh_1s'].cumsum()

    stats = {
        'name': name,
        'energia_kwh': df_hist['Energia_kWh_1s'].sum(),
        # BENCHMARK_CRT (zadanie "śnieg jako zakłócenie"): ile energii model
        # śniegu fizycznie pobrał z szyny w tym przebiegu - liczone ZAWSZE
        # (niezależnie od SPRZEZENIE_SNIEGU_WLACZONE), bo to właściwość
        # samego modelu śniegu, nie tego, czy ją komukolwiek oddajemy z
        # powrotem. Przy fladze wyłączonej ta energia NIE jest odjęta od HRT
        # (stare, jednokierunkowe zachowanie) - kolumna czysto diagnostyczna.
        'energia_zabrana_sniegowi_kwh': energia_zabrana_sniegowi_kwh_suma,
        'sprzezenie_sniegu_aktywne': int(SPRZEZENIE_SNIEGU_WLACZONE),
        'przelaczenia': switches,
        'dni': total_steps * dt / 86400.0,
        'srednia_moc_pct': df_hist['Moc_procent'].mean(),
        'max_snieg_mm': df_hist['Snieg_mm'].max(),
        'max_lod_mm': df_hist['Lod_mm'].max(),
        'godziny_ze_sniegiem': (df_hist['Snieg_mm'] > 0.0).sum() * dt / 3600.0,
        'min_hrt': df_hist['HRT'].min(),
        'max_hrt': df_hist['HRT'].max(),
        'zabezpieczen_normy_uzytych': zabezpieczen_uzytych,
        # Rzeczywiście zmierzona liczba FLOPs wykonanych PRZEZ TEN kontroler w
        # TYM przebiegu (patrz rdzen_kontrolera.KontrolerBazowy._dodaj_flopy) -
        # None dla kontrolerów bez tego licznika (nie powinno się zdarzyć,
        # wszystkie 42 algorytmy go mają, ale getattr na wszelki wypadek).
        'flops_rzeczywiste': getattr(controller, '_flops_licznik', None),
        # --- Jakość regulacji (patrz notatki/IAE_ISE_ITAE.md) - None tylko,
        # gdy w CAŁYM przebiegu nigdy nie wystąpił krok z need_heat=True
        # (iae_liczba_krokow==0), np. bardzo ciepła pogoda przez całe okno. ---
        'iae': iae_suma if iae_liczba_krokow > 0 else None,
        'ise': ise_suma if iae_liczba_krokow > 0 else None,
        'itae': itae_suma if iae_liczba_krokow > 0 else None,
        # --- Kara bezpieczeństwa (patrz notatki/kara_bezpieczenstwa.md) ---
        'kara_bezpieczenstwa': kara_bezpieczenstwa_suma,
        'epizody_ponizej_floor': epizody_ponizej_floor,
        # BENCHMARK_CRT (2026-09-27): monitoring HRT>45°C - patrz HRT_LIMIT_OSTRZEGAWCZY_C w nagłówku pliku.
        'epizody_powyzej_45c_hrt': epizody_powyzej_45c_hrt,
        'czas_powyzej_45c_hrt_s': czas_powyzej_45c_hrt_s,
        # BENCHMARK_CRT (2026-09-28): to, co dzieje się na CRT + zabezpieczenie termiczne.
        'min_crt': df_hist['CRT'].min(),
        'max_crt': df_hist['CRT'].max(),
        'kara_bezpieczenstwa_crt': kara_bezpieczenstwa_crt_suma,
        'kara_bezpieczenstwa_hrt': kara_bezpieczenstwa_suma - kara_bezpieczenstwa_crt_suma,  # śnieg + HRT (floor/marznący deszcz)
        'epizody_ponizej_floor_crt': epizody_ponizej_floor_crt,
        'zabezp_termiczne_aktywne': int(bool(zabezpieczenie_termiczne_45c)),
        'czas_zabezp_termicznego_s': czas_zabezp_termicznego_s,
        'kroki_zabezp_termicznego': kroki_zabezp_termicznego,
    }
    # Analiza wrażliwości wag kary bezpieczeństwa - jedna dodatkowa kolumna na
    # scenariusz (patrz KARA_WAGI_SCENARIUSZE), prefiks 'kara_bezpieczenstwa__'.
    for etykieta, wartosc in kara_bezpieczenstwa_scenariusze.items():
        stats[f'kara_bezpieczenstwa__{etykieta}'] = wartosc
    if print_progress and snow_reference_mm is not None:
        print(f"  Bezpiecznik parytetu ze śniegiem z normy zadziałał {zabezpieczen_uzytych} razy.")

    return df_hist, stats, snow_depth_history, power_history


def przygotuj_do_zapisu(df_hist, co_n_sekund):
    """
    Zmniejsza rozdzielczość przebiegu (uśrednianie w oknach co_n_sekund) PRZED
    zapisem do CSV/wykresu. Statystyki (stats z uruchom_kontroler) są zawsze
    liczone WCZEŚNIEJ, z pełnej rozdzielczości 1s - to obniża TYLKO rozmiar
    zapisywanych przebiegów, nie dokładność żadnej statystyki. Współdzielona
    przez test_wszystkie_algorytmy_wszystkie_lokalizacje.py i
    test_wszystkie_rownolegle.py, żeby obie ścieżki (sekwencyjna i równoległa)
    zapisywały przebiegi identycznie.
    """
    if co_n_sekund <= 1:
        return df_hist
    return (df_hist.set_index('Timestamp')
                    .resample(f'{co_n_sekund}s').mean(numeric_only=True)
                    .reset_index())
