FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    ansible \
    curl \
    iputils-ping \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN chmod +x handlers/*.sh handlers/*.py target_web/ctl.sh target_web/server.py

EXPOSE 5050 8081

CMD ["python", "app.py"]
