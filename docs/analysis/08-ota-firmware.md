# 08. Cập nhật firmware ESP từ xa

## 1. Chức năng

Nạp file `.bin` vào ESP đang cắm ở máy Edge, qua chính cáp USB dùng để đọc số liệu, và tự nạp lại bản cũ khi bản mới không chạy. Các ESP khác
vẫn hoạt động. Thuộc mục **5.3**.

## 2. Cách hoạt động

Sơ đồ trình tự: `docs/protocol.md:111-137`.

1. `api` nhận đủ file, giữ khóa "mỗi thiết bị một OTA" và publish `ota/<dev>` gồm `url`, `sha256`, `size`, `version`
   (`api/api.py:106-135`). `version` là `upload-<8 ký tự đầu của sha256>` (`api/api.py:128`).
2. `reader` đóng cổng rồi báo `released` kèm `hold_s` (`reader/reader.py:376-385`).
3. `flasher` ghép yêu cầu đã nhận với tin `released` và tạo một `Job` (`flasher/flasher.py:271-284`).

### Các trạng thái của flasher

| Trạng thái | Việc làm | Tham chiếu |
|---|---|---|
| `downloading` | tải file từ `api` vào thư mục tạm | `flasher/flasher.py:210-211`, `flasher/flasher.py:159-169` |
| `verifying` | so kích thước, sha256; đọc header; hỏi chip; chọn offset | `flasher/flasher.py:170-189` |
| `backup` | `read-flash` đúng vùng sẽ ghi, làm tròn lên 4096 byte | `flasher/flasher.py:213-216` |
| `flashing` | `write-flash`, dùng tối đa nửa thời gian còn lại | `flasher/flasher.py:223-225` |
| `rebooting` | trả cổng, chờ dòng hợp lệ đầu tiên | `flasher/flasher.py:229-231` |
| `done` | cổng đã lên tiếng; tên mới ghi trong `detail` nếu đổi | `flasher/flasher.py:194-195` |
| `rolled_back` | đã nạp lại bản sao lưu | `flasher/flasher.py:245-252` |
| `failed` | lỗi khác, kèm lý do | `flasher/flasher.py:201-203` |

### Kiểm tra header và chip

1. Đủ 24 byte và byte đầu `0xE9` (`flasher/flasher.py:61-64`).
2. ESP8266 không có mã chip trong header, nhận ra qua địa chỉ nạp của đoạn đầu tiên (`flasher/flasher.py:65-67`).
3. Chip khác: đọc mã ở byte 12–13 và tra bảng (`flasher/flasher.py:68-71`, `flasher/flasher.py:41-42`).
4. Chạy `esptool chip-id`, so chip đang cắm với chip trong header; khác nhau thì dừng, chưa ghi gì (`flasher/flasher.py:180-189`).
5. Offset: ESP8266 `0x0`, chip khác `0x10000` (`flasher/flasher.py:74-75`).

### Xác nhận và khôi phục

1. Xác nhận theo **cổng**, không theo tên: `ota/<dev>/alive` phải mang đúng `port` (`flasher/flasher.py:266-270`).
2. Im lặng quá `OTA_CONFIRM_S`: xin lại đúng cổng đó, nạp bản sao lưu (`flasher/flasher.py:234-243`).
3. Dòng hợp lệ đến muộn trong lúc xin lại cổng vẫn tính là thành công (`flasher/flasher.py:239-241`).
4. Ghi lỗi giữa chừng: nạp lại bản sao lưu ngay khi còn giữ cổng (`flasher/flasher.py:226-228`).

### Thử lại

Mỗi lệnh `esptool` chạy tối đa 3 lượt trong cùng một ngân sách thời gian, nghỉ 2 giây; từ lượt hai không quá 115200
(`flasher/flasher.py:118-129`, `flasher/flasher.py:32-34`). Log ghi nguyên lệnh đã chạy (`flasher/flasher.py:133-135`).

### Phân chia thời gian giữ cổng

Với mặc định, `reader` nhả 300 giây (`reader/reader.py:47`). `flasher` tự dừng trước hạn 10 giây (`flasher/flasher.py:36`, `flasher/flasher.py:106`)
và luôn chừa 120 giây cho phần ghi (`flasher/flasher.py:37`, `flasher/flasher.py:215-216`). Như vậy tải, hỏi chip và sao lưu có tối đa
300 − 10 − 120 = 170 giây.

## 3. Cấu hình

| Biến | Mặc định | Ý nghĩa | Đặt ở đâu |
|---|---|---|---|
| `OTA_CONFIRM_S` | `30` giây | chờ dòng hợp lệ sau khi nạp | `flasher/flasher.py:30`, `docker-compose.yml:72` |
| `FLASH_BAUD` | `115200` | tốc độ đọc và ghi flash ở lượt đầu | `flasher/flasher.py:31`, `docker-compose.yml:73`, `.env.example:7` |
| `OTA_HOLD_MAX_S` | `300` giây | `reader` nhả cổng tối đa | `reader/reader.py:47`, `docker-compose.yml:24` |
| `UPLOAD_TIMEOUT_S`, `UPLOAD_MAX_BYTES` | `120` giây, `2097152` | hạn và kích thước file | `api/api.py:27-28`, `docker-compose.yml:53-54` |
| `SAFE_BAUD`, `ATTEMPTS`, `RETRY_WAIT_S` | `115200`, `3`, `2` giây | hằng số thử lại | `flasher/flasher.py:32-34` |
| `RELEASE_WAIT_S`, `MARGIN_S`, `MIN_FLASH_S` | `20`, `10`, `120` giây | hằng số thời gian | `flasher/flasher.py:35-37` |
| `MQTT_HOST`, `MQTT_PORT` | `mosquitto`, `1883` | broker | `flasher/flasher.py:28-29`, `docker-compose.yml:71` |

## 4. Giao tiếp

| Hướng | Topic / địa chỉ | QoS | Tham chiếu |
|---|---|---|---|
| subscribe | `ota/+`, `ota/+/released`, `ota/+/alive` | 1 | `flasher/flasher.py:257` |
| publish | `ack/<dev>`, tiến trình | 1 | `flasher/flasher.py:96-97` |
| publish | `ota/<dev>/done`, `ota/<dev>/failed` | 1 | `flasher/flasher.py:113`, `flasher/flasher.py:288` |
| publish | `ota/<dev>` có `rollback` | 0 | `flasher/flasher.py:235` |
| HTTP | `GET /firmware/<id>` của `api` | | `flasher/flasher.py:161`, `api/api.py:367-373` |
| thiết bị | cổng serial, chỉ khi `reader` đã nhả | | `flasher/flasher.py:79`, `flasher/flasher.py:132` |

Không tin nào có retain. File tạm: `new.bin` và `backup.bin` trong thư mục tạm của container (`flasher/flasher.py:199-200`).

## 5. Xử lý lỗi và trường hợp biên

| Tình huống | Kết quả | Tham chiếu |
|---|---|---|
| File sai kích thước, sha256 hoặc header | `failed`, chưa mở cổng | `flasher/flasher.py:171-178` |
| Hỏi chip hoặc sao lưu lỗi sau khi hết lượt | `failed`, không ghi; kéo EN để chạy lại firmware cũ | `flasher/flasher.py:181-183`, `flasher/flasher.py:217-219` |
| Không còn đủ 120 giây trước khi ghi | `failed`, không ghi | `flasher/flasher.py:220-222` |
| Ghi lỗi | nạp lại bản sao lưu, `rolled_back` | `flasher/flasher.py:226-228` |
| Khôi phục cũng lỗi | `failed`, "cần nạp bằng dây" | `flasher/flasher.py:248-249` |
| `released` không có yêu cầu, hoặc `flasher` đang tắt | trả cổng ngay | `flasher/flasher.py:278-279`, `flasher/flasher.py:285-288` |
| `flasher` không chạy | `reader` tự lấy lại cổng sau `OTA_HOLD_MAX_S` | `reader/reader.py:399-402` |
| `docker stop` khi đang nạp | chờ xong mới tắt | `flasher/flasher.py:300-302`, `docker-compose.yml:77` |

## 6. Bảo mật

- Chạy bằng `edge` (`flasher/Dockerfile:16`), quyền thiết bị giống hệt `reader` (`docker-compose.yml:68-69`).
- `esptool` từ chối chạy khi `reader` chưa nhả cổng (`flasher/flasher.py:132`).
- File không được chạy trên máy Edge; chỉ đọc 24 byte đầu và chuyển cho `esptool` (`flasher/flasher.py:59-71`).
- Không có chữ ký firmware: sha256 chỉ phát hiện file hỏng (`docs/ota.md:100-101`). Ai publish được `cloud/cmd` hoặc tới được cổng 8000 đều nạp được
  firmware bất kỳ.
- Broker nội bộ cho phép ẩn danh, nên process trên host tự publish được `ota/<dev>` với `url` tùy ý (`mosquitto/mosquitto.conf:2`,
  `flasher/flasher.py:84`).

## 7. Giới hạn đã biết

- **GH-08-1.** File tối đa 2 MB (`api/api.py:28`, `web/logic.js:93`). Ở 115200, file trên khoảng 1 MB có thể không kịp sao lưu; con số này là ước
  tính trong tài liệu (`docs/ota.md:64-66`).
- **GH-08-2.** Chỉ ghi vùng ứng dụng, không ghi bootloader và bảng phân vùng (`docs/ota.md:68-69`).
- **GH-08-3.** Khôi phục tự động chỉ phát hiện firmware im lặng. Firmware gửi được một dòng JSON rồi treo vẫn được tính là `done`
  (`flasher/flasher.py:231-233`). Firmware LCD gửi dòng `serial_ready` trước khi khởi tạo màn hình (`firmware/main_backup.cpp:41-42`).
- **GH-08-4.** Bản sao lưu nằm trong thư mục tạm: mất điện lúc đang ghi thì mất cả hai (`docs/ota.md:73`).
- **GH-08-5.** Chỉ nạp được thiết bị đang online (`api/api.py:111-112`) và board có mạch tự reset qua DTR/RTS (`docs/ota.md:74`).
- **GH-08-6.** Thời gian xấu nhất theo hằng số mặc định vượt `stop_grace_period`: hai lần giữ cổng 290 giây, hai lần chờ xác nhận 30 giây và 20 giây chờ
  nhả cổng là 660 giây, so với 600 giây (`flasher/flasher.py:30`, `flasher/flasher.py:35-36`, `docker-compose.yml:77`).
- **GH-08-7.** Thiết bị mang tên có chữ hoa như `unknown-ttyUSB0` không nạp được: gói bị bỏ và chỉ ghi log (`api/api.py:142`, `api/api.py:242-244`), web
  báo nhầm là `api` chưa chạy hoặc là bản cũ (`web/app.js:697`).

## 8. Test liên quan

`tests/test_flasher.py`, 34 trường hợp, dùng MQTT và `esptool` giả (`tests/test_flasher.py:22-24`):

- luồng thành công và thứ tự các bước (`tests/test_flasher.py:111`), file tải sai không đụng cổng (`tests/test_flasher.py:126`);
- sao lưu lỗi không ghi (`tests/test_flasher.py:134`), ghi lỗi thì khôi phục (`tests/test_flasher.py:144`), im lặng thì khôi phục
  (`tests/test_flasher.py:151`), khôi phục lỗi (`tests/test_flasher.py:170`), thiếu thời gian (`tests/test_flasher.py:176`);
- đổi tên thiết bị, dòng đến muộn (`tests/test_flasher.py:202`, `tests/test_flasher.py:209`);
- chọn chip và offset, sai chip, không phải ảnh ESP, bảng mã chip khớp `esptool` (`tests/test_flasher.py:225`, `tests/test_flasher.py:237`,
  `tests/test_flasher.py:246`, `tests/test_flasher.py:259`);
- thử lại và hạ baud, hết thời gian, log lệnh (`tests/test_flasher.py:267`, `tests/test_flasher.py:280`, `tests/test_flasher.py:287`).

Phần nhận file ở `tests/test_api.py:146-312`, phần nhả cổng ở `tests/test_reader.py:236-349`.

Thư mục `ota-test/` **không có** trong repo và cũng không có trong lịch sử commit, nên không có kịch bản nào để phân tích.

## 9. Câu hỏi mở

- **CH-08-1.** OTA đã chạy trọn vẹn trên ESP thật chưa? Commit `79ab0b4` thêm thử lại và hạ baud, nhưng repo không có log của một lần nạp thành công.
- **CH-08-2.** Thư mục `ota-test/` nêu trong yêu cầu đang nằm ở đâu, và gồm những kịch bản nào?
- **CH-08-3.** Thời gian đọc và ghi thực tế ở 115200 và 460800 là bao nhiêu? Repo chỉ có con số ước tính.
- **CH-08-4.** Đã thử với ESP8266 và các dòng ESP32 khác chưa? Test chỉ dùng ảnh giả.
