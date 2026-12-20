# Подготовка сервера (только установка, без деплоя)

ОС: **Ubuntu 22.04 LTS** (или 24.04) — на Timeweb берётся готовая.

## 1. Что установить на хост

Всё приложение работает в Docker, поэтому на сам сервер ставим только **Docker**, **Git** и **файрвол**. Больше ничего.

```bash
# 1) Docker Engine + Docker Compose v2
curl -fsSL https://get.docker.com | sudo sh

# 2) Git — для получения кода
sudo apt-get update && sudo apt-get install -y git

# 3) UFW — файрвол (рекомендую)
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

Проверка установки:

```bash
docker --version
docker compose version
```

## 2. Что ставить НЕ нужно

PostgreSQL, Caddy, Node.js, pnpm и сами приложения — **на хост не ставятся**.
Они живут внутри Docker-контейнеров (поднимутся автоматически на этапе деплоя).

## 3. Сеть (панель Timeweb)

Открыть порты:

- **22** — SSH
- **80** — HTTP
- **443** — HTTPS

Порт **5432** (PostgreSQL) наружу **не открывать** — он используется только внутри сервера.

## 4. Домен

- A-запись домена → IP-адрес сервера.
