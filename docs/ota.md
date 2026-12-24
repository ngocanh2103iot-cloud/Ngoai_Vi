# Cập nhật firmware ESP từ xa (OTA)

ESP cắm nguyên ở máy Edge. Bạn gửi file `.bin` đã build, máy Edge nạp qua chính cáp USB đang dùng để đọc số liệu. Các ESP
khác vẫn chạy bình thường. Bản firmware đang nằm trên ESP không cần hỗ trợ gì.

Máy Edge phải chạy đủ `reader`, `api`, `flasher` cùng phiên bản.

## Chuẩn bị file

Build bằng PlatformIO trên máy bạn (`pio run -d firmware`), lấy file `.pio/build/<env>/firmware.bin`. Nên gửi trường `fw` là
một hằng số trong mã nguồn (ví dụ `#define FW_VERSION "1.1"`) và đổi nó ở mỗi bản, để biết ESP đang chạy bản nào.

## Nạp từ web

1. Thẻ thiết bị đang online → **Cập nhật firmware** → **Nạp file .bin**, chọn file. Trang hiện tên, kích thước và sha256.
2. Gõ lại tên thiết bị để xác nhận → **Nạp file**.
3. Giữ trang mở tới khi báo đã gửi xong. Sau đó đóng trang cũng được, máy Edge tự nạp tiếp.

## Nạp bằng curl

Trong mạng LAN của máy Edge:

```bash
curl -i localhost:8000/ota -F dev=quoc-dht -F file=@firmware/.pio/build/esp32dev/firmware.bin
docker compose exec mosquitto mosquitto_sub -v -t 'ack/quoc-dht'     # tiến trình
```

202 nghĩa là đã bắt đầu, chưa phải đã xong. Các mã lỗi: [api/README.md](../api/README.md#ota).

## Kết quả

| Trạng thái | Nghĩa |
|---|---|
| `done` | đã nạp và cổng đó đã gửi lại dữ liệu; tên thiết bị đổi thì tên mới nằm trong `detail` |
| `rolled_back` | bản mới lỗi, đã nạp lại bản cũ |
| `failed` | không cập nhật được, lý do trong `detail` |

Sau `done`, xem trường `fw` trên web để chắc thiết bị đang chạy đúng bản.

File không cần mang cùng tên thiết bị. Firmware mới dùng tên khác thì tên cũ chuyển `offline`, tên mới hiện thành thẻ mới.
Trùng tên với một ESP khác đang cắm thì thành `<dev>-dup-<cổng>`.

Trước khi ghi, flasher hỏi chip đang cắm, so với mã chip trong header của file và chọn địa chỉ: ESP8266 `0x0`, chip khác
`0x10000`. Không khớp thì `failed`, không ghi. Phiên bản hiện dạng `upload-<8 ký tự đầu của sha256>`.

## Rollback

- **Tự động:** sau khi nạp mà trong 30 giây (`OTA_CONFIRM_S`) cổng đó không gửi dòng JSON hợp lệ nào (số liệu, `ack` hay
  heartbeat, tên nào cũng được), flasher nạp lại bản đã sao lưu. Ghi lỗi giữa chừng cũng vậy.
- **Bằng tay:** nạp lại file `.bin` của bản cũ, nên hãy giữ file của từng bản.

Rollback tự động chỉ phát hiện firmware im lặng. Bản mới vẫn gửi dữ liệu nhưng gửi sai thì phải quay lại bằng tay.

## Giới hạn

- File tối đa 2 MB. Muốn đổi thì sửa cả `UPLOAD_MAX_BYTES` trong `.env` và `MAX_FIRMWARE` trong `web/logic.js`.
- Từ web phải gửi đủ trong 120 giây (`UPLOAD_TIMEOUT_S`), tức mạng tải lên từ khoảng 200 kbit/s cho file 2 MB. Mỗi thiết bị
  một phiên; bỏ dở thì phải chờ hết hạn mới gửi lại được.
- Chỉ nhận ảnh ứng dụng. `firmware.factory.bin` (file gộp) và `bootloader.bin` của một số chip cũng bắt đầu bằng `0xE9`
  nên vẫn được ghi: ESP không chạy và được nạp lại bản cũ.
- Firmware phải gửi ít nhất một dòng JSON trong 30 giây sau khi nạp, nếu không sẽ bị coi là lỗi và quay lại bản cũ. Ví dụ
  Blink không gửi gì thì không nạp được bằng cách này.
- Board dùng bảng phân vùng riêng mà ứng dụng không nằm ở `0x10000` thì phải nạp bằng dây.
- Tốc độ đọc và ghi flash là `FLASH_BAUD` trong `.env`, mặc định `115200`. Ở tốc độ này đọc 1 MB mất khoảng 90 giây, nên
  file trên khoảng 1 MB có thể không kịp thời gian giữ cổng (`OTA_HOLD_MAX_S`, 300 giây): báo `failed`, chưa ghi gì. Dây tốt
  thì đặt `460800`.
- Nhiều máy Edge chung một broker đều nhận các gói, chỉ máy có thiết bị đó mới ghép và nạp.
- Chỉ ghi phần ứng dụng: ESP32 ở `0x10000`, ESP8266 ở `0x0`. Không ghi bootloader và bảng phân vùng, nên đổi bảng phân
  vùng phải nạp bằng dây.
- ESP32 mà firmware tự cập nhật qua WiFi có thể đang chạy từ phân vùng `app1`. OTA này chỉ ghi `app0`, thiết bị vẫn
  chạy bản cũ và vẫn báo `done`: kiểm tra `fw`. Firmware trong repo không dùng cách đó.
- Chỉ OTA được thiết bị đang online. ESP kẹt trong bootloader, hoặc `failed` kèm "cần nạp bằng dây", phải cắm tay.
- Máy Edge mất điện đúng lúc đang ghi: firmware trên ESP hỏng và bản sao lưu cũng mất, phải cắm tay.
- Board phải có mạch tự reset qua DTR/RTS (đa số board ESP32 DevKit có).
- `flasher` không chạy thì reader giữ cổng đóng tới 300 giây (`OTA_HOLD_MAX_S`) rồi mới tự lấy lại.

## Khi đường truyền lỗi

Mỗi lệnh esptool (hỏi chip, sao lưu, ghi) được thử tối đa 3 lần, nghỉ 2 giây giữa các lần. Từ lần thứ hai dùng `115200` nếu
`FLASH_BAUD` cao hơn. Hết lượt ở bước hỏi chip hoặc sao lưu: `failed`, **không ghi gì**, trả cổng cho reader. Hết lượt ở bước
ghi: nạp lại bản sao lưu.

`Packet content transfer stopped`, `Corrupt data`, `Invalid head of packet` đều là mất hoặc hỏng byte trên đường USB. Log của
flasher có nguyên lệnh đã chạy, để chạy lại bằng tay trong lúc reader dừng (sẽ khởi động lại ESP, chỉ đọc):

```bash
docker compose logs flasher | grep "INFO chạy"
docker compose stop reader
docker compose exec flasher python -m esptool --chip esp32 --port /dev/ttyUSB0 --baud 115200 \
  --before default-reset --after hard-reset read-flash 0x10000 0x42000 /tmp/t.bin
docker compose start reader
sudo dmesg | grep -i cp210x
```

`dmesg` báo `failed to get comm status: -121` nghĩa là chính chip USB không trả lời máy chủ. Giảm tốc độ hay thử lại không chắc
cứu được: kiểm tra dây, hub, nguồn và board.

## Rủi ro

Ai có tài khoản `dashboard`, hoặc ở cùng LAN với máy Edge (`POST /ota` không có xác thực), đều nạp được **firmware bất kỳ** vào
mọi ESP đang online. `sha256` chỉ phát hiện file truyền hỏng, không phải chữ ký.

Phạm vi chỉ là ESP: file không được chạy trên máy Edge. Nhưng firmware lạ có thể điều khiển mọi thứ nối vào ESP đó và gửi số
liệu giả. Sau buổi demo nên đổi mật khẩu `dashboard`.
