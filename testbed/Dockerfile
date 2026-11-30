# One image for all four services and for the experiment runner.
FROM python:3.11-slim

WORKDIR /app
RUN pip install --no-cache-dir aiohttp==3.9.5 matplotlib==3.8.4

COPY service/ /app/service/
COPY runner/ /app/runner/

ENV PYTHONUNBUFFERED=1
