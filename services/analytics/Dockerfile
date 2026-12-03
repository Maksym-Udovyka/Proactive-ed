FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Сначала зависимости: слой кэшируется, пока requirements.txt не меняется
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# Запуск без root
RUN useradd --create-home --uid 1000 appuser
USER appuser

EXPOSE 8004

CMD ["python", "-m", "app.main"]