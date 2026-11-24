FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 STUDIO_DATA=/tmp/aivid
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg espeak-ng ca-certificates && rm -rf /var/lib/apt/lists/* && useradd -m -u 10001 studio
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py studio.py storage.py ./
COPY static ./static
USER studio
EXPOSE 10000
CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1"]
