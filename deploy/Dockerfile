FROM node:22-alpine AS vue
WORKDIR /src
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM nginx:stable-alpine AS web
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=vue /src/dist/ /usr/share/nginx/html/

FROM python:3.12-slim-bookworm AS api
WORKDIR /app
ENV PYTHONPATH=/app/backend PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements.txt backend/
RUN pip install --no-cache-dir -r backend/requirements.txt gunicorn==23.0.0 \
    && install -d -o 10001 -g 10001 /data/files
COPY alembic.ini ./
COPY migrations/ migrations/
COPY backend/mvstudy/ backend/mvstudy/
COPY deploy/demo.py deploy/volume.py ./
USER 10001:10001
CMD ["gunicorn", "-b", "0.0.0.0:8000", "--threads", "4", "--timeout", "90", "mvstudy.app:create_app()"]

FROM api AS worker
USER root
RUN apt-get update && apt-get install -y --no-install-recommends fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r backend/mvstudy/domains/experiments/requirements-worker.txt \
    && python -c "import cv2; from PIL import ImageFont; ImageFont.truetype('NotoSansCJK-Regular.ttc', 14)"
USER 10001:10001
CMD ["python", "-m", "mvstudy.domains.experiments.worker"]
