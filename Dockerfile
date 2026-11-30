FROM python:3.12-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libgdal36 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
ARG REQUIREMENTS_FILE=base.txt
COPY requirements/ /tmp/requirements/
RUN python -m pip install --no-cache-dir --requirement "/tmp/requirements/${REQUIREMENTS_FILE}"

RUN groupadd --system medcycle \
    && useradd --system --gid medcycle --create-home --home-dir /home/medcycle medcycle
COPY --chown=medcycle:medcycle . /app
RUN mkdir -p /app/staticfiles /app/media && chown -R medcycle:medcycle /app/staticfiles /app/media

USER medcycle
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
  CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/health/live/', timeout=2)"

CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--access-logfile", "-", "--error-logfile", "-"]
