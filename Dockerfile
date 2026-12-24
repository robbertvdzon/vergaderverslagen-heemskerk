FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir faster-whisper==1.2.1
ENV PYTHONUNBUFFERED=1 HOME=/data HF_HUB_DISABLE_XET=1 OMP_NUM_THREADS=2
WORKDIR /app
COPY app.py .
USER 1001
CMD ["python", "app.py"]
