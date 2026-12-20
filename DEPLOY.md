# Деплой сервиса «Свидания вслепую» (MVP)

Пошаговая инструкция: как развернуть и обновлять сервис на VPS через git.
Стек — монолит **Django 5 + PostgreSQL**, всё работает в **Docker Compose** (Caddy → gunicorn → PostgreSQL).

---

## 1. Почему деплой через git, а не «руками»

- **Точная фиксация версии на сервере** — `git log` / `git rev-parse HEAD`.
- **Откат одной командой** — `git checkout <тег/коммит>`.
- **Атомарность** — обновление одной пачкой, а не «догрузил половину файлов».
- **История и аудит** — видно, что и зачем менялось.
- **Бэкап** — код не существует только на одной машине.

Деплой руками (scp/rsync/FTP) допустим только на совсем мелких проектах; здесь он не нужен.

> **Репозиторий заводим сразу**, до первого деплоя. Журнал изменений: веди осмысленные сообщения коммитов с первого дня; `CHANGELOG.md` заводи, когда появятся релизы/теги (формат [Keep a Changelog](https://keepachangelog.com/)).

---

## 2. Схема деплоя

```
Локально:  git commit → git push
                 ↓
VPS:        git pull → docker compose build → up -d
                 ↓
          Caddy (HTTPS) → gunicorn:8000 → PostgreSQL
```

На хосте живёт только **код из git + файл `.env`** (секреты). Всё остальное — внутри контейнеров.

---

## 3. Подготовка сервера (один раз)

ОС: **Ubuntu 22.04 LTS** (или 24.04). На хост ставим только Docker, Compose и Git (см. `SERVER_SETUP.md`):

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo apt-get update && sudo apt-get install -y git
sudo ufw allow OpenSSH && sudo ufw allow 80/tcp && sudo ufw allow 443/tcp && sudo ufw enable
```

Python, PostgreSQL, Caddy, Node.js на хост **не ставятся** — они внутри контейнеров.

---

## 4. Первый деплой (clone + секреты)

```bash
# 1) заходим на VPS по SSH
ssh user@<IP>

# 2) клонируем репозиторий
sudo mkdir -p /opt/blind && sudo chown $USER /opt/blind
git clone git@github.com:<ты>/<репо>.git /opt/blind
cd /opt/blind
```

> Приватный репозиторий — заведи на сервере **deploy key** (SSH-ключ только на чтение) и добавь его в настройки репо.

**Секреты** кладутся на сервер один раз, в git не попадают (уже исключены в `.gitignore` и `.dockerignore`):

```bash
cp .env.example .env
nano .env   # DJANGO_SECRET_KEY, POSTGRES_PASSWORD, DOMAIN,
            # SMTP_HOST/SMTP_USER/SMTP_API_KEY, CAPTCHA_SERVER_KEY,
            # TELEGRAM_BOT_TOKEN, TELEGRAM_ORGANIZER_CHAT_ID
```

`DOMAIN` обязателен — он используется в `DJANGO_ALLOWED_HOSTS` и в Caddy для HTTPS.
Перед первым запуском направь **A-запись домена на IP сервера** (иначе Caddy не выпустит сертификат).

---

## 5. Сборка и запуск

```bash
cd /opt/blind
docker compose -f docker-compose.prod.yml up -d --build
```

Что происходит (уже прописано в `Dockerfile` и `docker-compose.prod.yml`):

- Собирается образ: зависимости → копирование кода → `collectstatic`.
- Контейнер `web` при старте автоматически выполняет `migrate`, затем gunicorn (2 воркера) на `:8000`.
- `postgres` поднимается первым (healthcheck), данные в томе `pgdata`.
- `caddy` сам получает HTTPS-сертификат для `$DOMAIN` и проксирует на `web:8000`.

Проверка:

```bash
docker compose -f docker-compose.prod.yml logs -f web
docker compose -f docker-compose.prod.yml ps
```

---

## 6. Начальные данные (один раз)

```bash
docker compose -f docker-compose.prod.yml exec -T web python manage.py seed
docker compose -f docker-compose.prod.yml exec -T web python manage.py changepassword admin
```

`seed` создаёт города, тестовое заведение, оферты и учётку `admin/admin`.
**Обязательно смени `admin/admin`** — на проде это критично.

---

## 7. Фоновые задачи (cron)

Запускаются внутри контейнера, crontab на хосте:

```cron
* * * * * cd /opt/blind && docker compose -f docker-compose.prod.yml exec -T web python manage.py close_due_meetings
* * * * * cd /opt/blind && docker compose -f docker-compose.prod.yml exec -T web python manage.py process_notifications
```

---

## 8. Обычный деплой обновлений

```bash
# локально
git add . && git commit -m "что изменилось" && git push

# на сервере
cd /opt/blind
git pull
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml logs -f web   # убедиться, что поднялся
```

Обёртка `deploy.sh` на сервере:

```bash
#!/usr/bin/env bash
set -e
cd /opt/blind
git pull
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml exec -T web python manage.py migrate --noinput
```

`migrate` и так идёт в `CMD`, но явный вызов не помешает — идемпотентен.

---

## 9. Откат

```bash
cd /opt/blind
git log --oneline            # выбрать нужный коммит/тег
git checkout <тег_или_коммит>
docker compose -f docker-compose.prod.yml up -d --build
```

Тегируй релизы (`git tag v1.0.0`) — откат становится «по имени версии».

---

## 10. Секреты и `.env`

- `.env` живёт только на сервере, не коммитится (`.gitignore` + `.dockerignore`).
- Сделай **бэкап `.env` отдельно** — это единственное, что не восстановится из репо.
- `POSTGRES_PASSWORD` сохраняется в томе `pgdata` при первом запуске. Если поменять его в `.env` позже — Postgres не подхватит (нужно пересоздавать том).
- `DJANGO_DEBUG` на проде — `false` (в `docker-compose.prod.yml` задано принудительно).
- Порт **5432 наружу не открывать** (в prod-файле postgres наружу не публикуется).

---

## 11. Чек-лист перед продеплоем

- [ ] `DJANGO_SECRET_KEY` — случайная строка 50+ символов.
- [ ] `DOMAIN` задан, A-запись направлена на IP сервера.
- [ ] SMTP и Telegram переменные заполнены.
- [ ] `admin/admin` сменён после `seed`.
- [ ] В `.dockerignore` добавлены `node_modules` и `.tmp` (не нужны для Django-образа).
- [ ] `docker compose -f docker-compose.prod.yml ps` — все три сервиса `up` и `healthy`.

---

## 12. Git: аккаунт, remote, свой сервер

**Сам git — локальная программа**, работает без аккаунта и интернета (`init`, `commit`, `log`, `branch`).
`user.name` / `user.email` — просто подпись к коммитам, а не аккаунт.

Аккаунт нужен только для **удалённого репозитория (remote)**:

| Действие | Нужен ли аккаунт |
|---|---|
| `git clone` публичного репо по ссылке | Нет |
| `git clone` приватного репо | Да (логин/токен или SSH-ключ) |
| `git push` в любой репо | Да (всегда авторизация) |

Альтернатива стороннему хостингу — **свой VPS как remote** (без аккаунта на GitHub):

```bash
# на VPS (один раз)
sudo apt-get install -y git
mkdir -p /opt/blind.git && cd /opt/blind.git
git init --bare

# на компьютере
git remote add origin ssh://user@<IP>/opt/blind.git
git push -u origin main
```

Дальше на сервере клонируем рабочую копию и обновляем её `git pull` (или настраиваем post-receive hook для автодеплоя).
Здесь роль «авторизации» выполняет обычный SSH-доступ к серверу.
