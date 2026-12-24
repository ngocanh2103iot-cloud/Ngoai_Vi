# Portainer: quản lý container trên các máy Edge từ xa

- **Server** chạy trên laptop quản trị, bằng compose trong thư mục này.
- **Agent** (`portainer-agent`) nằm trong compose chính, tự có trên mọi máy Edge sau khi cập nhật.

## 1. Máy Edge (Pi, BeagleBone)

```bash
git pull
docker compose pull
docker compose up -d --no-build
docker compose ps portainer-agent        # phải là Up
```

## 2. Server trên laptop

```bash
cd portainer
docker compose up -d
docker compose logs portainer | grep setup_token=
```

Mở `https://localhost:9443` (chứng chỉ tự ký nên trình duyệt cảnh báo, chọn tiếp tục), dán setup token rồi tạo
tài khoản admin với mật khẩu từ 12 ký tự. Phải làm **trong 5 phút đầu**; quá hạn thì chạy
`docker compose restart` và lấy lại token trong log.

## 3. Thêm máy Edge

**Environments → Add environment → Docker Standalone → Start Wizard → Agent**, bỏ qua lệnh `docker run` mà
Portainer gợi ý vì agent đã chạy sẵn:

- **Name**: ví dụ `pi4`, `beaglebone`
- **Environment URL**: `<ip-may-edge>:9001`, không có `https://`

Bấm **Connect**. Làm lại cho từng máy.

## 4. Thao tác để demo

Chọn môi trường, vào **Containers**:

| Việc | Cách làm |
|---|---|
| Xem log | bấm `ngoai_vi-reader-1` → **Logs** |
| Restart reader | tích chọn `ngoai_vi-reader-1` → **Restart**; `status/<dev>` thành `offline` rồi `online` lại |
| Xem CPU/RAM | bấm container → **Stats** |
| Xem phiên bản đang chạy | cột **Image**, ví dụ `ngoaivi-reader:2.6` |

Tên container có thể khác nếu thư mục repo trên máy Edge không phải `Ngoai_Vi`. Chỉ dùng Portainer để xem và
restart. Đổi phiên bản vẫn qua `TAG` trong `.env`, nếu không lần `up` sau sẽ ghi đè.

## Bảo mật

- Agent có **toàn quyền Docker**, tương đương root trên máy Edge. Chỉ dùng trong LAN tin cậy, **không mở hay
  forward cổng 9001 ra Internet**. `ufw` không chặn được cổng do Docker mở.
- Agent không đặt `AGENT_SECRET`: sau mỗi lần khởi động, client đầu tiên kết nối tới sẽ được agent tin. Vì vậy hãy
  thêm máy vào Portainer ngay sau khi agent chạy.
- Cổng 9443 của laptop cũng chỉ nên mở trong LAN.

## Đổi phiên bản

Server và agent phải cùng phiên bản. Sửa giá trị mặc định của `PORTAINER_VERSION` ở cả hai file
`docker-compose.yml` (gốc và `portainer/`); `pytest` báo lỗi nếu hai chỗ lệch nhau. Sau đó `pull` và `up -d` ở
laptop trước, rồi tới các máy Edge.
