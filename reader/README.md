# reader: serial gateway

Quét cổng USB Serial mỗi 2 giây, mở mỗi cổng trong một thread, lấy tên thiết bị từ trường `dev` và nối
ESP với MQTT. Giao thức và topic: [docs/protocol.md](../docs/protocol.md).

## Biến môi trường

| Biến | Mặc định | |
|---|---|---|
| `PORT_GLOBS` | `/dev/ttyUSB*,/dev/ttyACM*` | mẫu cổng cần quét |
| `EXTRA_PORTS` | rỗng | cổng thêm, cách nhau dấu phẩy |
| `SCAN_INTERVAL` | `2` | giây |
| `BAUD` | `115200` | chung cho mọi cổng |
| `MQTT_HOST`, `MQTT_PORT` | rỗng, `1883` | host rỗng = chỉ in ra màn hình |
| `APP_VERSION` | `dev` | đặt lúc build, in khi khởi động |

## Dockerfile

- `python:3.11-slim`, cài pyserial và paho-mqtt trước khi copy code để tận dụng cache.
- `ARG APP_VERSION` ghi phiên bản vào image.
- User `edge` thuộc nhóm `dialout` (gid 20 trên cả Debian và Ubuntu), đủ quyền mở `/dev/ttyUSB*`.

## Khối compose

- `image` + `build`: `up` tìm image trên máy, rồi trên Docker Hub, không có mới build; `--build` ép build.
- `volumes: /dev:/dev`: thấy cổng cắm sau khi container đã chạy. `devices:` thì không: nó chốt danh
  sách lúc khởi động và báo lỗi nếu cổng chưa có.
- `device_cgroup_rules`: cho mở major 188 (ttyUSB) và 166 (ttyACM).

**Đánh đổi bảo mật:** container nhìn thấy toàn bộ cây `/dev` của máy, nhưng cgroup chỉ cho mở cổng
serial USB cùng nhóm thiết bị mặc định của Docker (`null`, `zero`, `random`, `tty`, pts...). Đĩa, bàn
phím, camera không mở được. Hai điểm còn hở so với `devices:`: container dùng chung `/dev/pts` và
`/dev/shm` với máy chủ, chỉ còn quyền file bảo vệ; user `edge` có uid 1000, thường trùng uid của
người dùng trên Pi. Không dùng `privileged`.

## Chạy thử

```bash
python3 tools/fake_esp.py --dev esp-dht                     # in ra /dev/pts/N
EXTRA_PORTS=/dev/pts/N .venv/bin/python reader/reader.py    # không có MQTT_HOST: chỉ in ra
```

Thử cả stack: xem [README gốc](../README.md#kiểm-thử-không-cần-phần-cứng).

## Phát hành 2.0

```bash
docker buildx build --platform linux/amd64,linux/arm64 \
  --build-arg APP_VERSION=2.0 \
  -t glitchyspider4662/ngoaivi-reader:2.0 --push ./reader
```

## Quyết định thiết kế

- Giữ các biện pháp ổn định của 1.x cho từng cổng: chờ 2 giây, đổi baud qua lại, xóa bộ đệm, 3 dòng rác
  thì mở lại. ESP lỗi chỉ ảnh hưởng thread của nó.
- Khi nối lại broker, reader gửi lại `online` cho thiết bị đang cắm và sửa thành `offline` những tin
  `online` cũ của thiết bị không còn cắm.
- `docker stop` báo `offline` cho mọi thiết bị trước khi thoát. Nếu reader chết đột ngột, Last Will chỉ
  đổi `status/gateway`; `api` dựa vào đó để coi mọi thiết bị là offline.
- Tên `unknown-*` và `*-dup-*` chứa tên cổng viết hoa (`ttyUSB0`) nên `api` không nhận lệnh cho chúng:
  đây là trạng thái lỗi cần sửa firmware.
- Thời gian nhận thiết bị: tối đa 2 giây quét + 2 giây chờ ổn định + một chu kỳ gửi của ESP.
