# ==============================================================================
# Benchmark_crt/benchmark/model_stanowy_szyny.py
#
# JEDEN dyskretny model stanowy CAŁEJ szyny (wszystkie kanały naraz), zbudowany
# z tych samych transmitancji co symulacja_fizyczna.py. Powstał na potrzeby
# estymatora zakłócenia śniegowego (filtr Kalmana na modelu rozszerzonym, patrz
# RAPORT_snieg_zaklocenie.md, zadanie B) - estymator potrzebuje JEDNEJ pary
# (A, B, C, D) z jawnym stanem, a symulator liczy kanały osobno (pogodę i słońce
# wektorowo z góry przez dlsim, grzanie rekurencyjnie w pętli).
#
# Ten plik NICZEGO nie zmienia w symulatorze - jest tylko alternatywnym,
# równoważnym zapisem tego samego modelu. Równoważność jest sprawdzana testem
# (testy/jednostkowe/test_model_stanowy.py), bo to warunek wstępny całego
# zadania: estymator ma pracować na modelu identycznym z "rośliną".
#
# ------------------------------------------------------------------------------
# STRUKTURA MODELU (ta sama co symulacja_fizyczna.py, punkt 5 jej nagłówka):
#
#   HRT = G_W(AT) + w_slonca * G_S,HRT(slonce) + G_H(u)
#   CRT = G_W(AT) + w_slonca * G_S,CRT(slonce) + G_HC(u)
#
# Pięć kanałów, każdy pierwszego rzędu => PIĘĆ stanów. Kanał pogodowy jest
# WSPÓLNY dla obu wyjść (jeden stan, dwa odczepy) - dokładnie jak w symulatorze,
# gdzie `hrt_weather_comp` wchodzi i do HRT, i do CRT.
#
#   stan 0: pogoda      (AT -> obie szyny)
#   stan 1: slonce_hrt  (slonce -> HRT)
#   stan 2: slonce_crt  (slonce -> CRT)
#   stan 3: grzanie_hrt (u -> HRT)
#   stan 4: grzanie_crt (u -> CRT)
#
# WEJŚCIA  u_vec = [AT, slonce, moc_u],  moc_u = moc_procent / 100 (ułamek 0..1)
# WYJŚCIA  y_vec = [HRT, CRT]
#
# ------------------------------------------------------------------------------
# UWAGA O KONWENCJI WYJŚCIA (ważne - inaczej model NIE jest równoważny):
#
# Symulator liczy kanały grzania tak:
#       x_{k+1} = A x_k + B u_k
#       y_k     = C x_{k+1} + D u_k        <-- wyjście z JUŻ ZAKTUALIZOWANEGO stanu
#
# a kanały pogodowy i słoneczne przez scipy.signal.dlsim, czyli standardowo:
#       y_k     = C x_k + D u_k
#       x_{k+1} = A x_k + B u_k
#
# Te dwie konwencje różnią się o jeden krok. Żeby zapisać CAŁOŚĆ w jednej,
# standardowej postaci (wymaganej przez filtr Kalmana), kanały grzania są
# przeliczane algebraicznie - podstawiając x_{k+1}:
#
#       y_k = C (A x_k + B u_k) + D u_k = (C A) x_k + (C B + D) u_k
#
# czyli C' = C A, D' = C B + D. To jest przekształcenie DOKŁADNE (nie
# przybliżenie), więc model stanowy odtwarza symulator co do bitu.
# Parametr `zgodnosc_z_symulatorem=False` wyłącza je i daje czystą konwencję
# standardową dla wszystkich kanałów (fizycznie o pół kroku "późniejsza"
# odpowiedź grzania; przy dt=10 s i T1=2462 s różnica jest nieistotna, ale
# istnieje - stąd jawny przełącznik zamiast cichego wyboru).
# ==============================================================================

import os
import sys
from dataclasses import dataclass, field

import numpy as np
from scipy import signal

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import symulacja_fizyczna as sf  # noqa: E402  (jedno źródło prawdy dla transmitancji)

NAZWY_STANOW = ('pogoda', 'slonce_hrt', 'slonce_crt', 'grzanie_hrt', 'grzanie_crt')
NAZWY_WEJSC = ('AT', 'slonce', 'moc_u')
NAZWY_WYJSC = ('HRT', 'CRT')

I_AT, I_SLONCE, I_MOC = 0, 1, 2
I_HRT, I_CRT = 0, 1


@dataclass
class ModelStanowy:
    """Dyskretny model stanowy: x[k+1] = A x[k] + B u[k],  y[k] = C x[k] + D u[k]."""

    A: np.ndarray
    B: np.ndarray
    C: np.ndarray
    D: np.ndarray
    dt: float
    nazwy_stanow: tuple = field(default=NAZWY_STANOW)
    nazwy_wejsc: tuple = field(default=NAZWY_WEJSC)
    nazwy_wyjsc: tuple = field(default=NAZWY_WYJSC)

    @property
    def n_stanow(self):
        return self.A.shape[0]

    def krok(self, x, u_vec):
        """Jeden krok: zwraca (y[k], x[k+1]). x i u_vec jako wektory 1-D."""
        y = self.C @ x + self.D @ u_vec
        x_nast = self.A @ x + self.B @ u_vec
        return y, x_nast

    def symuluj(self, u_seria, x0=None):
        """
        Przepuszcza całą serię wejść przez model.

        u_seria: tablica (N, 3) w kolejności NAZWY_WEJSC.
        Zwraca (y_seria (N, 2), x_koncowy).
        """
        u_seria = np.asarray(u_seria, dtype=float)
        n = u_seria.shape[0]
        x = np.zeros(self.n_stanow) if x0 is None else np.asarray(x0, dtype=float).copy()
        y_seria = np.empty((n, self.C.shape[0]))
        for k in range(n):
            y_seria[k], x = self.krok(x, u_seria[k])
        return y_seria, x


def _dyskretyzuj(tf, dt):
    """Transmitancja ciągła -> dyskretny model stanowy (ZOH), dokładnie jak w symulatorze."""
    ss_ciagly = signal.tf2ss(tf.num, tf.den)
    A, B, C, D, _ = signal.cont2discrete(ss_ciagly, dt, method='zoh')
    return np.atleast_2d(A), np.atleast_2d(B), np.atleast_2d(C), np.atleast_2d(D)


def zbuduj_model_stanowy(dt=1.0, wspolczynnik_slonca=None, zgodnosc_z_symulatorem=True):
    """
    Składa pięciokanałowy model stanowy szyny.

    wspolczynnik_slonca: mnożnik kanałów słonecznych; None = weź
        symulacja_fizyczna.WSPOLCZYNNIK_SLONCA_ZIMA (domyślnie 0.5).
    zgodnosc_z_symulatorem: True = kanały grzania przeliczone na (C A, C B + D),
        żeby odtworzyć konwencję symulatora co do bitu (patrz nagłówek pliku).
    """
    w_slonca = sf.WSPOLCZYNNIK_SLONCA_ZIMA if wspolczynnik_slonca is None else float(wspolczynnik_slonca)

    kanaly = [
        # (transmitancja, indeks wejścia, [(indeks wyjścia, wzmocnienie odczepu)], czy_grzanie)
        (sf.TF_WEATHER,     I_AT,     [(I_HRT, 1.0), (I_CRT, 1.0)], False),
        (sf.TF_SUN_HRT,     I_SLONCE, [(I_HRT, w_slonca)],          False),
        (sf.TF_SUN_CRT,     I_SLONCE, [(I_CRT, w_slonca)],          False),
        (sf.TF_HEATING,     I_MOC,    [(I_HRT, 1.0)],               True),
        (sf.TF_CRT_HEATING, I_MOC,    [(I_CRT, 1.0)],               True),
    ]

    n_stanow = len(kanaly)
    A = np.zeros((n_stanow, n_stanow))
    B = np.zeros((n_stanow, len(NAZWY_WEJSC)))
    C = np.zeros((len(NAZWY_WYJSC), n_stanow))
    D = np.zeros((len(NAZWY_WYJSC), len(NAZWY_WEJSC)))

    for i, (tf, i_wej, odczepy, czy_grzanie) in enumerate(kanaly):
        Ak, Bk, Ck, Dk = _dyskretyzuj(tf, dt)
        if czy_grzanie and zgodnosc_z_symulatorem:
            Ck, Dk = Ck @ Ak, Ck @ Bk + Dk
        A[i, i] = Ak[0, 0]
        B[i, i_wej] = Bk[0, 0]
        for i_wyj, wzmocnienie in odczepy:
            C[i_wyj, i] = wzmocnienie * Ck[0, 0]
            D[i_wyj, i_wej] += wzmocnienie * Dk[0, 0]

    return ModelStanowy(A=A, B=B, C=C, D=D, dt=float(dt))


# ==============================================================================
# MODEL ROZSZERZONY O ZAKŁÓCENIE WEJŚCIOWE d (offset-free estimation)
# ==============================================================================
# d [W] to ciepło zabierane szynie przez topniejący śnieg (d < 0). Wchodzi TYM
# SAMYM torem co moc grzania, ale - decyzja uzgodniona z użytkownikiem - TYLKO
# na HRT, nie na CRT: śnieg topi się w strefie GRZANEJ i czerpie ciepło z niej,
# a szyna nieogrzewana nie jest odśnieżana, więc nie ma tam czego odejmować.
# Dzięki temu CRT zostaje niezależnym świadkiem pogody, co pomaga odróżnić błąd
# pogodowy od śniegowego.
#
# PRZELICZNIK d [W] -> ułamek mocy: u = moc_procent/100, a u = 1 odpowiada
# RZECZYWISTEJ mocy zmierzonej w testach skokowych (MOC_ODNIESIENIA_W), bo to
# przy niej zidentyfikowano K_H = 47,17 °C. Od 2026-12-04 symulator rozlicza
# energię tą samą mocą (MOC_ZAMIANOWA_GRZALKI_KW = 7,712 kW; wcześniej 14 kW
# znamionowe - rozbieżność opisana w RAPORT_snieg_zaklocenie.md jest usunięta).
MOC_ODNIESIENIA_W = 7712.0


def rozszerz_o_zaklocenie(model, a_zaniku=1.0, tylko_hrt=True):
    """
    Dokłada do modelu szósty stan: zakłócenie wejściowe d [W].

    a_zaniku: 1.0 = błądzenie losowe (d_{k+1} = d_k + w_k, wariant podstawowy),
        wartość < 1 bliska jedności = Gauss-Markov (d_{k+1} = a d_k + w_k).
    tylko_hrt: True = d działa wyłącznie na kanał grzania HRT (ustalone z
        użytkownikiem); False = d wchodzi dokładnie tam gdzie moc, czyli też na
        CRT przez G_HC (dosłowne B_d = B_P z briefu) - zostawione jako wariant
        do analizy wrażliwości.

    Zwraca ModelStanowy o n+1 stanach; wejściami pozostają NAZWY_WEJSC
    (d jest stanem, nie wejściem - to jest sedno offset-free estimation).
    """
    n = model.n_stanow
    skala = 1.0 / MOC_ODNIESIENIA_W  # [W] -> ułamek mocy

    A = np.zeros((n + 1, n + 1))
    A[:n, :n] = model.A
    A[n, n] = float(a_zaniku)

    # d wchodzi w stany tak samo jak moc, przeskalowana z watów na ułamek mocy.
    kolumna_mocy = model.B[:, I_MOC].copy()
    if tylko_hrt:
        kolumna_mocy = kolumna_mocy.copy()
        kolumna_mocy[NAZWY_STANOW.index('grzanie_crt')] = 0.0
    A[:n, n] = kolumna_mocy * skala

    B = np.zeros((n + 1, model.B.shape[1]))
    B[:n, :] = model.B

    C = np.zeros((model.C.shape[0], n + 1))
    C[:, :n] = model.C
    # Bezpośrednie przejście d -> wyjście w tym samym kroku (odpowiednik D*u dla mocy).
    kolumna_d_wyj = model.D[:, I_MOC].copy()
    if tylko_hrt:
        kolumna_d_wyj[I_CRT] = 0.0
    C[:, n] = kolumna_d_wyj * skala

    return ModelStanowy(
        A=A, B=B, C=C, D=model.D.copy(), dt=model.dt,
        nazwy_stanow=tuple(model.nazwy_stanow) + ('zaklocenie_d',),
        nazwy_wejsc=model.nazwy_wejsc,
        nazwy_wyjsc=model.nazwy_wyjsc,
    )


def rzad_obserwowalnosci(model, wiersze_wyjsc=None):
    """
    Rząd macierzy obserwowalności [C; CA; CA^2; ...]. Model jest obserwowalny,
    gdy rząd == liczba stanów. `wiersze_wyjsc` pozwala sprawdzić, co się dzieje
    przy pomiarze samego HRT (np. [0]) wobec pomiaru HRT i CRT (None = oba).
    """
    C = model.C if wiersze_wyjsc is None else model.C[list(wiersze_wyjsc), :]
    bloki = [C]
    for _ in range(model.n_stanow - 1):
        bloki.append(bloki[-1] @ model.A)
    return int(np.linalg.matrix_rank(np.vstack(bloki)))
