#!/usr/bin/env python3
"""Перевірка процесів GitHub Actions перед тим, як вони щось зберуть чи опублікують.

Автор: В'ячеслав Плескач. Версія 1.0 (20.12.2026).

Для кожного файла .github/workflows/*.yml:
  - файл має розбиратися як YAML;
  - кожен крок `run` з оболонкою bash/sh перевіряється `bash -n` (синтаксис без виконання);
  - крок з оболонкою python перевіряється compile() (теж без виконання).
Вирази `${{ … }}` перед перевіркою замінюються заглушкою, бо GitHub підставляє їх до запуску оболонки.

Код виходу: 0 — усе гаразд; 1 — знайдено помилки (перелік — у виводі).
Запуск: python3 -I .github/perevirka_procesiv.py [тека з процесами]
"""
import glob
import os
import re
import subprocess
import sys
import tempfile

import yaml

VYRAZ = re.compile(r'\$\{\{.*?\}\}', re.S)


def obolonka(krok, robota, proces):
    sh = krok.get('shell')
    for dzherelo in (robota, proces):
        sh = sh or (((dzherelo or {}).get('defaults') or {}).get('run') or {}).get('shell')
    return str(sh).split()[0] if sh else 'bash'


def perevir_bash(kod):
    with tempfile.NamedTemporaryFile('w', suffix='.sh', delete=False, encoding='utf-8') as f:
        f.write(kod)
        shliakh = f.name
    try:
        r = subprocess.run(['bash', '-n', shliakh], capture_output=True, text=True)
        return r.returncode == 0, r.stderr.replace(shliakh, 'крок').strip()
    finally:
        os.unlink(shliakh)


def perevir_python(kod):
    try:
        compile(kod, 'крок', 'exec')
        return True, ''
    except SyntaxError as e:
        return False, f'{e.msg}, рядок {e.lineno}'


def main():
    teka = sys.argv[1] if len(sys.argv) > 1 else '.github/workflows'
    faily = sorted(glob.glob(os.path.join(teka, '*.yml')) + glob.glob(os.path.join(teka, '*.yaml')))
    if not faily:
        print(f'У {teka} немає файлів процесів')
        return 1
    pomylky, krokiv = [], 0
    for fl in faily:
        try:
            with open(fl, encoding='utf-8') as f:
                proces = yaml.safe_load(f)
        except yaml.YAMLError as e:
            pomylky.append(f'{fl}: не розбирається як YAML: {e}')
            continue
        for nazva_r, robota in ((proces or {}).get('jobs') or {}).items():
            for i, krok in enumerate((robota or {}).get('steps') or [], 1):
                if 'run' not in krok:
                    continue
                krokiv += 1
                nazva = krok.get('name') or f'крок {i}'
                kod = VYRAZ.sub('ZAGLUSHKA', str(krok['run']))
                sh = obolonka(krok, robota, proces)
                if sh in ('bash', 'sh'):
                    ok, tekst = perevir_bash(kod)
                elif sh.startswith('python'):
                    ok, tekst = perevir_python(kod)
                else:
                    print(f'{fl} / {nazva_r} / {nazva}: оболонку «{sh}» не перевіряю')
                    continue
                if not ok:
                    pomylky.append(f'{fl} / {nazva_r} / {nazva}: {tekst}')
    print(f'Файлів процесів: {len(faily)}, кроків з командами: {krokiv}, помилок: {len(pomylky)}')
    for p in pomylky:
        print('ПОМИЛКА', p)
    return 1 if pomylky else 0


if __name__ == '__main__':
    sys.exit(main())
