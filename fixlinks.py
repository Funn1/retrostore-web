#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fixlinks.py — превращает облачные ссылки в apps.json в прямые ссылки на скачивание.

Как пользоваться:
  1. В apps.json вставь ссылку «поделиться» в поле debUrl нужной записи
     (Google Drive, Яндекс.Диск, Dropbox, OneDrive — или уже прямую).
  2. Запусти:  python fixlinks.py <путь к apps.json> [--check]
     --check — дополнительно проверить каждую ссылку запросом
     (статус, Content-Type, размер).
  3. Скрипт перезапишет debUrl прямыми ссылками. Ссылки «поделиться»
     не трогает, прямые не трогает. Перед изменением делает бэкап.

Нюансы облаков:
  - Google Drive: прямая ссылка постоянная. Если --check показывает
    text/html — файл слишком большой и Google просит подтверждение,
    попробуй перезалить или используй другой хостинг.
  - Яндекс.Диск: прямая ссылка живёт примерно сутки. Перед публикацией
    каталога запусти скрипт заново, чтобы ссылки обновились.
  - Dropbox: постоянная, ?dl=1 отдаёт файл напрямую.
  - OneDrive: постоянная.
"""
import json, sys, re, base64, os, shutil, urllib.parse, urllib.request

UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) RetroStoreFix/1.0'}

# ------------------------------------------------------------ распознавание ---

_RE_GDRIVE = (
    re.compile(r'drive\.google\.com/file/d/([\w-]+)'),
    re.compile(r'drive\.google\.com/(?:open|uc)\?(?:[^\s]*&)?id=([\w-]+)'),
)

def direct_gdrive(link):
    for rx in _RE_GDRIVE:
        m = rx.search(link)
        if m:
            return ('https://drive.google.com/uc?export=download&confirm=t&id='
                    + m.group(1))
    return None

def direct_dropbox(link):
    if 'dropbox.com' not in link:
        return None
    if 'dl=0' in link:
        return link.replace('dl=0', 'dl=1')
    if 'dl=' in link:
        return link
    return link + ('&' if '?' in link else '?') + 'dl=1'

def direct_onedrive(link):
    if '1drv.ms' not in link and 'onedrive.live.com' not in link:
        return None
    enc = base64.urlsafe_b64encode(link.encode()).decode().rstrip('=')
    return 'https://api.onedrive.com/v1.0/shares/u!' + enc + '/root/content'

def direct_yandex(link):
    """Яндекс.Диск: запрашивает короткоживущую прямую ссылку через API."""
    if not ('yadi.sk' in link or 'disk.yandex' in link or 'yandex.ru/disk' in link):
        return None
    api = ('https://cloud-api.yandex.net/v1/disk/public/resources/download'
           '?public_key=' + urllib.parse.quote(link, safe=''))
    try:
        req = urllib.request.Request(api, headers=UA)
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r).get('href')
    except Exception as e:
        print(f'  [Я.Диск] не удалось получить ссылку: {e!r}')
        return None

CONVERTERS = [direct_gdrive, direct_yandex, direct_dropbox, direct_onedrive]

def looks_direct(url):
    """Похоже на прямую ссылку на файл (ipa/deb) — конвертировать не надо."""
    path = urllib.parse.urlparse(url).path.lower()
    return path.endswith(('.ipa', '.deb'))

# ------------------------------------------------------------ проверка ---

def check_url(url):
    """HEAD-запрос: статус, Content-Type, Content-Length."""
    try:
        req = urllib.request.Request(url, method='HEAD', headers=UA)
        with urllib.request.urlopen(req, timeout=20) as r:
            ctype = r.headers.get('Content-Type', '?')
            clen = r.headers.get('Content-Length')
            return r.status, ctype, clen
    except Exception as e:
        return 0, f'ошибка: {e!r}', None

# ------------------------------------------------------------ main ---

def main():
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(1)
    json_path = os.path.expanduser(sys.argv[1])
    do_check = '--check' in sys.argv

    if not os.path.isfile(json_path):
        print(f'ОШИБКА: файл не найден: {json_path}'); sys.exit(1)

    with open(json_path, 'r', encoding='utf-8') as f:
        apps = json.load(f)
    if not apps:
        print('apps.json пуст'); sys.exit(1)

    backup = json_path + '.bak'
    shutil.copy2(json_path, backup)
    print(f'Бэкап: {backup}\n' + '=' * 60)

    changed = 0
    for a in apps:
        name = a.get('name', '?')
        url = (a.get('debUrl') or '').strip()
        if not url:
            print(f'{name}: debUrl пуст — вставь ссылку, потом запусти снова')
            continue

        direct = None
        if looks_direct(url):
            print(f'{name}: уже прямая — не трогаю')
        else:
            for conv in CONVERTERS:
                direct = conv(url)
                if direct:
                    break
            if direct:
                a['debUrl'] = direct
                changed += 1
                print(f'{name}: {url}  ->  {direct}')
            else:
                print(f'{name}: облако не распознано, ссылка осталась: {url}')
        url_final = a.get('debUrl', '')

        if do_check and url_final:
            status, ctype, clen = check_url(url_final)
            size = (f'{int(clen)/1048576:.1f} МБ' if clen and clen.isdigit()
                    else '?')
            print(f'   проверка: HTTP {status}, {ctype}, {size}')
            if status == 200 and 'text/html' in ctype:
                print('   ВНИМАНИЕ: отдаётся страница, а не файл —'
                      ' скачивание в приложении может не сработать')

    if changed:
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(apps, f, ensure_ascii=False, indent=2)
        print('=' * 60)
        print(f'Исправлено ссылок: {changed}. Записи в json перезаписаны.')
    else:
        print('=' * 60)
        print('Новых ссылок нет — json не менялся.')

if __name__ == '__main__':
    main()
