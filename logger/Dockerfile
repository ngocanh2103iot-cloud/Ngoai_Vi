FROM python:3.11-slim 
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt 
RUN useradd --create-home edge
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION
COPY logger.py .
USER edge
CMD ["python","-u","logger.py"]