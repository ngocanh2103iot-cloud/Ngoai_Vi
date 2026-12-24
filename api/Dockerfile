FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN useradd --create-home edge
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION
COPY api.py commands.yaml ota.yaml ./
EXPOSE 8000
USER edge 
CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000"]