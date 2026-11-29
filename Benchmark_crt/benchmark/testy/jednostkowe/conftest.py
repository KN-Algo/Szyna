# Wspólna konfiguracja dla testów jednostkowych (pytest).
#
# Katalog testy/jednostkowe/ jest CELOWO oddzielony od testy/test_*.py - te
# drugie to samodzielne skrypty symulacyjne uruchamiane ręcznie (python
# testy/test_wszystkie_rownolegle.py, sterowanie zmiennymi SZYNA_*), a nie testy
# pytest. Wrzucenie obu do jednego worka sprawiłoby, że pytest próbowałby
# zbierać i uruchamiać wielogodzinne przebiegi benchmarku.
#
# Zakres pytest jest zawężony do tego katalogu przez pytest.ini w katalogu
# benchmark/ (testpaths).

import os
import sys

BENCHMARK_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))

for sciezka in (BENCHMARK_DIR,
                os.path.join(BENCHMARK_DIR, 'Algorytmy'),
                os.path.join(BENCHMARK_DIR, 'Model_sniegu_SnowClim')):
    if sciezka not in sys.path:
        sys.path.insert(0, sciezka)
