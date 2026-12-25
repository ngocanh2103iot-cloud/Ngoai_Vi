# 04. MQTT nội bộ, bridge lên Cloud và logger

## 1. Chức năng

Broker Mosquitto nội bộ nối các service trên máy Edge; bridge đưa một phần topic lên EMQX Cloud qua TLS và nhận lệnh về. `logger` ghi số liệu
ra CSV trên máy Edge. Thuộc mục **5.4**.

## 2. Cách hoạt động

1. Mosquitto nghe cổng 1883, cho phép ẩn danh, và nạp thêm cấu hình trong `conf.d` (`mosquitto/mosquitto.conf:1-3`).
2. Compose mount `bridge.conf` vào `conf.d` cùng gói chứng chỉ CA của host (`docker-compose.yml:6-8`).
3. Bridge nối tới Cloud ở cổng 8883 (`mosquitto/bridge.conf.example:2`), kiểm tra chứng chỉ bằng `bridge_cafile`
   (`mosquitto/bridge.conf.example:6`).
4. Bốn nhóm topic đi lên và một topic đi xuống, đều khai QoS 1 (`mosquitto/bridge.conf.example:10-14`).
5. `logger` nhận `sensor/+`, thêm một dòng vào CSV cho mỗi tin (`logger/logger.py:21`, `logger/logger.py:33-40`).

## 3. Cấu hình

### Bridge (file mẫu)

| Tham số | Giá trị trong file mẫu | Ý nghĩa | Tham chiếu |
|---|---|---|---|
| `address` | địa chỉ broker, cổng 8883 | đích của bridge | `mosquitto/bridge.conf.example:2` |
| `remote_clientid`, `remote_username`, `remote_password` | để che hoặc trống | mỗi máy Edge tự điền | `mosquitto/bridge.conf.example:3-5` |
| `bridge_cafile` | `/mosquitto/certs/ca-certificates.crt` | CA để kiểm tra broker | `mosquitto/bridge.conf.example:6` |
| `bridge_protocol_version` | `mqttv311` | phiên bản giao thức | `mosquitto/bridge.conf.example:7` |
| `try_private` | `false` | không báo với broker đích rằng đây là bridge | `mosquitto/bridge.conf.example:8` |
| `notifications` | `false` | bridge không publish trạng thái kết nối của nó | `mosquitto/bridge.conf.example:9` |

### logger

| Biến | Mặc định | Ý nghĩa | Đặt ở đâu |
|---|---|---|---|
| `MQTT_HOST`, `MQTT_PORT` | `mosquitto`, `1883` | broker | `logger/logger.py:9-10`, `docker-compose.yml:38` |
| `TOPIC_DATA` | `sensor/+` | topic cần ghi | `logger/logger.py:11`, compose không khai |
| `CSV_PATH` | `/data/sensor.csv` | file kết quả | `logger/logger.py:12`, compose không khai |

## 4. Giao tiếp

### Toàn bộ topic

"Cloud" cho biết topic có được khai trong bridge mẫu hay không. QoS là QoS lúc publish.

| Topic | Publish | Subscribe | QoS | Retain | Cloud |
|---|---|---|---|---|---|
| `sensor/<dev>` | `reader` (`reader/reader.py:258`) | `logger` (`logger/logger.py:21`), web (`web/app.js:9`) | 0 | không | lên (`mosquitto/bridge.conf.example:10`) |
| `ack/<dev>` | `reader` (`reader/reader.py:258`, `reader/reader.py:352`), `api` (`api/api.py:195`, `api/api.py:272`) | `api` (`api/api.py:302`), web | 0 | không | lên (`mosquitto/bridge.conf.example:13`) |
| `ack/<dev>` (tiến trình OTA) | `flasher` (`flasher/flasher.py:96-97`) | `api`, web | 1 | không | lên |
| `status/<dev>` | `reader` (`reader/reader.py:89`) | `api` (`api/api.py:302`), `reader` (`reader/reader.py:280`), web | 0 | có | lên (`mosquitto/bridge.conf.example:12`) |
| `status/gateway` | `reader`, và broker qua Last Will (`reader/reader.py:412`) | như trên | 0 | có | lên |
| `meta/commands` | `api` (`api/api.py:303`) | web (`web/app.js:9`) | 1 | có | lên (`mosquitto/bridge.conf.example:14`) |
| `cloud/cmd` | web (`web/app.js:152`) | `api` (`api/api.py:302`) | 0 cho lệnh, 1 cho gói file | không | xuống (`mosquitto/bridge.conf.example:11`) |
| `cmd/<dev>` | `api` (`api/api.py:294`) | `reader` (`reader/reader.py:280`) | 0 | không | không |
| `ota/<dev>` | `api` (`api/api.py:120`), `flasher` khi xin lại cổng (`flasher/flasher.py:235`) | `reader` (`reader/reader.py:281`), `flasher` (`flasher/flasher.py:257`) | 0 | không | không |
| `ota/<dev>/released` | `reader` (`reader/reader.py:384-385`) | `flasher` (`flasher/flasher.py:257`) | 1 | không | không |
| `ota/<dev>/alive` | `reader` (`reader/reader.py:248`) | `flasher` (`flasher/flasher.py:257`) | 1 | không | không |
| `ota/<dev>/done`, `ota/<dev>/failed` | `flasher` (`flasher/flasher.py:113`, `flasher/flasher.py:288`) | `reader` (`reader/reader.py:281`) | 1 | không | không |
| `status/edge/<máy>` | không có mã nào trong repo publish | web (`web/app.js:190`) | | | xem CH-04-1 |

### Last Will

Chỉ `reader` đặt Last Will: `status/gateway` = `offline`, retain (`reader/reader.py:412`). Khi thoát chủ động, `reader` tự publish `offline`
vì lúc đó broker không gửi Last Will (`reader/reader.py:436`). `api` coi mọi thiết bị là offline khi gateway không online
(`api/api.py:279-281`).

### File CSV

Ba cột `time`, `dev`, `data` (`logger/logger.py:36`):

- `time`: giờ máy Edge lúc ghi, chính xác tới giây (`logger/logger.py:39`);
- `dev`: lấy từ topic, không lấy từ payload (`logger/logger.py:37`);
- `data`: phần còn lại của payload dạng JSON gọn, đã bỏ `dev` (`logger/logger.py:38-40`).

File nằm ở `./data` trên host (`docker-compose.yml:40`).

## 5. Xử lý lỗi và trường hợp biên

- Broker nội bộ khởi động lại: `reader` gửi lại toàn bộ trạng thái (`reader/reader.py:276-279`), `api` gửi lại `meta/commands`
  (`api/api.py:303`). `mosquitto.conf` không bật lưu trữ (`mosquitto/mosquitto.conf:1-3`).
- Máy Edge rớt mạng: tin `online` retain trên Cloud không tự mất. `reader` gửi lại mỗi 20 giây và phía xem coi quá 60 giây không có tin mới
  là mất liên lạc (`docs/protocol.md:77-80`).
- `logger` bỏ qua tin không phải JSON, không phải object, hoặc có `hb` (`logger/logger.py:25-31`).
- Mỗi tin mở file, ghi rồi đóng; tạo header nếu file chưa có (`logger/logger.py:32-36`).

## 6. Bảo mật

- Cổng 1883 chỉ mở ở `127.0.0.1` của host (`docker-compose.yml:4`), nhưng cho phép ẩn danh (`mosquitto/mosquitto.conf:2`): mọi container cùng
  mạng compose và mọi process trên host đều publish được, kể cả `cmd/<dev>` và `ota/<dev>`.
- Kết nối lên Cloud dùng TLS, có kiểm tra CA (`mosquitto/bridge.conf.example:2`, `mosquitto/bridge.conf.example:6`).
- `bridge.conf` chứa mật khẩu, nằm trong `.gitignore` (`.gitignore:5`) và được mount chỉ đọc (`docker-compose.yml:7`).
- `ota/#` và `cmd/#` không có trong bridge mẫu, nên không gửi thẳng từ Cloud được (`mosquitto/bridge.conf.example:10-14`).
- ACL phía Cloud: [05-web-dashboard.md](05-web-dashboard.md) mục 6.

## 7. Giới hạn đã biết

- **GH-04-1.** File CSV không xoay vòng, tăng mãi (`logger/README.md:32`).
- **GH-04-2.** `logger` không ghi `ack` và `status` (`logger/logger.py:11`).
- **GH-04-3.** Nhiều máy Edge dùng chung broker thì `meta/commands` và `status/gateway` ghi đè nhau, vì tên topic không chứa tên máy
  (`docs/protocol.md:103`, `reader/reader.py:55`, `api/api.py:24`).
- **GH-04-4.** Các publish ở QoS 0 có thể mất tin; số liệu không được gửi lại (`reader/reader.py:258`).
- **GH-04-5.** Broker nội bộ không có xác thực (`mosquitto/mosquitto.conf:2`).

## 8. Test liên quan

- `tests/test_logger.py:7-20`: ghi số liệu, bỏ heartbeat và tin không phải JSON.
- `tests/test_reader.py:196`: gửi lại trạng thái khi nối lại. `tests/test_api.py:110`: `meta/commands` có QoS 1 và retain.
- Không có test tự động cho cấu hình Mosquitto và bridge.

## 9. Câu hỏi mở

- **CH-04-1.** Ai publish `status/edge/<máy>`? Web có xử lý với giá trị `1` và `0` (`web/app.js:241-244`), nhưng file mẫu đặt
  `notifications false` và không service nào gửi topic này. Có thể do `bridge.conf` thật cấu hình khác file mẫu.
- **CH-04-2.** `bridge.conf` thật có giống file mẫu về topic và QoS không? File thật không được đọc khi viết tài liệu này.
- **CH-04-3.** QoS hiệu dụng của `sensor/#` khi tới Cloud là bao nhiêu? `reader` publish QoS 0 còn bridge khai QoS 1; repo không có phép đo.
- **CH-04-4.** Tin phát sinh lúc mất Internet có được bridge gửi bù không? Repo không có cấu hình hàng đợi hay phép thử.
