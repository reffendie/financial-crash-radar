FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
# Same UID/GID as k8s/api.yaml; /data is pre-owned so a fresh named volume is writable.
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid 10001 --create-home app \
    && mkdir -p /data && chown app:app /data
USER 10001:10001
ENV DATABASE_URL=sqlite:////data/crash_radar.db
VOLUME ["/data"]
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
