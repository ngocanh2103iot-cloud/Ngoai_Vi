# logger: ghi số liệu ra CSV

Subscribe `sensor/+`, ghi thêm vào `data/sensor.csv`, tạo header nếu file mới. Tin không phải JSON
hoặc có trường `hb` (heartbeat) bị bỏ qua.

```
time,dev,data
2026-12-24T01:20:52,esp-dht,"{""seq"":4,""temp"":26.7,""hum"":72.0,""ts"":""..."",""port"":""ttyUSB0""}"
```

## Dockerfile

`python:3.11-slim`, chỉ thêm paho-mqtt, chạy bằng user `edge` (uid 1000).

## Khối compose

- `./data:/data`: CSV nằm trên Pi, không mất khi xóa container. Thư mục phải cho uid 1000 ghi.
- `/etc/localtime`: cột `time` theo giờ địa phương.
- Biến môi trường: `MQTT_HOST`, `MQTT_PORT`, `TOPIC_DATA` (`sensor/+`), `CSV_PATH` (`/data/sensor.csv`).

## Chạy thử

```bash
docker compose exec mosquitto mosquitto_pub -t sensor/esp-test -m '{"dev":"esp-test","x":1}'
tail -1 data/sensor.csv
```

## Quyết định thiết kế

- Số liệu nằm gọn trong một cột JSON nên cảm biến mới không làm đổi cấu trúc file.
- Cột `dev` lấy từ topic, vì tên trong topic đã được reader xử lý trùng và thiếu tên.
- File không tự xoay vòng; cột giữ nguyên như 1.x nên ghi tiếp được vào file cũ.
