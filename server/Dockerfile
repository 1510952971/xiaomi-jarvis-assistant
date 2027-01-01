FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 18790 jarvis \
    && useradd --uid 18790 --gid 18790 --no-create-home jarvis \
    && install -d -o jarvis -g jarvis /app/data
COPY app ./app

USER jarvis
VOLUME ["/app/data"]
EXPOSE 18790
CMD ["python", "-m", "app.main"]
