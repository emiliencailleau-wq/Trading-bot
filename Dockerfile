FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements-crypto.txt requirements-desk.txt ./
RUN pip install --no-cache-dir -r requirements-desk.txt
COPY crypto/ crypto/
COPY desk/ desk/
RUN useradd -m bot && mkdir -p /app/data && chown bot /app/data
USER bot

HEALTHCHECK --interval=2m --timeout=20s --start-period=5m CMD python -m crypto.health
CMD ["python", "-m", "crypto.bot"]
