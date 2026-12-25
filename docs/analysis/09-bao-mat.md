# 09. Bảo mật

## 1. Chức năng

Tổng hợp các biện pháp giới hạn quyền, bảo vệ đường truyền và bí mật của hệ thống, cùng rủi ro còn lại. Liên quan mục **5.1** (quyền phần cứng), **5.3**
(quản lý từ xa) và **5.4** (kết nối Cloud).

## 2. Cách hoạt động

Một lệnh từ Internet tới ESP đi qua các lớp:

1. Broker Cloud: đăng nhập và ACL của tài khoản `dashboard` (`web/README.md:88-100`).
2. Bridge TLS do máy Edge chủ động nối ra (`mosquitto/bridge.conf.example:2`, `mosquitto/bridge.conf.example:6`); chỉ `cloud/cmd` đi xuống
   (`mosquitto/bridge.conf.example:11`).
3. `api` kiểm tra theo danh sách cho phép (`api/api.py:74-91`).
4. `reader` chỉ ghi vào cổng đang giữ đúng tên thiết bị (`reader/reader.py:297-302`).
5. Kernel chỉ cho mở cổng đúng nhóm và đúng loại thiết bị (`docker-compose.yml:17-18`).

## 3. Cấu hình

| Service | User | `privileged` | `docker.sock` | Quyền thiết bị |
|---|---|---|---|---|
| `reader` | `edge` (`reader/Dockerfile:9`) | không | không | 188, 166, nhóm `ESP_GID` (`docker-compose.yml:17-18`) |
| `logger` | `edge` (`logger/Dockerfile:9`) | không | không | không |
| `api` | `edge` (`api/Dockerfile:10`) | không | không | không |
| `flasher` | `edge` (`flasher/Dockerfile:16`) | không | không | như `reader` (`docker-compose.yml:68-69`) |
| `mosquitto` | theo image, compose không khai (`docker-compose.yml:2-9`) | không | không | không |
| `portainer-agent` | theo image, compose không khai (`docker-compose.yml:83-90`) | không | **có** (`docker-compose.yml:88`) | toàn quyền Docker |

## 4. Giao tiếp

| Cổng | Phạm vi | Xác thực | Mã hóa | Tham chiếu |
|---|---|---|---|---|
| 1883 | `127.0.0.1` và mạng compose | không | không | `docker-compose.yml:4`, `mosquitto/mosquitto.conf:2` |
| 8000 | mọi giao diện | không | không | `docker-compose.yml:55`, `api/README.md:61` |
| 9001 | mọi giao diện | không đặt `AGENT_SECRET` | xem CH-09-1 | `docker-compose.yml:86`, `portainer/README.md:55` |
| 8883, chiều ra | tới Cloud | tài khoản bridge | TLS | `mosquitto/bridge.conf.example:2-6` |
| 8084, trình duyệt | tới Cloud | tài khoản `dashboard` | WSS | `web/config.js:3-4`, `web/app.js:91-92` |

## 5. Xử lý lỗi và trường hợp biên

- `REQUIRE_ESP_GROUP` gõ sai thì vẫn kiểm tra nhóm, chỉ `false` mới tắt (`reader/reader.py:42-43`).
- `commands.yaml` hỏng thì từ chối mọi lệnh (`api/api.py:55-57`).
- Quyền cổng bị thu hồi khi đang mở: đóng ở lần quét kế tiếp (`reader/reader.py:332-343`).
- ESP không dùng được tên `gateway` (`reader/reader.py:55`, `reader/reader.py:116`), và không tự kết thúc OTA được (`api/api.py:315-316`).

## 6. Bảo mật

Bí mật và nơi giữ:

| Bí mật | Nơi giữ | Có trong git không |
|---|---|---|
| Tài khoản bridge | `mosquitto/bridge.conf` | không (`.gitignore:5`) |
| Biến triển khai | `.env` | không ở hiện tại (`.gitignore:7`); từng được commit, xem GH-09-6 |
| File mật khẩu Mosquitto, nếu có | `mosquitto/passwd` | không (`.gitignore:3`) |
| Mật khẩu `dashboard` | `localStorage` của trình duyệt | không (`web/config.js:5`) |

- File mẫu bridge che tài khoản và để trống mật khẩu (`mosquitto/bridge.conf.example:3-5`).
- Web không đưa dữ liệu nhận được vào HTML (`web/app.js:37-41`).

## 7. Giới hạn đã biết

- **GH-09-1.** `POST /cmd` và `POST /ota` không có xác thực, ai trong LAN cũng gửi được (`docker-compose.yml:55`, `docs/ota.md:100-101`).
- **GH-09-2.** Firmware không có chữ ký (`docs/ota.md:101`).
- **GH-09-3.** `portainer-agent` tương đương root trên máy Edge và tin client đầu tiên (`portainer/README.md:53-56`).
- **GH-09-4.** Container `reader` và `flasher` thấy toàn bộ `/dev`, dùng chung `/dev/pts` và `/dev/shm` với host; `edge` có uid 1000, thường trùng uid
  người dùng trên Pi (`reader/README.md:37-41`).
- **GH-09-5.** File mẫu bridge chứa một địa chỉ broker cụ thể, không phải giá trị giữ chỗ (`mosquitto/bridge.conf.example:2`), khác `web/config.js:3`. File
  này còn được chép sang nhánh `deploy` (`.github/workflows/deploy-branch.yml:27`).
- **GH-09-6.** `.env` từng nằm trong git từ commit `272e44c` tới khi bị xóa ở `c250269`, nên nội dung cũ vẫn còn trong lịch sử.
- **GH-09-7.** Với `.env.example`, nhóm được cấp là `dialout` và tắt kiểm tra (`.env.example:4-5`): container mở được mọi cổng USB serial, không chỉ ESP.

## 8. Test liên quan

- `tests/test_compose.py:17-23`: quyền `reader` và `flasher` trùng nhau, không `privileged`, không `docker.sock`.
- `tests/test_reader.py:111`, `tests/test_reader.py:127`: chỉ mở cổng đúng nhóm, đóng khi bị thu hồi.
- `tests/test_api.py:61`: lệnh ngoài danh sách bị từ chối và không publish gì.
- Không có test cho ACL, TLS và cấu hình broker.

## 9. Câu hỏi mở

- **CH-09-1.** Kết nối giữa Portainer Server và agent được mã hóa thế nào? Repo không cấu hình phần này.
- **CH-09-2.** `.env` cũ trong lịch sử git có chứa bí mật không? Nội dung không được đọc khi viết tài liệu này.
- **CH-09-3.** Mỗi máy Edge đã dùng tài khoản bridge riêng chưa, và ACL của các tài khoản đó ra sao? Cấu hình nằm trên Cloud.
