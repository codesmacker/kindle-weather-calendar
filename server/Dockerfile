FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core tzdata ca-certificates \
    && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir Pillow==13.0.0
WORKDIR /app
COPY assets ./assets
COPY weather.py termine_web.py station_common.py ./
CMD ["python","-u","weather.py"]
