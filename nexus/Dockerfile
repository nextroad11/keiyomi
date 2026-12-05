# リポジトリの一番上から:  docker build -f nexus/Dockerfile .
FROM python:3.12-slim
WORKDIR /app
COPY nexus/requirements.txt nexus/requirements.txt
RUN pip install --no-cache-dir -r nexus/requirements.txt
COPY nexus/ nexus/
COPY scraper/crypt.py scraper/crypt.py
# NEXUS_LINK_TOKEN と APP_PASS は実行環境の環境変数で渡す（ここには書かない）
ENV PYTHONUNBUFFERED=1
CMD ["python", "nexus/app.py"]
