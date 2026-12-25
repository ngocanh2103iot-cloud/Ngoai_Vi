# 10. Kiểm thử

## 1. Chức năng

Kiểm tra tự động phần xử lý của `reader`, `api`, `flasher`, `logger`, cấu hình compose và phần logic của web, không cần phần cứng hay broker. Phục vụ cả
bốn mục 5.1 đến 5.4.

## 2. Cách hoạt động

1. `pytest` đọc `pytest.ini`: thư mục `tests`, thêm mã nguồn các service vào đường dẫn import (`pytest.ini:2-3`).
2. `conftest.py` trỏ MQTT vào một cổng đóng trên máy, để `import api` không nối tới broker thật (`tests/conftest.py:3-5`).
3. Test thay `publish` bằng danh sách ghi lại (`tests/test_reader.py:15-20`, `tests/test_api.py:21-26`), thay cổng bằng cổng giả
   (`tests/test_reader.py:86-105`), và thay `esptool` bằng hàm giả (`tests/test_flasher.py:56-76`).
4. Test JS chạy bằng `node --test`, import thẳng `web/logic.js` (`tests/test_web.mjs:1-4`).

## 3. Cấu hình

| Thành phần | Giá trị | Tham chiếu |
|---|---|---|
| Thư viện test | phụ thuộc của `reader`, `api`, `flasher`, cộng `pytest`, `httpx` | `requirements-dev.txt:1-5` |
| `pythonpath` | `reader api logger flasher scripts` | `pytest.ini:3` |

Cách chạy, từ gốc repo:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
node --test tests/test_web.mjs
```

Hai lệnh đầu theo `README.md:158-159`, lệnh thứ ba theo `web/README.md:24`.

## 4. Giao tiếp

Test không dùng mạng, broker hay thiết bị thật. Một test mở pseudo-terminal để thử khóa cổng (`tests/test_reader.py:338-349`).

Thử tay cả hệ thống bằng ESP giả lập: `tools/fake_esp.py` tạo pseudo-terminal, gửi số liệu, trả ack, phát rác theo yêu cầu
(`tools/fake_esp.py:38-67`). Các bước ở `README.md:162-197`.

## 5. Xử lý lỗi và trường hợp biên

| File | Số trường hợp | Kiểm gì |
|---|---|---|
| `tests/test_api.py` | 62 | kiểm tra lệnh, REST, lệnh từ Cloud, `meta/commands`, `commands.yaml` hỏng, nhận file, `POST /ota` |
| `tests/test_reader.py` | 39 | phân loại dòng, định danh, nhóm quyền, trạng thái, nhả và lấy lại cổng, khóa cổng |
| `tests/test_flasher.py` | 34 | trình tự OTA, kiểm file và chip, sao lưu, khôi phục, thử lại, log lệnh |
| `tests/test_compose.py` | 2 | phiên bản Portainer khớp nhau, quyền `flasher` trùng `reader` |
| `tests/test_logger.py` | 1 | ghi CSV, bỏ heartbeat và tin hỏng |
| `tests/test_web.mjs` | 12 | toàn bộ hàm quan trọng của `web/logic.js` |

### Kết quả chạy lại

Chạy ngày 2026-12-24 trên máy dev x86, mã nguồn tại commit `79ab0b4` cộng `firmware/platformio.ini` chưa commit:

| Lệnh | Kết quả |
|---|---|
| `pytest` (Python 3.12.3, pytest 9.2.0) | **138 passed**, 1 warning, 10,33 giây |
| `node --test tests/test_web.mjs` (Node 22.23.2) | **12 pass**, 0 fail |
| `docker compose config -q` với `.env.example` | hợp lệ |
| `docker compose config -q` cho `portainer/` | hợp lệ |
| `bash -n scripts/release.sh` | đúng cú pháp; không chạy thật |

Cảnh báo duy nhất: Starlette báo dùng `httpx` với `TestClient` đã lỗi thời. Không ảnh hưởng kết quả.

## 6. Bảo mật

Test không cần tài khoản hay mật khẩu; địa chỉ MQTT bị ép về `127.0.0.1` cổng 1 (`tests/conftest.py:4-5`).

## 7. Giới hạn đã biết

- **GH-10-1.** Không có test nào chạy trên phần cứng thật; `esptool` luôn là bản giả (`tests/test_flasher.py:56-76`).
- **GH-10-2.** `web/app.js` và `web/demo.js` không có test (`tests/test_web.mjs:4` chỉ import `logic.js`).
- **GH-10-3.** Không có test tích hợp nhiều service trong repo; thử cả hệ thống phải làm tay (`README.md:162-197`).
- **GH-10-4.** Repo không có workflow chạy test: chỉ có hai workflow triển khai (`.github/workflows/pages.yml:1`,
  `.github/workflows/deploy-branch.yml:1`).
- **GH-10-5.** Test chạy với Python 3.12.3 ở lần này, còn image dùng Python 3.11 (`reader/Dockerfile:1`).
- **GH-10-6.** Chưa có test cho đường lệnh `cmd/<dev>` xuống cổng serial (`reader/reader.py:261-271`, `reader/reader.py:297-302`).
- **GH-10-7.** `pytest.ini:3` còn khai thư mục `scripts`, nơi hiện chỉ có `release.sh`.

## 8. Test liên quan

Toàn bộ file này. Vị trí từng test nằm ở mục 8 của các file 01 đến 09.

## 9. Câu hỏi mở

- **CH-10-1.** Có biên bản thử trên phần cứng thật (Pi, BeagleBone, ESP) để đưa vào báo cáo không? Repo không có.
- **CH-10-2.** Độ phủ mã nguồn là bao nhiêu? Dự án không cấu hình công cụ đo.
