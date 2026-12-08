# TV3 Validation Rules v0.1 (Days 6–9)

## 1. Phạm vi & Nguyên tắc

- Tài liệu này quy định quy tắc kiểm tra hợp lệ (validation) cho dữ liệu thô do **TV2 (ESP32/Wokwi)** gửi tới **TV3 (IoT / Backend)**.
- Toàn bộ tên trường và kiểu dữ liệu bám sát **AGREED TV2 → TV3 JSON Schema** (`schema_version = "1.0"`).
- Các ngưỡng số học dưới đây (như `fs`, `sample_count`, giá trị không âm của `red`/`ir`) là **ngưỡng kiểm tra kỹ thuật** để loại dữ liệu lỗi định dạng/truyền dẫn, **không phải ngưỡng chẩn đoán y tế**.
- Việc tính toán và đánh giá hợp lệ tín hiệu sinh lý (`hr`, `spo2`, `is_valid`, `error_code`) thuộc quyền sở hữu của **TV1**.

---

## 2. Bảng quy tắc trường dữ liệu TV2 → TV3 (`AGREED`)

| Trường | Bắt buộc | Kiểu dữ liệu | Ràng buộc kỹ thuật | Hành động khi sai |
|---|---|---|---|---|
| `schema_version` | Có | `string` | Giá trị `"1.0"` | `REJECTED` (`INVALID_SCHEMA_VERSION` / `MISSING_FIELD`) |
| `device_id` | Có | `string` | Không rỗng, khớp `^[A-Za-z0-9_-]{1,64}$`, khớp `device_id` trên topic (nếu có) | `REJECTED` (`MISSING_FIELD` / `OUT_OF_RANGE` / `DEVICE_MISMATCH`) |
| `boot_id` | Có | `string` | Không rỗng, độ dài `1..64` | `REJECTED` (`MISSING_FIELD` / `WRONG_TYPE` / `OUT_OF_RANGE`) |
| `sequence` | Có | `integer` (không phải `bool`) | `>= 0` | `REJECTED` (`MISSING_FIELD` / `WRONG_TYPE` / `OUT_OF_RANGE`) |
| `uptime_ms` | Có | `integer` (không phải `bool`) | `>= 0` | `REJECTED` (`MISSING_FIELD` / `WRONG_TYPE` / `OUT_OF_RANGE`) |
| `case` | Không (Optional) | `string` hoặc `null` | Độ dài tối đa `128` ký tự | `REJECTED` (`WRONG_TYPE` / `OUT_OF_RANGE`) |
| `fs` | Có | `integer` (không phải `bool`) | `1 <= fs <= 1000` (cấu hình mô phỏng hiện tại: `100` Hz) | `REJECTED` (`MISSING_FIELD` / `WRONG_TYPE` / `OUT_OF_RANGE`) |
| `sample_count` | Có | `integer` (không phải `bool`) | `1 <= sample_count <= 5000` (cấu hình mô phỏng hiện tại: `400`) | `REJECTED` (`MISSING_FIELD` / `WRONG_TYPE` / `OUT_OF_RANGE`) |
| `red` | Có | `array[integer]` | Mọi phần tử là `int >= 0` (không phải `bool`), `len(red) == sample_count` | `REJECTED` (`MISSING_FIELD` / `WRONG_TYPE` / `OUT_OF_RANGE` / `LENGTH_MISMATCH`) |
| `ir` | Có | `array[integer]` | Mọi phần tử là `int >= 0` (không phải `bool`), `len(ir) == sample_count` | `REJECTED` (`MISSING_FIELD` / `WRONG_TYPE` / `OUT_OF_RANGE` / `LENGTH_MISMATCH`) |

> Không chấp nhận trường dư ngoài schema (`extra="forbid"` -> `EXTRA_FIELD`).

---

## 3. Phân loại trạng thái & Mã lý do (`ReasonCode`)

### Kết quả kiểm tra ở tầng TV3
- `ACCEPTED`: Bản tin hợp lệ toàn bộ theo schema TV2 → TV3, sẵn sàng đưa vào bước chống trùng `(device_id, boot_id, sequence)` và chuyển tiếp khi tích hợp TV1.
- `REJECTED`: Bản tin lỗi giải mã, sai JSON, sai schema, hoặc lệch `device_id` so với topic. **Không đưa vào pipeline xử lý/lưu measurement**, ghi vào `logs/rejected.jsonl` (kèm payload cắt ngắn và timestamp UTC).

### Bảng mã lý do (TV3)
| Mã lý do | Ý nghĩa | Hành động |
|---|---|---|
| `INVALID_UTF8` | Payload bytes không giải mã được UTF-8 | `REJECTED`, ghi `rejected.jsonl` |
| `INVALID_JSON` | Chuỗi không parse được thành JSON | `REJECTED`, ghi `rejected.jsonl` |
| `WRONG_ROOT_TYPE` | JSON gốc không phải object (`dict`) | `REJECTED`, ghi `rejected.jsonl` |
| `MISSING_FIELD` | Thiếu trường bắt buộc | `REJECTED`, ghi `rejected.jsonl` |
| `WRONG_TYPE` | Sai kiểu dữ liệu (vd chuỗi thay số, `bool` thay `int`) | `REJECTED`, ghi `rejected.jsonl` |
| `OUT_OF_RANGE` | Giá trị âm hoặc vượt ngưỡng kỹ thuật | `REJECTED`, ghi `rejected.jsonl` |
| `LENGTH_MISMATCH` | `len(red) != sample_count` hoặc `len(ir) != sample_count` | `REJECTED`, ghi `rejected.jsonl` |
| `INVALID_SCHEMA_VERSION` | `schema_version` không phải `"1.0"` | `REJECTED`, ghi `rejected.jsonl` |
| `EXTRA_FIELD` | Có trường lạ không nằm trong schema đã thống nhất | `REJECTED`, ghi `rejected.jsonl` |
| `DEVICE_MISMATCH` | `device_id` trong topic khác `device_id` trong payload | `REJECTED`, ghi `rejected.jsonl` |
| `DUPLICATE` | Trùng khóa `(device_id, boot_id, sequence)` | Bỏ qua, không xử lý/lưu lặp, ghi nhận vào `recv_log.csv` |

---

## 4. Hợp đồng đầu ra TV1 (`AGREED`, chờ tích hợp)

Khi TV1 được tích hợp, đầu ra của TV1 có cấu trúc đã thống nhất:
```json
{
  "hr": 75.0,
  "spo2": 97.0,
  "is_valid": true,
  "error_code": null
}
```
Khi tín hiệu không hợp lệ (`is_valid: false`, ví dụ `"error_code": "NO_FINGER"`), `hr` và `spo2` là `null`. TV1 sở hữu toàn bộ thuật toán và danh sách `error_code` chính thức.
