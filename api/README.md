# api: cổng nhận lệnh

Nhận lệnh từ HTTP và từ Cloud (`cloud/cmd`), kiểm tra bằng cùng một model, gửi xuống `cmd/<dev>`.

| Endpoint | |
|---|---|
| `POST /cmd` | `{"dev":"esp-dht","cmd":"led","value":1}` → 200; lệnh sai 422; thiết bị offline 409 |
| `POST /ota` | `{"dev":"quoc-dht","version":"1.1"}` → 202; xem [OTA](#ota) |
| `GET /devices` | `[{"dev":"esp-dht","status":"online"}]` |
| `GET /health` | `{"version":"2.6","mqtt_connected":true}` |

Lệnh sai hoặc thiết bị offline từ Cloud thì ghi log `TỪ CHỐI`. Trả 200 nghĩa là lệnh đã đưa cho broker;
ESP đã thực hiện hay chưa thì xem `ack/<dev>`.

## Thêm lệnh

Sửa [`commands.yaml`](commands.yaml) rồi `docker compose up -d --build api` để thử. File nằm
trong image nên muốn đưa lên thiết bị phải [phát hành phiên bản mới](../README.md#phát-hành-phiên-bản). File có ba cấp: thiết bị → lệnh →
tham số.

```yaml
esp-lcd:
  text:
    line:  {type: int, min: 0, max: 1}
    value: {type: str, max_len: 16, ascii: true}
  clear: {}
```

- `int`: `min`, `max`. `str`: `max_len`, `ascii` (`true` = chỉ ký tự 0x20-0x7E).
- Mọi tham số khai báo đều bắt buộc, tham số lạ bị từ chối.
- Thiết bị không có trong file, hoặc lệnh không thuộc thiết bị đó → 422.
- File thiếu, sai cú pháp hoặc khai sai quy tắc: api vẫn chạy, ghi log `LỖI commands.yaml` và từ chối
  **mọi** lệnh.
- Danh sách lệnh (hoặc lỗi) được publish lên [`meta/commands`](../docs/protocol.md#metacommands) cho dashboard web.

## OTA

Cập nhật firmware ESP từ release của repo này ([docs/ota.md](../docs/ota.md)). Từ Cloud: `{"dev":"...","ota":"1.1"}` vào
`cloud/cmd`. [`ota.yaml`](ota.yaml) cố định gốc URL và khai thiết bị nào thuộc project nào; người gửi không đưa URL
vào được.

| Mã | Khi nào |
|---|---|
| 202 | đã giao cho reader và flasher; kết quả xem `ack/<dev>` |
| 404 | không có bản phát hành đó |
| 409 | thiết bị offline hoặc đang OTA |
| 422 | sai định dạng, `ota.yaml` không khai thiết bị, manifest hỏng hoặc của thiết bị khác |
| 502 / 503 | không tải được từ GitHub / chưa nối được broker |

## Dockerfile

`python:3.11-slim`, FastAPI + uvicorn + paho-mqtt + pyyaml, copy cả `commands.yaml` và `ota.yaml`, chạy bằng user `edge`.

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
- Kiểm tra lệnh trước, trạng thái sau: lệnh sai tới thiết bị offline trả 422, không phải 409.
