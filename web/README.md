# Dashboard web

Trang tĩnh (HTML, CSS, JavaScript thuần, không bước build) xem số liệu và gửi lệnh qua EMQX Cloud bằng
MQTT trên WebSocket. Thiết bị, trường số liệu và bảng điều khiển đều suy ra từ topic và payload
([giao thức](../docs/protocol.md)).

## Chạy thử cục bộ

```bash
cd web && python3 -m http.server 8080
```

- <http://localhost:8080/?demo=1>: dữ liệu giả lập, không cần broker. Ở `demo-lcd`, lệnh `text` với giá trị `err`
  cho ack lỗi, `timeout` cho trường hợp không có xác nhận. `demo-soil` ở trạng thái
  đang chờ, sau 10 giây thành mất liên lạc.
- <http://localhost:8080/>: kết nối thật. Mở *Cài đặt kết nối*, điền `wss://<địa chỉ broker>:8084/mqtt`, tên
  đăng nhập và mật khẩu.

Mở thẳng file `index.html` không chạy được, phải qua máy chủ HTTP.

Có thể điền sẵn `MQTT_URL` và `USERNAME` trong [`config.js`](config.js). **Không** điền `PASSWORD`: file được
commit và công khai.

Kiểm tra phần xử lý dữ liệu: `node --test tests/test_web.mjs` (chạy ở thư mục gốc của repo).

## Trạng thái thiết bị

| Trạng thái | Khi nào |
|---|---|
| online | có tin mới (`status/<dev>` = `online` hoặc `sensor/<dev>`) trong 60 giây gần nhất |
| đang chờ | mới chỉ có tin `online` cũ lưu trên broker, trang kết nối chưa quá 60 giây |
| mất liên lạc | quá 60 giây không có tin mới, thường do máy Edge mất mạng hoặc mất điện |
| offline | reader báo `offline` cho thiết bị, hoặc `status/gateway` là `offline` |
| không rõ | trang chưa kết nối broker, hoặc chưa có trạng thái nào của thiết bị |

Thiết bị không online thì số liệu được làm mờ và ghi tin cuối cách đây bao lâu. Chỉ gửi được lệnh khi thiết bị online; các trường hợp khác nút bị khóa và có ghi lý do. Gateway dùng cùng quy tắc,
chỉ tính tin `status/gateway`.

Reader từ bản 2.6 gửi lại `online` mỗi 20 giây nên ngưỡng 60 giây chịu được mất hai nhịp. Ngưỡng là `STALE_S`
trong [`logic.js`](logic.js). **Reader cũ hơn 2.6** không gửi lại: thiết bị không có số liệu định kỳ (như LCD) và
gateway sẽ bị báo mất liên lạc sau 60 giây, nên cập nhật reader trước khi đưa bản web này lên.

## Cập nhật firmware

Thẻ thiết bị hiện phiên bản firmware nếu ESP gửi trường `fw`. Mục **Cập nhật firmware** nhận phiên bản đã phát hành
(ví dụ `1.1`), gửi `{"dev":"...","ota":"1.1"}` vào `cloud/cmd` và hiện tiến trình từ `ack/<dev>`. Chi tiết:
[docs/ota.md](../docs/ota.md).

**Nạp file .bin** gửi thẳng một file từ máy bạn: chọn file, gõ lại tên thiết bị, bấm nạp. Cách dùng và giới hạn:
[docs/ota.md](../docs/ota.md#nạp-file-bin-từ-web). Cần api, reader và flasher phát hành cùng bản có tính năng này; api cũ
thì trang báo lỗi sau 10 giây. Trang phải mở qua `https` hoặc `localhost` thì trình duyệt mới tính được sha256.

**Không cần thêm quyền ACL:** cả yêu cầu lẫn gói file đều đi qua `cloud/cmd`, tiến trình về qua `ack/#`, tài khoản
`dashboard` đã có cả hai. Nếu quyền Publish `cloud/cmd` trên EMQX có giới hạn QoS thì phải cho cả QoS 1.

Vì vậy **ai có mật khẩu này đều nạp được firmware bất kỳ** vào các ESP đang online.

Ở chế độ demo, nhập `9` để xem trường hợp quay lại bản cũ.

Biểu đồ dùng được bằng bàn phím: Tab tới biểu đồ, phím mũi tên đi từng điểm, Page Up/Down đi 10 điểm, Home/End tới
hai đầu, Esc để bỏ chọn.

## Đưa lên GitHub Pages

1. Trên GitHub: **Settings → Pages → Source: GitHub Actions** (không chọn *Deploy from a branch*).
2. Push thay đổi trong `web/` lên `main`, hoặc chạy tay workflow
   [`pages.yml`](../.github/workflows/pages.yml) ở tab **Actions**. Chỉ thư mục `web/` được xuất bản.
3. Trang ở `https://<tài khoản>.github.io/Ngoai_Vi/`.

## Chuẩn bị trên từng máy Edge

1. Cập nhật api lên bản có publish `meta/commands` ([phát hành](../README.md#phát-hành-phiên-bản),
   [cập nhật](../README.md#cập-nhật--quay-lại-phiên-bản-trên-thiết-bị)).
2. Thêm vào `mosquitto/bridge.conf`, cạnh các dòng `topic ... out` khác:

   ```
   topic meta/# out 1
   ```

3. Khởi động lại broker: `docker compose restart mosquitto`.

Thiếu bước này thì trang vẫn hiện số liệu nhưng báo chưa nhận được danh sách lệnh.

## Bảo mật

Tạo user EMQX riêng cho trang web. **Không dùng tài khoản của bridge.**

1. EMQX Cloud → **Access Control → Authentication**: thêm user `dashboard`.
2. **Access Control → Authorization**: thêm quyền cho đúng user `dashboard`:

   | Quyền | Hành động | Topic |
   |---|---|---|
   | Allow | Subscribe | `sensor/#` |
   | Allow | Subscribe | `status/#` |
   | Allow | Subscribe | `ack/#` |
   | Allow | Subscribe | `meta/#` |
   | Allow | Publish | `cloud/cmd` |
   | Deny | Publish và Subscribe | `#` |

   Dòng Deny phải xét sau các dòng Allow. Chỉ chặn cho user này, đừng chặn nhầm user của bridge.

- Mật khẩu nhập trên trình duyệt **không bí mật tuyệt đối**: nó nằm trong `localStorage`, ai dùng được trình duyệt
  đó đều đọc được, và các trang khác cùng tên miền `<tài khoản>.github.io` cũng vậy.
- An toàn dựa vào hai lớp: ACL ở trên giới hạn user làm được gì, và api trên Edge kiểm tra mọi lệnh theo
  `commands.yaml`. Kiểm tra trên trình duyệt chỉ để báo lỗi sớm.
- Ai có mật khẩu này vẫn gửi được mọi lệnh hợp lệ và nạp được firmware bất kỳ vào ESP. Lộ thì đổi mật khẩu user `dashboard` trên EMQX.

## Giới hạn

- Biểu đồ chỉ có dữ liệu từ lúc mở trang, giữ 5 phút, tối đa 5 điểm mỗi giây cho một thiết bị.
- Edge mất mạng thì trang vẫn hiện `online` cho đến khi quá 60 giây không có tin mới.

## Thư viện

Nằm sẵn trong `vendor/`, giấy phép MIT: mqtt.js 5.18.1, uPlot 1.6.32.
