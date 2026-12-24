# Cập nhật firmware ESP từ xa (OTA)

ESP cắm nguyên ở máy Edge. GitHub build firmware, máy Edge tải về và nạp qua chính cáp USB đang dùng để đọc số liệu.
Các ESP khác vẫn chạy bình thường.

## Chuẩn bị một lần

1. Trong `platformio.ini` của firmware, ở mục `[env:...]`:

   ```ini
   custom_ota_project = dht        ; tên trong tag
   custom_ota_dev = quoc-dht       ; trùng trường "dev" firmware gửi lên
   ```

2. Khai cùng cặp đó trong [`api/ota.yaml`](../api/ota.yaml), rồi [phát hành image](../README.md#phát-hành-phiên-bản) để
   api có danh sách mới.
3. Máy Edge chạy đủ `reader`, `api`, `flasher` cùng phiên bản. Trên máy Edge phải truy cập được `github.com`.
4. Repo phải công khai: máy Edge tải release không dùng tài khoản.

Firmware nên gửi trường `fw`. CI truyền phiên bản qua macro `FW_VERSION`; build tay thì là `dev`.

Bản firmware đang nằm trên ESP không cần hỗ trợ gì, nên lần đầu cũng OTA được.

## Phát hành một bản firmware

`firmware/src/main.cpp` phải build được, gồm cả `DHT_PIN` đã điền đúng chân. Commit và push `main` trước, rồi:

```bash
git tag fw-dht-v1.1
git push origin fw-dht-v1.1
```

Workflow [`firmware.yml`](../.github/workflows/firmware.yml) build và tạo GitHub Release gồm `fw-dht-v1.1.bin` và
`manifest.json`. Xem kết quả ở tab **Actions**. Mỗi bản dùng số mới, không ghi đè tag cũ.

## Gửi OTA

Bằng web: thẻ thiết bị → **Cập nhật firmware** → nhập `1.1` → **Cập nhật**.

Bằng curl, trong mạng LAN của máy Edge:

```bash
curl -i localhost:8000/ota -H 'content-type: application/json' -d '{"dev":"quoc-dht","version":"1.1"}'
docker compose exec mosquitto mosquitto_sub -v -t 'ack/quoc-dht'     # tiến trình
```

202 nghĩa là đã bắt đầu, chưa phải đã xong. Các mã lỗi: [api/README.md](../api/README.md#ota).

Kết thúc bằng một trong ba trạng thái:

| Trạng thái | Nghĩa |
|---|---|
| `done` | đã nạp và thiết bị đã gửi số liệu lại |
| `rolled_back` | bản mới lỗi, đã nạp lại bản cũ |
| `failed` | không cập nhật được, lý do trong `detail` |

Sau `done`, xem trường `fw` trên web để chắc thiết bị đang chạy đúng bản.

## Rollback

- **Tự động:** sau khi nạp mà 30 giây (`OTA_CONFIRM_S`) không thấy số liệu hoặc `online`, flasher nạp lại bản đã sao lưu.
  Ghi lỗi giữa chừng cũng vậy.
- **Bằng tay:** gửi OTA với số phiên bản cũ. Bản cũ phải là bản đã phát hành.

Rollback tự động chỉ phát hiện firmware im lặng. Bản mới vẫn gửi dữ liệu nhưng gửi sai thì phải quay lại bằng tay.

## Giới hạn

- Chỉ ghi phần ứng dụng: ESP32 ở `0x10000`, ESP8266 ở `0x0`. Không ghi bootloader và bảng phân vùng, nên đổi bảng phân
  vùng phải nạp bằng dây.
- ESP32 mà firmware tự cập nhật qua WiFi có thể đang chạy từ phân vùng `app1`. OTA này chỉ ghi `app0`, thiết bị vẫn
  chạy bản cũ và vẫn báo `done`: kiểm tra `fw`. Firmware trong repo không dùng cách đó.
- Chỉ OTA được thiết bị đang online. ESP kẹt trong bootloader, hoặc `failed` kèm "cần nạp bằng dây", phải cắm tay.
- Máy Edge mất điện đúng lúc đang ghi: firmware trên ESP hỏng và bản sao lưu cũng mất, phải cắm tay.
- Board phải có mạch tự reset qua DTR/RTS (đa số board ESP32 DevKit có).
- `sha256` phát hiện file tải hỏng, không phải chữ ký: ai có quyền ghi vào repo thì phát hành được firmware cho thiết bị.
- `POST /ota` không có xác thực, giống `POST /cmd`: chỉ dùng trong LAN.
- `flasher` không chạy thì reader giữ cổng đóng tới 300 giây (`OTA_HOLD_MAX_S`) rồi mới tự lấy lại.
