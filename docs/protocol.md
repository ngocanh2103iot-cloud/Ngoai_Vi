# Giao thức ESP ⇄ Pi (USB Serial, 115200 8N1)

## Lên (ESP → Pi)

Mỗi dòng là một object JSON UTF-8, kết thúc `\n`, tối đa 512 byte.

| Trường | Bắt buộc | Ý nghĩa |
|---|---|---|
| `dev` | có | Tên thiết bị, `^[a-z0-9-]{1,32}$`, duy nhất trong hệ thống. `gateway` là tên dành riêng |
| `seq` | không | Số nguyên tăng dần |
| số liệu | không | Tên trường tùy ý, giá trị là số |
| `fw` | không | Phiên bản firmware, chuỗi. Nên có để biết OTA đã đổi bản hay chưa |
| `err` | không | Chuỗi mô tả khi đọc cảm biến lỗi |
| `hb` | dòng heartbeat | Báo còn sống, giá trị bất kỳ, thường là `1` |
| `ack` | dòng xác nhận | Tên lệnh vừa thực hiện |

```json
{"dev":"esp-dht","seq":42,"temp":27.0,"hum":65.0}
{"dev":"esp-dht","seq":43,"err":"read_fail"}
{"dev":"esp-oled","ack":"text"}
{"dev":"esp-lcd","hb":1}
```

`NaN`/`Infinity` không phải JSON: khi đọc lỗi hãy gửi `err`.

Mỗi thiết bị phải gửi ít nhất một dòng hợp lệ (số liệu, `ack` hoặc heartbeat) trong 15 giây
(`OFFLINE_TIMEOUT` của reader), nếu không sẽ bị báo `offline`. ESP không có số liệu định kỳ nên gửi
heartbeat mỗi 5 giây. Không đặt `hb` chung dòng với số liệu hay `ack`: cả dòng sẽ không được publish.

## Xuống (Pi → ESP)

Một dòng JSON gọn, không có dấu cách giữa các phần tử, kết thúc `\n`, không có `dev`.
Dấu cách nằm trong giá trị chuỗi được giữ nguyên; ký tự ngoài ASCII được viết dạng `\uXXXX`.

```json
{"cmd":"led","value":1}
{"cmd":"text","line":0,"value":"xin chao"}
```

Danh sách lệnh: [`api/commands.yaml`](../api/commands.yaml).

## Cách Pi xử lý

| Dòng nhận được | Xử lý |
|---|---|
| JSON có `hb` | định danh, giữ `online`; không publish |
| JSON có `ack` | publish `ack/<dev>` |
| JSON khác | publish `sensor/<dev>` |
| Không phải object JSON (log khởi động) | ghi log, bỏ qua |
| Không phải JSON và chứa ký tự không giải mã được | tính là rác; 3 dòng liên tiếp thì mở lại cổng |

- Payload gửi lên MQTT là JSON gốc thêm `ts` (thời điểm Pi nhận, ISO 8601, giờ địa phương) và `port`.
  Không dùng hai tên này trong firmware vì sẽ bị ghi đè.
- Cổng chưa có tên mà dòng thiếu `dev` hoặc `dev` sai: dùng tên `unknown-<cổng>`.
- Cổng đã có tên thì dòng thiếu `dev` được tính cho tên đó.
- `dev` đổi trên cùng cổng: tên cũ `offline`, tên mới `online`.
- Hai cổng cùng `dev`: cổng sau dùng `<dev>-dup-<cổng>`.
- Quá 15 giây không có dòng hợp lệ: `offline` nhưng vẫn giữ cổng và tên; có dòng lại: `online`.
- Tên cổng là đường dẫn bỏ `/dev/`, thay `/` bằng `-`: `ttyUSB0`, `pts-3`.

## Topic MQTT

| Topic | Hướng | Retain | Nội dung |
|---|---|---|---|
| `sensor/<dev>` | reader → | không | số liệu (bridge đẩy lên Cloud) |
| `ack/<dev>` | reader, flasher, api → | không | xác nhận lệnh; [tiến trình OTA](#tiến-trình) |
| `status/<dev>` | reader → | có | `online` / `offline` |
| `status/gateway` | reader → | có | trạng thái của reader, kèm Last Will |
| `cmd/<dev>` | api → reader | không | lệnh xuống ESP |
| `cloud/cmd` | Cloud → api | không | lệnh kèm `dev`, chưa kiểm tra; có trường `ota` thì là [yêu cầu OTA](#ota-cập-nhật-firmware), có `upload` thì là [gói file](#gói-file-bin) |
| `ota/<dev>` | api, flasher → reader, flasher | không | yêu cầu OTA hoặc rollback |
| `ota/<dev>/released` | reader → flasher | không | reader đã đóng cổng |
| `ota/<dev>/done`, `ota/<dev>/failed` | flasher → reader | không | flasher đã đóng cổng, reader mở lại |
| `ota/<dev>/alive` | reader → flasher | không | cổng vừa trả đã gửi dòng hợp lệ đầu tiên |
| `meta/commands` | api → | có | danh sách lệnh hợp lệ, QoS 1 (bridge đẩy lên Cloud) |

Reader gửi lại `online` (retain) cho `status/gateway` và mọi thiết bị đang online mỗi 20 giây
(`STATUS_REFRESH_S`). Tin retain trên Cloud không tự mất khi máy Edge rớt mạng, nên phía xem phải phân biệt tin
retain nhận lúc subscribe với tin mới: quá 60 giây không có tin mới (`status/<dev>` = `online` hoặc
`sensor/<dev>`) thì coi là mất liên lạc, dù tin retain vẫn là `online`. Dashboard web làm theo quy tắc này.

Khi `status/gateway` là `offline`, các `status/<dev>` có thể đã cũ: coi mọi thiết bị là offline.

### `meta/commands`

Nội dung `api/commands.yaml` đổi sang JSON: thiết bị → lệnh → tham số → quy tắc. Lệnh không tham số là `{}`.
api đọc file một lần khi khởi động và publish mỗi khi kết nối được broker.

```json
{
  "esp-lcd": {
    "text": {
      "line": {"type": "int", "min": 0, "max": 1},
      "value": {"type": "str", "max_len": 16, "ascii": true}
    },
    "clear": {}
  }
}
```

- `int`: `min`, `max`. `str`: `max_len` (số ký tự), `ascii` (`true` = chỉ 0x20-0x7E). Các giới hạn đều có thể vắng.
- File thiếu, sai cú pháp hoặc khai sai quy tắc: `{"error":"<mô tả>"}`, `error` là chuỗi. Khi đó api từ chối mọi lệnh.
- Nhiều máy Edge dùng chung một broker Cloud thì ghi đè lên nhau; các máy cần chạy cùng phiên bản api.

## OTA: cập nhật firmware

Hướng dẫn sử dụng: [ota.md](ota.md). Các topic `ota/...` chỉ dùng trong broker nội bộ, không đưa lên bridge.

Yêu cầu từ Cloud đi chung topic `cloud/cmd`, phân biệt bằng trường `ota` (phiên bản), chỉ có đúng hai trường:

```json
{"dev":"quoc-dht","ota":"1.1"}
```

Dùng chung topic nên không phải sửa bridge hay quyền của tài khoản dashboard.

```mermaid
sequenceDiagram
    participant A as api
    participant R as reader
    participant F as flasher
    participant E as ESP
    A->>A: kiểm tra manifest, online, không OTA trùng
    A->>R: ota/dev (flasher cũng nhận)
    R->>R: đóng cổng, không mở lại
    R->>F: ota/dev/released {port, hold_s}
    F->>F: tải .bin, kiểm tra size và sha256
    F->>E: read-flash (sao lưu), write-flash, reset
    F->>R: ota/dev/done
    R->>E: mở lại cổng
    alt cổng có dòng JSON hợp lệ trong OTA_CONFIRM_S
        E->>R: dòng đầu tiên, dev bất kỳ
        R->>F: ota/dev/alive {port, dev}
        F->>A: ack/dev {"ota":"done"}
    else im lặng
        F->>R: ota/dev {port, rollback}
        R->>F: ota/dev/released
        F->>E: write-flash bản sao lưu
        F->>R: ota/dev/failed
        F->>A: ack/dev {"ota":"rolled_back"}
    end
```

| Topic | Payload |
|---|---|
| `ota/<dev>` (api) | `{"url","sha256","size","offset":"0x10000","chip":"esp32","version"}` |
| `ota/<dev>` (api, file từ web) | như trên nhưng không có `chip`, `offset`: flasher hỏi chip đang cắm rồi tự chọn |
| `ota/<dev>` (flasher xin lại cổng) | `{"version","port":"/dev/ttyUSB0","rollback":true}` |
| `ota/<dev>/released` | `{"port":"/dev/ttyUSB0","hold_s":300}` |
| `ota/<dev>/done`, `/failed` | `{"version"}`, reader không đọc nội dung |
| `ota/<dev>/alive` | `{"port":"/dev/ttyUSB0","dev":"<tên trong dòng vừa nhận>"}`; `<dev>` ở topic là tên lúc yêu cầu OTA |

- Flasher chỉ mở cổng từ lúc nhận `released` tới lúc gửi `done` hoặc `failed`, và tự dừng esptool trước hạn `hold_s`.
- Quá `OTA_HOLD_MAX_S` (300 giây) không có `done`/`failed`: reader tự lấy lại cổng và báo `failed`.
- Khi rollback, firmware mới có thể chưa gửi dòng nào nên reader tìm cổng theo `port`. Reader từ chối nếu cổng đó đang
  là của thiết bị khác.
- Trong lúc nhả cổng `status/<dev>` là `offline`, nên api không nhận lệnh cho thiết bị đó.

### Gói file .bin

File từ web đi chung topic `cloud/cmd`, QoS 1, mỗi gói một tin JSON:

```json
{"upload":"<32 ký tự hex>","dev":"quoc-dht","seq":0,"total":13,"size":812345,"sha256":"<sha256 cả file>","data":"<base64>"}
```

| Trường | Ý nghĩa |
|---|---|
| `upload` | id phiên, web sinh ngẫu nhiên |
| `seq`, `total` | số thứ tự từ 0, tổng số gói (tối đa 256) |
| `size`, `sha256` | của cả file, giống nhau ở mọi gói |
| `data` | một đoạn của file, mặc định 64 KB trước khi mã hóa, thành tin khoảng 87 KB |

1. Web gửi gói 0 rồi chờ api trả `ack/<dev>` `{"ota":"uploading","upload":"<id>"}` trong 10 giây mới gửi tiếp. Mỗi gói chờ
   broker xác nhận (PUBACK) và cách nhau ít nhất 150 ms.
2. api ghép các gói, đến lộn thứ tự hay lặp lại đều được, rồi kiểm tra kích thước và sha256.
3. Đủ và đúng: api publish `ota/<dev>`, `url` trỏ về `GET /firmware/<id>` của chính api, `version` là `upload-<8 ký tự sha256>`.
   Từ đây tiến trình giống OTA thường.
4. Lỗi (thiếu gói quá `UPLOAD_TIMEOUT_S`, sai sha256, quá `UPLOAD_MAX_BYTES`, thiết bị đang OTA hoặc đang nhận file khác):
   `{"ota":"rejected","upload":"<id>","detail":"..."}`. Chưa đụng tới ESP, và không ảnh hưởng lần OTA đang chạy nếu có.

Thiết bị không online ở máy Edge này thì api chỉ ghi log, vì nhiều máy có thể cùng nhận `cloud/cmd`.

[EMQX Serverless](https://docs.emqx.com/en/cloud/latest/create/restriction.html) cho mỗi tin tối đa 1 MB và mỗi client gửi
tối đa 10 tin/giây, không xin nâng được (xem ngày 2026-12-24).

### Tiến trình

`ack/<dev>`: `{"ota":"<trạng thái>","version":"1.1","detail":"..."}`. Khác ack của lệnh ở chỗ không có trường `ack`.

`downloading` → `verifying` → `backup` → `flashing` → `rebooting` → `done`. Hai kết thúc khác: `rolled_back` (đã nạp lại
bản cũ) và `failed` (`detail` ghi lý do). Yêu cầu từ Cloud bị api từ chối cũng báo `failed`, trừ khi thiết bị đang OTA
hoặc yêu cầu sai định dạng thì chỉ ghi log.
