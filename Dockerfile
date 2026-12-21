FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/niusha
COPY requirements-runtime.txt requirements-v3.txt ./
RUN python -m pip install --no-cache-dir -r requirements-runtime.txt -r requirements-v3.txt
COPY app/ app/
COPY scripts/ scripts/
COPY static/ static/
USER 10001:10001
CMD ["python", "-m", "scripts.container"]
