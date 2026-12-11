FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
ARG APP
COPY shared ./shared
COPY ${APP}/backend ./${APP}/backend
ENV PYTHONUNBUFFERED=1
USER 10001
