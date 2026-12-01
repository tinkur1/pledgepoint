# PledgePoint Edu: one image for every deployment (Afrihost, AWS or a school's own server).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 pledgepoint

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
# Static files are collected at build time (no secrets needed for that step).
RUN DJANGO_SECRET_KEY=build-only python manage.py collectstatic --noinput \
    && mkdir -p /data/media && chown -R pledgepoint:pledgepoint /app /data

USER pledgepoint
ENV MEDIA_ROOT=/data/media
EXPOSE 8000
ENTRYPOINT ["/app/deploy/entrypoint.sh"]
CMD ["gunicorn", "pledgepoint.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "120", "--access-logfile", "-"]
