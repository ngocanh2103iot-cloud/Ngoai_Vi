# 05. Dashboard web

## 1. Chức năng

Trang tĩnh xem số liệu, trạng thái thiết bị, gửi lệnh và nạp firmware qua EMQX Cloud bằng MQTT trên WebSocket. Bảng điều khiển tự sinh từ
`meta/commands`. Thuộc mục **5.4**; phần nạp file thuộc **5.3**.

## 2. Cách hoạt động

### Kết nối

1. Đọc cấu hình từ `config.js`, ghi đè bằng giá trị lưu trong `localStorage` (`web/app.js:73-77`).
2. Kiểm tra địa chỉ: phải là `wss://`, hoặc `ws://` khi trang không chạy trên https (`web/app.js:87-94`).
3. Kết nối bằng MQTT 5 với Client ID ngẫu nhiên, tự thử lại sau 5 giây (`web/app.js:109-118`).
4. Subscribe `sensor/#` QoS 0; `status/#`, `ack/#`, `meta/commands` QoS 1 (`web/app.js:9`, `web/app.js:128-129`).

### Trạng thái thiết bị

Hàm `presence` (`web/logic.js:14-20`) phân biệt tin retain với tin mới:

| Kết quả | Điều kiện |
|---|---|
| `offline` | tin trạng thái gần nhất là `offline` (`web/logic.js:15`), hoặc gateway offline (`web/app.js:299`) |
| `online` | có tin mới trong 60 giây (`web/logic.js:16`) |
| `unknown` | chưa có tin nào, hoặc chưa nối broker (`web/logic.js:17`, `web/app.js:297`) |
| `waiting` | chỉ có tin `online` retain, nối chưa quá 60 giây (`web/logic.js:19`) |
| `lost` | các trường hợp còn lại (`web/logic.js:19`) |

Trạng thái được tính lại mỗi giây (`web/app.js:736`). Thiết bị không hoạt động được gom xuống mục riêng (`web/app.js:318-325`).

### Số liệu

1. Mọi trường kiểu số, trừ `seq`, thành một biểu đồ (`web/logic.js:53-55`, `web/app.js:392-399`).
2. Giữ 5 phút gần nhất, tối đa 5 điểm mỗi giây (`web/logic.js:3-6`, `web/logic.js:131-150`).
3. `seq` nhảy thì cộng vào số dòng mất (`web/logic.js:48-50`, `web/app.js:208-211`).

### Gửi lệnh

1. Với mỗi thiết bị, tạo một form cho mỗi lệnh trong `meta/commands` (`web/app.js:500-505`).
2. Tham số chỉ có hai giá trị thì thành hai nút hoặc hai lựa chọn; còn lại là ô nhập có gợi ý giới hạn (`web/logic.js:77`,
   `web/app.js:574-586`, `web/app.js:510-539`).
3. Kiểm tra giá trị tại trình duyệt theo cùng quy tắc với `api` (`web/logic.js:23-34`).
4. Chỉ gửi khi thiết bị online và lệnh đó không đang chờ (`web/app.js:553`).
5. Gửi vào `cloud/cmd` QoS 0, chờ ack 5 giây (`web/app.js:561-569`, `web/app.js:11`).
6. Ack có `err` thì báo lỗi, không thì báo đã thực hiện (`web/app.js:219-223`).

### Nạp file .bin

1. Chọn file: kiểm kích thước, byte đầu `0xE9`, tính sha256 (`web/app.js:644-651`, `web/logic.js:97-101`).
2. Phải gõ lại đúng tên thiết bị thì nút mới mở (`web/app.js:725`).
3. Chia gói 64 KB, mã hóa base64 (`web/logic.js:94`, `web/logic.js:106-112`).
4. Gửi gói đầu, chờ `api` nhận phiên trong 10 giây (`web/app.js:695-699`), rồi gửi tiếp. Mỗi gói QoS 1, cách nhau ít nhất 150 ms
   (`web/app.js:694-700`).
5. Hiện tiến trình từ `ack/<dev>` (`web/logic.js:79-91`, `web/app.js:632-642`).

### Chế độ demo

`?demo=1` (`web/app.js:8`) không nối broker; dữ liệu giả đi qua cùng hàm `onMessage` (`web/app.js:747-752`, `web/demo.js:1`). Có các ca ack
lỗi, không ack, thiết bị mất liên lạc và nạp file (`web/demo.js:57-70`, `web/demo.js:25-26`).

### Xuất bản

Push thay đổi trong `web/` lên `main` thì workflow đưa thư mục `web/` lên GitHub Pages (`.github/workflows/pages.yml:3-7`,
`.github/workflows/pages.yml:34-38`). Trước đó gắn `?v=<commit>` vào đường dẫn CSS và JS để không lẫn bản cũ trong cache, có kiểm tra số chỗ đã
thay (`.github/workflows/pages.yml:26-32`).

## 3. Cấu hình

| Tham số | Giá trị | Ý nghĩa | Đặt ở đâu |
|---|---|---|---|
| `MQTT_URL`, `USERNAME`, `PASSWORD` | địa chỉ để trống dạng giữ chỗ, `dashboard`, rỗng | điền trên trang hoặc trong file | `web/config.js:3-5` |
| `STALE_S` | `60` giây | ngưỡng mất liên lạc | `web/logic.js:7` |
| `WINDOW_S`, `MIN_STEP_S` | `300`, `0.2` giây | độ dài và độ mịn biểu đồ | `web/logic.js:3`, `web/logic.js:6` |
| `ACK_TIMEOUT_MS` | `5000` | chờ ack của lệnh | `web/app.js:11` |
| `OTA_START_MS`, `OTA_STEP_MS` | `45000`, `330000` | chờ tin OTA đầu tiên, tin kế tiếp | `web/app.js:12-13` |
| `UPLOAD_MS`, `UPLOAD_ACCEPT_MS`, `UPLOAD_GAP_MS` | `120000`, `10000`, `150` | hạn gửi, chờ nhận phiên, giãn cách gói | `web/app.js:14-16` |
| `MAX_FIRMWARE`, `CHUNK_SIZE` | 2 MB, 64 KB | giới hạn file, kích thước gói | `web/logic.js:93-94` |

## 4. Giao tiếp

| Hướng | Topic | QoS | Tham chiếu |
|---|---|---|---|
| subscribe | `sensor/#` | 0 | `web/app.js:129` |
| subscribe | `status/#`, `ack/#`, `meta/commands` | 1 | `web/app.js:129` |
| publish | `cloud/cmd`, lệnh | 0 | `web/app.js:150-152`, `web/app.js:569` |
| publish | `cloud/cmd`, gói file | 1 | `web/app.js:695` |

Trang không gọi REST của `api`. Thư viện nằm sẵn trong repo: mqtt.js 5.18.1 và uPlot 1.6.32 (`web/index.html:9-12`).

## 5. Xử lý lỗi và trường hợp biên

- Lý do bị broker từ chối được dịch ra tiếng Việt; cùng một lỗi lặp lại chỉ ghi nhật ký một lần (`web/app.js:19-25`, `web/app.js:139-144`).
- Lệnh gửi lúc mất kết nối không được để dành (`web/app.js:117`).
- `meta/commands` lỗi thì hiện lý do và không tạo nút (`web/app.js:229-236`).
- Trang mất kết nối rồi nối lại: xóa `seq` cuối để không tính nhầm là thiết bị mất dòng (`web/app.js:68`).
- Đồng hồ máy Edge lùi quá 5 phút: biểu đồ bắt đầu lại (`web/logic.js:133-135`).
- Mất broker khi đang gửi file: hủy phiên (`web/app.js:727`). Tin của phiên khác thì bỏ qua (`web/app.js:718`).
- Đang nạp hoặc vừa nạp lỗi thì thẻ vẫn ở danh sách chính (`web/app.js:729-730`).

## 6. Bảo mật

- Dữ liệu từ broker chỉ đưa vào trang bằng `textContent`, không thành HTML (`web/app.js:37-41`).
- Mật khẩu nhập trên trang nằm trong `localStorage` (`web/app.js:79-81`); ai dùng được trình duyệt đó đều đọc được (`web/README.md:102-103`).
- `config.js` được commit và công khai, để trống mật khẩu (`web/config.js:1-5`).
- Kiểm tra ở trình duyệt chỉ để báo lỗi sớm; lớp quyết định là `api` (`web/README.md:104-105`).

Quyền ACL cần cho tài khoản `dashboard` (`web/README.md:91-100`):

| Quyền | Hành động | Topic |
|---|---|---|
| Allow | Subscribe | `sensor/#`, `status/#`, `ack/#`, `meta/#` |
| Allow | Publish, cho cả QoS 0 và 1 | `cloud/cmd` |
| Deny | Publish và Subscribe | `#`, xét sau các dòng Allow |

Ai có mật khẩu này nạp được firmware bất kỳ vào ESP đang online (`web/README.md:58`).

## 7. Giới hạn đã biết

- **GH-05-1.** Biểu đồ chỉ có dữ liệu từ lúc mở trang (`web/README.md:110`).
- **GH-05-2.** Trường `fw` chỉ được đọc từ tin `sensor/<dev>` (`web/app.js:205-207`). Firmware nháy LED đặt `fw` trong dòng heartbeat
  (`firmware/src/main.cpp:6`), nên phiên bản của nó không hiện trên web (xem GH-02-5).
- **GH-05-3.** Ack ghép theo tên lệnh, không theo mã riêng (`web/app.js:222`): hai người cùng gửi một lệnh thì ack của người này kết thúc lượt chờ của
  người kia.
- **GH-05-4.** Đóng trang khi chưa gửi hết file thì phiên hỏng, phải chờ `api` hết hạn mới gửi lại được (`docs/ota.md:57-58`).
- **GH-05-5.** Tính sha256 cần trang https hoặc localhost (`web/app.js:649`).

## 8. Test liên quan

`tests/test_web.mjs`, 12 test, chỉ kiểm `web/logic.js`: tham số (`tests/test_web.mjs:6`), `seq` (`tests/test_web.mjs:16`), chọn trường số
(`tests/test_web.mjs:24`), định dạng (`tests/test_web.mjs:28`), tham số hai giá trị (`tests/test_web.mjs:36`), `meta/commands`
(`tests/test_web.mjs:41`), trạng thái (`tests/test_web.mjs:47`), biểu đồ (`tests/test_web.mjs:68`), tiến trình OTA (`tests/test_web.mjs:82`), chia
gói (`tests/test_web.mjs:92`), kiểm file (`tests/test_web.mjs:104`), đổi hex (`tests/test_web.mjs:112`).

`web/app.js` và `web/demo.js` không có test trong repo.

## 9. Câu hỏi mở

- **CH-05-1.** ACL thật trên EMQX đã đặt đúng bảng ở mục 6 chưa? Cấu hình nằm trên Cloud, không có trong repo.
- **CH-05-2.** Giới hạn 1 MB mỗi tin và 10 tin/giây (`docs/protocol.md:177-178`) có đúng với gói EMQX đang dùng không? Repo chỉ dẫn lại tài liệu của EMQX.
- **CH-05-3.** Trang đã thử trên những trình duyệt nào? Repo không ghi.
