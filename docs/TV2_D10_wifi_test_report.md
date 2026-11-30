# BÁO CÁO D10 – KẾT NỐI WI-FI TRÊN ESP32 WOKWI

**Người thực hiện:** TV2  
**Nhiệm vụ:** Kết nối Wi-Fi trên ESP32 mô phỏng bằng Wokwi  
**Môi trường:** Wokwi ESP32 Simulator

## 1. Mục tiêu

- Thiết lập kết nối Wi-Fi cho ESP32 trên môi trường mô phỏng Wokwi.
- Hiển thị trạng thái kết nối và địa chỉ IP khi kết nối thành công.
- Thiết lập thời gian chờ tối đa khi kết nối thất bại.
- Đảm bảo chương trình vẫn tạo, kiểm tra và xuất dữ liệu PPG khi không có kết nối Wi-Fi.
- Theo dõi sự thay đổi trạng thái kết nối Wi-Fi.

## 2. Cấu hình Wi-Fi

Sử dụng mạng Wi-Fi mặc định của Wokwi:

| Thông số | Giá trị |
|---|---|
| SSID | `Wokwi-GUEST` |
| Password | Chuỗi rỗng (`""`) |
| Channel | `6` |
| Timeout | `10000 ms` |

Sử dụng thư viện `WiFi.h` để thực hiện kết nối Wi-Fi.

## 3. Nội dung triển khai

### 3.1. Hàm kết nối Wi-Fi

Xây dựng hàm `connectWifi()` với các chức năng:

- Chuyển ESP32 sang chế độ Wi-Fi Station bằng `WiFi.mode(WIFI_STA)`.
- Thực hiện kết nối bằng `WiFi.begin()`.
- Kiểm tra trạng thái kết nối trong thời gian tối đa 10 giây.
- Nếu kết nối thành công, hiển thị thông báo và địa chỉ IP.
- Nếu hết thời gian chờ, hiển thị thông báo timeout và tiếp tục chương trình mà không có mạng.

### 3.2. Theo dõi trạng thái Wi-Fi

Xây dựng hàm `monitorWifiState()` để kiểm tra trạng thái kết nối hiện tại.

Chương trình hiển thị thông báo khi trạng thái thay đổi:

- `CONNECTED`: ESP32 đã kết nối Wi-Fi.
- `DISCONNECTED`: ESP32 chưa kết nối hoặc đã mất kết nối.

Hàm được gọi trong `loop()` để theo dõi trạng thái kết nối.

### 3.3. Đảm bảo hoạt động khi mất Wi-Fi

Việc kết nối Wi-Fi được thực hiện trước khi tạo tín hiệu PPG. Khi kết nối thất bại và hết thời gian chờ, chương trình vẫn tiếp tục:

- Tạo hai kênh dữ liệu RED và IR.
- Kiểm tra dữ liệu PPG.
- Chuyển dữ liệu thành JSON.
- Xuất bản tin qua Serial Monitor.

Như vậy, việc mất kết nối Wi-Fi không làm chương trình dừng quá trình tạo dữ liệu PPG trong phạm vi thử nghiệm này.

## 4. Kiểm thử

Thực hiện hai trường hợp kiểm thử trên Wokwi.

### 4.1. Trường hợp A – SSID đúng

**Cấu hình:**

- SSID: `Wokwi-GUEST`
- Password: `""`
- Channel: `6`

**Kết quả Serial Monitor:**

```text
[WIFI] Connecting...
[WIFI] Connected
[WIFI] IP: 10.10.0.2
TV2 ESP32 PPG simulator started
[VALIDATE] Data is valid
JSON_BEGIN
...
JSON_END
[WIFI] Status: CONNECTED
[WIFI] IP: 10.10.0.2
```

**Đánh giá:** ESP32 kết nối Wi-Fi thành công, nhận được địa chỉ IP `10.10.0.2`. Sau khi kết nối, chương trình tiếp tục tạo tín hiệu PPG, kiểm tra dữ liệu và xuất JSON thành công.

### 4.2. Trường hợp B – SSID sai

**Cấu hình:**

- SSID: `Wokwi-GUEST_WRONG`
- Password: `""`

**Kết quả Serial Monitor:**

```text
[WIFI] Connecting...
[WIFI] Connection timeout
[WIFI] Continue without network
TV2 ESP32 PPG simulator started
[VALIDATE] Data is valid
JSON_BEGIN
...
JSON_END
[WIFI] Status: DISCONNECTED
```

**Đánh giá:** ESP32 không thể kết nối do SSID không chính xác. Sau khi hết thời gian chờ, chương trình không dừng mà tiếp tục tạo tín hiệu PPG, kiểm tra dữ liệu và xuất JSON thành công.

### 4.3. Tổng hợp kết quả

| Tiêu chí | Trường hợp A | Trường hợp B |
|---|---|---|
| Kết nối Wi-Fi | Thành công | Thất bại |
| Nhận địa chỉ IP | Có | Không |
| Xử lý timeout | Không cần | Thành công |
| Tạo tín hiệu PPG | Thành công | Thành công |
| Kiểm tra dữ liệu | Valid | Valid |
| Xuất JSON | Thành công | Thành công |
| Trạng thái cuối | CONNECTED | DISCONNECTED |

## 5. Kết luận

Đã hoàn thành thử nghiệm kết nối Wi-Fi cho ESP32 trên môi trường mô phỏng Wokwi.

Chương trình có thể kết nối với mạng Wi-Fi mặc định của Wokwi, hiển thị địa chỉ IP và theo dõi trạng thái kết nối. Khi kết nối thất bại, chương trình có cơ chế timeout và vẫn tiếp tục tạo, kiểm tra, xuất dữ liệu PPG.

Kết quả thử nghiệm đáp ứng mục tiêu D10 trong phạm vi mô phỏng. Đây là cơ sở để tiếp tục triển khai truyền dữ liệu qua MQTT hoặc HTTP ở D11.

**Lưu ý:** Kết quả hiện tại được kiểm tra trên Wokwi, chưa đánh giá trên phần cứng ESP32 và mạng Wi-Fi thực tế.