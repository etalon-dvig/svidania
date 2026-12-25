FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# На этапе сборки .env нет — запускаем collectstatic в dev-режиме,
# чтобы не срабатывали прод-проверки (SECRET_KEY / ALLOWED_HOSTS).
RUN DJANGO_DEBUG=true python manage.py collectstatic --noinput

EXPOSE 8000

# --timeout 60: SMTP-попытка (EMAIL_TIMEOUT) + Telegram-fallback не должны
# упираться в дефолтные 30 с gunicorn — иначе worker убивается, а клиент
# получает 500 вместо нормального ответа.
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 2 --timeout 60"]
