# Imagen de BLINDAJE PSA: API con la web de analistas, puente al sandbox y carga.
# Los datos del caso (NDA), el modelo y el estado NO se copian a la imagen: se montan desde el equipo
# (ver servicios con perfil app / evaluacion / carga en docker-compose.yml).

# 1) La web de analistas (React) se compila aparte; a la imagen final solo llega web/dist.
FROM node:22.18.0-bookworm-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# 2) La aplicación Python
FROM python:3.13.7-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    BLINDAJE_CONTENEDOR=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
# Dependencias primero: la capa se reutiliza mientras no cambien los requirements
COPY requirements.txt requirements-infra.txt ./
RUN pip install -r requirements-infra.txt

COPY blindaje ./blindaje
COPY loadtest ./loadtest
COPY config ./config
COPY policies/blindaje.rego ./policies/
COPY --from=web /web/dist ./web/dist

# Usuario sin privilegios; /app/data es donde escriben la bitácora y el estado
RUN useradd --create-home --uid 10001 blindaje && mkdir -p /app/data /app/models && chown -R blindaje /app/data
USER blindaje

EXPOSE 8000
CMD ["uvicorn", "blindaje.api:app", "--host", "0.0.0.0", "--port", "8000"]
