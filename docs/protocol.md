# Giao thức ESP ⇄ Pi (USB Serial, 115200 8N1)

## Lên (ESP → Pi)

Mỗi dòng là một object JSON UTF-8, kết thúc `\n`, tối đa 512 byte.

| Trường | Bắt buộc | Ý nghĩa |
|---|---|---|
| `dev` | có | Tên thiết bị, `^[a-z0-9-]{1,32}$`, duy nhất trong hệ thống. `gateway` là tên dành riêng |
| `seq` | không | Số nguyên tăng dần |
| số liệu | không | Tên trường tùy ý, giá trị là số |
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
| `ack/<dev>` | reader → | không | xác nhận lệnh |
| `status/<dev>` | reader → | có | `online` / `offline` |
| `status/gateway` | reader → | có | trạng thái của reader, kèm Last Will |
| `cmd/<dev>` | api → reader | không | lệnh xuống ESP |
| `cloud/cmd` | Cloud → api | không | lệnh kèm `dev`, chưa kiểm tra |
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
