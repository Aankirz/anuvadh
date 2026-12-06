FROM node:24-bookworm-slim AS web
WORKDIR /src
COPY web/package*.json ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi
COPY web/ ./
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r requirements-cloud.txt
COPY server ./server
COPY crm ./crm
COPY data ./data
COPY --from=web /src/out ./web/out
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080
USER 10001
# The same image runs the CRM sandbox when APP_MODULE=crm.main:app (Cloud Run service anuvadh-crm).
CMD ["sh", "-c", "exec uvicorn ${APP_MODULE:-server.app:app} --host 0.0.0.0 --port ${PORT:-8080} --ws-max-size 20000"]
