# ==============================================================================
# Benchmark_crt/benchmark/estymator_zaklocenia_sniegu.py
#
# Zadanie B briefu ("śnieg jako niemierzone zakłócenie", patrz
# RAPORT_snieg_zaklocenie.md) - filtr Kalmana na MODELU ROZSZERZONYM
# (model_stanowy_szyny.rozszerz_o_zaklocenie, zweryfikowany w punkcie 2 tego
# zadania) estymujący d̂ (ciepło odbierane szynie przez śnieg/lód, nieznane
# wprost sterownikowi - patrz brief, offset-free estimation).
#
# Działa PRZYCZYNOWO (online, krok po kroku) - dokładnie tak, jak docelowy
# sterownik by to robił: zna tylko model, znane wejścia (AT, słońce, moc) i
# pomiar HRT (opcjonalnie + CRT). Wygładzanie RTS (patrzy w przyszłość, offline)
# jest OSOBNĄ funkcją na końcu pliku, wyraźnie oznaczoną - WYŁĄCZNIE narzędzie
# analizy, nigdy nie używane przez sam filtr online.
#
# d̂ zbiera WSZYSTKIE błędy modelu (nie tylko śnieg - też niedopasowanie
# transmitancji, błędy prognozy pogody, brak wiatru w modelu szyny itd.) -
# dlatego d̂_snow = d̂ - baza_sucha (mediana krocząca z okresów bez opadu,
# PRZYCZYNOWA - tylko wstecz, bez zaglądania w przyszłość).
# ==============================================================================

import numpy as np
import pandas as pd

from model_stanowy_szyny import I_AT, I_MOC, I_SLONCE, rozszerz_o_zaklocenie, zbuduj_model_stanowy

# Domyślne okno kroczącej mediany bazy suchej - 24h, żeby uśredniać dobowy
# cykl (słońce/temperatura) zamiast traktować go jako "zakłócenie".
BAZA_OKNO_PUNKTOW_DOMYSLNE = None  # ustalane z dt w funkcjach niżej (24h/dt)


class FiltrKalmanaZaklocenia:
    """
    Standardowy dyskretny filtr Kalmana (predict/update) na modelu LTI z
    model_stanowy_szyny.rozszerz_o_zaklocenie(). Wejścia (AT, słońce, moc) są
    traktowane jako ZNANE DOKŁADNIE (bez własnego szumu - to sygnały
    sterujące/pomiarowe spoza pętli odhaczanej przez R, zgodnie ze standardowym
    schematem offset-free estimation z literatury briefu). Jedyny zaszumiony
    pomiar to HRT (opcjonalnie dodatkowo CRT - patrz `mierz_crt`).
    """

    def __init__(self, dt, q_stany, q_d, r_hrt, r_crt=None, a_zaniku=1.0,
                 mierz_crt=False, tylko_hrt_w_d=True, wspolczynnik_slonca=None):
        """
        wspolczynnik_slonca: przekazywane wprost do zbuduj_model_stanowy -
        None (domyślne) = zimowe tłumienie 0.5 z symulacja_fizyczna.py. NA
        DANYCH, na których G_S zostało dopasowane (wiosna, bez śniegu) trzeba
        podać 1.0 (brak tłumienia) - inaczej model systematycznie
        NIEDOSZACOWUJE nasłonecznienia i d̂ wychłonie tę różnicę jako silny,
        fałszywy cykl dobowy (znalezisko z pierwszej kalibracji, patrz
        RAPORT_snieg_zaklocenie.md).
        """
        model = rozszerz_o_zaklocenie(zbuduj_model_stanowy(dt=dt, wspolczynnik_slonca=wspolczynnik_slonca),
                                       a_zaniku=a_zaniku, tylko_hrt=tylko_hrt_w_d)
        self.A = model.A
        self.B = model.B
        n = model.n_stanow
        self.mierz_crt = mierz_crt

        if mierz_crt:
            if r_crt is None:
                raise ValueError("mierz_crt=True wymaga podania r_crt")
            self.C = model.C.copy()          # oba wyjścia: [HRT, CRT]
            self.R = np.diag([r_hrt, r_crt])
        else:
            self.C = model.C[:1, :].copy()   # tylko HRT
            self.R = np.array([[r_hrt]])
        self.D = model.D[:self.C.shape[0], :].copy()

        # Q: małe, wspólne dla stanów fizycznych (niepewność modelu obiektu -
        # transmitancje są zidentyfikowane, ale nie idealnie), Q_d osobno i
        # ZNACZNIE większe (d ma się dowolnie zmieniać - to jest to, co wolno
        # mu robić, żeby mogło "nadążyć" za prawdziwym zakłóceniem).
        Q = np.eye(n) * q_stany
        Q[-1, -1] = q_d
        self.Q = Q

        self.x = np.zeros(n)
        # Niepewność początkowa: stan startuje od zera (szyna "zimna" na
        # starcie symulacji/logu) - skromna, bo wiemy że x0=0 jest rozsądnym
        # przybliżeniem (logi zaczynają się od chłodnego poranka).
        self.P = np.eye(n) * 1.0

    def krok(self, u_wektor, y_pomiar):
        """
        Jeden krok predict+update.

        u_wektor: [AT, słońce, moc_u] - znane wejścia TEGO kroku.
        y_pomiar: HRT (skalar) albo [HRT, CRT] (gdy mierz_crt=True).

        Zwraca (x_po_update, innowacja, S) - S to kowariancja innowacji,
        potrzebna do standaryzacji (NIS) i strojenia Q/R.
        """
        x_pred = self.A @ self.x + self.B @ u_wektor
        P_pred = self.A @ self.P @ self.A.T + self.Q

        y_pred = self.C @ x_pred + self.D @ u_wektor
        innowacja = np.atleast_1d(y_pomiar) - y_pred
        S = self.C @ P_pred @ self.C.T + self.R
        K = P_pred @ self.C.T @ np.linalg.inv(S)

        self.x = x_pred + K @ innowacja
        self.P = (np.eye(len(self.x)) - K @ self.C) @ P_pred
        return self.x.copy(), innowacja, S

    @property
    def d_hat(self):
        return self.x[-1]


def uruchom_estymator(df, dt, q_stany, q_d, r_hrt, r_crt=None, a_zaniku=1.0,
                       mierz_crt=False, tylko_hrt_w_d=True, wspolczynnik_slonca=None):
    """
    Przepuszcza całą serię (df z kolumnami AT, HRT[, CRT], slonce_wejscie,
    moc_u) przez filtr, krok po kroku (przyczynowo). Zwraca DataFrame z
    kolumnami: d_hat, innowacja_standaryzowana (per wymiar pomiaru), nis.

    Chociaż cała seria jest dostępna z góry (jak w kalibracji offline), pętla
    NIE zagląda w przyszłość - każdy krok k używa wyłącznie danych z kroku k i
    stanu z kroku k-1, dokładnie jak działałby prawdziwy, uruchomiony na żywo
    sterownik.
    """
    kf = FiltrKalmanaZaklocenia(dt=dt, q_stany=q_stany, q_d=q_d, r_hrt=r_hrt,
                                r_crt=r_crt, a_zaniku=a_zaniku, mierz_crt=mierz_crt,
                                tylko_hrt_w_d=tylko_hrt_w_d, wspolczynnik_slonca=wspolczynnik_slonca)
    n = len(df)
    d_hat = np.empty(n)
    n_wymiarow = 2 if mierz_crt else 1
    innowacje_std = np.empty((n, n_wymiarow))
    nis = np.empty(n)

    at = df['AT'].to_numpy()
    slonce = df['slonce_wejscie'].to_numpy() if 'slonce_wejscie' in df.columns else np.zeros(n)
    moc_u = df['moc_u'].to_numpy()
    hrt = df['HRT'].to_numpy()
    crt = df['CRT'].to_numpy() if mierz_crt else None

    for k in range(n):
        u = np.array([at[k], slonce[k], moc_u[k]])
        y = np.array([hrt[k], crt[k]]) if mierz_crt else hrt[k]
        _, innowacja, S = kf.krok(u, y)
        d_hat[k] = kf.d_hat
        S_inv_sqrt_diag = 1.0 / np.sqrt(np.diag(S))
        innowacje_std[k] = innowacja * S_inv_sqrt_diag
        nis[k] = float(innowacja @ np.linalg.solve(S, innowacja))

    wynik = pd.DataFrame({'d_hat': d_hat, 'nis': nis}, index=df.index)
    for i in range(n_wymiarow):
        wynik[f'innowacja_std_{i}'] = innowacje_std[:, i]
    return wynik


# ==============================================================================
# DIAGNOSTYKA STROJENIA (biel innowacji, NIS) - brief sekcja C2
# ==============================================================================

def autokorelacja(seria, opoznienia):
    """Próbkowa autokorelacja (znormalizowana, r(0)=1) dla zadanych opóźnień."""
    x = np.asarray(seria, dtype=float)
    x = x - x.mean()
    n = len(x)
    c0 = np.dot(x, x) / n
    wynik = np.empty(len(opoznienia))
    for i, L in enumerate(opoznienia):
        wynik[i] = np.dot(x[:n - L], x[L:]) / n / c0 if c0 > 0 else 0.0
    return wynik


def statystyka_ljung_box(seria, max_opoznienie=20):
    """
    Test bieli Ljunga-Boxa (im MNIEJSZA wartość względem progu chi-kwadrat,
    tym bliżej białego szumu). Implementacja własna (bez statsmodels - brak w
    środowisku) wg standardowego wzoru: Q = n(n+2) * sum_{L=1..h} r_L^2/(n-L).
    """
    n = len(seria)
    opoznienia = np.arange(1, max_opoznienie + 1)
    r = autokorelacja(seria, opoznienia)
    Q = n * (n + 2) * np.sum((r ** 2) / (n - opoznienia))
    return Q, r


def nis_sredni(wynik_estymatora):
    """Średnie NIS (normalized innovation squared) - dla DOBRZE dostrojonego
    filtru powinno wychodzić bliskie liczbie wymiarów pomiaru (1 dla samego
    HRT, 2 dla HRT+CRT)."""
    return float(wynik_estymatora['nis'].mean())


def strojenie_grid(df, dt, kandydaci_q_d, kandydaci_a_zaniku, r_hrt, q_stany=1e-6,
                    r_crt=None, mierz_crt=False, max_opoznienie_lb=20, wspolczynnik_slonca=None):
    """
    Przeszukanie siatki (q_d, a_zaniku) - dla KAŻDEJ kombinacji liczy NIS
    średnie (cel: blisko 1 dla pomiaru 1-wymiarowego) i statystykę Ljunga-Boxa
    (cel: jak najmniejsza - mniej autokorelacji w innowacjach). Zwraca
    DataFrame wyników posortowany wg odległości NIS od oczekiwanej wartości.
    """
    oczekiwane_nis = 2.0 if mierz_crt else 1.0
    wiersze = []
    for q_d in kandydaci_q_d:
        for a in kandydaci_a_zaniku:
            wynik = uruchom_estymator(df, dt, q_stany=q_stany, q_d=q_d, r_hrt=r_hrt,
                                       r_crt=r_crt, a_zaniku=a, mierz_crt=mierz_crt,
                                       wspolczynnik_slonca=wspolczynnik_slonca)
            nis_sr = nis_sredni(wynik)
            lb, _ = statystyka_ljung_box(wynik['innowacja_std_0'].to_numpy(), max_opoznienie_lb)
            wiersze.append({
                'q_d': q_d, 'a_zaniku': a, 'nis_sredni': nis_sr,
                'nis_odchylenie_od_oczekiwanego': abs(nis_sr - oczekiwane_nis),
                'ljung_box': lb,
            })
    tabela = pd.DataFrame(wiersze)
    return tabela.sort_values('nis_odchylenie_od_oczekiwanego').reset_index(drop=True)


# ==============================================================================
# BAZA SUCHA I DETEKTOR ŚNIEGU - brief sekcja B.5
# ==============================================================================

def baza_sucha(d_hat, okno_punktow):
    """
    Mediana krocząca PRZYCZYNOWA (tylko dane z przeszłości - pandas .rolling
    domyślnie patrzy wstecz, right-aligned) - szacuje "typowy" poziom d̂ w danym
    momencie, niezależny od pojedynczych zdarzeń. d̂_snow = d̂ - ta baza.
    `min_periods=1` - na samym początku serii baza = dostępna (krótsza) historia,
    zamiast NaN.
    """
    return pd.Series(d_hat).rolling(okno_punktow, min_periods=1).median().to_numpy()


def prog_z_kwantyla_bazy_suchej(d_snow_na_bazie_suchej, kwantyl=0.99):
    """
    Próg detektora z kwantyla |d̂_snow| zmierzonego na danych BEZ śniegu (baza
    sucha) - odpowiada zadanemu odsetkowi fałszywych alarmów (1-kwantyl), jeśli
    rozkład d̂_snow na danych suchych jest reprezentatywny dla przyszłego szumu.
    """
    return float(np.quantile(np.abs(d_snow_na_bazie_suchej), kwantyl))


def detektor_zdarzen(d_snow, prog, histereza_wzgledna=0.5):
    """
    Detektor progowy z histerezą (bez niej stan migałby na granicy progu).
    Załącza się, gdy d̂_snow < -prog (śnieg CHŁODZI, więc ujemne), wyłącza
    dopiero gdy wróci powyżej -prog*histereza_wzgledna (bliżej zera).

    Zwraca tablicę bool (czy w danym kroku wykryto aktywny "epizod śnieżny").
    """
    prog_wylaczenia = -prog * histereza_wzgledna
    stan = np.zeros(len(d_snow), dtype=bool)
    aktywny = False
    for k, wartosc in enumerate(d_snow):
        if not aktywny and wartosc < -prog:
            aktywny = True
        elif aktywny and wartosc > prog_wylaczenia:
            aktywny = False
        stan[k] = aktywny
    return stan


# ==============================================================================
# WYGŁADZANIE RTS - WYŁĄCZNIE NARZĘDZIE ANALIZY (offline, patrzy w przyszłość)
# ==============================================================================

def wygladzanie_rts_OFFLINE(df, dt, q_stany, q_d, r_hrt, r_crt=None, a_zaniku=1.0,
                             mierz_crt=False, tylko_hrt_w_d=True, wspolczynnik_slonca=None):
    """
    Rauch-Tung-Striebel smoother - PRZEJŚCIE WSTECZNE po już policzonych
    filtrach Kalmana (forward pass). W odróżnieniu od `uruchom_estymator`,
    wynik w kroku k zależy też od pomiarów PO k - nie da się tego uruchomić
    online. WYŁĄCZNIE do analizy jakości/diagnostyki post-hoc (np. porównanie
    "jak dobrze dałoby się wyestymować d, mając pełną historię" z tym, co
    widzi online działający filtr) - NIGDY nie używać jako wejścia sterownika.
    """
    model = rozszerz_o_zaklocenie(zbuduj_model_stanowy(dt=dt, wspolczynnik_slonca=wspolczynnik_slonca),
                                   a_zaniku=a_zaniku, tylko_hrt=tylko_hrt_w_d)
    A, B = model.A, model.B
    n_stan = model.n_stanow
    if mierz_crt:
        C = model.C.copy()
        R = np.diag([r_hrt, r_crt])
    else:
        C = model.C[:1, :].copy()
        R = np.array([[r_hrt]])
    D = model.D[:C.shape[0], :].copy()
    Q = np.eye(n_stan) * q_stany
    Q[-1, -1] = q_d

    n = len(df)
    at = df['AT'].to_numpy()
    slonce = df['slonce_wejscie'].to_numpy() if 'slonce_wejscie' in df.columns else np.zeros(n)
    moc_u = df['moc_u'].to_numpy()
    hrt = df['HRT'].to_numpy()
    crt = df['CRT'].to_numpy() if mierz_crt else None

    x_filt = np.empty((n, n_stan))
    P_filt = np.empty((n, n_stan, n_stan))
    x_pred_hist = np.empty((n, n_stan))
    P_pred_hist = np.empty((n, n_stan, n_stan))

    x = np.zeros(n_stan)
    P = np.eye(n_stan) * 1.0
    for k in range(n):
        u = np.array([at[k], slonce[k], moc_u[k]])
        x_pred = A @ x + B @ u
        P_pred = A @ P @ A.T + Q
        x_pred_hist[k] = x_pred
        P_pred_hist[k] = P_pred

        y = np.array([hrt[k], crt[k]]) if mierz_crt else np.array([hrt[k]])
        y_pred = C @ x_pred + D @ u
        innowacja = y - y_pred
        S = C @ P_pred @ C.T + R
        K = P_pred @ C.T @ np.linalg.inv(S)
        x = x_pred + K @ innowacja
        P = (np.eye(n_stan) - K @ C) @ P_pred
        x_filt[k], P_filt[k] = x, P

    x_wygladzone = x_filt.copy()
    for k in range(n - 2, -1, -1):
        Gk = P_filt[k] @ A.T @ np.linalg.inv(P_pred_hist[k + 1])
        x_wygladzone[k] = x_filt[k] + Gk @ (x_wygladzone[k + 1] - x_pred_hist[k + 1])

    return pd.DataFrame({'d_hat_rts': x_wygladzone[:, -1]}, index=df.index)
