ARG PYTHON_IMAGE=python:3.12-slim-bookworm@sha256:e697c81897302a4c4333bade000d98038fbb21eb064f8ee1fd42d02ebcd9d337
FROM ${PYTHON_IMAGE}

ARG PIP_INDEX_URL=https://package-mirror.liara.ir/repository/pypi/simple
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app TZ=Asia/Tehran
WORKDIR /app
COPY requirements.lock ./
RUN python -m pip install --disable-pip-version-check --no-input --no-cache-dir \
      --require-hashes --index-url "$PIP_INDEX_URL" --timeout 60 --retries 5 \
      -r requirements.lock \
    && groupadd --gid 10001 bank \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin bank \
    && mkdir -p /state \
    && chown 10001:10001 /state
COPY --chown=10001:10001 bank_api ./bank_api
COPY --chown=10001:10001 contracts ./contracts
COPY --chown=10001:10001 standalone ./standalone
COPY --chown=10001:10001 client ./client
COPY --chown=10001:10001 scripts ./scripts
COPY --chown=10001:10001 tests ./tests
USER 10001:10001
EXPOSE 7060
CMD ["python", "-m", "standalone.server"]
