FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
RUN useradd --create-home --groups dialout edge
COPY reader.py .
ENV SERIAL_PORT=/dev/ttyUSB0 BAUD=115200
USER edge
CMD ["python","-u","reader.py"]