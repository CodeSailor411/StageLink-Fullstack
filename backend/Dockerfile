FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt requirements-pdf.txt ./
RUN pip install -r requirements.txt

COPY . .
RUN useradd -m app && mkdir -p /data && chown app /data
USER app

# Mount a persistent volume on /data, otherwise the database is lost on every deploy.
ENV DB_PATH=/data/internships.db PORT=8000 TRUST_PROXY=1
EXPOSE 8000

# One worker: the crawl status and rate limiter live in memory. Threads handle concurrency.
CMD ["sh", "-c", "gunicorn -w 1 --threads 4 -b 0.0.0.0:${PORT} wsgi:app"]
