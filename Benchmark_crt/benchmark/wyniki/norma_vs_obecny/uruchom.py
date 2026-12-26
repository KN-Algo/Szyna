# wyniki/norma_vs_obecny/uruchom.py
# (2026-12-23) Pełny sezon XI-III: algorytm z normy vs obecny algorytm (kosztcrt z domyślnymi ustawieniami:
# W_C 90, MROZ_TRYB=plan, korekta godzinowa AT) na kilku lokalizacjach. Warunki symulacji jak w
# wyniki/zjawiska/uruchom_tylko_crt.sh (kara tylko CRT, sprzężenie śniegu, poprawka chmur, waga śniegu 1,0).
# Pokazuje pasek postępu całości i każdego przebiegu, a na końcu robi wykresy i Excela (raport.py).
#
# Użycie (z dowolnego katalogu):
#   python uruchom.py                         # 5 domyślnych lokalizacji, 4 przebiegi naraz
#   python uruchom.py --lok oslo krakow       # inne lokalizacje (nazwy plików z Pogoda_pomiary_15_minut bez .csv
#                                             # i bez _60min_2025; można też podać pełną nazwę)
#   python uruchom.py --rownolegle 3          # mniej przebiegów naraz
#   python uruchom.py --tylko-raport          # bez liczenia, tylko wykresy + Excel z tego, co już jest
# Przebiegi, które mają już kompletny log, są pomijane (można przerwać Ctrl+C i wznowić).
import argparse
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.stdout.reconfigure(encoding='utf-8')
TU = os.path.dirname(os.path.abspath(__file__))
BENCH = os.path.dirname(os.path.dirname(TU))
POGODA = os.path.join(BENCH, 'Pogoda_pomiary_15_minut')
KAT = TU                                   # przy --test: TU/test (żeby nie mieszać z sezonem)

DOMYSLNE_LOK = ['garmisch_partenkirchen', 'ostersund', 'rovaniemi', 'quebec_city', 'harbin']
ALGORYTMY = {
    'norma': 'algorytm_z_normy',
    'obecny': 'fuzzy_ryzyko_najbardziej_agresywny_rls_e_przeszukiwanie_model_crt_zjawiska_kosztcrt',
}
# Te same warunki co uruchom_tylko_crt.sh; obecny algorytm bez żadnych SZYNA_CRT_* = jego ustawienia domyślne.
ENV_WSPOLNE = {
    'PYTHONIOENCODING': 'utf-8', 'SZYNA_KARA_WAGA_SNIEG': '1.0', 'SZYNA_RLS_OKNO': 'calosc',
    'SZYNA_SPRZEZENIE_SNIEGU': '1', 'SZYNA_SNIEG_CHMURY_ZAWSZE': '1', 'SZYNA_KARA_TYLKO_CRT': '1',
    'SZYNA_POSTEP': '1',
}
TEST = False
RE_PROC = re.compile(r'\] +(\d+\.\d+)% \|')


def pelna_nazwa(lok):
    if os.path.exists(os.path.join(POGODA, lok + '.csv')):
        return lok
    for f in sorted(os.listdir(POGODA)):
        if f.startswith(lok + '_') and f.endswith('.csv'):
            return f[:-4]
    sys.exit(f'Nie ma pliku pogody dla "{lok}" w {POGODA}')


def log_kompletny(sciezka):
    if not os.path.exists(sciezka):
        return False
    with open(sciezka, encoding='utf-8', errors='replace') as f:
        return 'rozklad kary:' in f.read()


def postep(sciezka):
    try:
        with open(sciezka, 'rb') as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 600))
            m = RE_PROC.findall(f.read().decode('utf-8', 'replace'))
        return float(m[-1]) if m else 0.0
    except OSError:
        return 0.0


def jeden(zad):
    alg, lok = zad
    log = os.path.join(KAT, 'logi', f'log_{alg}_{lok}.txt')
    env = {k: v for k, v in os.environ.items() if not k.startswith('SZYNA_')}   # bez env z powłoki użytkownika
    env.update(ENV_WSPOLNE)
    env['SZYNA_ALG'] = ALGORYTMY[alg]
    env['SZYNA_RLS_LOKALIZACJA'] = lok
    env['SZYNA_ZAPIS_HIST'] = os.path.join(KAT, 'przebiegi', f'{alg}_{lok}.csv')
    if TEST:
        env['SZYNA_RLS_OKNO'] = 'zimno'; env['SZYNA_RLS_DNI'] = '2'
    with open(log, 'w', encoding='utf-8') as f:
        r = subprocess.run([sys.executable, '-u', os.path.join(BENCH, 'testy', 'porownanie_z_norma.py')],
                           cwd=BENCH, env=env, stdout=f, stderr=subprocess.STDOUT)
    return r.returncode


def pasek(p, szer=40):
    n = int(round(szer * p / 100))
    return '#' * n + '-' * (szer - n)


def fmt_czas(s):
    s = int(s)
    return f'{s // 3600:d}:{s % 3600 // 60:02d}:{s % 60:02d}'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lok', nargs='+', default=DOMYSLNE_LOK)
    ap.add_argument('--rownolegle', type=int, default=4)
    ap.add_argument('--tylko-raport', action='store_true')
    ap.add_argument('--test', action='store_true', help='szybki test: 2 najzimniejsze dni, katalog test/')
    a = ap.parse_args()
    global KAT, TEST
    TEST = a.test
    if TEST:
        KAT = os.path.join(TU, 'test')
    LOGI, HIST = os.path.join(KAT, 'logi'), os.path.join(KAT, 'przebiegi')
    lok = [pelna_nazwa(x) for x in a.lok]
    os.makedirs(LOGI, exist_ok=True)
    os.makedirs(HIST, exist_ok=True)
    with open(os.path.join(KAT, 'lokalizacje.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(lok) + '\n')

    if not a.tylko_raport:
        zad = [(alg, l) for l in lok for alg in ('obecny', 'norma')]     # obecny pierwszy: liczy się dłużej
        gotowe = {z for z in zad if log_kompletny(os.path.join(LOGI, f'log_{z[0]}_{z[1]}.txt'))
                  and os.path.exists(os.path.join(HIST, f'{z[0]}_{z[1]}.csv'))}
        do_zrobienia = [z for z in zad if z not in gotowe]
        print(f'Lokalizacje: {", ".join(lok)}')
        print(f'Przebiegów: {len(zad)} (już gotowe: {len(gotowe)}), naraz: {a.rownolegle}. Ctrl+C przerywa; '
              f'ponowne uruchomienie dokończy brakujące.\n')
        os.system('')                     # włącza kody ANSI w konsoli Windows
        t0 = time.time()
        bledy = []
        with ThreadPoolExecutor(a.rownolegle) as ex:
            fut = {z: ex.submit(jeden, z) for z in do_zrobienia}
            linii = 0
            while True:
                stan = []
                for z in zad:
                    log = os.path.join(LOGI, f'log_{z[0]}_{z[1]}.txt')
                    if z in gotowe:
                        p, s = 100.0, 'gotowe wcześniej'
                    elif fut[z].done():
                        kod = fut[z].result()
                        p, s = (100.0, 'gotowe') if kod == 0 and log_kompletny(log) else (100.0, f'BŁĄD (kod {kod})')
                    elif fut[z].running():
                        p, s = postep(log), 'liczy się'
                    else:
                        p, s = 0.0, 'czeka'
                    stan.append((z, p, s))
                calosc = sum(p for _, p, _ in stan) / len(stan)
                uplyn = time.time() - t0
                zrobione_teraz = sum(p for z, p, _ in stan if z not in gotowe)
                eta = uplyn / zrobione_teraz * (100 * len(do_zrobienia) - zrobione_teraz) if zrobione_teraz > 1 else 0
                wiersze = [f'CAŁOŚĆ [{pasek(calosc)}] {calosc:5.1f}% | upłynęło {fmt_czas(uplyn)} | '
                           f'zostało ok. {fmt_czas(eta) if eta else "?"}', '']
                for (alg, l), p, s in stan:
                    wiersze.append(f'  {alg:7s} {l:34s} [{pasek(p, 25)}] {p:5.1f}%  {s}')
                if linii:
                    sys.stdout.write(f'\x1b[{linii}F')
                sys.stdout.write(''.join(w + '\x1b[K\n' for w in wiersze))
                sys.stdout.flush()
                linii = len(wiersze)
                if all(f.done() for f in fut.values()):
                    break
                time.sleep(2)
            bledy = [z for z in do_zrobienia if fut[z].result() != 0]
        print(f'\nKoniec liczenia po {fmt_czas(time.time() - t0)}.')
        if bledy:
            print('Przebiegi z błędem (zobacz logi w ' + LOGI + '):')
            for alg, l in bledy:
                print(f'  {alg} {l}')

    print('Robię wykresy i Excela...')
    subprocess.run([sys.executable, os.path.join(TU, 'raport.py'), KAT], check=False)


if __name__ == '__main__':
    main()
