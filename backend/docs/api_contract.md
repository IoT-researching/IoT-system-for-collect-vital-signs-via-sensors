# TV3 FastAPI Contract (D17–D21)

Khớp theo thống nhất với TV4 (`TV4_TRA_LOI_XAC_NHAN_TICH_HOP.md` mục 5):
- Tên trường trả về trùng tên cột CSDL `dbo.measurements`.
- Thời gian theo chuẩn ISO-8601 UTC hậu tố `Z`.
- Khi `measurement_valid = false`, `heart_rate_bpm` và `spo2_percent` trả về `null` (không dùng `0`).
- Ngưỡng trạng thái thiết bị mặc định (chu kỳ 4s): `online <= 10s`, `stale <= 30s`, `offline > 30s`.

---

## 1. `GET /health`

Kiểm tra backend và kết nối CSDL. Trả HTTP `200` khi DB bình thường, HTTP `503` khi DB lỗi.

```json
{
  "status": "ok",
  "db": "ok",
  "database_backend": "sqlite",
  "mqtt": "external_process",
  "time_utc": "2026-12-08T14:00:00.000Z"
}
```

## 2. `GET /api/v1/measurements/latest?device_id=esp32_tv2`

Trả bản ghi mới nhất (trả HTTP `404` nếu chưa có dữ liệu):

```json
{
  "id": 125,
  "device_id": "esp32_tv2",
  "boot_id": "a1b2c3d4",
  "sequence": 125,
  "uptime_ms": 504000,
  "sim_case": "Clean 75 bpm",
  "measured_at": "2026-12-08T14:00:00.350Z",
  "received_at": "2026-12-08T14:00:00.350Z",
  "heart_rate_bpm": 74.8,
  "spo2_percent": 99.6,
  "signal_quality": "good",
  "measurement_valid": true,
  "error_code": 0
}
```

## 3. `GET /api/v1/measurements`

Tham số query:
- `device_id` (tùy chọn)
- `from`, `to` (ISO-8601 UTC, tùy chọn)
- `limit` (1–5000, mặc định `100`)
- `offset` (mặc định `0`)
- `valid_only` (`true` / `false`, mặc định `false`)

Sắp xếp tăng dần theo `measured_at, id`. Nếu rỗng trả HTTP `200` với `count: 0, items: []`.

```json
{
  "device_id": "esp32_tv2",
  "count": 1,
  "items": [
    {
      "id": 1,
      "device_id": "esp32_tv2",
      "boot_id": "a1b2c3d4",
      "sequence": 1,
      "uptime_ms": 4000,
      "sim_case": "Clean 75 bpm",
      "measured_at": "2026-12-08T14:00:00.000Z",
      "received_at": "2026-12-08T14:00:00.000Z",
      "heart_rate_bpm": 75.0,
      "spo2_percent": 99.6,
      "signal_quality": "good",
      "measurement_valid": true,
      "error_code": 0
    }
  ]
}
```

## 4. `GET /api/v1/devices/status` (hoặc `/api/v1/devices`)

```json
{
  "items": [
    {
      "device_id": "esp32_tv2",
      "last_received_at": "2026-12-08T14:00:00.350Z",
      "age_seconds": 3.2,
      "status": "online",
      "last_boot_id": "a1b2c3d4",
      "last_sequence": 125,
      "lwt_status": "online",
      "lwt_updated_at": "2026-12-08T13:59:00.000Z"
    }
  ]
}
```

## 5. `GET /api/v1/devices/{device_id}/latest`

Trả bản ghi mới nhất kèm `age_seconds` và `node_status`, hoặc HTTP `404` nếu thiết bị chưa có dữ liệu.
