#!/usr/bin/env python3
"""Перевірка кроку «Журнал тестів коміту збирача» у zbirka.yml і erdr.yml без мережі (аудит ЄДРСР № 31, 49).

Автор: В'ячеслав Плескач. Версія 1.0 (21.12.2026; рецензія раунду 3, № 49: перенесено check_ci.py аудитора з архіву
EDRSR_R3_fixes.zip і додано очікування незавершених тестів).

Крок кожного процесу виконується в bash (-e -o pipefail, як у GitHub) з підміною curl: відповідь API — з файлів
vidpovid_N.json за порядком опитувань (далі — остання). Перевіряється:
  - фільтр запуску: успіх лише для «Тести edrsr.py» саме цього SHA, testy.yml, гілки main, події push чи
    workflow_dispatch, найновішого запуску; невдача, скасування, чужий SHA, інший процес чи гілка — зупинка (код 1, ::error::);
  - очікування: незавершені тести, запуск, якого ще немає, і збій API — повтор опитування; тести завершилися (чи запуск
    з'явився) під час очікування — збірка йде; не підтверджено до кінця очікування — зупинка після CHEKATY_HV + 1 опитувань;
  - типові межі в процесі: спільний ліміт 20 хв, пауза 60 с, тайм-аут кроку не менший за очікування.
Для швидкості тут EDRSR_TESTY_CHEKATY_HV=3 і EDRSR_TESTY_PAUZA_S=0.

Код виходу: 0 — усе гаразд; 1 — є невдалі випадки. Запуск: python3 -I .github/perevirka_ci_testiv.py [корінь репозиторію]
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

KROK = 'Журнал тестів коміту збирача'
CHEKATY = 3
RUN = dict(name='Тести edrsr.py', path='.github/workflows/testy.yml', head_sha='abc', head_branch='main', event='push',
           status='completed', conclusion='success', id=1, html_url='https://example.org/1')
TRYVAIE = dict(RUN, status='in_progress', conclusion=None)
# (назва, відповіді API за опитуваннями — None: API не відповів, очікуваний код, очікувана кількість опитувань)
VYPADKY = [
    ('успіх', [[RUN]], 0, 1),
    ('ручний запуск', [[dict(RUN,event='workflow_dispatch')]], 0, 1),
    ('тайм-аут тестів', [[dict(RUN,conclusion='timed_out')]], 1, 1),
    ('новіша помилка', [[dict(RUN,id=2,conclusion='failure'),RUN]], 1, 1),
    ('порожньо', [[]], 1, CHEKATY + 1),
    ('чужий SHA', [[dict(RUN, head_sha='def')]], 1, CHEKATY + 1),
    ('інший процес', [[dict(RUN, path='other')]], 1, CHEKATY + 1),
    ('інша гілка', [[dict(RUN, head_branch='dev')]], 1, CHEKATY + 1),
    ('pull_request не рахується', [[dict(RUN, event='pull_request')]], 1, CHEKATY + 1),
    ('новий запуск триває', [[RUN, dict(TRYVAIE, id=2)]], 1, CHEKATY + 1),
    ('скасовано', [[dict(RUN, conclusion='cancelled')]], 1, 1),
    ('помилка', [[dict(RUN, conclusion='failure')]], 1, 1),
    ('немає відповіді', [None], 1, CHEKATY + 1),
    ('тести завершилися під час очікування', [[TRYVAIE], [TRYVAIE], [RUN]], 0, 3),
    ('тести впали під час очікування', [[TRYVAIE], [dict(RUN, conclusion='failure')]], 1, 2),
    ('запуск з\'явився під час очікування', [[], [TRYVAIE], [RUN]], 0, 3),
    ('API відновився під час очікування', [None, [RUN]], 0, 2),
]


def krok(proces):
    dani = yaml.safe_load(proces.read_text(encoding='utf-8'))
    kroky = [k for robota in dani['jobs'].values() for k in robota.get('steps', []) if k.get('name', '').startswith(KROK)]
    if len(kroky) != 1:
        raise SystemExit(f'{proces.name}: крок «{KROK}» знайдено {len(kroky)} разів')
    return kroky[0]


def zapusk(kod, vidpovidi, teka):
    for f in Path(teka).glob('vidpovid_*'):
        f.unlink()
    for i, v in enumerate(vidpovidi):
        (Path(teka) / f'vidpovid_{i}').write_text('' if v is None else json.dumps(dict(workflow_runs=v)), encoding='utf-8')
    (Path(teka) / 'lichba').write_text('0')
    zaglushka = ('curl() { n=$(cat lichba); echo $((n + 1)) > lichba; f=vidpovid_$n; '
                 f'[ -f "$f" ] || f=vidpovid_{len(vidpovidi) - 1}; '
                 'if [ -s "$f" ]; then cat "$f"; else return 22; fi; }\n')
    env = dict(PATH=os.environ['PATH'], GITHUB_ENV=os.path.join(teka, 'env'), SHA='abc', GH_TOKEN='',
               EDRSR_TESTY_CHEKATY_HV=str(CHEKATY), EDRSR_TESTY_PAUZA_S='0')
    r = subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', zaglushka + kod], env=env, cwd=teka,
                       capture_output=True, text=True)
    return r, int((Path(teka) / 'lichba').read_text())


def check_clock(code, folder, mode):
    """Модель часу, без мережі. Дві секунди до кінця після першого опитування."""
    clock = "clock_s() { python3 -c 'import time; print(int(time.monotonic()))'; }"
    assert clock in code
    code = code.replace(clock, 'clock_s() { cat now; }')
    root = Path(folder)
    (root/'now').write_text('0')
    (root/'env').write_text('')
    (root/'calls').write_text('')
    (root/'ok').write_text(json.dumps(dict(workflow_runs=[RUN])))
    stub = """
curl() {
  echo "$@" >> calls
  case "$MODE" in
    late) echo 1201 > now; cat ok ;;
    slow) echo 1198 > now; echo '{"workflow_runs":[]}' ;;
    partial) cat ok; return 28 ;;
    narrow) if [ "$(cat now)" = 0 ]; then echo 1138 > now; echo '{"workflow_runs":[]}'; else cat ok; fi ;;
  esac
}
sleep() { echo "wait $1" >> calls; echo $(( $(cat now) + $1 )) > now; }
"""
    env = dict(PATH=os.environ['PATH'], GITHUB_ENV=str(root/'env'), SHA='abc', GH_TOKEN='', MODE=mode)
    r = subprocess.run(['bash','-e','-o','pipefail','-c',stub+code],cwd=root,env=env,
                       capture_output=True,text=True,timeout=15)
    calls = (root/'calls').read_text().splitlines()
    if not calls or '--max-time 30 ' not in calls[0]:
        return False
    if mode == 'narrow':
        return r.returncode == 0 and len(calls)==3 and '--max-time 2 ' in calls[-1]
    if mode == 'slow' and calls[1:] != ['wait 2']:
        return False
    return r.returncode == 1 and '::error::' in r.stdout and 'success' not in (root/'env').read_text()


def main():
    korin = Path(sys.argv[1] if len(sys.argv) > 1 else '.')
    nevdachi = 0
    with tempfile.TemporaryDirectory() as teka:
        for nazva in ('zbirka', 'erdr'):
            k = krok(korin / '.github' / 'workflows' / f'{nazva}.yml')
            kod = k['run']
            meji = (re.search(r'EDRSR_TESTY_CHEKATY_HV:-(\d+)', kod), re.search(r'EDRSR_TESTY_PAUZA_S:-(\d+)', kod))
            ok = (all(meji) and int(meji[0].group(1)) == 20 and int(meji[1].group(1)) == 60
                  and int(k.get('timeout-minutes') or 0) >= 21)
            print(nazva, 'типові межі очікування (20 × 60 с, тайм-аут кроку)', 'PASS' if ok else 'FAIL')
            nevdachi += not ok
            for mode in ('late', 'slow', 'partial', 'narrow'):
                ok = check_clock(kod, teka, mode)
                print(nazva, mode, 'PASS' if ok else 'FAIL')
                nevdachi += not ok
            for tytul, vidpovidi, kod_ochik, opytuvan in VYPADKY:
                r, n = zapusk(kod, vidpovidi, teka)
                ok = (r.returncode == kod_ochik and n == opytuvan
                      and (kod_ochik == 0 or '::error::' in r.stdout))
                print(nazva, tytul, 'PASS' if ok else f'FAIL (код {r.returncode}, опитувань {n})')
                if not ok:
                    nevdachi += 1
                    print(r.stdout[-800:], r.stderr[-800:], sep='\n')
    print(f'Невдалих випадків: {nevdachi}')
    return 1 if nevdachi else 0


if __name__ == '__main__':
    sys.exit(main())
