# 02. reader: serial gateway

## 1. Chức năng

Quét cổng USB serial, mở mỗi cổng trong một thread, lấy tên thiết bị từ dữ liệu và nối ESP với MQTT hai chiều. Nhả cổng cho `flasher`
khi có yêu cầu nạp firmware. Thuộc mục **5.1** (quyền phần cứng) và **5.4** (tích hợp Sensor–MCU–Edge–MQTT).

## 2. Cách hoạt động

### Vòng chính

Mỗi `SCAN_INTERVAL` giây: xử lý hàng đợi OTA, quét cổng, và gửi lại trạng thái khi tới hạn (`reader/reader.py:424-430`).

### Quét và mở cổng

1. Lấy đường dẫn khớp `PORT_GLOBS`, cộng `EXTRA_PORTS` đang tồn tại (`reader/reader.py:307-308`).
2. Đổi về đường dẫn thật để symlink và cổng thật chỉ mở một lần (`reader/reader.py:310`).
3. Đọc GID: đúng `ESP_GID` hoặc đã tắt kiểm tra thì cho phép, còn lại bỏ qua (`reader/reader.py:312-318`).
4. Đóng cổng đã mất, bị thu hồi quyền hoặc có thread đã chết (`reader/reader.py:340-343`).
5. Mở cổng mới, trừ cổng đang nhả cho `flasher` (`reader/reader.py:344-347`).
6. Khi mở: khóa `exclusive`, chờ 2 giây, đổi baud sang 9600 rồi về `BAUD`, xóa bộ đệm (`reader/reader.py:200-205`).

### Đọc và phân loại dòng

| Dòng | Loại | Xử lý |
|---|---|---|
| object JSON có `hb` | heartbeat | định danh, giữ online, không publish (`reader/reader.py:83-84`, `reader/reader.py:249-253`) |
| object JSON có `ack` | ack | publish `ack/<dev>` (`reader/reader.py:85`, `reader/reader.py:257-258`) |
| object JSON khác | số liệu | publish `sensor/<dev>` (`reader/reader.py:257-258`) |
| không phải object JSON | text | ghi log (`reader/reader.py:240-242`) |
| không phải JSON và có ký tự giải mã lỗi | rác | ba dòng liên tiếp thì đóng rồi mở lại cổng (`reader/reader.py:80`, `reader/reader.py:226-229`) |

Trước khi publish, `reader` thêm `ts` (ISO 8601, mili giây) và `port` (`reader/reader.py:255-256`).

### Nhận diện thiết bị

1. Tên hợp lệ khớp `[a-z0-9-]{1,32}` và khác `gateway` (`reader/reader.py:54-55`, `reader/reader.py:116`).
2. Cổng đã có tên thì dòng thiếu hoặc sai `dev` không đổi tên (`reader/reader.py:117-118`).
3. Cổng chưa có tên và `dev` không hợp lệ: dùng `unknown-<cổng>` (`reader/reader.py:120-121`).
4. Tên đang được cổng khác giữ: dùng `<dev>-dup-<cổng>` (`reader/reader.py:124-125`).
5. `dev` đổi trên cùng cổng: tên cũ offline, tên mới online (`reader/reader.py:128-131`).

### Trạng thái

1. Dòng hợp lệ bất kỳ đặt mốc thời gian và chuyển online (`reader/reader.py:243-245`).
2. Quá `OFFLINE_TIMEOUT` giây không có dòng hợp lệ: báo offline, vẫn giữ cổng và tên (`reader/reader.py:231-235`).
3. Mỗi `STATUS_REFRESH_S` giây gửi lại `online` cho gateway và thiết bị đang online (`reader/reader.py:101-110`,
   `reader/reader.py:428-430`). Lý do: tin retain trên Cloud không tự hết hạn (`reader/reader.py:104`).
4. Khi nối broker: gửi lại trạng thái thật của mọi thiết bị (`reader/reader.py:276-279`), và sửa thành `offline` các tin `online` cũ
   của thiết bị không còn cắm (`reader/reader.py:286-292`).

### Định tuyến lệnh

`cmd/<dev>` tới thì tìm cổng đang giữ tên đó và ghi payload cộng `\n` (`reader/reader.py:297-302`, `reader/reader.py:267`). Không có
thiết bị thì ghi cảnh báo và bỏ lệnh (`reader/reader.py:299-301`).

### Bàn giao cổng cho flasher

1. `ota/<dev>` được đưa vào hàng đợi, xử lý ở vòng chính (`reader/reader.py:293-296`, `reader/reader.py:390-394`).
2. Đóng cổng và chờ thread kết thúc tối đa 5 giây (`reader/reader.py:376-381`).
3. Ghi cổng vào `held` với hạn `OTA_HOLD_MAX_S`, rồi mới báo `ota/<dev>/released` (`reader/reader.py:382-385`).
4. Nhận `done` hoặc `failed`: bỏ khỏi `held`, lần quét ngay sau đó mở lại (`reader/reader.py:395-398`, `reader/reader.py:426-427`).
5. Dòng hợp lệ đầu tiên của cổng vừa trả được báo một lần qua `ota/<dev>/alive`, kèm tên hiện tại (`reader/reader.py:246-248`).

## 3. Cấu hình

| Biến | Mặc định | Ý nghĩa | Đặt ở đâu |
|---|---|---|---|
| `PORT_GLOBS` | `/dev/ttyUSB*,/dev/ttyACM*` | mẫu cổng cần quét | `reader/reader.py:39`, compose không khai |
| `EXTRA_PORTS` | rỗng | cổng thêm | `reader/reader.py:40`, `docker-compose.yml:21` |
| `ESP_GID` | `2000` | GID được phép | `reader/reader.py:41`, `docker-compose.yml:22` |
| `REQUIRE_ESP_GROUP` | `true` | chỉ giá trị `false` mới tắt kiểm tra | `reader/reader.py:42-43`, `docker-compose.yml:23` |
| `SCAN_INTERVAL` | `2` giây | chu kỳ quét | `reader/reader.py:44`, compose không khai |
| `OFFLINE_TIMEOUT` | `15` giây | ngưỡng offline | `reader/reader.py:45`, compose không khai |
| `STATUS_REFRESH_S` | `20` giây | chu kỳ gửi lại online | `reader/reader.py:46`, compose không khai |
| `OTA_HOLD_MAX_S` | `300` giây | thời gian nhả cổng tối đa | `reader/reader.py:47`, `docker-compose.yml:24` |
| `BAUD` | `115200` | chung cho mọi cổng | `reader/reader.py:48`, compose không khai |
| `MQTT_HOST`, `MQTT_PORT` | rỗng, `1883` | host rỗng thì chỉ in ra màn hình | `reader/reader.py:49-50`, `docker-compose.yml:20` |
| `MAX_LINE`, `MAX_BAD` | `512` byte, `3` dòng | hằng số trong mã | `reader/reader.py:52-53` |

## 4. Giao tiếp

| Hướng | Topic | QoS | Retain | Tham chiếu |
|---|---|---|---|---|
| publish | `sensor/<dev>`, `ack/<dev>` | 0 | không | `reader/reader.py:258` |
| publish | `ack/<dev>` khi nhả cổng lỗi | 0 | không | `reader/reader.py:352` |
| publish | `status/<dev>`, `status/gateway` | 0 | có | `reader/reader.py:89` |
| Last Will | `status/gateway` = `offline` | 0 | có | `reader/reader.py:412` |
| publish | `ota/<dev>/released` | 1 | không | `reader/reader.py:384-385` |
| publish | `ota/<dev>/alive` | 1 | không | `reader/reader.py:248` |
| subscribe | `cmd/+`, `status/+` | 0 | | `reader/reader.py:280` |
| subscribe | `ota/+`, `ota/+/done`, `ota/+/failed` | 1 | | `reader/reader.py:281` |

QoS 0 ở các dòng không ghi `qos` là giá trị mặc định của `publish` và `will_set` trong paho-mqtt.

Thiết bị: cổng serial ở `BAUD`, 115200 theo mặc định (`reader/reader.py:48`).

## 5. Xử lý lỗi và trường hợp biên

- Lỗi serial: nhả tên, báo offline, thử lại sau 3 giây (`reader/reader.py:183-194`). Thiếu quyền chỉ ghi log một lần
  (`reader/reader.py:185-190`).
- Hết timeout giữa dòng: giữ phần đã đọc, đợi phần còn lại (`reader/reader.py:220-222`).
- `NaN`, `Infinity` bị coi là không phải JSON (`reader/reader.py:70-77`).
- Yêu cầu OTA lặp khi cổng đang nhả thì bỏ qua (`reader/reader.py:364-366`); payload sai định dạng thì bỏ qua (`reader/reader.py:361-363`).
- Khôi phục khi firmware mới im lặng: tìm cổng theo `port`, chỉ khi cổng chưa có tên hoặc tên `unknown-` (`reader/reader.py:369-372`).
- Quá hạn mà `flasher` không trả cổng: `reader` tự lấy lại và báo `failed` (`reader/reader.py:399-402`).
- Trong lúc nhả, vòng quét vẫn liệt kê và đọc GID của cổng nhưng không mở (`reader/reader.py:305-319`, `reader/reader.py:344`).
- `docker stop`: SIGTERM đi vào nhánh `finally`, đóng cổng, báo offline, rồi ngắt MQTT (`reader/reader.py:409`, `reader/reader.py:431-438`).

## 6. Bảo mật

- Chạy bằng `edge` (`reader/Dockerfile:9`), chỉ thêm nhóm `ESP_GID` (`docker-compose.yml:18`).
- Đọc lại GID ở mỗi lần quét để đóng cổng đang mở mà bị thu hồi quyền (`reader/reader.py:332-334`, `reader/reader.py:340-343`).
- Khóa `exclusive` cùng loại với `esptool` để không chen vào lúc đang nạp (`reader/reader.py:199-200`).
- Dữ liệu đi qua: số liệu cảm biến và lệnh, ghi nguyên dòng vào log (`reader/reader.py:254`, `reader/reader.py:271`).

## 7. Giới hạn đã biết

- **GH-02-1.** Danh sách cổng đang nhả chỉ nằm trong bộ nhớ (`reader/reader.py:59`). `reader` khởi động lại giữa lúc nạp sẽ quên; khi đó
  chỉ còn khóa `exclusive`, tức không được bảo vệ ở khoảng giữa hai lệnh `esptool`.
- **GH-02-2.** Lệnh tới khi cổng chưa mở hoặc thiết bị không có thì bị bỏ, chỉ ghi log, không trả ack lỗi (`reader/reader.py:263-265`,
  `reader/reader.py:299-301`).
- **GH-02-3.** Dòng dài hơn 512 byte bị cắt khúc (`reader/reader.py:220-223`), nên không còn là một JSON.
- **GH-02-4.** Trường `ts` và `port` do firmware gửi sẽ bị ghi đè (`reader/reader.py:255-256`).
- **GH-02-5.** Dòng heartbeat không được publish, nên trường khác đặt chung dòng (ví dụ `fw`) không tới được Cloud hay web
  (`reader/reader.py:249-253`).
- **GH-02-6.** Một baud chung cho mọi cổng (`reader/reader.py:200`).

## 8. Test liên quan

`tests/test_reader.py`, 39 trường hợp:

- phân loại dòng (`tests/test_reader.py:33`), topic của số liệu và ack (`tests/test_reader.py:39`), rác và log khởi động
  (`tests/test_reader.py:51`);
- `dev` sai hoặc thiếu, đổi tên, trùng tên (`tests/test_reader.py:59`, `tests/test_reader.py:65`);
- nhóm cho phép, thu hồi rồi trả quyền, tắt kiểm tra, thiếu quyền (`tests/test_reader.py:111`, `tests/test_reader.py:127`,
  `tests/test_reader.py:147`, `tests/test_reader.py:154`);
- heartbeat, timeout, nối lại broker, gửi lại định kỳ (`tests/test_reader.py:170`, `tests/test_reader.py:179`,
  `tests/test_reader.py:196`, `tests/test_reader.py:208`);
- nhả và lấy lại cổng, quá hạn, yêu cầu sai, khôi phục theo cổng, báo `alive` một lần (`tests/test_reader.py:260`,
  `tests/test_reader.py:282`, `tests/test_reader.py:291`, `tests/test_reader.py:298`, `tests/test_reader.py:309`);
- cổng đang nhả không bị mở, cổng bị khóa thì không dùng (`tests/test_reader.py:322`, `tests/test_reader.py:338`).

Không có test cho `Link.send` và nhánh `cmd/<dev>` của `on_message`.

## 9. Câu hỏi mở

- **CH-02-1.** Số cổng tối đa mà `reader` chịu được trên Pi hoặc BeagleBone là bao nhiêu? Mã nguồn không giới hạn và không có phép đo.
- **CH-02-2.** Khóa `exclusive` có tác dụng giữa hai container trên cổng ttyUSB thật không? Test chỉ dùng pseudo-terminal trong một process
  (`tests/test_reader.py:338-349`).
