FROM python:3.11-slim

WORKDIR /app

# System deps required by py-clob-client (eth crypto libs)
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc g++ libssl-dev libffi-dev && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Logs volume — trade history persists across container restarts
VOLUME ["/app/logs"]

# Local dashboard port
EXPOSE 8080

CMD ["python", "main.py"]
