#!/usr/bin/env python3
"""Giả lập một ESP trên pseudo-terminal, chỉ dùng thư viện chuẩn.

  python3 tools/fake_esp.py --dev esp-dht
  python3 tools/fake_esp.py --dev esp-imu --interval 0.5 --garbage-every 20

In ra đường dẫn slave để đưa vào EXTRA_PORTS. Dừng chương trình = rút cáp.
"""
import argparse
import json
import os
import random
import select
import time
import tty

BOOT_LOG = b"rst:0x1 (POWERON_RESET),boot:0x13 (SPI_FAST_FLASH_BOOT)\r\nentry 0x400805e4\r\n"
GARBAGE = b"\xff\xfe\x80\x9c\n" * 3   # 3 dòng: đủ để reader đóng và mở lại cổng


def send(fd, data):
    try:
        os.write(fd, data)
    except BlockingIOError:
        pass   # chưa ai đọc cổng, bộ đệm đầy: bỏ như UART thật


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--dev", default="esp-fake", help="giá trị trường dev; chuỗi rỗng = không gửi dev")
    ap.add_argument("--interval", type=float, default=1.0, help="số giây giữa hai dòng số liệu")
    ap.add_argument("--garbage-every", type=int, default=0, metavar="N",
                    help="phát 3 dòng rác sau mỗi N dòng số liệu (0 = tắt)")
    args = ap.parse_args()
    ident = {"dev": args.dev} if args.dev else {}

    # giữ slave mở để master không báo EIO khi reader chưa kết nối
    master, slave = os.openpty()
    tty.setraw(slave)
    os.set_blocking(master, False)
    path = os.ttyname(slave)
    os.chmod(path, 0o666)   # user edge trong container có thể khác uid
    print(path, flush=True)

    seq, buf, next_send = 0, b"", time.monotonic()
    while True:
        if select.select([master], [], [], max(0, next_send - time.monotonic()))[0]:
            buf += os.read(master, 1024)
            *lines, buf = buf.split(b"\n")
            for line in lines:
                print(f"[{args.dev}] nhận: {line.decode(errors='replace')}", flush=True)
                try:
                    ack = {**ident, "ack": json.loads(line)["cmd"]}
                except (ValueError, KeyError, TypeError):
                    continue
                send(master, json.dumps(ack, separators=(",", ":")).encode() + b"\n")
        if time.monotonic() < next_send:
            continue
        next_send += args.interval
        if seq % 10 == 0:
            send(master, BOOT_LOG)
        data = {**ident, "seq": seq, "temp": round(random.uniform(20, 35), 1),
                "hum": round(random.uniform(40, 80), 1)}
        send(master, json.dumps(data, separators=(",", ":")).encode() + b"\n")
        seq += 1
        if args.garbage_every and seq % args.garbage_every == 0:
            send(master, GARBAGE)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
