# Локальная проверка «Перекрёстка»

GitHub-hosted и другие дата-центровые IP могут получать от сайта X5 страницу «Проблемы со связью». Для проверки с обычного подключения запустите тот же сценарий на своём компьютере.

## Windows (PowerShell)

Из корневой папки репозитория:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-collector.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m collector.perekrestok_probe --headed
```

## macOS / Linux

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-collector.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python -m collector.perekrestok_probe --headed
```

Откроется обычное видимое окно Chromium. Сценарий попробует выбрать адрес **Москва, Строгинский бульвар, 1** и проверить, открылся ли каталог. Он сохраняет только технический статус, результат выбора адреса и количество видимых контейнеров карточек. Названия товаров, цены, скидки, тексты сайта и снимки страниц не записываются. Авторизация не выполняется. CAPTCHA, ограничения сайта и защитные механизмы не обходятся.

Технический результат записывается в `probe-artifacts/report.json`.

Это диагностический запуск, не регулярный сбор цен. Если сайт продолжит возвращать 403 с обычного подключения, автоматизация останавливается; подмену IP и ротацию прокси сценарий не использует.
