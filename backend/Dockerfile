FROM python:3.13-slim

WORKDIR /code

COPY pyproject.toml ./
COPY app/ ./app/

RUN pip install --no-cache-dir .

COPY alembic.ini ./
COPY migrations/ ./migrations/

EXPOSE 8000

CMD ["sh", "-ec", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
