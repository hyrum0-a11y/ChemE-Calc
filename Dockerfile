FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY chemecalc ./chemecalc
COPY app ./app

# The database lives in /data, a named Docker volume (see docker-compose.yml), so it
# survives rebuilds. The directory is created here so the volume is owned by appuser.
RUN useradd --system --no-create-home appuser && mkdir /data && chown appuser /data
ENV DATABASE_URL=sqlite:////data/cheme.db
VOLUME /data
USER appuser

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
