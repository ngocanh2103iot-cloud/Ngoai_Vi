# Ngoai_Vi: gateway cảm biến ESP trên Raspberry Pi 4

Cắm một ESP gửi đúng [giao thức](docs/protocol.md) qua USB là hệ thống tự nhận, không sửa cấu hình,
không khởi động lại.

```
ESP ─USB─ reader ─ sensor/<dev>, ack/<dev>, status/<dev> → mosquitto ─ sensor/# → EMQX Cloud
ESP ─USB─ reader ← cmd/<dev> ─ api ← POST /cmd  |  cloud/cmd ← EMQX Cloud
                                logger ← sensor/+ → data/sensor.csv
```

| Service | Việc |
|---|---|
| `mosquitto` | broker nội bộ `127.0.0.1:1883`, bridge lên EMQX Cloud |
| [`reader`](reader/README.md) | quét cổng, đọc nhiều ESP, chuyển lệnh xuống đúng ESP |
| [`logger`](logger/README.md) | ghi CSV |
| [`api`](api/README.md) | kiểm tra và gửi lệnh (HTTP cổng 8000 và Cloud) |
| [`flasher`](flasher/README.md) | nạp firmware ESP từ xa ([OTA](docs/ota.md)) |
| [`portainer-agent`](portainer/README.md) | cho Portainer trên laptop quản lý container từ xa (cổng 9001, chỉ dùng trong LAN) |

## Chạy

Cần có `mosquitto/bridge.conf` (chứa mật khẩu, không nằm trong git). Nếu thiếu, Docker sẽ tạo một
*thư mục* trùng tên và broker không chạy đúng.

Cấu hình máy trước (mục dưới), rồi:

```bash
docker compose pull && docker compose up -d --no-build   # thiết bị: chỉ kéo image, không cần build
docker compose up -d --build                             # máy dev: build từ source

docker compose logs -f reader
curl localhost:8000/devices
curl localhost:8000/health                               # có phiên bản đang chạy
```

## Dashboard web

Trang tĩnh trong [`web/`](web/README.md) xem số liệu và gửi lệnh qua EMQX Cloud, đưa lên GitHub Pages. Cách chạy
thử, triển khai và cấu hình tài khoản: [web/README.md](web/README.md).

## Cập nhật firmware ESP từ xa

Đẩy tag `fw-<project>-v<version>` để GitHub build, rồi gửi yêu cầu bằng web hoặc `POST /ota`; hoặc nạp thẳng một file
`.bin` từ web: [docs/ota.md](docs/ota.md).

## Cấu hình máy

Reader chỉ mở cổng thuộc nhóm `esp` của host ([giải thích](reader/README.md#cô-lập-cổng-bằng-nhóm-esp)).

**Máy có cấu hình nhóm esp** (Pi). Bản udev rule thật là [`99-esp.rules`](99-esp.rules) trong repo và phải
dùng `GROUP:="esp"`; kiểm tra trước khi cài, vì rule gán nhóm khác thì reader sẽ bỏ qua cổng:

```bash
grep 'GROUP:="esp"' 99-esp.rules
sudo groupadd -g 2000 esp
sudo cp 99-esp.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=tty
ls -l /dev/ttyUSB* /dev/ttyACM*          # cổng ESP phải thuộc nhóm esp
```

Nếu GID 2000 đã bị dùng, chọn số khác và đặt `ESP_GID` theo `getent group esp`.

**Máy chưa cấu hình** (laptop): đặt `ESP_GID=20` (nhóm `dialout`) và `REQUIRE_ESP_GROUP=false`. Khi đó
reader mở mọi cổng USB serial.

Đặt các biến trong `.env`, mẫu cho cả hai loại máy ở [`.env.example`](.env.example). `.env` không nằm
trong git.

## Phát hành phiên bản

Chạy trên máy dev, không chạy trên thiết bị:

```bash
docker login
./scripts/release.sh 2.6
```

Script build `reader`, `logger`, `api`, `flasher` cho amd64, arm64 và arm/v7 rồi đẩy lên Docker Hub
(`glitchyspider4662/ngoaivi-<service>`) dưới cùng một số phiên bản. Mỗi lần phát hành dùng số mới: đẩy lại
số cũ sẽ ghi đè image và làm mất bản để quay lại.

## Cập nhật / quay lại phiên bản trên thiết bị

Thiết bị không cần build, chỉ kéo image. `TAG` trong `.env` quyết định phiên bản của cả hệ thống trên máy đó.

```bash
nano .env                                # đặt TAG=<phiên bản>
docker compose pull
docker compose up -d --no-build
curl localhost:8000/health               # kiểm tra "version"
```

- Quay lại bản cũ: đặt `TAG` về số cũ rồi chạy đúng các lệnh trên.
- Chỉ dùng được số phiên bản có đủ cả bốn image; `flasher` có từ bản phát hành đầu tiên sau 2.6. Các bản phát hành trước khi có `scripts/release.sh` chỉ có
  image `reader`.
- Nếu `docker-compose.yml` cũng thay đổi giữa hai phiên bản thì `git pull` trước khi `docker compose pull`.

## Thiết bị ARM 32-bit (BeagleBone)

Cả hệ thống có image `linux/arm/v7`, chạy được trên BeagleBone Green (Cortex-A8). Docker tự chọn đúng kiến trúc
khi `pull`.

| Service | amd64 | arm64 | arm/v7 | Dung lượng arm/v7 (tải về / trên đĩa) |
|---|---|---|---|---|
| `reader` | có | có | có | 46 MB / 206 MB |
| `logger` | có | có | có | 46 MB / 205 MB |
| `api` | có | có | có | 56 MB / 240 MB |
| `flasher` | có | có | có | 58 MB / 258 MB |
| `mosquitto` | có | có | có (dùng bản arm/v6) | |

Bốn image dùng chung lớp nền Python nên tổng dung lượng thật nhỏ hơn cộng dồn.

**Cài Docker** từ gói Debian armhf, trên Debian 13 (trixie) trở lên:

```bash
sudo apt update
sudo apt install docker.io docker-cli docker-compose ca-certificates
sudo usermod -aG docker $USER            # đăng nhập lại để có hiệu lực
docker compose version
```

Debian 12 (bookworm) chỉ có `docker-compose` 1.29, không có lệnh `docker compose` mà tài liệu này dùng.

**Giới hạn phần cứng:** RAM 512 MB, eMMC 4 GB.

- Chạy cả hệ điều hành từ thẻ microSD (16 GB trở lên): image, log và `data/sensor.csv` dễ làm đầy eMMC.
- Sau khi cập nhật, `docker image prune -a` để xóa image cũ. Bản cũ sẽ phải tải lại nếu cần quay lại.
- Log của Docker mặc định không giới hạn dung lượng; theo dõi bằng `df -h`.

**Không build trên thiết bị.** Build cần nhiều RAM và đĩa hơn mức máy có. Luôn dùng:

```bash
docker compose pull
docker compose up -d --no-build
```

Cấu hình nhóm `esp`, udev và `.env` giống Pi (mục [Cấu hình máy](#cấu-hình-máy)).

## Nâng cấp từ 1.x (breaking changes)

- Topic số liệu `sensor/data` → `sensor/<dev>`. Bridge `sensor/#` không cần sửa, nhưng rule hay
  dashboard trên Cloud đang nghe `sensor/data` phải đổi sang `sensor/+`.
- Topic lệnh `cmd/esp` → `cmd/<dev>`.
- Lệnh qua `POST /cmd` và `cloud/cmd` phải có `dev`, và đúng kiểu (`"1"` không còn được nhận thay `1`).
- Firmware phải gửi `dev` trong mọi dòng.
- Reader bỏ `SERIAL_PORT`, `TOPIC_DATA`, `TOPIC_CMD` và tham số dòng lệnh; không còn cần `/dev/ttyESP`.
- Biến chọn phiên bản đổi tên thành `TAG` (mặc định `2.6`), dùng chung cho reader, logger, api và flasher. Tên cũ
  không còn tác dụng, phải sửa trong `.env`. Đừng đặt `TAG` về bản quá cũ:
  image 1.x không hiểu cấu hình compose mới, image 2.0 không kiểm tra nhóm `esp`,
  image 2.2 trở về trước đẩy heartbeat lên `sensor/<dev>`.
- `api/commands.yaml` khai lệnh theo từng thiết bị; cấu trúc cũ không còn được nhận.

## Kiểm thử không cần phần cứng

Unit test:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
```

Cả stack với 2 ESP giả lập. Mỗi lệnh `fake_esp` chạy ở một terminal và in ra đường dẫn cổng:

```bash
python3 tools/fake_esp.py --dev esp-dht     # ví dụ in ra /dev/pts/5
python3 tools/fake_esp.py --dev esp-lcd     # ví dụ in ra /dev/pts/6
REQUIRE_ESP_GROUP=false ESP_GID=20 EXTRA_PORTS=/dev/pts/5,/dev/pts/6 docker compose up -d --build
```

- `REQUIRE_ESP_GROUP=false`: cổng giả lập thuộc nhóm `tty`, không phải `esp`.
- `ESP_GID=20`: chỉ cần trên máy chưa có nhóm `esp`, để cắm thêm ESP thật cũng mở được.
- Nếu reader báo không đủ quyền mở `/dev/pts/N`, tạm thêm `'c 136:* rmw'` (major của pts) vào
  `device_cgroup_rules` của `reader`, thử xong thì bỏ.

Nếu chỉ thử trên laptop, tạo `mosquitto/bridge.conf` rỗng để không đẩy dữ liệu giả lên Cloud.

```bash
# theo dõi mọi topic
docker compose exec mosquitto mosquitto_sub -v -t 'status/#' -t 'sensor/#' -t 'ack/#' -t 'cmd/#'

post() { curl -s -w ' [%{http_code}]\n' localhost:8000/cmd -H 'content-type: application/json' -d "$1"; }
post '{"dev":"esp-dht","cmd":"led","value":1}'    # 200, chỉ cửa sổ esp-dht in ra lệnh
post '{"dev":"esp-dht","cmd":"led","value":7}'    # 422
post '{"dev":"esp-dht","cmd":"clear"}'            # 422, lệnh của esp-lcd
post '{"dev":"esp-adc","cmd":"led","value":1}'    # 409, chưa cắm

# giống lệnh tới từ Cloud
docker compose exec mosquitto mosquitto_pub -t cloud/cmd -m '{"dev":"esp-lcd","cmd":"clear"}'
docker compose logs api
cut -d, -f2 data/sensor.csv | sort | uniq -c      # có dòng của cả hai thiết bị
```

- Rút cáp: Ctrl-C một `fake_esp` → `status/<dev>` thành `offline`, thiết bị kia không bị gián đoạn.
- Cắm lại: chạy lại lệnh đó. Thường được cấp đúng số pts cũ; nếu khác thì cập nhật `EXTRA_PORTS`
  và chạy lại `docker compose up -d`.
- Mở lại cổng khi gặp rác: thêm `--garbage-every 10`.
- ESP thiếu `dev`: `--dev ""` → `unknown-pts-N`.
