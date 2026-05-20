# License Monitor MVP v4

Минимальный веб-реестр лицензий для внутреннего использования: FastAPI + SQLite + HTML + Excel.

## Что добавлено в v4 после v2/v3

1. Поиск по продукту, объекту, поставщику, договору и комментарию.
2. Фильтры по статусу, ответственному, категории и источнику.
3. Карточка лицензии `/licenses/{id}` с редактированием и паспортом записи.
4. Категории: `software`, `ssl`, `domain`, `support`, `contract`, `subscription`, `hardware`, `other`.
5. История изменений: создание, обновление полей, автообновление статуса.
6. Email-уведомления через SMTP: `jobs/notify_email.py`.
7. API/metrics для мониторинга: `/api/monitoring/summary` и `/metrics`.

## Быстрый запуск без Docker

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Открыть:

```text
http://127.0.0.1:8000/
```

## Запуск в Docker

```bash
cp .env.example .env
docker compose up -d --build
```

## Основные URL

```text
/                         главная страница
/licenses/{id}            карточка лицензии
/history                  история изменений
/export.xlsx              выгрузка Excel
/import.xlsx              загрузка Excel
/api/licenses             JSON со списком лицензий
/api/monitoring/summary   summary для мониторинга/уведомлений
/metrics                  простые метрики в text/plain
/health                   healthcheck
```

## Excel

Экспорт создаёт файл со всеми колонками. Импорт добавляет новые строки и не удаляет существующие записи.

Обязательные поля для импорта:

```text
Продукт
Дата окончания
```

Остальные поля необязательны.

## Важный нюанс по базе

SQLite-файл создаётся автоматически. Если ты уже запускал старую v2 и хочешь попробовать v3 на тех же данных, лучше сделать бэкап базы и запустить v3 на новой базе, потому что в v3 добавлены новые колонки и таблица истории.

## Email-уведомления

В v4 вместо Telegram добавлен SMTP-скрипт:

```bash
python jobs/notify_email.py
```

Он берёт проблемные лицензии из:

```text
http://127.0.0.1:8000/api/monitoring/summary
```

И отправляет письмо на адреса из `SMTP_TO`.

Пример `.env`:

```env
LICENSE_MONITOR_URL=http://127.0.0.1:8000
SMTP_HOST=smtp.company.local
SMTP_PORT=587
SMTP_FROM=license-monitor@company.local
SMTP_TO=admin@company.local,it@company.local
SMTP_USER=license-monitor@company.local
SMTP_PASSWORD=secret
SMTP_STARTTLS=true
SMTP_SSL=false
```

Для корпоративного SMTP без авторизации оставь `SMTP_USER` и `SMTP_PASSWORD` пустыми.

Пример cron на ежедневную отправку в 09:00:

```cron
0 9 * * * cd /opt/license_monitor && . .venv/bin/activate && python jobs/notify_email.py >> /var/log/license-monitor-email.log 2>&1
```


## Отличие от v3

Telegram-заготовка заменена на email-уведомления через SMTP. Остальная логика v3 сохранена: поиск, фильтры, карточка лицензии, история изменений, API и `/metrics`.
