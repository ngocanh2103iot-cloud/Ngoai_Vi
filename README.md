# Ngoai_Vi: gateway cảm biến ESP trên Raspberry Pi 4

Cắm một ESP gửi đúng [giao thức](docs/protocol.md) qua USB là hệ thống tự nhận, không sửa cấu hình,
không khởi động lại.

```
ESP ─USB─ reader ─ sensor/<dev>, ack/<dev>, status/<dev> → mosquitto ─ sensor/# → EMQX Cloud
ESP ─USB─ reader ← cmd/<dev> ─ api ← POST /cmd  |  cloud/cmd ← EMQX Cloud
                                logger ← sensor/+ → data/sensor.csv
```

| Service | Việc |
|---|---|
| `mosquitto` | broker nội bộ `127.0.0.1:1883`, bridge lên EMQX Cloud |
| [`reader`](reader/README.md) | quét cổng, đọc nhiều ESP, chuyển lệnh xuống đúng ESP |
| [`logger`](logger/README.md) | ghi CSV |
| [`api`](api/README.md) | kiểm tra và gửi lệnh (HTTP cổng 8000 và Cloud) |

## Chạy

Cần có `mosquitto/bridge.conf` (chứa mật khẩu, không nằm trong git). Nếu thiếu, Docker sẽ tạo một
*thư mục* trùng tên và broker không chạy đúng.

```bash
docker compose up -d --build
docker compose logs -f reader
curl localhost:8000/devices
```

## Nâng cấp từ 1.x (breaking changes)

- Topic số liệu `sensor/data` → `sensor/<dev>`. Bridge `sensor/#` không cần sửa, nhưng rule hay
  dashboard trên Cloud đang nghe `sensor/data` phải đổi sang `sensor/+`.
- Topic lệnh `cmd/esp` → `cmd/<dev>`.
- Lệnh qua `POST /cmd` và `cloud/cmd` phải có `dev`, và đúng kiểu (`"1"` không còn được nhận thay `1`).
- Firmware phải gửi `dev` trong mọi dòng.
- Reader bỏ `SERIAL_PORT`, `TOPIC_DATA`, `TOPIC_CMD` và tham số dòng lệnh; không còn cần `/dev/ttyESP`.
- `READER_TAG` mặc định là `2.0`. Nếu trên Pi đang đặt `READER_TAG=1.x` (trong `.env` hoặc shell) thì
  phải đổi, vì image 1.x không hiểu cấu hình compose mới.

## Kiểm thử không cần phần cứng

Unit test:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
```

Cả stack với 2 ESP giả lập. Mỗi lệnh `fake_esp` chạy ở một terminal và in ra đường dẫn cổng:

```bash
python3 tools/fake_esp.py --dev esp-dht     # ví dụ in ra /dev/pts/5
python3 tools/fake_esp.py --dev esp-imu     # ví dụ in ra /dev/pts/6
EXTRA_PORTS=/dev/pts/5,/dev/pts/6 docker compose up -d --build
```

Nếu chỉ thử trên laptop, tạo `mosquitto/bridge.conf` rỗng để không đẩy dữ liệu giả lên Cloud.

```bash
# theo dõi mọi topic
docker compose exec mosquitto mosquitto_sub -v -t 'status/#' -t 'sensor/#' -t 'ack/#' -t 'cmd/#'

post() { curl -s -w ' [%{http_code}]\n' localhost:8000/cmd -H 'content-type: application/json' -d "$1"; }
post '{"dev":"esp-dht","cmd":"led","value":1}'    # 200, chỉ cửa sổ esp-dht in ra lệnh
post '{"dev":"esp-dht","cmd":"led","value":7}'    # 422
post '{"dev":"esp-la","cmd":"clear"}'             # 409

# giống lệnh tới từ Cloud
docker compose exec mosquitto mosquitto_pub -t cloud/cmd -m '{"dev":"esp-imu","cmd":"clear"}'
docker compose logs api
cut -d, -f2 data/sensor.csv | sort | uniq -c      # có dòng của cả hai thiết bị
```

- Rút cáp: Ctrl-C một `fake_esp` → `status/<dev>` thành `offline`, thiết bị kia không bị gián đoạn.
- Cắm lại: chạy lại lệnh đó. Thường được cấp đúng số pts cũ; nếu khác thì cập nhật `EXTRA_PORTS`
  và chạy lại `docker compose up -d`.
- Mở lại cổng khi gặp rác: thêm `--garbage-every 10`.
- ESP thiếu `dev`: `--dev ""` → `unknown-pts-N`.
