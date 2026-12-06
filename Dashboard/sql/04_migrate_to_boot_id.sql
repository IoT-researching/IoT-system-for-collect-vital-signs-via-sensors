/* =====================================================================
   TV4 - 04_migrate_to_boot_id.sql : nâng cấp CSDL ĐÃ TẠO bằng DDL cũ lên bản tích hợp
   - thêm boot_id, uptime_ms, sim_case
   - đổi khóa chống trùng UNIQUE (device_id, sequence) -> UNIQUE (device_id, boot_id, sequence)
   - signal_quality: mặc định 'unknown' + CHECK giá trị
   Dòng cũ nhận boot_id = 'legacy'. Chạy nhiều lần an toàn. Mỗi bước nằm trong một batch riêng (GO).
   ===================================================================== */
USE HRSpO2Db;
GO
IF COL_LENGTH('dbo.measurements', 'boot_id') IS NULL
BEGIN
    ALTER TABLE dbo.measurements ADD boot_id NVARCHAR(16) NOT NULL CONSTRAINT DF_meas_boot_tmp DEFAULT N'legacy';
    ALTER TABLE dbo.measurements DROP CONSTRAINT DF_meas_boot_tmp;  -- không giữ default: buộc TV3 phải gửi boot_id
END
GO
IF COL_LENGTH('dbo.measurements', 'uptime_ms') IS NULL ALTER TABLE dbo.measurements ADD uptime_ms BIGINT NULL;
GO
IF COL_LENGTH('dbo.measurements', 'sim_case') IS NULL ALTER TABLE dbo.measurements ADD sim_case NVARCHAR(50) NULL;
GO
IF EXISTS (SELECT 1 FROM sys.key_constraints WHERE name = N'UQ_measurements_device_seq')
    ALTER TABLE dbo.measurements DROP CONSTRAINT UQ_measurements_device_seq;
GO
IF NOT EXISTS (SELECT 1 FROM sys.key_constraints WHERE name = N'UQ_measurements_device_boot_seq')
    ALTER TABLE dbo.measurements ADD CONSTRAINT UQ_measurements_device_boot_seq UNIQUE (device_id, boot_id, sequence);
GO
IF NOT EXISTS (SELECT 1 FROM sys.default_constraints WHERE name = N'DF_measurements_quality')
    ALTER TABLE dbo.measurements ADD CONSTRAINT DF_measurements_quality DEFAULT N'unknown' FOR signal_quality;
GO
-- Nếu bước này lỗi: có dòng cũ mang signal_quality ngoài danh sách; sửa dữ liệu rồi chạy lại.
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE name = N'CK_measurements_quality')
    ALTER TABLE dbo.measurements ADD CONSTRAINT CK_measurements_quality
        CHECK (signal_quality IN (N'good', N'fair', N'poor', N'no_signal', N'unknown'));
GO
