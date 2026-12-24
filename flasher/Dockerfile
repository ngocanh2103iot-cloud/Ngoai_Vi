# esptool cần cffi, arm/v7 không có wheel dựng sẵn: biên dịch ở tầng này để image cuối không chứa gcc
FROM python:3.11-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev libffi-dev
COPY requirements.txt .
RUN pip wheel --no-cache-dir -w /wheels -r requirements.txt

FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN --mount=type=bind,from=build,source=/wheels,target=/wheels \
    pip install --no-cache-dir --no-index --find-links /wheels -r requirements.txt
RUN useradd --create-home edge
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION
COPY flasher.py .
USER edge
CMD ["python", "-u", "flasher.py"]
