# 07. Quản lý container từ xa bằng Portainer

## 1. Chức năng

Portainer Server chạy trên laptop, kết nối tới agent trên từng máy Edge để xem log, tài nguyên và khởi động lại container. Thuộc mục **5.3**.

## 2. Cách hoạt động

1. `portainer-agent` nằm trong compose chính nên tự có trên mọi máy Edge (`docker-compose.yml:83-90`, `portainer/README.md:4`).
2. Agent điều khiển Docker qua `docker.sock` (`docker-compose.yml:88`).
3. Server chạy riêng bằng `portainer/docker-compose.yml`, chỉ trên laptop quản trị (`portainer/docker-compose.yml:1-9`).
4. Người quản trị tạo tài khoản bằng setup token trong log (`portainer/README.md:20-25`).
5. Thêm máy Edge với địa chỉ `<ip>:9001` (`portainer/README.md:29-35`).
6. Thao tác khi demo: xem log, khởi động lại `reader`, xem CPU/RAM, xem phiên bản image (`portainer/README.md:41-46`).

## 3. Cấu hình

| Tham số | Mặc định | Ý nghĩa | Đặt ở đâu |
|---|---|---|---|
| `PORTAINER_VERSION` | `2.45.6` | phiên bản chung của server và agent | `docker-compose.yml:85`, `portainer/docker-compose.yml:5` |
| `portainer_data` | named volume | dữ liệu của server | `portainer/docker-compose.yml:8`, `portainer/docker-compose.yml:11-12` |

## 4. Giao tiếp

| Cổng | Ở đâu | Tham chiếu |
|---|---|---|
| `9443` | server, trên laptop, giao diện HTTPS với chứng chỉ tự ký | `portainer/docker-compose.yml:6`, `portainer/README.md:23` |
| `9001` | agent, trên máy Edge, mở mọi giao diện mạng | `docker-compose.yml:86` |

Portainer không dùng MQTT.

## 5. Xử lý lỗi và trường hợp biên

- Quá 5 phút chưa tạo tài khoản admin: khởi động lại server để lấy token mới (`portainer/README.md:24-25`).
- Server và agent phải cùng phiên bản; có test bắt lệch (`portainer/README.md:61-63`, `tests/test_compose.py:8-14`).
- Đổi phiên bản container trong Portainer sẽ bị lần `up` sau ghi đè, vì phiên bản do `TAG` quyết định (`portainer/README.md:48-49`).

## 6. Bảo mật

- Agent có toàn quyền Docker, tương đương root trên máy Edge (`docker-compose.yml:81`, `portainer/README.md:53`).
- Agent là service duy nhất mount `docker.sock` (`docker-compose.yml:88`).
- Không đặt `AGENT_SECRET`: sau mỗi lần khởi động, client đầu tiên kết nối tới sẽ được agent tin (`portainer/README.md:55-56`). Trong lúc chưa thêm
  máy vào Portainer, bất kỳ ai trong LAN cũng có thể chiếm vị trí đó.
- Chỉ dùng trong LAN, không mở cổng 9001 ra Internet; `ufw` không chặn được cổng do Docker mở (`portainer/README.md:53-54`).

## 7. Giới hạn đã biết

- **GH-07-1.** Agent không có `AGENT_SECRET` (`docker-compose.yml:83-90`, `portainer/README.md:55`).
- **GH-07-2.** Cổng 9001 mở trên mọi giao diện, không giới hạn địa chỉ (`docker-compose.yml:86`).
- **GH-07-3.** Server phải tới được IP của máy Edge (`portainer/README.md:33`), nên không quản lý được máy ở mạng khác nếu không có đường mạng riêng.

## 8. Test liên quan

`tests/test_compose.py:8-14`: server và agent cùng phiên bản, không dùng `latest`.

## 9. Câu hỏi mở

- **CH-07-1.** Agent `2.45.6` đã chạy thật trên arm/v7 chưa? Bảng kiến trúc ở `README.md:103-109` không có dòng cho Portainer.
- **CH-07-2.** Có định đặt `AGENT_SECRET` cho buổi demo không?
