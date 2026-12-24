# flasher: nạp firmware ESP

Luôn chạy ở trạng thái chờ. Khi reader nhả một cổng, flasher tải firmware, kiểm tra, sao lưu, nạp bằng esptool rồi trả
cổng. Cách dùng: [docs/ota.md](../docs/ota.md). Topic và trình tự: [docs/protocol.md](../docs/protocol.md#ota-cập-nhật-firmware).

## Biến môi trường

| Biến | Mặc định | |
|---|---|---|
| `OTA_CONFIRM_S` | `30` | giây chờ cổng vừa nạp gửi dòng JSON hợp lệ đầu tiên, quá thì nạp lại bản cũ |
| `FLASH_BAUD` | `115200` | tốc độ đọc và ghi flash; dây tốt thì tăng lên `460800` cho file lớn |
| `MQTT_HOST`, `MQTT_PORT` | `mosquitto`, `1883` | |

Đặt `OTA_CONFIRM_S`, `FLASH_BAUD` trong `.env`.

## Quyền

Giống hệt reader: `group_add` nhóm `esp`, cgroup 188 và 166, mount `/dev`, user `edge` không phải root, không
`privileged`, không `docker.sock`. `tests/test_compose.py` kiểm tra hai khối này luôn trùng nhau.

## Quyết định thiết kế

- Chỉ dùng `read-flash` và `write-flash` trên đúng vùng sẽ ghi, không `erase-flash`. `write-flash` tự so lại hash.
- Hỏi chip đang cắm bằng `chip-id` trước, rồi chọn offset theo chip và dùng `--chip` đó cho các lệnh sau.
- Mỗi lệnh esptool thử tối đa 3 lần trong cùng một ngân sách thời gian, từ lần hai không quá `115200`. Log ghi đủ tham số.
- Luôn đọc header của file trước khi ghi: byte đầu `0xE9` và mã chip phải khớp. ESP8266 không có mã chip, nhận ra qua địa
  chỉ nạp của đoạn đầu tiên.
- Xác nhận theo cổng, không theo tên: firmware mới có thể dùng `dev` khác. Reader báo `ota/<dev>/alive` vì chỉ reader thấy
  được cả heartbeat lẫn tên cổng.
- Ghi lỗi giữa chừng: nạp lại bản sao lưu ngay khi còn giữ cổng. Thời gian giữ cổng được chia để luôn còn chỗ cho bước này,
  nên `OTA_HOLD_MAX_S` của reader phải lớn hơn khoảng 130 giây.
- `docker stop` trong lúc nạp: chờ xong mới tắt (`stop_grace_period: 10m`).
- Bản sao lưu nằm trong thư mục tạm, mất nếu máy tắt đột ngột giữa lúc nạp.
- esptool cần `cffi`, arm/v7 không có wheel sẵn nên Dockerfile biên dịch ở một tầng riêng.
