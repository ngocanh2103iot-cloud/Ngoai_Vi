# 03. api: REST và Function Calling

## 1. Chức năng

Nhận lệnh JSON từ HTTP hoặc từ Cloud, kiểm tra theo `commands.yaml`, chỉ gửi xuống ESP khi hợp lệ và thiết bị online. Nhận file firmware
và giao cho `reader`, `flasher`. Thuộc mục **5.2**; phần nhận firmware thuộc **5.3**.

## 2. Cách hoạt động

### Khởi động

1. Đọc `commands.yaml` thành cấu trúc thiết bị → lệnh → tham số → quy tắc, và kiểm tra chính các quy tắc đó
   (`api/api.py:39-54`).
2. Mỗi lần nối broker: xóa bảng trạng thái, subscribe, publish `meta/commands` có retain (`api/api.py:299-303`).

### Kiểm tra một lệnh

1. `dev` khớp `^[a-z0-9-]{1,32}$`, `cmd` là chuỗi (`api/api.py:76-77`).
2. Thiết bị có trong `commands.yaml` (`api/api.py:81-83`), lệnh thuộc thiết bị đó (`api/api.py:84-86`).
3. Tập tham số phải trùng khít: không thiếu, không thừa (`api/api.py:87-88`).
4. Từng tham số (`api/api.py:63-71`):

| Quy tắc | Áp dụng cho | Kiểm tra |
|---|---|---|
| kiểu | `int`, `str` | so đúng kiểu, `True` không được tính là `int` (`api/api.py:64`) |
| `min`, `max` | `int` | trong khoảng (`api/api.py:66`) |
| `max_len` | `str` | số ký tự (`api/api.py:68`) |
| `ascii` | `str` | chỉ ký tự ASCII in được (`api/api.py:70`) |

### Gửi lệnh

HTTP và Cloud dùng chung model `Command` và hàm `forward` (`api/api.py:329`, `api/api.py:359-360`, `api/api.py:288`):

1. Thiết bị online khi cả `status/<dev>` và `status/gateway` là `online` (`api/api.py:279-281`).
2. Bỏ `dev`, viết JSON gọn rồi publish `cmd/<dev>` (`api/api.py:284-285`, `api/api.py:293-294`).

### So sánh với mô hình Function Calling

| Function Calling | Trong dự án | Tham chiếu |
|---|---|---|
| Khai báo hàm và schema tham số | `commands.yaml` | `api/commands.yaml:7-25` |
| Cung cấp danh sách hàm cho phía gọi | `meta/commands`, retain | `api/api.py:303` |
| Bên gọi sinh JSON gồm tên hàm và đối số | `{"dev","cmd",...}` từ web qua `cloud/cmd` | `web/app.js:554` |
| Kiểm tra đối số theo schema trước khi chạy | model `Command`, `check_param` | `api/api.py:74-91` |
| Gọi hàm | `cmd/<dev>` → `reader` → serial → hàm `handle` của firmware LCD | `api/api.py:294`, `reader/reader.py:267`, `firmware/main_backup.cpp:15-37` |
| Trả kết quả cho bên gọi | dòng `ack` của ESP → `ack/<dev>` | `firmware/main_backup.cpp:10-13`, `reader/reader.py:257-258` |

Bên gọi hiện tại là người dùng web hoặc HTTP. Trong repo không có mô hình ngôn ngữ nào sinh lệnh.

### Nhận file firmware

Hai đường vào, cùng kết thúc ở `launch` (`api/api.py:124-135`):

- **Gói file qua `cloud/cmd`:** kiểm tra định dạng từng gói (`api/api.py:138-147`), mở phiên và giữ chỗ (`api/api.py:219-236`), ghép và kiểm
  kích thước cùng sha256 (`api/api.py:172-185`).
- **`POST /ota` multipart:** đọc file, kiểm kích thước và byte đầu `0xE9` (`api/api.py:376-394`).

Phần sau đó: [08-ota-firmware.md](08-ota-firmware.md).

## 3. Cấu hình

| Biến | Mặc định | Ý nghĩa | Đặt ở đâu |
|---|---|---|---|
| `MQTT_HOST`, `MQTT_PORT` | `mosquitto`, `1883` | broker nội bộ | `api/api.py:21-22`, `docker-compose.yml:52` |
| `TOPIC_CLOUD` | `cloud/cmd` | topic nhận lệnh từ Cloud | `api/api.py:23`, compose không khai |
| `API_URL` | `http://api:8000` | địa chỉ để `flasher` tải file | `api/api.py:26`, compose không khai |
| `UPLOAD_TIMEOUT_S` | `120` giây | hạn nhận đủ gói | `api/api.py:27`, `docker-compose.yml:53` |
| `UPLOAD_MAX_BYTES` | `2097152` | kích thước file tối đa | `api/api.py:28`, `docker-compose.yml:54` |
| `OTA_BUSY_MAX_S` | `900` giây | hằng số, tự mở khóa khi mất tin kết thúc | `api/api.py:94` |
| `commands.yaml` | trong image | danh sách lệnh hợp lệ | `api/Dockerfile:8` |

Lệnh khai sẵn: `esp-lcd` có `text`, `print`, `clear`, `backlight` (`api/commands.yaml:7-17`); `esp-dht` và `esp-adc` có `led`
(`api/commands.yaml:19-25`).

## 4. Giao tiếp

### REST

| Endpoint | Đầu vào | Thành công | Lỗi | Tham chiếu |
|---|---|---|---|---|
| `GET /health` | | `version`, `mqtt_connected` | | `api/api.py:347-349` |
| `GET /devices` | | danh sách `dev`, `status`, trừ gateway | | `api/api.py:352-355` |
| `POST /cmd` | JSON `dev`, `cmd`, tham số | 200, `sent` và `ok` | 422 lệnh sai, 409 offline | `api/api.py:358-364` |
| `GET /firmware/{ident}` | id phiên | file `.bin` | 404 | `api/api.py:367-373` |
| `POST /ota` | form `dev`, `file` | 202 | 409, 413, 422, 503 | `api/api.py:376-394` |

`FastAPI(...)` không tắt tài liệu tự động (`api/api.py:344`), nên còn `/openapi.json`, `/docs`, `/docs/oauth2-redirect` và `/redoc`; đã xác nhận
bằng cách liệt kê `app.routes`.

### MQTT

| Hướng | Topic | QoS | Retain | Tham chiếu |
|---|---|---|---|---|
| subscribe | `cloud/cmd` | 1 | | `api/api.py:302` |
| subscribe | `status/+` | 0 | | `api/api.py:302` |
| subscribe | `ack/+` | 1 | | `api/api.py:302` |
| publish | `cmd/<dev>` | 0 | không | `api/api.py:294` |
| publish | `ota/<dev>` | 0 | không | `api/api.py:120` |
| publish | `ack/<dev>` (`uploading`, `rejected`) | 0 | không | `api/api.py:195`, `api/api.py:272` |
| publish | `meta/commands` | 1 | có | `api/api.py:303` |

## 5. Xử lý lỗi và trường hợp biên

| Tình huống | HTTP | Cloud |
|---|---|---|
| Lệnh sai | 422 (`tests/test_api.py:65`) | chỉ ghi log `TỪ CHỐI`, **không** trả ack (`api/api.py:330-333`) |
| Thiết bị offline | 409 (`api/api.py:361-362`) | chỉ ghi log (`api/api.py:290-292`) |
| File bị từ chối | 409, 413, 422 hoặc 503 | ack `{"ota":"rejected","upload","detail"}` (`api/api.py:198-202`) |
| Gói file sai định dạng | | chỉ ghi log, không in nội dung (`api/api.py:242-244`) |
| OTA theo số phiên bản (lệnh kiểu cũ) | 422 (`tests/test_api.py:297`) | ack `rejected` (`api/api.py:266-273`) |

- `commands.yaml` thiếu hoặc sai: `api` vẫn chạy, từ chối mọi lệnh, `meta/commands` mang trường `error` (`api/api.py:55-57`).
- Kiểm tra lệnh trước, trạng thái sau: lệnh sai tới thiết bị offline trả 422 (`api/README.md:76`).
- Gói file lặp hoặc lộn thứ tự đều được (`api/api.py:161-170`); gói đến sau khi phiên kết thúc bị bỏ qua (`api/api.py:246-247`).
- Thiết bị không online ở máy này: im lặng, vì nhiều máy Edge có thể cùng nhận `cloud/cmd` (`api/api.py:220-224`).
- Broker mất kết nối khi giao OTA: báo lỗi ngay, không để dành (`api/api.py:119-121`).
- ESP không tự kết thúc OTA được: tin có trường `ack` không được tính (`api/api.py:315-316`).

## 6. Bảo mật

- Chạy bằng `edge` (`api/Dockerfile:10`), không có quyền thiết bị.
- Cổng 8000 mở ra LAN và không có xác thực (`docker-compose.yml:55`, `api/README.md:61`).
- Danh sách cho phép: thiết bị, lệnh và tham số không khai đều bị từ chối (`api/api.py:81-88`).
- `dev` bị giới hạn ký tự nên không chèn được `/`, `+`, `#` vào topic (`api/api.py:76`, `api/api.py:142`).
- `POST /ota` chỉ kiểm byte đầu và kích thước, không kiểm chữ ký (`api/api.py:379-382`).

## 7. Giới hạn đã biết

- **GH-03-1.** Lệnh bị từ chối từ Cloud không có phản hồi (`api/api.py:330-333`); web chỉ thấy hết 5 giây chờ xác nhận (`web/app.js:561-564`).
- **GH-03-2.** HTTP 200 chỉ nghĩa là đã đưa lệnh cho broker, ESP làm hay chưa phải xem `ack/<dev>` (`api/README.md:13-14`).
- **GH-03-3.** Không có mã định danh cho từng lệnh; web ghép ack theo tên lệnh (`web/app.js:222`).
- **GH-03-4.** Quy tắc từng tham số là độc lập: `print` nhận `col` 15 cùng chuỗi 16 ký tự (`api/commands.yaml:11-14`) dù LCD khai 16 cột
  (`firmware/main_backup.cpp:6`).
- **GH-03-5.** Chỉ có hai kiểu `int` và `str` (`api/api.py:31-32`), mọi tham số đều bắt buộc (`api/api.py:87`).
- **GH-03-6.** Sửa lệnh phải phát hành image mới (`api/README.md:18-19`).
- **GH-03-7.** Thiết bị mang tên `unknown-ttyUSB0` có chữ hoa nên `api` không nhận lệnh hay file cho nó (`api/api.py:76`, `api/api.py:142`).

## 8. Test liên quan

`tests/test_api.py`, 62 trường hợp:

- lệnh hợp lệ và payload gửi xuống (`tests/test_api.py:37`), 15 lệnh sai trả 422 (`tests/test_api.py:41-66`);
- 200, 409, `/devices`, gateway chết (`tests/test_api.py:69`), `/health` (`tests/test_api.py:81`);
- lệnh từ Cloud (`tests/test_api.py:85`), `meta/commands` khớp YAML (`tests/test_api.py:110`), chín kiểu `commands.yaml` hỏng
  (`tests/test_api.py:127`);
- gói file: ghép, thiếu gói, file sai, hai phiên cùng thiết bị, thiết bị ở máy khác, broker chết (`tests/test_api.py:188`,
  `tests/test_api.py:208`, `tests/test_api.py:229`, `tests/test_api.py:241`, `tests/test_api.py:253`, `tests/test_api.py:269`);
- `POST /ota` và lệnh kiểu cũ (`tests/test_api.py:275`, `tests/test_api.py:291`, `tests/test_api.py:296`, `tests/test_api.py:303`).

## 9. Câu hỏi mở

- **CH-03-1.** Báo cáo có cần minh họa một mô hình ngôn ngữ sinh JSON gọi lệnh không? Repo mới có phần kiểm tra và thực thi.
- **CH-03-2.** Có cần xác thực cho cổng 8000 khi demo ngoài LAN tin cậy không? Repo không có cơ chế nào.
