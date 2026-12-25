# 11. Hạn chế và hướng phát triển

File này gom mục 7 (Giới hạn đã biết) và mục 9 (Câu hỏi mở) của các file 00 đến 10, nên không theo khung chín mục. Có 60 giới hạn và 29 câu hỏi mở.
Sửa nội dung thì sửa ở file gốc trước.

## A. Giới hạn đã biết

### 00. Tổng quan hệ thống

- **[GH-00-1](00-tong-quan.md).** Giá trị mặc định `TAG=2.6` (`docker-compose.yml:63`, `.env.example:2`) không dùng được cho `flasher`: `README.md:94` ghi `flasher` chỉ có từ bản phát hành sau 2.6.
- **[GH-00-2](00-tong-quan.md).** Mã nguồn trong repo chỉ có firmware `esp-blink` và `esp-lcd`. Firmware cho `esp-dht`, `esp-adc` (khai ở `api/commands.yaml:19-25`) không có; ngược lại `esp-blink` không có trong `commands.yaml` nên không nhận lệnh nào (`firmware/src/main.cpp:6`, `api/api.py:81-83`).

### 01. Docker cho Embedded/Edge

- **[GH-01-1](01-docker-edge.md).** `reader` đặt `ENV APP_VERSION` trước `pip install` (`reader/Dockerfile:2-6`), nên đổi số phiên bản làm mất cache của lớp cài thư viện.
- **[GH-01-2](01-docker-edge.md).** `reader` không dùng `--no-cache-dir` khi cài thư viện (`reader/Dockerfile:6`), khác `logger` (`logger/Dockerfile:4`) và `api` (`api/Dockerfile:4`).
- **[GH-01-3](01-docker-edge.md).** Thư viện Python không ghim phiên bản, trừ `esptool==5.7.0` (`flasher/requirements.txt:1`, `api/requirements.txt:1-5`, `reader/requirements.txt:1-2`). Build lại cùng mã nguồn có thể ra thư viện khác.
- **[GH-01-4](01-docker-edge.md).** cgroup chỉ phân biệt được loại thiết bị, không phân biệt từng cổng (`reader/README.md:57`).
- **[GH-01-5](01-docker-edge.md).** udev rule chỉ khớp hai cổng USB của một máy cụ thể (`99-esp.rules:1-2`); máy khác phải sửa hoặc dùng nhóm `dialout`.
- **[GH-01-6](01-docker-edge.md).** `commands.yaml` nằm trong image (`api/Dockerfile:8`) và không được mount (`docker-compose.yml:56-57`). Bản chép sang nhánh `deploy` (`.github/workflows/deploy-branch.yml:25`) vì vậy không có tác dụng khi chạy.

### 02. reader: serial gateway

- **[GH-02-1](02-reader.md).** Danh sách cổng đang nhả chỉ nằm trong bộ nhớ (`reader/reader.py:59`). `reader` khởi động lại giữa lúc nạp sẽ quên; khi đó chỉ còn khóa `exclusive`, tức không được bảo vệ ở khoảng giữa hai lệnh `esptool`.
- **[GH-02-2](02-reader.md).** Lệnh tới khi cổng chưa mở hoặc thiết bị không có thì bị bỏ, chỉ ghi log, không trả ack lỗi (`reader/reader.py:263-265`, `reader/reader.py:299-301`).
- **[GH-02-3](02-reader.md).** Dòng dài hơn 512 byte bị cắt khúc (`reader/reader.py:220-223`), nên không còn là một JSON.
- **[GH-02-4](02-reader.md).** Trường `ts` và `port` do firmware gửi sẽ bị ghi đè (`reader/reader.py:255-256`).
- **[GH-02-5](02-reader.md).** Dòng heartbeat không được publish, nên trường khác đặt chung dòng (ví dụ `fw`) không tới được Cloud hay web (`reader/reader.py:249-253`).
- **[GH-02-6](02-reader.md).** Một baud chung cho mọi cổng (`reader/reader.py:200`).

### 03. api: REST và Function Calling

- **[GH-03-1](03-api-function-calling.md).** Lệnh bị từ chối từ Cloud không có phản hồi (`api/api.py:330-333`); web chỉ thấy hết 5 giây chờ xác nhận (`web/app.js:561-564`).
- **[GH-03-2](03-api-function-calling.md).** HTTP 200 chỉ nghĩa là đã đưa lệnh cho broker, ESP làm hay chưa phải xem `ack/<dev>` (`api/README.md:13-14`).
- **[GH-03-3](03-api-function-calling.md).** Không có mã định danh cho từng lệnh; web ghép ack theo tên lệnh (`web/app.js:222`).
- **[GH-03-4](03-api-function-calling.md).** Quy tắc từng tham số là độc lập: `print` nhận `col` 15 cùng chuỗi 16 ký tự (`api/commands.yaml:11-14`) dù LCD khai 16 cột (`firmware/main_backup.cpp:6`).
- **[GH-03-5](03-api-function-calling.md).** Chỉ có hai kiểu `int` và `str` (`api/api.py:31-32`), mọi tham số đều bắt buộc (`api/api.py:87`).
- **[GH-03-6](03-api-function-calling.md).** Sửa lệnh phải phát hành image mới (`api/README.md:18-19`).
- **[GH-03-7](03-api-function-calling.md).** Thiết bị mang tên `unknown-ttyUSB0` có chữ hoa nên `api` không nhận lệnh hay file cho nó (`api/api.py:76`, `api/api.py:142`).

### 04. MQTT nội bộ, bridge lên Cloud và logger

- **[GH-04-1](04-mqtt-cloud.md).** File CSV không xoay vòng, tăng mãi (`logger/README.md:32`).
- **[GH-04-2](04-mqtt-cloud.md).** `logger` không ghi `ack` và `status` (`logger/logger.py:11`).
- **[GH-04-3](04-mqtt-cloud.md).** Nhiều máy Edge dùng chung broker thì `meta/commands` và `status/gateway` ghi đè nhau, vì tên topic không chứa tên máy (`docs/protocol.md:103`, `reader/reader.py:55`, `api/api.py:24`).
- **[GH-04-4](04-mqtt-cloud.md).** Các publish ở QoS 0 có thể mất tin; số liệu không được gửi lại (`reader/reader.py:258`).
- **[GH-04-5](04-mqtt-cloud.md).** Broker nội bộ không có xác thực (`mosquitto/mosquitto.conf:2`).

### 05. Dashboard web

- **[GH-05-1](05-web-dashboard.md).** Biểu đồ chỉ có dữ liệu từ lúc mở trang (`web/README.md:110`).
- **[GH-05-2](05-web-dashboard.md).** Trường `fw` chỉ được đọc từ tin `sensor/<dev>` (`web/app.js:205-207`). Firmware nháy LED đặt `fw` trong dòng heartbeat (`firmware/src/main.cpp:6`), nên phiên bản của nó không hiện trên web (xem GH-02-5).
- **[GH-05-3](05-web-dashboard.md).** Ack ghép theo tên lệnh, không theo mã riêng (`web/app.js:222`): hai người cùng gửi một lệnh thì ack của người này kết thúc lượt chờ của người kia.
- **[GH-05-4](05-web-dashboard.md).** Đóng trang khi chưa gửi hết file thì phiên hỏng, phải chờ `api` hết hạn mới gửi lại được (`docs/ota.md:57-58`).
- **[GH-05-5](05-web-dashboard.md).** Tính sha256 cần trang https hoặc localhost (`web/app.js:649`).

### 06. Cập nhật container từ xa

- **[GH-06-1](06-ota-container.md).** Cập nhật và quay lại đều làm bằng tay; không có bước tự kiểm tra sức khỏe rồi tự quay lại (`README.md:86-93`).
- **[GH-06-2](06-ota-container.md).** `TAG` không điều khiển `mosquitto` và `portainer-agent` (`docker-compose.yml:3`, `docker-compose.yml:85`).
- **[GH-06-3](06-ota-container.md).** `eclipse-mosquitto:2` là tag động, hai lần kéo có thể ra hai bản khác nhau (`docker-compose.yml:3`).
- **[GH-06-4](06-ota-container.md).** Script không chặn việc phát hành trùng số (`scripts/release.sh:6-10`).
- **[GH-06-5](06-ota-container.md).** Quay lại số cũ có giới hạn: phải là bản có đủ bốn image (`README.md:94-95`), và image quá cũ không hiểu cấu hình compose mới (`README.md:148-150`).

### 07. Quản lý container từ xa bằng Portainer

- **[GH-07-1](07-quan-ly-tu-xa.md).** Agent không có `AGENT_SECRET` (`docker-compose.yml:83-90`, `portainer/README.md:55`).
- **[GH-07-2](07-quan-ly-tu-xa.md).** Cổng 9001 mở trên mọi giao diện, không giới hạn địa chỉ (`docker-compose.yml:86`).
- **[GH-07-3](07-quan-ly-tu-xa.md).** Server phải tới được IP của máy Edge (`portainer/README.md:33`), nên không quản lý được máy ở mạng khác nếu không có đường mạng riêng.

### 08. Cập nhật firmware ESP từ xa

- **[GH-08-1](08-ota-firmware.md).** File tối đa 2 MB (`api/api.py:28`, `web/logic.js:93`). Ở 115200, file trên khoảng 1 MB có thể không kịp sao lưu; con số này là ước tính trong tài liệu (`docs/ota.md:64-66`).
- **[GH-08-2](08-ota-firmware.md).** Chỉ ghi vùng ứng dụng, không ghi bootloader và bảng phân vùng (`docs/ota.md:68-69`).
- **[GH-08-3](08-ota-firmware.md).** Khôi phục tự động chỉ phát hiện firmware im lặng. Firmware gửi được một dòng JSON rồi treo vẫn được tính là `done` (`flasher/flasher.py:231-233`). Firmware LCD gửi dòng `serial_ready` trước khi khởi tạo màn hình (`firmware/main_backup.cpp:41-42`).
- **[GH-08-4](08-ota-firmware.md).** Bản sao lưu nằm trong thư mục tạm: mất điện lúc đang ghi thì mất cả hai (`docs/ota.md:73`).
- **[GH-08-5](08-ota-firmware.md).** Chỉ nạp được thiết bị đang online (`api/api.py:111-112`) và board có mạch tự reset qua DTR/RTS (`docs/ota.md:74`).
- **[GH-08-6](08-ota-firmware.md).** Thời gian xấu nhất theo hằng số mặc định vượt `stop_grace_period`: hai lần giữ cổng 290 giây, hai lần chờ xác nhận 30 giây và 20 giây chờ nhả cổng là 660 giây, so với 600 giây (`flasher/flasher.py:30`, `flasher/flasher.py:35-36`, `docker-compose.yml:77`).
- **[GH-08-7](08-ota-firmware.md).** Thiết bị mang tên có chữ hoa như `unknown-ttyUSB0` không nạp được: gói bị bỏ và chỉ ghi log (`api/api.py:142`, `api/api.py:242-244`), web báo nhầm là `api` chưa chạy hoặc là bản cũ (`web/app.js:697`).

### 09. Bảo mật

- **[GH-09-1](09-bao-mat.md).** `POST /cmd` và `POST /ota` không có xác thực, ai trong LAN cũng gửi được (`docker-compose.yml:55`, `docs/ota.md:100-101`).
- **[GH-09-2](09-bao-mat.md).** Firmware không có chữ ký (`docs/ota.md:101`).
- **[GH-09-3](09-bao-mat.md).** `portainer-agent` tương đương root trên máy Edge và tin client đầu tiên (`portainer/README.md:53-56`).
- **[GH-09-4](09-bao-mat.md).** Container `reader` và `flasher` thấy toàn bộ `/dev`, dùng chung `/dev/pts` và `/dev/shm` với host; `edge` có uid 1000, thường trùng uid người dùng trên Pi (`reader/README.md:37-41`).
- **[GH-09-5](09-bao-mat.md).** File mẫu bridge chứa một địa chỉ broker cụ thể, không phải giá trị giữ chỗ (`mosquitto/bridge.conf.example:2`), khác `web/config.js:3`. File này còn được chép sang nhánh `deploy` (`.github/workflows/deploy-branch.yml:27`).
- **[GH-09-6](09-bao-mat.md).** `.env` từng nằm trong git từ commit `272e44c` tới khi bị xóa ở `c250269`, nên nội dung cũ vẫn còn trong lịch sử.
- **[GH-09-7](09-bao-mat.md).** Với `.env.example`, nhóm được cấp là `dialout` và tắt kiểm tra (`.env.example:4-5`): container mở được mọi cổng USB serial, không chỉ ESP.

### 10. Kiểm thử

- **[GH-10-1](10-kiem-thu.md).** Không có test nào chạy trên phần cứng thật; `esptool` luôn là bản giả (`tests/test_flasher.py:56-76`).
- **[GH-10-2](10-kiem-thu.md).** `web/app.js` và `web/demo.js` không có test (`tests/test_web.mjs:4` chỉ import `logic.js`).
- **[GH-10-3](10-kiem-thu.md).** Không có test tích hợp nhiều service trong repo; thử cả hệ thống phải làm tay (`README.md:162-197`).
- **[GH-10-4](10-kiem-thu.md).** Repo không có workflow chạy test: chỉ có hai workflow triển khai (`.github/workflows/pages.yml:1`, `.github/workflows/deploy-branch.yml:1`).
- **[GH-10-5](10-kiem-thu.md).** Test chạy với Python 3.12.3 ở lần này, còn image dùng Python 3.11 (`reader/Dockerfile:1`).
- **[GH-10-6](10-kiem-thu.md).** Chưa có test cho đường lệnh `cmd/<dev>` xuống cổng serial (`reader/reader.py:261-271`, `reader/reader.py:297-302`).
- **[GH-10-7](10-kiem-thu.md).** `pytest.ini:3` còn khai thư mục `scripts`, nơi hiện chỉ có `release.sh`.

## B. Hướng phát triển

Đây là **đề xuất** suy ra trực tiếp từ các giới hạn ở trên, chưa có trong mã nguồn.

| Hướng | Giải quyết |
|---|---|
| Thêm xác thực cho `api` | GH-09-1 |
| Ký firmware và kiểm chữ ký trước khi nạp | GH-09-2 |
| Đặt `AGENT_SECRET`, giới hạn địa chỉ được tới cổng 9001 | GH-07-1, GH-07-2, GH-09-3 |
| Trả ack lỗi cho lệnh từ Cloud bị từ chối, thêm mã định danh cho từng lệnh | GH-03-1, GH-03-3, GH-05-3, GH-02-2 |
| Đưa `fw` của thiết bị chỉ có heartbeat lên web | GH-02-5, GH-05-2 |
| Thêm tên máy Edge vào topic `status/gateway` và `meta/commands` | GH-04-3 |
| Xoay vòng file CSV | GH-04-1 |
| Phát hành bản có đủ bốn image rồi đổi `TAG` mặc định | GH-00-1 |
| Ghim phiên bản thư viện và image nền | GH-01-3, GH-06-3 |
| Chạy test tự động khi push, thêm test cho `web/app.js` và đường lệnh serial | GH-10-2, GH-10-4, GH-10-6 |
| Xác nhận firmware mới chặt hơn một dòng JSON | GH-08-3 |

## C. Chỗ mã nguồn và tài liệu lệch nhau

| Mã | Tài liệu | Mã nguồn hoặc cấu hình |
|---|---|---|
| LT-1 | `README.md:50-54` yêu cầu `99-esp.rules` dùng `GROUP:="esp"` và có lệnh `grep` để kiểm tra | File dùng `GROUP="esp"` (`99-esp.rules:1-2`), nên lệnh `grep` đó không tìm thấy gì |
| LT-2 | `README.md:94` ghi `flasher` chỉ có từ bản sau 2.6 | Mặc định là 2.6 cho cả `flasher` (`docker-compose.yml:63`, `.env.example:2`) |
| LT-3 | `docs/ota.md:38` bảo xem `fw` trên web để biết đúng bản; `docs/protocol.md:12` khuyên nên có `fw` | `fw` chỉ hiện khi nằm trong tin `sensor/` (`web/app.js:205-207`), còn heartbeat không được publish (`reader/reader.py:249-253`). Firmware nháy LED đặt `fw` đúng ở dòng heartbeat (`firmware/src/main.cpp:6`) nên không hiện |
| LT-4 | `reader/README.md:24` nói cài thư viện trước để tận dụng cache | `ENV APP_VERSION` nằm trước `pip install` (`reader/Dockerfile:2-6`), nên đổi phiên bản là mất cache |
| LT-5 | `README.md:7` chỉ ghi `sensor/#` lên EMQX Cloud | Bridge mẫu còn đưa lên `status/#`, `ack/#`, `meta/#` (`mosquitto/bridge.conf.example:12-14`) |
| LT-6 | `README.md:84` nói `TAG` quyết định phiên bản của cả hệ thống | `mosquitto` và `portainer-agent` không theo `TAG` (`docker-compose.yml:3`, `docker-compose.yml:85`) |
| LT-7 | `reader/README.md:37-38` nói cgroup mặc định cho mở pts, còn `reader/README.md:98` nói phải thêm `c 136` | Hai câu trong cùng tài liệu mâu thuẫn; compose không khai 136 (`docker-compose.yml:17`) |
| LT-8 | `reader/README.md:118-119` nói `unknown-*` có chữ hoa nên `api` không nhận | Đúng với `ttyUSB0`, sai với cổng giả lập: `unknown-pts-3` (`tests/test_reader.py:59-62`) khớp mẫu tên của `api` (`api/api.py:142`), nên nhận được file OTA |
| LT-9 | `docs/protocol.md:11` nói giá trị số liệu là số | Firmware LCD gửi trường `stage` là chuỗi (`firmware/main_backup.cpp:41-46`), được publish ở `sensor/esp-lcd` và ghi vào CSV |
| LT-10 | `docs/protocol.md:61-75` liệt kê các topic | Thiếu `status/edge/<máy>` mà web có xử lý và không service nào publish (`web/app.js:190-196`) |

## D. Câu hỏi mở

### 00. Tổng quan hệ thống

- **[CH-00-1](00-tong-quan.md).** Số phiên bản nào đang chạy thật trên từng máy Edge? Repo không ghi, vì `.env` không nằm trong git (`.gitignore:7`).
- **[CH-00-2](00-tong-quan.md).** Firmware `esp-dht` và `esp-adc` nằm ở đâu? Phần "Sensor" của mục 5.4 cần mã này để phân tích việc đọc cảm biến.

### 01. Docker cho Embedded/Edge

- **[CH-01-1](01-docker-edge.md).** Dung lượng image arm/v7 ở `README.md:103-109` được đo trên bản nào? Repo không có script hay log đo.
- **[CH-01-2](01-docker-edge.md).** Đã chạy đủ hệ thống trên BeagleBone chưa? `README.md:100` khẳng định chạy được, repo không có bằng chứng kiểm thử.
- **[CH-01-3](01-docker-edge.md).** `mosquitto` và `portainer-agent` chạy bằng user nào trong container? Compose không khai `user` (`docker-compose.yml:2-9`, `docker-compose.yml:83-90`).

### 02. reader: serial gateway

- **[CH-02-1](02-reader.md).** Số cổng tối đa mà `reader` chịu được trên Pi hoặc BeagleBone là bao nhiêu? Mã nguồn không giới hạn và không có phép đo.
- **[CH-02-2](02-reader.md).** Khóa `exclusive` có tác dụng giữa hai container trên cổng ttyUSB thật không? Test chỉ dùng pseudo-terminal trong một process (`tests/test_reader.py:338-349`).

### 03. api: REST và Function Calling

- **[CH-03-1](03-api-function-calling.md).** Báo cáo có cần minh họa một mô hình ngôn ngữ sinh JSON gọi lệnh không? Repo mới có phần kiểm tra và thực thi.
- **[CH-03-2](03-api-function-calling.md).** Có cần xác thực cho cổng 8000 khi demo ngoài LAN tin cậy không? Repo không có cơ chế nào.

### 04. MQTT nội bộ, bridge lên Cloud và logger

- **[CH-04-1](04-mqtt-cloud.md).** Ai publish `status/edge/<máy>`? Web có xử lý với giá trị `1` và `0` (`web/app.js:241-244`), nhưng file mẫu đặt `notifications false` và không service nào gửi topic này. Có thể do `bridge.conf` thật cấu hình khác file mẫu.
- **[CH-04-2](04-mqtt-cloud.md).** `bridge.conf` thật có giống file mẫu về topic và QoS không? File thật không được đọc khi viết tài liệu này.
- **[CH-04-3](04-mqtt-cloud.md).** QoS hiệu dụng của `sensor/#` khi tới Cloud là bao nhiêu? `reader` publish QoS 0 còn bridge khai QoS 1; repo không có phép đo.
- **[CH-04-4](04-mqtt-cloud.md).** Tin phát sinh lúc mất Internet có được bridge gửi bù không? Repo không có cấu hình hàng đợi hay phép thử.

### 05. Dashboard web

- **[CH-05-1](05-web-dashboard.md).** ACL thật trên EMQX đã đặt đúng bảng ở mục 6 chưa? Cấu hình nằm trên Cloud, không có trong repo.
- **[CH-05-2](05-web-dashboard.md).** Giới hạn 1 MB mỗi tin và 10 tin/giây (`docs/protocol.md:177-178`) có đúng với gói EMQX đang dùng không? Repo chỉ dẫn lại tài liệu của EMQX.
- **[CH-05-3](05-web-dashboard.md).** Trang đã thử trên những trình duyệt nào? Repo không ghi.

### 06. Cập nhật container từ xa

- **[CH-06-1](06-ota-container.md).** Những số phiên bản nào đã phát hành và bản nào từng được dùng để quay lại? Repo không có git tag hay nhật ký phát hành.
- **[CH-06-2](06-ota-container.md).** Khi nào phát hành bản đầu tiên có đủ `flasher`, để đổi giá trị mặc định `2.6`?

### 07. Quản lý container từ xa bằng Portainer

- **[CH-07-1](07-quan-ly-tu-xa.md).** Agent `2.45.6` đã chạy thật trên arm/v7 chưa? Bảng kiến trúc ở `README.md:103-109` không có dòng cho Portainer.
- **[CH-07-2](07-quan-ly-tu-xa.md).** Có định đặt `AGENT_SECRET` cho buổi demo không?

### 08. Cập nhật firmware ESP từ xa

- **[CH-08-1](08-ota-firmware.md).** OTA đã chạy trọn vẹn trên ESP thật chưa? Commit `79ab0b4` thêm thử lại và hạ baud, nhưng repo không có log của một lần nạp thành công.
- **[CH-08-2](08-ota-firmware.md).** Thư mục `ota-test/` nêu trong yêu cầu đang nằm ở đâu, và gồm những kịch bản nào?
- **[CH-08-3](08-ota-firmware.md).** Thời gian đọc và ghi thực tế ở 115200 và 460800 là bao nhiêu? Repo chỉ có con số ước tính.
- **[CH-08-4](08-ota-firmware.md).** Đã thử với ESP8266 và các dòng ESP32 khác chưa? Test chỉ dùng ảnh giả.

### 09. Bảo mật

- **[CH-09-1](09-bao-mat.md).** Kết nối giữa Portainer Server và agent được mã hóa thế nào? Repo không cấu hình phần này.
- **[CH-09-2](09-bao-mat.md).** `.env` cũ trong lịch sử git có chứa bí mật không? Nội dung không được đọc khi viết tài liệu này.
- **[CH-09-3](09-bao-mat.md).** Mỗi máy Edge đã dùng tài khoản bridge riêng chưa, và ACL của các tài khoản đó ra sao? Cấu hình nằm trên Cloud.

### 10. Kiểm thử

- **[CH-10-1](10-kiem-thu.md).** Có biên bản thử trên phần cứng thật (Pi, BeagleBone, ESP) để đưa vào báo cáo không? Repo không có.
- **[CH-10-2](10-kiem-thu.md).** Độ phủ mã nguồn là bao nhiêu? Dự án không cấu hình công cụ đo.
