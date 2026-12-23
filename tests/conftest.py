import os

# api tự kết nối MQTT khi import: trỏ vào cổng đóng để test không đụng broker thật
os.environ["MQTT_HOST"] = "127.0.0.1"
os.environ["MQTT_PORT"] = "1"
