# 01. Docker cho Embedded/Edge

## 1. Chức năng

Đóng gói bốn service tự viết thành image chạy được trên amd64, arm64 và arm/v7, rồi triển khai lên máy Edge bằng một file compose.
Container đọc và ghi được cổng USB serial mà không cần `privileged`. Thuộc mục **5.1**.

## 2. Cách hoạt động

### Dockerfile

| Service | Image gốc | Thứ tự lớp sau image gốc | User |
|---|---|---|---|
| `reader` | `python:3.11-slim` (`reader/Dockerfile:1`) | `ARG`/`ENV` phiên bản → `requirements.txt` → `pip install` → tạo user → `reader.py` (`reader/Dockerfile:2-8`) | `edge` (`reader/Dockerfile:9`) |
| `logger` | `python:3.11-slim` (`logger/Dockerfile:1`) | `requirements.txt` → `pip install` → tạo user → `ARG`/`ENV` → `logger.py` (`logger/Dockerfile:3-8`) | `edge` (`logger/Dockerfile:9`) |
| `api` | `python:3.11-slim` (`api/Dockerfile:1`) | như `logger`, cuối cùng chép `api.py` và `commands.yaml` (`api/Dockerfile:3-8`) | `edge` (`api/Dockerfile:10`) |
| `flasher` | `python:3.11-slim`, hai tầng (`flasher/Dockerfile:2`, `flasher/Dockerfile:7`) | tầng `build` cài gcc và tạo wheel; tầng cuối cài từ wheel (`flasher/Dockerfile:3-5`, `flasher/Dockerfile:10-11`) | `edge` (`flasher/Dockerfile:16`) |

- `flasher` cần hai tầng vì `esptool` phụ thuộc `cffi`, arm/v7 không có wheel dựng sẵn; image cuối không chứa gcc
  (`flasher/Dockerfile:1`).
- Tầng cuối mount thư mục wheel lúc `RUN` thay vì `COPY`, và cài với `--no-index` (`flasher/Dockerfile:10-11`).
- Ở `logger`, `api`, `flasher`, `ARG APP_VERSION` nằm sau `pip install` (`logger/Dockerfile:6`, `api/Dockerfile:6`,
  `flasher/Dockerfile:13`). Ở `reader`, nó nằm trước (`reader/Dockerfile:2-6`).

### Phát hành

1. `scripts/release.sh` nhận đúng một tham số dạng `số.số` (`scripts/release.sh:6-10`).
2. Khởi động builder, dừng nếu thiếu `linux/arm64` hoặc `linux/arm/v7` và in cách cài bộ giả lập (`scripts/release.sh:14-27`).
3. Dừng nếu chưa đăng nhập Docker Hub (`scripts/release.sh:29-32`).
4. `docker buildx bake` đọc `docker-compose.yml`, build bốn service cho ba nền tảng rồi đẩy lên (`scripts/release.sh:34-35`).
5. Phiên bản được ghi vào image qua build arg `APP_VERSION` (`docker-compose.yml:15-16`).

### Triển khai

1. Máy Edge chỉ kéo image: `docker compose pull`, `docker compose up -d --no-build` (`README.md:29`).
2. Nhánh `deploy` có lịch sử riêng, chỉ chứa file máy Edge cần (`.github/workflows/deploy-branch.yml:3`).
3. Mỗi lần push `main`, workflow chép năm file sang `deploy`: `.env.example`, `api/commands.yaml`, `docker-compose.yml`,
   `mosquitto/bridge.conf.example`, `mosquitto/mosquitto.conf` (`.github/workflows/deploy-branch.yml:23-28`,
   `.github/workflows/deploy-branch.yml:41`).
4. Không có gì đổi thì dừng; có thì commit đứng tên người vừa commit lên `main` rồi push, không force
   (`.github/workflows/deploy-branch.yml:36-48`).

### Quyền cổng serial

1. Mount cả `/dev` để thấy cổng cắm nóng (`docker-compose.yml:26`).
2. `device_cgroup_rules` cho phép major 188 (ttyUSB) và 166 (ttyACM) (`docker-compose.yml:17`).
3. `group_add` thêm GID nhóm được mở cổng cho process trong container (`docker-compose.yml:18`).
4. Trên host, udev rule gán nhóm `esp`, mode `0660` cho hai cổng USB cố định theo `ID_PATH` (`99-esp.rules:1-2`).
5. `reader` kiểm tra lại GID của từng cổng trước khi mở (`reader/reader.py:312-318`).

## 3. Cấu hình

| Biến / tham số | Mặc định | Ý nghĩa | Đặt ở đâu |
|---|---|---|---|
| `TAG` | `2.6` | phiên bản bốn image tự viết, cũng là `APP_VERSION` khi build | `.env`; `docker-compose.yml:12`, `docker-compose.yml:16` |
| `ESP_GID` | compose `2000` (`docker-compose.yml:18`), file mẫu `20` (`.env.example:4`) | GID được mở cổng: 2000 là nhóm `esp`, 20 là `dialout` | `.env` |
| `REQUIRE_ESP_GROUP` | compose `true` (`docker-compose.yml:23`), file mẫu `false` (`.env.example:5`) | `false` thì `reader` không kiểm tra nhóm | `.env` |
| `EXTRA_PORTS` | rỗng (`docker-compose.yml:21`) | cổng thêm khi thử bằng ESP giả lập | `.env` hoặc dòng lệnh |
| `APP_VERSION` | `reader` là `2.6` (`reader/Dockerfile:2`), ba service còn lại `dev` (`api/Dockerfile:6`) | phiên bản in ra khi khởi động | build arg |
| platform | `linux/amd64,linux/arm64,linux/arm/v7` | kiến trúc được build | `scripts/release.sh:35` |
| `stop_grace_period` | `10m` | thời gian chờ `flasher` nạp xong khi dừng | `docker-compose.yml:77` |

Compose không khai `networks`, nên các service dùng mạng mặc định của project và gọi nhau bằng tên service, ví dụ
`MQTT_HOST=mosquitto` (`docker-compose.yml:20`). Volume đều là bind mount: `./data` cho CSV (`docker-compose.yml:40`), không có named
volume trong compose chính.

## 4. Giao tiếp

- Cổng ra host: `127.0.0.1:1883` (`docker-compose.yml:4`), `8000` (`docker-compose.yml:55`), `9001` (`docker-compose.yml:86`).
- Thiết bị: `/dev/ttyUSB*`, `/dev/ttyACM*` (`reader/reader.py:39`).
- Docker Hub: `glitchyspider4662/ngoaivi-<service>` (`docker-compose.yml:12`).

## 5. Xử lý lỗi và trường hợp biên

- Thiếu `mosquitto/bridge.conf`: Docker tạo một thư mục trùng tên và broker không chạy đúng (`README.md:23-24`).
- `depends_on` chỉ khai tên service, không có điều kiện sức khỏe (`docker-compose.yml:28`); các service tự nối lại broker, xem
  [00](00-tong-quan.md) mục 5.
- Dừng `flasher` giữa lúc nạp: chờ OTA xong mới thoát (`flasher/flasher.py:300-302`).
- Cài đè số phiên bản cũ sẽ ghi đè image và mất bản để quay lại (`README.md:79-80`); script không chặn việc này.

## 6. Bảo mật

- Bốn image tự viết đều chạy bằng `edge`, không phải root (bảng Dockerfile ở mục 2).
- Không service tự viết nào khai `privileged` hay mount `docker.sock`; test kiểm tra điều này cho `reader` và `flasher`
  (`tests/test_compose.py:22-23`).
- `privileged` chỉ xuất hiện trong lệnh cài bộ giả lập trên máy dev do script gợi ý (`scripts/release.sh:19`).
- `/dev` của host nhìn thấy được trong container; việc mở bị cgroup và quyền nhóm giới hạn (`docker-compose.yml:26`,
  `reader/README.md:37-41`).

## 7. Giới hạn đã biết

- **GH-01-1.** `reader` đặt `ENV APP_VERSION` trước `pip install` (`reader/Dockerfile:2-6`), nên đổi số phiên bản làm mất cache
  của lớp cài thư viện.
- **GH-01-2.** `reader` không dùng `--no-cache-dir` khi cài thư viện (`reader/Dockerfile:6`), khác `logger` (`logger/Dockerfile:4`)
  và `api` (`api/Dockerfile:4`).
- **GH-01-3.** Thư viện Python không ghim phiên bản, trừ `esptool==5.7.0` (`flasher/requirements.txt:1`, `api/requirements.txt:1-5`,
  `reader/requirements.txt:1-2`). Build lại cùng mã nguồn có thể ra thư viện khác.
- **GH-01-4.** cgroup chỉ phân biệt được loại thiết bị, không phân biệt từng cổng (`reader/README.md:57`).
- **GH-01-5.** udev rule chỉ khớp hai cổng USB của một máy cụ thể (`99-esp.rules:1-2`); máy khác phải sửa hoặc dùng nhóm `dialout`.
- **GH-01-6.** `commands.yaml` nằm trong image (`api/Dockerfile:8`) và không được mount (`docker-compose.yml:56-57`). Bản chép sang
  nhánh `deploy` (`.github/workflows/deploy-branch.yml:25`) vì vậy không có tác dụng khi chạy.

## 8. Test liên quan

- `tests/test_compose.py:17-23`: `flasher` và `reader` có cùng `device_cgroup_rules`, `group_add`, `volumes`; không `privileged`,
  không `docker.sock`.
- Không có test tự động cho Dockerfile, `release.sh`, udev rule và workflow `deploy`.

## 9. Câu hỏi mở

- **CH-01-1.** Dung lượng image arm/v7 ở `README.md:103-109` được đo trên bản nào? Repo không có script hay log đo.
- **CH-01-2.** Đã chạy đủ hệ thống trên BeagleBone chưa? `README.md:100` khẳng định chạy được, repo không có bằng chứng kiểm thử.
- **CH-01-3.** `mosquitto` và `portainer-agent` chạy bằng user nào trong container? Compose không khai `user`
  (`docker-compose.yml:2-9`, `docker-compose.yml:83-90`).
