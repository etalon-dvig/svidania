# Деплой сервиса «Свидания вслепую» (продакшен)

Пошаговая инструкция: как развернуть и обновлять сервис на VPS через git.
Стек — монолит **Django 5.2 + PostgreSQL**, всё работает в **Docker Compose** (Caddy → gunicorn → PostgreSQL + отдельный сервис Telegram-бота).

Ветки: **`main`** — разработка, **`production`** — то, что крутится на сервере. Деплой всегда идёт с ветки `production`.

\---

## 1\. Почему деплой через git, а не «руками»

* **Точная фиксация версии на сервере** — `git log` / `git rev-parse HEAD`.
* **Откат одной командой** — `git checkout <тег/коммит>`.
* **Атомарность** — обновление одной пачкой.
* **История и аудит** — видно, что и зачем менялось.
* **Бэкап** — код не существует только на одной машине.

> Репозиторий приватный: на сервере используется \\\\\\\*\\\\\\\*deploy key\\\\\\\*\\\\\\\* (SSH-ключ только на чтение).

\---

## 2\. Схема деплоя

```
Локально (ветка production):
        git commit → git push origin production
                        ↓
VPS (ветка production):
        git pull origin production → docker compose build → up -d
                        ↓
   Caddy (HTTPS) → web:8000 (gunicorn, 2 воркера) → PostgreSQL
   bot (python manage.py telegram\\\\\\\_bot) → PostgreSQL + Telegram API
```

На хосте живёт только **код из git + файл `.env`** (секреты). Всё остальное — внутри контейнеров.

\---

## 3\. Подготовка сервера (один раз)

ОС: **Ubuntu 22.04 LTS** (или 24.04). На хост ставим только Docker, Compose и Git (подробно — `SERVER\\\\\\\_SETUP.md`):

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo apt-get update \\\\\\\&\\\\\\\& sudo apt-get install -y git
sudo ufw allow OpenSSH \\\\\\\&\\\\\\\& sudo ufw allow 80/tcp \\\\\\\&\\\\\\\& sudo ufw allow 443/tcp \\\\\\\&\\\\\\\& sudo ufw enable
```

Python, PostgreSQL, Caddy, Node.js и Telegram-бот на хост **не ставятся** — они внутри контейнеров.

\---

## 4\. Первый деплой (clone + секреты)

```bash
# 1) заходим на VPS по SSH
ssh user@<IP>

# 2) клонируем репозиторий и переходим на ветку production
sudo mkdir -p /opt/blind \\\\\\\&\\\\\\\& sudo chown $USER /opt/blind
git clone git@github.com:etalon-dvig/svidania.git /opt/blind
cd /opt/blind
git checkout production
```

> Для приватного репозитория заведи на сервере \\\\\\\*\\\\\\\*deploy key\\\\\\\*\\\\\\\* (SSH-ключ только на чтение) и добавь его в настройки репо (Settings → Deploy keys).

**Секреты** кладутся на сервер один раз, в git не попадают (исключены в `.gitignore` и `.dockerignore`):

```bash
cp .env.example .env
nano .env   # полный список и пояснения — в ENV.md
```

Обязательные для прода: `DJANGO\\\\\\\_SECRET\\\\\\\_KEY` (50+ символов), `DOMAIN`, `POSTGRES\\\\\\\_PASSWORD`,
`SMTP\\\\\\\_HOST/SMTP\\\\\\\_USER/SMTP\\\\\\\_API\\\\\\\_KEY`, `TELEGRAM\\\\\\\_BOT\\\\\\\_TOKEN`, `TELEGRAM\\\\\\\_ORGANIZER\\\\\\\_CHAT\\\\\\\_ID`.
`DJANGO\\\\\\\_DEBUG` на проде — `false` (задано принудительно в compose), `PUBLIC\\\\\\\_BASE\\\\\\\_URL=https://<DOMAIN>`.

Перед первым запуском направь **A-запись домена на IP сервера** (иначе Caddy не выпустит сертификат).

\---

## 5\. Сборка и запуск

```bash
cd /opt/blind
docker compose -f docker-compose.prod.yml up -d --build
```

Поднимаются **четыре сервиса** (`docker-compose.prod.yml`):

* `caddy` — HTTPS для `$DOMAIN`, проксирует на `web:8000`.
* `web` — при старте `migrate` + gunicorn (2 воркера) на `:8000`.
* `bot` — `python manage.py telegram\\\\\\\_bot` (long polling) отдельным контейнером.
* `postgres` — БД (healthcheck, данные в томе `pgdata`, наружу не публикуется).

Проверка:

```bash
docker compose -f docker-compose.prod.yml ps          # должно быть 4 сервиса, все up/healthy
docker compose -f docker-compose.prod.yml logs -f web
docker compose -f docker-compose.prod.yml logs -f bot
```

\---

## 6\. Начальные данные (один раз)

```bash
docker compose -f docker-compose.prod.yml exec -T web python manage.py seed
docker compose -f docker-compose.prod.yml exec -T web python manage.py createsuperuser
```

`seed` создаёт: города (Пермь, Москва), 3 заведения с аккаунтами, 20 участников, оферты и
историю встреч. **В проде суперпользователь `admin/admin` НЕ создаётся** — его заводят вручную
через `createsuperuser` (пароль задаётся сам).

\---

## 7\. Фоновые задачи (cron)

Запускаются внутри контейнера, crontab на хосте:

```cron
\\\\\\\* \\\\\\\* \\\\\\\* \\\\\\\* \\\\\\\* cd /opt/blind \\\\\\\&\\\\\\\& docker compose -f docker-compose.prod.yml exec -T web python manage.py close\\\\\\\_due\\\\\\\_meetings
\\\\\\\* \\\\\\\* \\\\\\\* \\\\\\\* \\\\\\\* cd /opt/blind \\\\\\\&\\\\\\\& docker compose -f docker-compose.prod.yml exec -T web python manage.py process\\\\\\\_notifications
```

Telegram-бот в cron **не нужен** — он работает постоянно в контейнере `bot`.

\---

## 8\. Обычный деплой обновлений

```bash
# локально (правки продакшена — на ветке production)
git checkout production
git add . \\\\\\\&\\\\\\\& git commit -m "что изменилось" \\\\\\\&\\\\\\\& git push origin production

# на сервере
cd /opt/blind
git pull origin production
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml logs -f web   # убедиться, что поднялся
```

Обёртка `deploy.sh` на сервере:

```bash
#!/usr/bin/env bash
set -e
cd /opt/blind
git checkout production
git pull origin production
docker compose -f docker-compose.prod.yml up -d --build
```

`migrate` и так выполняется при старте `web` (в `Dockerfile`), явный вызов не нужен.

\---

## 9\. Откат

```bash
cd /opt/blind
git log --oneline            # выбрать нужный коммит/тег
git checkout <тег\\\\\\\_или\\\\\\\_коммит>
docker compose -f docker-compose.prod.yml up -d --build
```

Тегируй релизы (`git tag v1.0.0`) — откат становится «по имени версии».

\---

## 10\. Секреты и `.env`

* `.env` живёт только на сервере, не коммитится (`.gitignore` + `.dockerignore`).
* Сделай **бэкап `.env` отдельно** — это единственное, что не восстановится из репо.
* `POSTGRES\\\\\\\_PASSWORD` сохраняется в томе `pgdata` при первом запуске; менять его позже нельзя без пересоздания тома.
* В проде приложение **не стартует** со слабым `DJANGO\\\\\\\_SECRET\\\\\\\_KEY` (<50 симв.) и с `DJANGO\\\\\\\_ALLOWED\\\\\\\_HOSTS='\\\\\\\*'` — защита в `settings.py`.
* Hardening (`Secure`-куки, HSTS, `SECURE\\\\\\\_SSL\\\\\\\_REDIRECT`, `SECURE\\\\\\\_PROXY\\\\\\\_SSL\\\\\\\_HEADER`) включается автоматически при `DEBUG=false`.
* Порт **5432 наружу не открывать**.
* Полный список переменных — в `ENV.md`.

\---

## 11\. Чек-лист перед продеплоем

* \[ ] `DJANGO\\\\\\\_SECRET\\\\\\\_KEY` — случайная строка 50+ символов.
* \[ ] `DOMAIN` задан, A-запись направлена на IP сервера.
* \[ ] SMTP и Telegram переменные заполнены.
* \[ ] `DJANGO\\\\\\\_DEBUG=false`, `DJANGO\\\\\\\_ALLOWED\\\\\\\_HOSTS=<домен>` (в compose задано).
* \[ ] После `seed` создан суперпользователь через `createsuperuser`.
* \[ ] `docker compose -f docker-compose.prod.yml ps` — все **четыре** сервиса `up` и `healthy`.
* \[ ] Бот отвечает: `/help` в Telegram от имени организатора.

\---

## 12\. Git: аккаунт, remote, свой сервер

**Сам git — локальная программа**, работает без аккаунта и интернета (`init`, `commit`, `log`, `branch`).
`user.name` / `user.email` — просто подпись к коммитам, а не аккаунт.

Аккаунт нужен только для **удалённого репозитория (remote)**:

|Действие|Нужен ли аккаунт|
|-|-|
|`git clone` публичного репо по ссылке|Нет|
|`git clone` приватного репо|Да (логин/токен или SSH-ключ)|
|`git push` в любой репо|Да (всегда авторизация)|

Альтернатива стороннему хостингу — **свой VPS как remote** (без аккаунта на GitHub):

```bash
# на VPS (один раз)
sudo apt-get install -y git
mkdir -p /opt/blind.git \\\\\\\&\\\\\\\& cd /opt/blind.git
git init --bare

# на компьютере
git remote add origin ssh://user@<IP>/opt/blind.git
git push -u origin main
git push -u origin production
```

Дальше на сервере клонируем рабочую копию и обновляем её `git pull` (или настраиваем post-receive hook для автодеплоя).
Здесь роль «авторизации» выполняет обычный SSH-доступ к серверу.

\---

## 13\. Бэкапы

**База данных (PostgreSQL):**

```bash
# разовый дамп
docker compose -f docker-compose.prod.yml exec -T postgres pg\\\\\\\_dump -U blind blind > /opt/backups/blind\\\\\\\_$(date +%F).sql

# ежедневный бэкап по cron (00:30), храним 7 последних
30 0 \\\\\\\* \\\\\\\* \\\\\\\* cd /opt/blind \\\\\\\&\\\\\\\& docker compose -f docker-compose.prod.yml exec -T postgres pg\\\\\\\_dump -U blind blind > /opt/backups/blind\\\\\\\_$(date +\\\\\\\\%F).sql \\\\\\\&\\\\\\\& find /opt/backups -name 'blind\\\\\\\_\\\\\\\*.sql' -mtime +7 -delete
```

**Секреты (`.env`):** скопируй `.env` в надёжное место (парольный менеджер или зашифрованный архив) — это единственное, что нельзя восстановить из репозитория.

**Восстановление БД:**

```bash
cat /opt/backups/blind\\\\\\\_2026-01-01.sql | docker compose -f docker-compose.prod.yml exec -T postgres psql -U blind blind
```

\---

## 14\. Логи и мониторинг

* Приложение пишет в stdout/stderr → доступно через `docker compose logs`:

```bash
  docker compose -f docker-compose.prod.yml logs -f web
  docker compose -f docker-compose.prod.yml logs -f bot
  ```

* Файловые логи `logs/app.log` и `logs/audit.log` живут **внутри контейнера** и теряются при пересоздании (не вынесены в том). Для постоянного хранения — логируй через stdout (docker logging driver) или смонтируй том `./logs:/app/logs`.
* Бизнес-журнал `AuditLog` хранится в БД и доступен в админке организатора — это основной аудит действий.

\---

## 15\. Решение частых проблем

|Симптом|Причина / решение|
|-|-|
|`up` падает на `collectstatic`|в Dockerfile `collectstatic` идёт с `DJANGO\\\\\\\_DEBUG=true`; локально проверь `DJANGO\\\\\\\_DEBUG=true python manage.py collectstatic`|
|Сайт работает, но нет стилей/картинок|не выполнен `collectstatic` — пересобери: `up -d --build`|
|Caddy не выпускает сертификат|проверь A-запись домена на IP и открытый порт 443|
|Бот не отвечает на команды|`docker compose logs bot`; проверь `TELEGRAM\\\\\\\_BOT\\\\\\\_TOKEN` и `TELEGRAM\\\\\\\_ORGANIZER\\\\\\\_CHAT\\\\\\\_ID`|
|«DJANGO\_SECRET\_KEY не задан…» при старте|задай ключ 50+ символов в `.env` (см. `ENV.md`)|
|«DJANGO\_ALLOWED\_HOSTS не должен быть "\*"»|задай `DOMAIN` / `DJANGO\\\\\\\_ALLOWED\\\\\\\_HOSTS`|

\---

## 16\. Производительность (когда трафик вырастет)

* **Статика**: сейчас отдаётся самим Django (`static()` в `config/urls.py`). При росте трафика подключи **WhiteNoise** или отдавай `staticfiles/` через Caddy/nginx.
* **Gunicorn**: `--workers 2` — увеличь до `2×CPU+1` и/или добавь `--threads`.
* Добавь мониторинг (uptime-проверка, Sentry для ошибок) и алерты.

