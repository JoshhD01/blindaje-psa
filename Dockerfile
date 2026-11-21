# Imagen de BLINDAJE PSA: API, consola, puente al sandbox y carga (D1-11).
# Los datos del caso (NDA), el modelo y el estado NO se copian a la imagen: se montan desde el equipo
# (ver servicios con perfil app / evaluacion / carga en docker-compose.yml).
FROM python:3.13.7-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
# Dependencias primero: la capa se reutiliza mientras no cambien los requirements
COPY requirements.txt requirements-infra.txt ./
RUN pip install -r requirements-infra.txt

COPY blindaje ./blindaje
COPY console ./console
COPY loadtest ./loadtest
COPY config ./config
COPY policies/blindaje.rego ./policies/
COPY .streamlit ./.streamlit

# Usuario sin privilegios; /app/data es donde escriben la bitácora y el estado
RUN useradd --create-home --uid 10001 blindaje && mkdir -p /app/data /app/models && chown -R blindaje /app/data
USER blindaje

EXPOSE 8000 8501
CMD ["uvicorn", "blindaje.api:app", "--host", "0.0.0.0", "--port", "8000"]
