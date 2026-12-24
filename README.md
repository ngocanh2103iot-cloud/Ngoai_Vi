# Demo  – Triển khai sang máy mới bằng image build sẵn

Demo này chứng minh mục 5.1: cùng một bộ image trên Docker Hub chạy được trên máy kiến trúc khác (amd64, arm64, arm/v7) mà không cần mã nguồn, không cần build, không cần udev rule. Máy mới chỉ cần Docker, nhánh `deploy` và hai file bí mật.

## Yêu cầu

- Máy Linux (Ubuntu/Debian; máy ảo VirtualBox, Raspberry Pi, BeagleBone đều được) có Internet
- Một ESP đã nạp firmware gửi mỗi dòng một JSON có trường `"dev"`, baud 115200
- Tài khoản EMQX riêng cho máy này và quyền xem web, xin từ người giữ EMQX (mục dưới)
- Image đã được phát hành lên Docker Hub với tag cần chạy

## Xin quyền truy cập từ người giữ EMQX

Mọi máy Edge đều gửi dữ liệu lên **chung một broker EMQX Cloud** và xem trên **chung một trang web**. Broker do một người trong nhóm quản lý (người giữ EMQX). Người triển khai không tự tạo tài khoản mà nhắn riêng cho người giữ EMQX để xin.

**Người triển khai gửi cho người giữ EMQX:**

- Tên máy sẽ chạy (ví dụ `tuan-vm`, `bbg`)
- Đề nghị cấp: một tài khoản bridge cho máy đó, và thông tin đăng nhập web

**Người giữ EMQX làm trên EMQX Cloud Console** (deployment `ngoaivi-edge`):

1. **Access Control → Authentication → Add**: tạo tài khoản bridge cho máy đó, ví dụ username `tuan-bridge`, mật khẩu dài và ngẫu nhiên. Mỗi máy một tài khoản, không dùng chung.
2. Chọn Client ID cho máy đó, ví dụ `tuan-bridge`, và kiểm tra trong **Monitor → Clients** rằng chưa máy nào dùng tên này.
3. Gửi **riêng** (tin nhắn trực tiếp, không gửi vào nhóm chat, không chụp màn hình công khai) cho người triển khai:

| Thông tin | Dùng ở đâu |
| --- | --- |
| Username và mật khẩu bridge | `remote_username`, `remote_password` trong `mosquitto/bridge.conf` |
| Client ID | `remote_clientid` trong `mosquitto/bridge.conf` |
| Username `dashboard` và mật khẩu | Ô **Cài đặt kết nối** trên trang web |

Địa chỉ broker đã có sẵn trong `mosquitto/bridge.conf.example`, không cần xin.

**Trang web:** https://ngocanh2103iot-cloud.github.io/Ngoai_Vi/

Mở trang, bấm **Cài đặt kết nối**, nhập địa chỉ broker WSS (người giữ EMQX gửi kèm nếu ô còn trống), username `dashboard` và mật khẩu, bấm **Lưu và kết nối**. Trình duyệt lưu lại thông tin này, nên chỉ đăng nhập trên máy của mình, không đăng nhập trên máy dùng chung. Thêm `?demo=1` vào cuối địa chỉ để xem giao diện mẫu mà không cần broker.

## Bước 0 – Xóa trạng thái cũ (máy đã từng chạy dự án)

```bash
docker ps -a --format '{{.Names}}\t{{.Status}}'
# còn container của dự án (ngoai_vi-..., ngoaivi-...) thì tắt theo tên project:
docker compose -p ngoai_vi down --rmi all -v --remove-orphans
docker compose -p ngoaivi  down --rmi all -v --remove-orphans

rm -rf ~/ngoaivi            # thư mục cũ, kể cả bridge.conf và .env cũ
docker system prune -a --volumes -f
docker images               # phải rỗng
docker ps -a                # phải rỗng
```

`docker system prune -a --volumes` xóa mọi image và volume không dùng trên máy, kể cả của dự án khác. Chỉ chạy trên máy dành cho demo.

Phải tắt container cũ trước khi xóa thư mục: container còn chạy sẽ giữ cổng 1883 và stack mới không khởi động được.

## Bước 1 – Cài Docker (bỏ qua nếu đã có)

```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER
# đăng xuất, đăng nhập lại
docker run --rm hello-world
docker compose version
```

## Bước 2 – Kiểm tra máy

```bash
uname -m        # x86_64 = amd64, aarch64 = arm64, armv7l = arm/v7
timedatectl     # cần "System clock synchronized: yes"
```

Giờ sai làm kết nối TLS tới EMQX thất bại. Nếu chưa đồng bộ: `sudo timedatectl set-ntp true`.

Máy ảo VirtualBox: cắm ESP rồi chọn **Devices → USB →** chip của ESP (CH340 / CP2102) để chuyển cổng vào máy ảo. Kiểm tra bằng `ls /dev/ttyUSB* /dev/ttyACM*`.

## Bước 3 – Lấy nhánh deploy và cấu hình

```bash
git clone -b deploy --single-branch --depth 1 \
  https://github.com/ngocanh2103iot-cloud/Ngoai_Vi.git ~/ngoaivi
cd ~/ngoaivi
cp .env.example .env
cp mosquitto/bridge.conf.example mosquitto/bridge.conf
```

Sửa `.env`:

| Biến | Giá trị | Ghi chú |
| --- | --- | --- |
| `TAG` | tag đã phát hành | Cùng bản đang chạy trên Pi |
| `ESP_GID` | `20` | Cổng `ttyUSB*` thuộc nhóm `dialout` (GID 20) trên Ubuntu/Debian |
| `REQUIRE_ESP_GROUP` | `false` | Máy mới không có nhóm `esp` |

Sửa `mosquitto/bridge.conf`:

- `remote_clientid`: Client ID người giữ EMQX đã cấp (trùng máy khác thì EMQX đá máy kia ra)
- `remote_username`, `remote_password`: tài khoản bridge người giữ EMQX đã cấp

Phải tạo `bridge.conf` **trước** khi chạy `up`. Nếu không, Docker tự tạo một thư mục cùng tên và mosquitto báo lỗi mount.

Không chụp màn hình, chia sẻ màn hình hay commit `bridge.conf` và `.env`.

## Bước 4 – Kéo image và chạy

```bash
docker compose pull
docker compose up -d --no-build
docker compose ps
```

Cả 6 container phải ở trạng thái `running`: `mosquitto`, `reader`, `logger`, `api`, `flasher`, `portainer-agent`.

`--no-build` là bắt buộc: nhánh `deploy` không có mã nguồn, thiếu cờ này compose sẽ cố build và báo lỗi.

Cho thấy Docker đã tự chọn đúng kiến trúc:

```bash
docker image inspect glitchyspider4662/ngoaivi-reader:<tag> \
  --format '{{.Os}}/{{.Architecture}}{{if .Variant}}/{{.Variant}}{{end}}'
```

Cùng tên và tag với image trên Pi (arm64), nhưng máy này nhận bản đúng kiến trúc của nó.

## Bước 5 – Cắm ESP và kiểm tra

```bash
docker compose logs -f reader
```

Mong đợi:

```
[-|gateway] Lần quét đầu: được phép ['ttyUSB0'], bỏ qua []
[ttyUSB0|?] Đã mở cổng @115200
[ttyUSB0|esp-xxx] online
```

- [ ] `reader` báo thiết bị `online` (tên thiết bị thay cho dấu `?`)
- [ ] Người giữ EMQX xác nhận trong **Monitor → Clients**: Client ID của máy này ở trạng thái Connected
- [ ] Web (https://ngocanh2103iot-cloud.github.io/Ngoai_Vi/, đăng nhập bằng tài khoản `dashboard`): thiết bị online, có số liệu, gửi thử một lệnh và thấy xác nhận

Câu nói khi demo: *"Máy này chưa từng có mã nguồn dự án. Nó chỉ tải image đã build sẵn cho đúng kiến trúc của nó; cắm ESP vào là tự đọc và đẩy lên Cloud."*

## Xử lý sự cố

| Triệu chứng | Nguyên nhân | Cách xử lý |
| --- | --- | --- |
| `Bind for 127.0.0.1:1883 failed: port already allocated` | Stack cũ còn chạy, hoặc mosquitto cài thẳng trên máy | `docker ps -a` rồi tắt theo tên project (bước 0); hoặc `sudo systemctl disable --now mosquitto` |
| `up` báo lỗi build, thiếu `./reader` | Thiếu `--no-build` | `docker compose up -d --no-build` |
| Lỗi mount, `bridge.conf` là thư mục | Chạy `up` trước khi tạo file | `rmdir mosquitto/bridge.conf`, chép lại file mẫu, `docker compose rm -sf mosquitto`, `up` lại |
| `pull` báo `no matching manifest` | Image thiếu kiến trúc của máy | Phát hành lại có đủ amd64, arm64, arm/v7 |
| Bridge không kết nối, lỗi TLS | Giờ hệ thống sai | `sudo timedatectl set-ntp true`, `docker compose restart mosquitto` |
| Máy khác bị đá khỏi EMQX (`Session taken over`) | Trùng `remote_clientid` | Đặt Client ID riêng |
| `reader` không thấy cổng | ESP chưa chuyển vào máy ảo; `brltty` chiếm CH340 | Devices → USB trong VirtualBox; `sudo apt remove brltty` rồi cắm lại |
| `reader` thấy cổng nhưng bỏ qua | `ESP_GID` không khớp nhóm của cổng | `stat -c '%g' /dev/ttyUSB0`, đặt `ESP_GID` bằng số đó |
| `[ttyUSB0|?]` mãi không online | ESP không gửi JSON | `docker compose stop reader`, `sudo stty -F /dev/ttyUSB0 115200 raw -echo`, `timeout 10 cat /dev/ttyUSB0`, bấm EN/RST trên board, rồi `docker compose start reader` |
| Client bị ngắt `exceeded timeout` rồi tự nối lại | Máy ảo bị khựng | Không ảnh hưởng; lặp lại nhiều thì tăng RAM/CPU cho máy ảo |

Xem log chung:

```bash
docker compose logs --since 5m reader mosquitto api | tail -80
```

## Sau demo

```bash
docker compose down
rm mosquitto/bridge.conf .env
```

Báo người giữ EMQX đã xong. Người giữ EMQX:

- Xóa tài khoản bridge của máy này (Access Control → Authentication)
- Đổi mật khẩu `dashboard` nếu đã đưa cho người ngoài nhóm, rồi gửi mật khẩu mới cho nhóm qua tin nhắn riêng
