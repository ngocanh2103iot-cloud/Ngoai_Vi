# api: cổng nhận lệnh

Nhận lệnh từ HTTP và từ Cloud (`cloud/cmd`), kiểm tra bằng cùng một model, gửi xuống `cmd/<dev>`.

| Endpoint | |
|---|---|
| `POST /cmd` | `{"dev":"esp-dht","cmd":"led","value":1}` → 200; lệnh sai 422; thiết bị offline 409 |
| `GET /devices` | `[{"dev":"esp-dht","status":"online"}]` |
| `GET /health` | trạng thái kết nối MQTT |

Lệnh sai hoặc thiết bị offline từ Cloud thì ghi log `TỪ CHỐI`. Trả 200 nghĩa là lệnh đã đưa cho broker;
ESP đã thực hiện hay chưa thì xem `ack/<dev>`.

## Thêm lệnh

Sửa [`commands.yaml`](commands.yaml) rồi `docker compose up -d --build api`. Kiểu `int` dùng `min`, `max`;
kiểu `str` dùng `max_len`. Mọi tham số khai báo đều bắt buộc, tham số lạ bị từ chối. File khai sai thì
api dừng ngay khi khởi động.

## Dockerfile

`python:3.11-slim`, FastAPI + uvicorn + paho-mqtt + pyyaml, copy cả `commands.yaml`, chạy bằng user `edge`.

## Khối compose

- `ports: 8000:8000`: mở ra mạng LAN và **không có xác thực**.
- Biến môi trường: `MQTT_HOST`, `MQTT_PORT`, `TOPIC_CLOUD` (`cloud/cmd`).

## Chạy thử

```bash
curl localhost:8000/devices
curl localhost:8000/cmd -H 'content-type: application/json' -d '{"dev":"esp-dht","cmd":"led","value":1}'
```

## Quyết định thiết kế

- Thiết bị online khi cả `status/<dev>` và `status/gateway` đều là `online`.
- So kiểu nghiêm ngặt: `"1"` và `true` không được nhận thay cho `1`.
- `commands.yaml` là danh sách chung: api không biết ESP nào hỗ trợ lệnh nào.
