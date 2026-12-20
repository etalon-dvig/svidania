# Свидания вслепую — MVP

Сервис очных знакомств проекта «Эталон Движ»: приложение подбирает случайную пару, участники согласуют заведение и время, встреча подтверждается исходом, а участия списываются с баланса. Заведения работают в отдельном кабинете, выдают приветственные коктейли и получают уведомления в Telegram.

**Стек:** Python / Django 5.2 + PostgreSQL, админка организатора — Django Admin, кабинет заведения и PWA участника — на серверных шаблонах + service worker.

## Страницы

| URL | Что это |
|---|---|
| `/` | Главная (постер, «Доверься случаю», радио-блок) |
| `/meetings/` | Свидания: управление встречей и история |
| `/account/` | Анкета и баланс: анкета, контакты, баланс |
| `/offer/` | Оферты (публичная и для заведений) из БД |
| `/contacts/` | Контакты организаторов |
| `/partner/` | Заявка от заведения |
| `/login/`, `/register/`, `/verify/` | Вход / регистрация участника по email+паролю / подтверждение кода |
| `/password-reset/`, `/password-reset/verify/` | Восстановление пароля участника |
| `/venue/login/` | Отдельный вход для заведения (email+пароль) |
| `/venue/` | Кабинет заведения: «бронирования сегодня», «история», «настройки» |
| `/admin/` | Админка организатора |

## Структура

- `config/` — настройки Django, кэш, логирование, автозапуск Telegram-бота в WSGI.
- `accounts/` — участники, заведения и организатор (роли), вход по email+паролю, регистрация по email+коду, сброс пароля, контакты.
- `core/` — города, заведения (часы работы, часовой пояс, закрытые слоты, аккаунт), заявки от заведений (`VenueApplication`), оферты (`Offer`), кабинет заведения, утилиты часовых поясов.
- `meetings/` — подбор пары, брони, исходы, неявки, оценки, коктейли, блокировки, очередь.
- `ledger/` — пакеты/участия/баланс.
- `support/` — обращения, сигналы угрозы, уведомления (email/Telegram), журнал (`AuditLog`), Telegram-бот.
- `domain/` — чистая доменная логика (матрица исходов, машина состояний, совместимость, окна времени).
- `tests/` — тесты доменной логики и Django-тесты сервисов.
- `static/` — PWA (manifest, service worker) и статика.

## Локальный запуск

```bash
# 1. Окружение
python -m venv .venv
# Windows: .venv\Scripts\activate   Linux/macOS: source .venv/bin/activate

# 2. Зависимости
pip install -r requirements.txt

# 3. Настройки
copy .env.example .env   # заполнить секреты (см. ENV.md)

# 4. База данных (PostgreSQL)
docker compose up -d

# 5. Миграции + начальные данные
python manage.py migrate
python manage.py seed
```

Сайт участника: `http://127.0.0.1:8000/`, кабинет заведения: `http://127.0.0.1:8000/venue/login/`, админка организатора: `http://127.0.0.1:8000/admin/`.

> Быстрый запуск **без PostgreSQL** (SQLite в файле):
> ```powershell
> $env:USE_SQLITE='true'
> $env:DJANGO_DEBUG='true'
> python manage.py migrate
> python manage.py seed
> python manage.py runserver
> ```

### Начальные данные (`manage.py seed`)

- Города: **Пермь**, **Москва**; оферты; суперпользователь `admin/admin`.
- Три заведения с входом в кабинет (пароль `1234567890`):
  - «Пельменная» — `test1@t.t` (Пермь);
  - «Рэсторан» — `test2@t.t` (Пермь);
  - «макдоналдс» — `test3@t.t` (Москва).
- 20 участников `user1@user.test` … `user20@user.test` (пароль `1234567890`) с заполненными анкетами (реальные имена) в Перми и 20 встречами на балансе.
- История: по 10 бронирований на каждое пермское заведение с разными исходами (состоявшиеся, неявка одного, «никто не пришёл», отменённые).
- 9 активных встреч по Перми (начало в последние 20–50 минут).

## Почта и Telegram

- **Email**: код подтверждения (регистрация/сброс пароля) и письмо с паролем заведению — через SMTP Яндекса (`SMTP_HOST`, `SMTP_USER`, `SMTP_API_KEY`). Если почта недоступна — код/пароль уходит организатору в Telegram.
- **Telegram-бот** (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_ORGANIZER_CHAT_ID`):
  - автозапускается вместе с сервером (в проде отключён `TELEGRAM_BOT_AUTOSTART=false`); можно запустить отдельно `python manage.py telegram_bot`;
  - организатор: `/reg_venue email название город` — регистрирует заведение (пароль всегда приходит организатору в Telegram + письмо на email), `/help`, `/accounts`, `/topup_meet`, `/topup_money`;
  - заведение: `/auth email пароль` — привязывает Telegram к кабинету для уведомлений.

Описание всех переменных — в `ENV.md`.

## Фоновые задачи (cron)

```cron
* * * * * cd /path/to/project && .venv/bin/python manage.py close_due_meetings
* * * * * cd /path/to/project && .venv/bin/python manage.py process_notifications
```

`process_notifications` нужен как fallback/retry для уведомлений.

## Логирование

- **Технические логи** — консоль + ротация файлов в `logs/` (`app.log`, `audit.log`); уровень через `DJANGO_LOG_LEVEL` (по умолчанию `INFO`).
- **Бизнес-журнал** — модель `AuditLog` (админка организатора): все значимые события (жизненный цикл встреч, коктейли, списания, блокировки, входы, действия заведения) через `support.audit.audit(...)` и дублируются в `logs/audit.log`.

## Проверка

```bash
python tests/test_domain.py     # доменная логика (матрица исходов, машина состояний, окна, совместимость)
python manage.py test tests     # Django-тесты сервисов (закрытие встречи, списание, неявка, отмена/обоюдная отмена)
python manage.py check          # системные проверки Django
```

## Боевой запуск

`docker compose -f docker-compose.prod.yml up -d --build` (Caddy + gunicorn + PostgreSQL). См. `.env.example` и `SERVER_SETUP.md`.

## PWA

manifest и service worker лежат в `static/`. Для полной устанавливаемости добавь иконки `static/icons/icon-192.png` и `static/icons/icon-512.png` и пропиши их в `static/manifest.json`.
