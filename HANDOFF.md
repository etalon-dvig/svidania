# Передача на деплой — «Свидания вслепую»

Памятка для того, кто разворачивает проект на сервере. Содержит всё необходимое: что нужно получить от владельца, и пошаговый порядок деплоя.

\---

## 1\. О проекте

* Сервис очных знакомств: **Django 5.2 + PostgreSQL**, Docker Compose (Caddy → gunicorn → PostgreSQL + отдельный контейнер Telegram-бота).
* Репозиторий (приватный): `https://github.com/etalon-dvig/svidania`
* **Ветка для деплоя: `production`** (в `main` — разработка).

\---

## 2\. Что получить от владельца проекта

### Доступ

* \[ ] Доступ к репозиторию (collaborator) или SSH deploy key.
* \[ ] VPS: IP, логин (`root` или пользователь), SSH-доступ (ключ/пароль). Если сервера нет — заказать (Ubuntu 22.04/24.04).
* \[ ] Домен и доступ к DNS (или IP сервера, чтобы владелец сам поставил A-запись).

### Секреты (только владелец знает эти значения)

|Переменная|Кто создаёт|
|-|-|
|`TELEGRAM\\\\\\\_BOT\\\\\\\_TOKEN`|владелец (токен бота от @BotFather)|
|`TELEGRAM\\\\\\\_ORGANIZER\\\\\\\_CHAT\\\\\\\_ID`|владелец (его chat\_id, узнать у @userinfobot)|
|`SMTP\\\\\\\_HOST`, `SMTP\\\\\\\_USER`, `SMTP\\\\\\\_API\\\\\\\_KEY` (или `SMTP\\\\\\\_PASS`)|владелец (Яндекс, «пароль приложения»)|
|`EMAIL\\\\\\\_FROM`|владелец (адрес отправителя)|
|`DJANGO\\\\\\\_SECRET\\\\\\\_KEY`|**сгенерировать самому** (50+ символов)|
|`POSTGRES\\\\\\\_PASSWORD`|**сгенерировать самому**|

> Локальный `.env` владельца НЕ использовать — там dev-настройки (`DEBUG=true`).

\---

## 3\. Порядок деплоя



sudo "команда" : выполнить от имени суперпользователя

chmod 755 файл / chmod +x script.sh — изменить права или сделать исполняемым

chown user:group файл — сменить владельца и группу

df -h — свободное место на дисках.

du -sh \* — размер папок в текущем каталоге



pwd : сведения о рабочей директории

ls -la \~/.ssh : выводит содержимое директории

ps, ps -e : просмотр выполняющихся процессов

cat \~/.ssh/config : вывести файл

ssh -vT git@github.com :



1. **Подготовить сервер** (Docker, Git, UFW) — подробно в `SERVER\\\\\\\_SETUP.md`:

```bash
   curl -fsSL https://get.docker.com | sudo sh
   sudo apt-get update \\\\\\\&\\\\\\\& sudo apt-get install -y git
   sudo ufw allow OpenSSH \\\\\\\&\\\\\\\& sudo ufw allow 80/tcp \\\\\\\&\\\\\\\& sudo ufw allow 443/tcp \\\\\\\&\\\\\\\& sudo ufw enable
   ```

mkdir -p \~/.ssh \&\& chmod 700 \~/.ssh



cat > \~/.ssh/config <<'EOF'

Host github.com

&#x20;   HostName github.com

&#x20;   User git

&#x20;   IdentityFile /root/.ssh/svidania\_deploy

&#x20;   IdentitiesOnly yes

EOF



chmod 600 \~/.ssh/config

cat \~/.ssh/config



2. **Клонировать репозиторий и перейти на ветку `production`:**

```bash
   sudo mkdir -p /opt/blind \\\\\\\&\\\\\\\& sudo chown $USER /opt/blind
   git clone git@github.com:etalon-dvig/svidania.git /opt/blind
   cd /opt/blind
   git checkout production
   ```

3. **Создать `.env`** из шаблона и заполнить (пояснения — в `ENV.md`):

```bash
   cp .env.example .env
   nano .env
   ```

Обязательные: `DJANGO\\\\\\\_SECRET\\\\\\\_KEY` (50+), `DOMAIN`, `POSTGRES\\\\\\\_PASSWORD`, SMTP, Telegram.
`DJANGO\\\\\\\_DEBUG` на проде — `false` (в compose задано принудительно).

4. **Настроить DNS**: A-запись домена → IP сервера (иначе Caddy не выпустит сертификат).
5. **Сборка и запуск:**

```bash
   cd /opt/blind
   docker compose -f docker-compose.prod.yml up -d --build
   ```

6. **Начальные данные (один раз):**

```bash
   docker compose -f docker-compose.prod.yml exec -T web python manage.py seed
   docker compose -f docker-compose.prod.yml exec -T web python manage.py createsuperuser
   ```

7. **Cron** (на хосте) — закрытие встреч и доотправка уведомлений (см. `DEPLOY.md`).

\---

## 4\. Проверка после деплоя

* \[ ] `docker compose -f docker-compose.prod.yml ps` — **4 сервиса** up/healthy (`caddy`, `web`, `bot`, `postgres`).
* \[ ] `curl -I https://<домен>/` → `200`.
* \[ ] `curl -I https://<домен>/static/assets/app-dates.css` → `200` (статика отдаётся).
* \[ ] В Telegram отправить боту `/help` — отвечает списком команд.
* \[ ] `docker compose -f docker-compose.prod.yml logs --tail 50 web` — нет критичных ошибок.
* \[ ] Админка `/admin/` открывается, вход созданным суперпользователем.

\---

## 5\. Полезные команды

|Действие|Команда|
|-|-|
|Обновить на сервере|`git pull origin production \\\\\\\&\\\\\\\& docker compose -f docker-compose.prod.yml up -d --build`|
|Логи веб|`docker compose -f docker-compose.prod.yml logs -f web`|
|Логи бота|`docker compose -f docker-compose.prod.yml logs -f bot`|
|Бэкап БД|`docker compose -f docker-compose.prod.yml exec -T postgres pg\\\\\\\_dump -U blind blind > blind\\\\\\\_$(date +%F).sql`|
|Откат|`git checkout <тег> \\\\\\\&\\\\\\\& docker compose -f docker-compose.prod.yml up -d --build`|

\---

## 6\. Ссылки на документацию в репозитории

* `DEPLOY.md` — полный деплой, бэкапы, решение проблем.
* `SERVER\\\\\\\_SETUP.md` — подготовка сервера.
* `ENV.md` — все переменные окружения.
* `GIT.md` — ветки `main`/`production`.

