FROM python:3.11-slim
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
RUN useradd --create-home --groups dialout edge
COPY reader.py .
USER edge
CMD ["python","-u","reader.py"]