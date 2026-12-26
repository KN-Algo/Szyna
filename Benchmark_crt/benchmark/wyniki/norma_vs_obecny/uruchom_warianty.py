# wyniki/norma_vs_obecny/uruchom_warianty.py
# (2026-12-24) Pełny sezon dla wariantów włączanych zmiennymi środowiskowymi, te same warunki co uruchom.py.
# Użycie: python uruchom_warianty.py "norma_ch obecny_ch rosa_ch" [lok1 lok2 ...]    (domyślnie 5 lokalizacji)
# Wyniki: warianty/log_<wariant>_<lok>.txt i warianty/<wariant>_<lok>.csv; zestawienie: zestawienie_warianty.py
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import uruchom as u

KAT = os.path.join(u.TU, 'warianty')
CH = {'SZYNA_SNIEG_PADA_CHMURY': '1'}            # symulator: noc z opadem = pełne zachmurzenie
ROSA = {**CH, 'SZYNA_SNIEG_OTOCZENIE': 'rosa'}   # sterownik: poprawiony bilans licznika śniegu
WARIANTY = {
    'norma_ch': ('norma', CH),
    'obecny_ch': ('obecny', CH),
    'rosa_ch': ('obecny', ROSA),
    'ogon_ch': ('obecny', {**ROSA, 'SZYNA_CRT_OGON_BUDZET': '0.01'}),   # + kończenie grzania przed ociepleniem
}


def jeden(z):
    war, lok = z
    log, csv = os.path.join(KAT, f'log_{war}_{lok}.txt'), os.path.join(KAT, f'{war}_{lok}.csv')
    if u.log_kompletny(log) and os.path.exists(csv):
        return
    alg, dod = WARIANTY[war]
    env = {k: v for k, v in os.environ.items() if not k.startswith('SZYNA_')}
    env.update(u.ENV_WSPOLNE, **dod, SZYNA_ALG=u.ALGORYTMY[alg], SZYNA_RLS_LOKALIZACJA=lok, SZYNA_ZAPIS_HIST=csv)
    with open(log, 'w', encoding='utf-8') as f:
        r = subprocess.run([sys.executable, '-u', os.path.join(u.BENCH, 'testy', 'porownanie_z_norma.py')],
                           cwd=u.BENCH, env=env, stdout=f, stderr=subprocess.STDOUT)
    print(war, lok, 'gotowe' if r.returncode == 0 else f'BŁĄD {r.returncode}', flush=True)


if __name__ == '__main__':
    os.makedirs(KAT, exist_ok=True)
    war = sys.argv[1].split()
    lok = [u.pelna_nazwa(x) for x in (sys.argv[2:] or u.DOMYSLNE_LOK)]
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(jeden, [(w, l) for w in war for l in lok]))
    print('KONIEC')
