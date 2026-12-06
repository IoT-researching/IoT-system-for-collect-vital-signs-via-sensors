/* =====================================================================
   TV4 - Database/Dashboard | Microsoft SQL Server
   01_create_schema.sql : tạo CSDL, bảng devices và measurements (BẢN TÍCH HỢP, có boot_id)
   Chạy lại nhiều lần an toàn (chỉ tạo nếu chưa có).
   Nếu CSDL đã tạo bằng bản DDL cũ (UNIQUE (device_id, sequence)) -> chạy 04_migrate_to_boot_id.sql.
   Quy ước: thời gian lưu UTC; số đo không hợp lệ = NULL (không dùng 0).
   ===================================================================== */
IF DB_ID(N'HRSpO2Db') IS NULL CREATE DATABASE HRSpO2Db;
GO
USE HRSpO2Db;
GO

IF OBJECT_ID(N'dbo.devices', N'U') IS NULL
CREATE TABLE dbo.devices (
    device_id     NVARCHAR(50)  NOT NULL CONSTRAINT PK_devices PRIMARY KEY,
    display_name  NVARCHAR(100) NULL,
    created_at    DATETIME2(3)  NOT NULL CONSTRAINT DF_devices_created DEFAULT SYSUTCDATETIME()
);
GO

IF OBJECT_ID(N'dbo.measurements', N'U') IS NULL
CREATE TABLE dbo.measurements (
    id                 BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_measurements PRIMARY KEY,
    device_id          NVARCHAR(50)  NOT NULL
                       CONSTRAINT FK_measurements_devices REFERENCES dbo.devices(device_id),
    boot_id            NVARCHAR(16)  NOT NULL,                       -- phiên khởi động ESP32 (TV2: 8 ký tự hex)
    measured_at        DATETIME2(3)  NOT NULL,                       -- UTC; chưa có NTP: TV3 tạm ghi = received_at
    received_at        DATETIME2(3)  NOT NULL
                       CONSTRAINT DF_measurements_received DEFAULT SYSUTCDATETIME(), -- UTC, đồng hồ server
    uptime_ms          BIGINT        NULL,                           -- thời gian chạy từ lúc khởi động (TV2)
    sim_case           NVARCHAR(50)  NULL,                           -- JSON "case": kịch bản mô phỏng (chỉ kiểm thử)
    heart_rate_bpm     FLOAT         NULL,                           -- = hr của TV1; NULL khi không hợp lệ (không lưu 0.0)
    spo2_percent       FLOAT         NULL,                           -- = spo2 của TV1 (MÔ PHỎNG); NULL khi không hợp lệ
    signal_quality     NVARCHAR(20)  NOT NULL
                       CONSTRAINT DF_measurements_quality DEFAULT N'unknown',  -- suy ra từ error_code: 0 good, 1 no_signal, 2 poor
    measurement_valid  BIT           NOT NULL,                       -- = is_valid của TV1
    sequence           BIGINT        NOT NULL,                       -- về 0/1 khi ESP32 reboot (boot_id đổi)
    error_code         INT           NULL,                           -- TV1: 0 hợp lệ, 1 không có ngón tay, 2 nhiễu/lỗi khác
    CONSTRAINT UQ_measurements_device_boot_seq UNIQUE (device_id, boot_id, sequence),  -- chống ghi trùng bản tin
    CONSTRAINT CK_measurements_hr   CHECK (heart_rate_bpm IS NULL OR (heart_rate_bpm >= 40 AND heart_rate_bpm <= 200)),
    CONSTRAINT CK_measurements_spo2 CHECK (spo2_percent  IS NULL OR (spo2_percent  >= 70 AND spo2_percent  <= 100)),
    CONSTRAINT CK_measurements_invalid_null
               CHECK (measurement_valid = 1 OR (heart_rate_bpm IS NULL AND spo2_percent IS NULL)),
    CONSTRAINT CK_measurements_quality
               CHECK (signal_quality IN (N'good', N'fair', N'poor', N'no_signal', N'unknown'))
);
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_measurements_device_time'
               AND object_id = OBJECT_ID(N'dbo.measurements'))
CREATE INDEX IX_measurements_device_time ON dbo.measurements (device_id, measured_at DESC)
    INCLUDE (heart_rate_bpm, spo2_percent, signal_quality, measurement_valid, sequence, boot_id, received_at);
GO

/* ---- TÙY CHỌN (không tạo mặc định): lưu gói thô RED/IR để tái lập/kiểm chứng.
   Mỗi gói ~6-8 KB JSON (2 x 400 số) => ~12-14 MB/giờ/node ở chu kỳ 4 s; nên có chính sách xóa cũ.
IF OBJECT_ID(N'dbo.raw_packets', N'U') IS NULL
CREATE TABLE dbo.raw_packets (
    id BIGINT IDENTITY(1,1) PRIMARY KEY, device_id NVARCHAR(50) NOT NULL, boot_id NVARCHAR(16) NOT NULL,
    sequence BIGINT NOT NULL, received_at DATETIME2(3) NOT NULL DEFAULT SYSUTCDATETIME(),
    payload NVARCHAR(MAX) NOT NULL, CONSTRAINT UQ_raw_packets UNIQUE (device_id, boot_id, sequence));
---------------------------------------------------------------------- */
