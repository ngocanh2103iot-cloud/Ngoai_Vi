# reader: serial gateway

Quét cổng USB Serial mỗi 2 giây, mở mỗi cổng trong một thread, lấy tên thiết bị từ trường `dev` và nối
ESP với MQTT. Giao thức và topic: [docs/protocol.md](../docs/protocol.md).

## Biến môi trường

| Biến | Mặc định | |
|---|---|---|
| `PORT_GLOBS` | `/dev/ttyUSB*,/dev/ttyACM*` | mẫu cổng cần quét |
| `EXTRA_PORTS` | rỗng | cổng thêm, cách nhau dấu phẩy |
| `ESP_GID` | `2000` | GID nhóm `esp` trên host |
| `REQUIRE_ESP_GROUP` | `true` | `false` = mở mọi cổng quét được, không kiểm tra nhóm |
| `SCAN_INTERVAL` | `2` | giây |
| `OFFLINE_TIMEOUT` | `15` | giây không có dòng hợp lệ thì báo `offline` |
| `STATUS_REFRESH_S` | `20` | giây giữa hai lần gửi lại `online`; không cần khai báo |
| `OTA_HOLD_MAX_S` | `300` | giây tối đa nhả một cổng cho flasher, quá thì tự lấy lại |
| `BAUD` | `115200` | chung cho mọi cổng |
| `MQTT_HOST`, `MQTT_PORT` | rỗng, `1883` | host rỗng = chỉ in ra màn hình |
| `APP_VERSION` | `2.6` | đặt lúc build, in khi khởi động |

## Dockerfile

- `python:3.11-slim`, cài pyserial và paho-mqtt trước khi copy code để tận dụng cache.
- `ARG APP_VERSION` ghi phiên bản vào image.
- User `edge` không thuộc `dialout`; quyền mở cổng đến từ `group_add` trong compose.

## Khối compose

- `image` + `build`: `up` tìm image trên máy, rồi trên Docker Hub, không có mới build; `--build` ép build.
- `volumes: /dev:/dev`: thấy cổng cắm sau khi container đã chạy. `devices:` thì không: nó chốt danh
  sách lúc khởi động và báo lỗi nếu cổng chưa có.
- `device_cgroup_rules`: cho mở major 188 (ttyUSB) và 166 (ttyACM).
- `group_add: ${ESP_GID}`: cho process trong container thuộc nhóm `esp` của host. Dùng số vì image không
  có nhóm tên `esp`.

**Đánh đổi bảo mật:** container nhìn thấy toàn bộ cây `/dev` của máy, nhưng cgroup chỉ cho mở cổng
serial USB cùng nhóm thiết bị mặc định của Docker (`null`, `zero`, `random`, `tty`, pts...). Đĩa, bàn
phím, camera không mở được. Hai điểm còn hở so với `devices:`: container dùng chung `/dev/pts` và
`/dev/shm` với máy chủ, chỉ còn quyền file bảo vệ; user `edge` có uid 1000, thường trùng uid của
người dùng trên Pi. Không dùng `privileged`.

## Heartbeat và timeout

- Dòng có trường `hb`, ví dụ `{"dev":"esp-lcd","hb":1}`, chỉ dùng để định danh và giữ `online`. Reader
  không publish dòng này lên topic nào và chỉ log lần đầu của mỗi lần kết nối.
- Quá `OFFLINE_TIMEOUT` giây không có dòng hợp lệ (số liệu, heartbeat hoặc `ack`) thì
  `status/<dev>` thành `offline`. Cổng vẫn mở, có dòng hợp lệ lại thì `online` ngay. Log khởi động và rác
  không tính là dòng hợp lệ.
- ESP chỉ nhận lệnh (LCD, OLED) phải gửi heartbeat, nếu không sẽ bị coi là offline và `api` trả 409.
  Nên gửi mỗi 5 giây để mất một, hai dòng vẫn không bị báo offline.

## Cô lập cổng bằng nhóm esp

Reader chỉ làm việc với cổng thuộc nhóm `esp` của host. Ba lớp:

1. **cgroup** (`device_cgroup_rules`): chỉ cho mở loại thiết bị serial USB, không phân biệt được từng cổng.
2. **udev** trên host: gán nhóm `esp` cho cổng ESP hợp lệ; cổng khác ở lại nhóm `dialout`.
3. **Quyền nhóm Linux + reader**: `edge` chỉ có thêm nhóm `esp` nên kernel từ chối mở cổng `dialout`.
   Kernel chỉ kiểm tra lúc mở, nên mỗi lần quét reader đọc lại gid để đóng cổng đang mở mà bị thu hồi.

`ESP_GID` phải trùng `getent group esp` trên host, đặt trong `.env` (mẫu: `.env.example`).

Kiểm chứng, với hai ESP đang chạy:

```bash
docker compose logs -f reader            # để ở một terminal khác
sudo chgrp dialout /dev/ttyUSB1          # đóng cổng, status/<dev>=offline ở lần quét kế tiếp (≤ SCAN_INTERVAL
                                         # giây); ESP khác vẫn chạy
sudo chgrp esp /dev/ttyUSB1              # tự mở lại, định danh lại, online
```

Máy chưa cấu hình nhóm `esp`: `REQUIRE_ESP_GROUP=false` chỉ tắt kiểm tra trong reader, kernel vẫn chặn
`edge` mở cổng `dialout`. Muốn container mở được các cổng đó thì đặt thêm `ESP_GID=20` (GID của
`dialout` trên Ubuntu, xem bằng `getent group dialout`).

## Nhả cổng cho flasher (OTA)

Nhận `ota/<dev>` thì ở nhịp quét kế tiếp reader đóng cổng, đợi đóng xong mới báo `ota/<dev>/released`, và không mở lại
cho tới khi có `ota/<dev>/done` hoặc `ota/<dev>/failed`. Mở lại rồi thì dòng hợp lệ đầu tiên của cổng, dù mang tên nào,
được báo một lần qua `ota/<dev>/alive`. Các cổng khác không bị ảnh hưởng.
Trong lúc nhả, vòng quét vẫn liệt kê và `stat` đường dẫn cổng nhưng không mở. Cổng luôn được mở với khóa `exclusive` như
esptool, nên reader khởi động lại giữa chừng cũng không mở chen vào lúc esptool đang chạy. Trình tự đầy đủ:
[docs/protocol.md](../docs/protocol.md#ota-cập-nhật-firmware).

## Chạy thử

```bash
python3 tools/fake_esp.py --dev esp-dht                     # in ra /dev/pts/N
REQUIRE_ESP_GROUP=false EXTRA_PORTS=/dev/pts/N .venv/bin/python reader/reader.py    # không có MQTT_HOST: chỉ in ra
```

Cổng giả lập `/dev/pts/N` thuộc nhóm `tty` và có major 136, không phải cổng ESP. Khi thử bằng `fake_esp`
với compose phải:

1. đặt `REQUIRE_ESP_GROUP=false`, ví dụ
   `REQUIRE_ESP_GROUP=false EXTRA_PORTS=/dev/pts/N docker compose up -d`;
2. tạm thêm `'c 136:* rmw'` vào `device_cgroup_rules` của `reader`, thử xong thì bỏ. Không đưa 136 vào
   cấu hình mặc định.

Thử cả stack: xem [README gốc](../README.md#kiểm-thử-không-cần-phần-cứng).

## Phát hành

Reader, logger, api và flasher phát hành chung một phiên bản: xem
[README gốc](../README.md#phát-hành-phiên-bản).

## Quyết định thiết kế

- Giữ các biện pháp ổn định của 1.x cho từng cổng: chờ 2 giây, đổi baud qua lại, xóa bộ đệm, 3 dòng rác
  thì mở lại. ESP lỗi chỉ ảnh hưởng thread của nó.
- Khi nối lại broker, reader gửi lại `online` cho thiết bị đang cắm và sửa thành `offline` những tin
  `online` cũ của thiết bị không còn cắm.
- Mỗi `STATUS_REFRESH_S` giây gửi lại `online` cho gateway và thiết bị đang online, để phía Cloud phân biệt
  được máy còn nối với tin retain cũ của máy đã rớt mạng.
- `docker stop` báo `offline` cho mọi thiết bị trước khi thoát. Nếu reader chết đột ngột, Last Will chỉ
  đổi `status/gateway`; `api` dựa vào đó để coi mọi thiết bị là offline.
- Tên `unknown-*` và `*-dup-*` chứa tên cổng viết hoa (`ttyUSB0`) nên `api` không nhận lệnh cho chúng:
  đây là trạng thái lỗi cần sửa firmware.
- Thời gian nhận thiết bị: tối đa 2 giây quét + 2 giây chờ ổn định + một chu kỳ gửi của ESP.
