FROM python:3.12-slim AS stage
WORKDIR /src
COPY . .
RUN python tools/build_public_runtime.py --output /export

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHON_DOTENV_DISABLED=1 \
    HOME=/state FOXCHASE_GEX_CONFIG_DIR=/state/config FOXCHASE_GEX_DATA_DIR=/state/archive
WORKDIR /srv
COPY --from=stage /export/runtime/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt 'Flask>=3.1,<4' 'waitress>=3.0.2,<4' && \
    install -d -m 0700 -o 10001 -g 10001 /state /state/config /state/archive
COPY --from=stage /export/runtime/gex_client ./gex_client
COPY --from=stage /export/runtime/LICENSE /src/docker/start.py ./
USER 10001:10001
ENTRYPOINT ["python", "start.py"]
CMD ["dashboard"]
