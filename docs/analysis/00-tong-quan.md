# 00. Tổng quan hệ thống

Nguồn: mã nguồn tại commit `79ab0b4` cộng `firmware/platformio.ini` đang sửa mà chưa commit. Tham chiếu ghi dạng `file:dòng`, tính từ gốc repo. Không đọc `mosquitto/bridge.conf` và `.env`.

Mã trong các file: `GH-xx-n` là giới hạn, `CH-xx-n` là câu hỏi mở; `xx` là số thứ tự file. Tất cả được gom ở
[11-han-che-va-huong-phat-trien.md](11-han-che-va-huong-phat-trien.md).

## 1. Chức năng

Gateway biên cho nhiều ESP cắm USB: nhận số liệu serial, đưa lên MQTT nội bộ và Cloud, nhận lệnh đã kiểm tra từ HTTP hoặc
Cloud, nạp firmware ESP từ xa. Thuộc cả bốn mục 5.1 đến 5.4 của đề cương.

| Tính năng | Mục | Service / file chính | Test tự động | Phân tích |
|---|---|---|---|---|
| Đóng gói từng service thành image, chạy bằng user không phải root | 5.1 | `*/Dockerfile` | không | [01](01-docker-edge.md) |
| Build đa kiến trúc, đẩy Docker Hub | 5.1 | `scripts/release.sh` | không | [01](01-docker-edge.md) |
| Cấp quyền cổng serial không dùng `privileged` | 5.1 | `docker-compose.yml:17-18`, `docker-compose.yml:68-69` | có, `tests/test_compose.py:17` | [01](01-docker-edge.md) |
| Nhánh `deploy` chỉ chứa file máy Edge cần | 5.1 | `.github/workflows/deploy-branch.yml` | không | [01](01-docker-edge.md) |
| Quét cổng cắm nóng, chỉ mở cổng thuộc nhóm cho phép | 5.1, 5.4 | `reader/reader.py:305-347` | có, `tests/test_reader.py:111` | [02](02-reader.md) |
| Nhận diện thiết bị, heartbeat, online/offline | 5.4 | `reader/reader.py:113-135`, `reader/reader.py:231-259` | có, `tests/test_reader.py:65` | [02](02-reader.md) |
| Định tuyến lệnh `cmd/<dev>` xuống đúng cổng | 5.4 | `reader/reader.py:297-302` | không có test riêng | [02](02-reader.md) |
| REST kiểm tra và gửi lệnh | 5.2 | `api/api.py:358-364` | có, `tests/test_api.py:69` | [03](03-api-function-calling.md) |
| Nhận lệnh từ Cloud, cùng bộ kiểm tra | 5.2 | `api/api.py:306-334` | có, `tests/test_api.py:85` | [03](03-api-function-calling.md) |
| Công bố danh sách lệnh `meta/commands` | 5.2, 5.4 | `api/api.py:39-60`, `api/api.py:303` | có, `tests/test_api.py:110` | [03](03-api-function-calling.md) |
| Bridge MQTT lên Cloud qua TLS | 5.4 | `mosquitto/bridge.conf.example` | không | [04](04-mqtt-cloud.md) |
| Ghi số liệu ra CSV | 5.4 | `logger/logger.py` | có, `tests/test_logger.py:7` | [04](04-mqtt-cloud.md) |
| Dashboard web, tự sinh bảng lệnh | 5.4 | `web/app.js`, `web/logic.js` | chỉ phần `logic.js`, `tests/test_web.mjs` | [05](05-web-dashboard.md) |
| Cập nhật và quay lại phiên bản container bằng `TAG` | 5.3 | `docker-compose.yml`, `README.md:82-96` | không | [06](06-ota-container.md) |
| Quản lý container từ xa bằng Portainer | 5.3 | `docker-compose.yml:83-90`, `portainer/` | chỉ kiểm phiên bản, `tests/test_compose.py:8` | [07](07-quan-ly-tu-xa.md) |
| Nạp file `.bin` vào ESP, tự khôi phục khi lỗi | 5.3 | `flasher/flasher.py`, `api/api.py:138-263` | có, `tests/test_flasher.py`, `tests/test_api.py:146` | [08](08-ota-firmware.md) |
| Giả lập ESP để thử không cần phần cứng | 5.4 | `tools/fake_esp.py` | không | [10](10-kiem-thu.md) |

## 2. Cách hoạt động

1. ESP gửi mỗi dòng một object JSON qua USB serial (`docs/protocol.md:5`).
2. `reader` thêm `ts` và `port` rồi publish `sensor/<dev>` hoặc `ack/<dev>` (`reader/reader.py:255-258`).
3. `logger` ghi `sensor/+` ra CSV (`logger/logger.py:21`, `logger/logger.py:33-40`); bridge đưa số liệu lên Cloud
   (`mosquitto/bridge.conf.example:10`).
4. Dashboard subscribe từ Cloud (`web/app.js:9`) và gửi lệnh vào `cloud/cmd` (`web/app.js:152`).
5. `api` kiểm tra lệnh theo `commands.yaml` rồi publish `cmd/<dev>` (`api/api.py:329-334`, `api/api.py:294`).
6. `reader` ghi lệnh xuống đúng cổng (`reader/reader.py:297-302`); ESP trả dòng có `ack`.
7. Khi nạp firmware, `api` ghép file, `reader` nhả cổng, `flasher` nạp rồi trả cổng (`docs/protocol.md:111-137`).

Thư mục `docs/diagrams/` chưa có. Sơ đồ duy nhất trong tài liệu là sơ đồ trình tự OTA ở `docs/protocol.md:111-137`.

Repo có hai firmware ESP: `firmware/src/main.cpp` là bản nháy LED chỉ gửi heartbeat, tên `esp-blink`; `firmware/main_backup.cpp` là bản điều khiển LCD,
tên `esp-lcd`. Các file phân tích dùng bản LCD làm ví dụ về nhận lệnh.

## 3. Cấu hình

Các service trong `docker-compose.yml`:

| Service | Image | Cổng host | Volume | Quyền đặc biệt |
|---|---|---|---|---|
| `mosquitto` | `eclipse-mosquitto:2` (`docker-compose.yml:3`) | `127.0.0.1:1883` (`docker-compose.yml:4`) | `mosquitto.conf`, `bridge.conf`, CA của host, đều chỉ đọc (`docker-compose.yml:6-8`) | không |
| `reader` | `glitchyspider4662/ngoaivi-reader:${TAG:-2.6}` (`docker-compose.yml:12`) | không | `/dev`, `/etc/localtime` (`docker-compose.yml:26-27`) | cgroup 188 và 166, nhóm `ESP_GID` (`docker-compose.yml:17-18`) |
| `logger` | `.../ngoaivi-logger:${TAG:-2.6}` (`docker-compose.yml:32`) | không | `./data`, `/etc/localtime` (`docker-compose.yml:40-41`) | không |
| `api` | `.../ngoaivi-api:${TAG:-2.6}` (`docker-compose.yml:46`) | `8000` mọi giao diện (`docker-compose.yml:55`) | `/etc/localtime` (`docker-compose.yml:57`) | không |
| `flasher` | `.../ngoaivi-flasher:${TAG:-2.6}` (`docker-compose.yml:63`) | không | `/dev`, `/etc/localtime` (`docker-compose.yml:75-76`) | giống `reader` (`docker-compose.yml:68-69`) |
| `portainer-agent` | `portainer/agent:${PORTAINER_VERSION:-2.45.6}` (`docker-compose.yml:85`) | `9001` mọi giao diện (`docker-compose.yml:86`) | `docker.sock`, `/var/lib/docker/volumes` (`docker-compose.yml:88-89`) | toàn quyền Docker (`docker-compose.yml:81`) |

Biến môi trường của từng service nằm ở mục 3 của file phân tích tương ứng.

## 4. Giao tiếp

- Các service nói chuyện với nhau qua MQTT; riêng `flasher` tải file từ `api` bằng HTTP (`api/api.py:26`, `flasher/flasher.py:161`).
- Bảng đầy đủ topic: [04-mqtt-cloud.md](04-mqtt-cloud.md). Endpoint REST: [03-api-function-calling.md](03-api-function-calling.md).

## 5. Xử lý lỗi và trường hợp biên

- Cả sáu service khai `restart: unless-stopped` (`docker-compose.yml:9`, `docker-compose.yml:29`, `docker-compose.yml:43`,
  `docker-compose.yml:59`, `docker-compose.yml:79`, `docker-compose.yml:90`).
- `reader`, `logger`, `api`, `flasher` dùng `connect_async` nên khởi động được khi broker chưa sẵn sàng (`reader/reader.py:414-415`,
  `logger/logger.py:49-50`, `api/api.py:341-342`, `flasher/flasher.py:297-298`).

## 6. Bảo mật

Tổng hợp ở [09-bao-mat.md](09-bao-mat.md).

## 7. Giới hạn đã biết

- **GH-00-1.** Giá trị mặc định `TAG=2.6` (`docker-compose.yml:63`, `.env.example:2`) không dùng được cho `flasher`: `README.md:94`
  ghi `flasher` chỉ có từ bản phát hành sau 2.6.
- **GH-00-2.** Mã nguồn trong repo chỉ có firmware `esp-blink` và `esp-lcd`. Firmware cho `esp-dht`, `esp-adc` (khai ở `api/commands.yaml:19-25`)
  không có; ngược lại `esp-blink` không có trong `commands.yaml` nên không nhận lệnh nào (`firmware/src/main.cpp:6`, `api/api.py:81-83`).

## 8. Test liên quan

Xem [10-kiem-thu.md](10-kiem-thu.md).

## 9. Câu hỏi mở

- **CH-00-1.** Số phiên bản nào đang chạy thật trên từng máy Edge? Repo không ghi, vì `.env` không nằm trong git (`.gitignore:7`).
- **CH-00-2.** Firmware `esp-dht` và `esp-adc` nằm ở đâu? Phần "Sensor" của mục 5.4 cần mã này để phân tích việc đọc cảm biến.
