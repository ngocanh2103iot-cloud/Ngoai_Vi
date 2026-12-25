# 06. Cập nhật container từ xa

## 1. Chức năng

Cập nhật phần mềm trên máy Edge bằng cách đổi số phiên bản image rồi kéo về; quay lại bản cũ bằng đúng thao tác đó. Thuộc mục **5.3**.

## 2. Cách hoạt động

1. Trên máy dev, `scripts/release.sh <phiên bản>` build và đẩy cả bốn image dưới cùng một số (`scripts/release.sh:34-35`).
2. Script in các bước cần làm trên thiết bị (`scripts/release.sh:37-43`).
3. Trên máy Edge, sửa `TAG` trong `.env` (`README.md:87`). Compose dùng biến này cho `reader`, `logger`, `api`, `flasher`
   (`docker-compose.yml:12`, `docker-compose.yml:32`, `docker-compose.yml:46`, `docker-compose.yml:63`).
4. `docker compose pull`, rồi `docker compose up -d --no-build` (`README.md:88-89`).
5. Kiểm tra bằng `GET /health`: trường `version` là `APP_VERSION` đã ghi vào image (`README.md:90`, `api/api.py:347-349`,
   `api/Dockerfile:6-7`).
6. **Quay lại bản cũ:** đặt `TAG` về số cũ và chạy lại đúng các lệnh trên (`README.md:93`).

### Thứ tự phát hành

1. Phát hành image trước, vì máy Edge chỉ kéo image (`README.md:84`).
2. Nếu `docker-compose.yml` thay đổi thì `git pull` trước khi `docker compose pull` (`README.md:96`). Trên nhánh `deploy`, file này được workflow
   chép sang khi push `main` (`.github/workflows/deploy-branch.yml:6-8`, `.github/workflows/deploy-branch.yml:26`).
3. Cập nhật `reader` trước khi đưa bản web cần tính năng gửi lại trạng thái (`web/README.md:42-44`).
4. Với OTA firmware, `reader`, `api`, `flasher` phải cùng phiên bản (`docs/ota.md:6`).

## 3. Cấu hình

| Biến | Mặc định | Ý nghĩa | Đặt ở đâu |
|---|---|---|---|
| `TAG` | `2.6` | phiên bản của bốn image tự viết | `.env`, mẫu `.env.example:2` |
| `PORTAINER_VERSION` | `2.45.6` | phiên bản Portainer, tách khỏi `TAG` | `docker-compose.yml:85` |
| image `mosquitto` | `eclipse-mosquitto:2` | không theo `TAG` | `docker-compose.yml:3` |

## 4. Giao tiếp

- Docker Hub: kéo image `glitchyspider4662/ngoaivi-<service>` (`docker-compose.yml:12`).
- REST: `GET /health` để xem phiên bản (`api/api.py:347-349`).
- Log khởi động của cả bốn service có phiên bản (`reader/reader.py:406`, `logger/logger.py:45`, `api/api.py:337`,
  `flasher/flasher.py:292`).

## 5. Xử lý lỗi và trường hợp biên

- Thiếu image hoặc quên `--no-build`: trên máy có mã nguồn, compose có thể build tại chỗ vì vẫn khai `build` (`docker-compose.yml:13-16`); vì vậy tài
  liệu luôn dùng `--no-build` (`README.md:130-135`).
- Cập nhật khi đang nạp firmware: `flasher` chờ xong mới dừng, tối đa 10 phút (`docker-compose.yml:77`, `flasher/flasher.py:300-302`).
- Dừng `reader`: đóng cổng và báo offline trước khi thoát (`reader/reader.py:431-438`).
- Đẩy lại một số phiên bản đã có sẽ ghi đè image cũ (`README.md:79-80`).

## 6. Bảo mật

- Cần đăng nhập Docker Hub để đẩy image (`scripts/release.sh:29-32`); thiết bị chỉ kéo.
- Người giữ quyền ghi vào kho image quyết định mã chạy trên mọi máy Edge. Compose tham chiếu theo tag, không theo digest (`docker-compose.yml:12`).
- `.env` không nằm trong git (`.gitignore:7`).

## 7. Giới hạn đã biết

- **GH-06-1.** Cập nhật và quay lại đều làm bằng tay; không có bước tự kiểm tra sức khỏe rồi tự quay lại (`README.md:86-93`).
- **GH-06-2.** `TAG` không điều khiển `mosquitto` và `portainer-agent` (`docker-compose.yml:3`, `docker-compose.yml:85`).
- **GH-06-3.** `eclipse-mosquitto:2` là tag động, hai lần kéo có thể ra hai bản khác nhau (`docker-compose.yml:3`).
- **GH-06-4.** Script không chặn việc phát hành trùng số (`scripts/release.sh:6-10`).
- **GH-06-5.** Quay lại số cũ có giới hạn: phải là bản có đủ bốn image (`README.md:94-95`), và image quá cũ không hiểu cấu hình compose mới
  (`README.md:148-150`).

## 8. Test liên quan

Không có test tự động cho quy trình phát hành và quay lại. `GET /health` có test trả đúng phiên bản (`tests/test_api.py:81-82`).

## 9. Câu hỏi mở

- **CH-06-1.** Những số phiên bản nào đã phát hành và bản nào từng được dùng để quay lại? Repo không có git tag hay nhật ký phát hành.
- **CH-06-2.** Khi nào phát hành bản đầu tiên có đủ `flasher`, để đổi giá trị mặc định `2.6`?
