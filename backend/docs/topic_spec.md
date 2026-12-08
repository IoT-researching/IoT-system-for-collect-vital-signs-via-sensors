# MQTT Topic Specification (TV3 ↔ TV2)

## 1. Cấu hình đã thống nhất với TV2 (D10–D13)

- **Broker:** `broker.hivemq.com`
- **Port:** `1883` (TCP, không TLS)
- **Authentication:** Không username/password
- **QoS:** `0` (khớp `PubSubClient` trên ESP32)
- **Topic measurement (D12):**
  - TV2 publish: `nhom_iot_2026/health/esp32_tv2/measurement`
  - TV3 subscribe: `nhom_iot_2026/health/+/measurement`
  - Chu kỳ: ~4 giây/bản tin (400 mẫu @ 100 Hz)
- **Topic status & LWT (D13 — đã thống nhất TV2 ↔ TV3):**
  - TV2 publish: `nhom_iot_2026/health/esp32_tv2/status`
  - TV3 subscribe: `nhom_iot_2026/health/+/status`
  - Payload online: `online` (`retained = true`, `QoS = 0`)
  - LWT payload: `offline` (`retained = true`, `QoS = 0`)
- **Ghi chú phát triển cục bộ:** Để test độc lập không cần Internet, đặt `MQTT_BROKER_HOST=127.0.0.1` trong `.env`.

## 2. Quy tắc đối chiếu topic với payload (D11)

1. TV3 tách `<device_id>` tại vị trí wildcard `+` trong `nhom_iot_2026/health/+/measurement`.
2. So sánh `<device_id>` trên topic với `payload["device_id"]`.
3. Nếu không khớp → từ chối bản tin với mã lý do `DEVICE_MISMATCH` và ghi vào `logs/rejected.jsonl`.
