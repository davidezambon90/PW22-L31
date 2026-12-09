FROM python:3.12.14-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --no-create-home --user-group --uid 10001 museo \
    && install -d -o museo -g museo /data

COPY --chown=museo:museo museodigitale/ ./museodigitale/
USER museo

EXPOSE 8080
CMD ["sh", "-c", "flask --app museodigitale init-db && exec flask --app museodigitale run --host 0.0.0.0 --port 8080"]
