# Cập nhật firmware ESP từ xa (OTA)

ESP cắm nguyên ở máy Edge. GitHub build firmware, máy Edge tải về và nạp qua chính cáp USB đang dùng để đọc số liệu.
Các ESP khác vẫn chạy bình thường. Muốn thử nhanh một file tự build thì [nạp file .bin từ web](#nạp-file-bin-từ-web).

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
| `done` | đã nạp và cổng đó đã gửi lại dữ liệu; tên thiết bị đổi thì tên mới nằm trong `detail` |
| `rolled_back` | bản mới lỗi, đã nạp lại bản cũ |
| `failed` | không cập nhật được, lý do trong `detail` |

Sau `done`, xem trường `fw` trên web để chắc thiết bị đang chạy đúng bản.

## Nạp file .bin từ web

Dùng để demo hoặc thử file tự build, không cần phát hành và không cần khai trong `ota.yaml`.

1. Thẻ thiết bị đang online → **Cập nhật firmware** → **Nạp file .bin**, chọn file. Với PlatformIO là
   `.pio/build/<env>/firmware.bin`. Trang hiện tên, kích thước và sha256.
2. Gõ lại tên thiết bị để xác nhận → **Nạp file**.
3. Giữ trang mở tới khi báo đã gửi xong. Sau đó đóng trang cũng được, máy Edge tự nạp tiếp.

File không cần mang cùng tên thiết bị. Firmware mới dùng tên khác thì tên cũ chuyển `offline`, tên mới hiện thành thẻ mới.
Trùng tên với một ESP khác đang cắm thì thành `<dev>-dup-<cổng>`.

api ghép và kiểm tra file, rồi đi đúng đường OTA ở trên: sao lưu, nạp, tự quay lại bản cũ nếu cổng im lặng. Trước khi
ghi, flasher hỏi chip đang cắm, so với mã chip trong header của file và chọn địa chỉ: ESP8266 `0x0`, chip khác `0x10000`.
Phiên bản hiện dạng `upload-<8 ký tự đầu của sha256>`.

**Giới hạn**

- Tối đa 2 MB. Muốn đổi thì sửa cả `UPLOAD_MAX_BYTES` trong `.env` và `MAX_FIRMWARE` trong `web/logic.js`.
- Phải gửi đủ trong 120 giây (`UPLOAD_TIMEOUT_S`), tức mạng tải lên từ khoảng 200 kbit/s cho file 2 MB. Mỗi thiết bị một
  phiên; bỏ dở thì phải chờ hết hạn mới gửi lại được.
- Chỉ nhận ảnh ứng dụng. `firmware.factory.bin` (file gộp) và `bootloader.bin` của một số chip cũng bắt đầu bằng `0xE9`
  nên vẫn được ghi: ESP không chạy và được nạp lại bản cũ.
- Firmware phải gửi ít nhất một dòng JSON trong 30 giây sau khi nạp, nếu không sẽ bị coi là lỗi và quay lại bản cũ. Ví dụ
  Blink không gửi gì thì không nạp được bằng cách này.
- Board dùng bảng phân vùng riêng mà ứng dụng không nằm ở `0x10000` thì phải nạp bằng dây.
- Hạ `OTA_BAUD` còn `115200` thì sao lưu file gần 2 MB không kịp thời gian giữ cổng: báo `failed`, chưa ghi gì.
- Nhiều máy Edge chung một broker đều nhận các gói, chỉ máy có thiết bị đó mới ghép và nạp.

**Rủi ro:** ai có tài khoản `dashboard` đều nạp được **firmware bất kỳ** vào mọi ESP đang online, không còn giới hạn ở các
bản đã phát hành. Phạm vi chỉ là ESP: file không được chạy trên máy Edge. Nhưng firmware lạ có thể điều khiển mọi thứ nối
vào ESP đó và gửi số liệu giả. Sau buổi demo nên đổi mật khẩu `dashboard`.

## Rollback

- **Tự động:** sau khi nạp mà trong 30 giây (`OTA_CONFIRM_S`) cổng đó không gửi dòng JSON hợp lệ nào (số liệu, `ack` hay
  heartbeat, tên nào cũng được), flasher nạp lại bản đã sao lưu. Ghi lỗi giữa chừng cũng vậy.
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
- Header của file phải đúng loại chip, cả với bản phát hành: sai thì `failed`, không ghi.
- `POST /ota` không có xác thực, giống `POST /cmd`: chỉ dùng trong LAN.
- `flasher` không chạy thì reader giữ cổng đóng tới 300 giây (`OTA_HOLD_MAX_S`) rồi mới tự lấy lại.
