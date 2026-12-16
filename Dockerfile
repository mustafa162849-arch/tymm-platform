# Çok aşamalı: önce ön yüz derlenir, sonra yalnız gerekli dosyalarla çalışma imajı oluşur.
FROM node:22-slim AS web
WORKDIR /w
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY db ./db
RUN pip install -e '.[serve,llm]' && useradd --system --uid 10001 tymm && mkdir /data && chown tymm /data
COPY --from=web /w/dist /app/web
USER tymm
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"
CMD ["python", "-m", "tymm.deploy"]
