FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core tzdata ca-certificates && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir "Pillow>=11,<14"
WORKDIR /app
COPY events.py weather.py ./
COPY faces faces
CMD ["python", "-u", "weather.py"]
