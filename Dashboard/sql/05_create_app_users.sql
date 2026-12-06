/* =====================================================================
   TV4 - 05_create_app_users.sql : tài khoản tối thiểu quyền cho tích hợp (SQL Server Authentication)
   - hrspo2_writer : TV3 (Backend) ghi dữ liệu
   - hrspo2_reader : TV4 (Dashboard) chỉ đọc
   BẮT BUỘC thay hai mật khẩu bên dưới trước khi chạy; KHÔNG commit mật khẩu thật lên GitHub.
   Server cần bật "SQL Server and Windows Authentication mode" và mở TCP/IP cổng 1433.
   ===================================================================== */
USE master;
GO
IF NOT EXISTS (SELECT 1 FROM sys.sql_logins WHERE name = N'hrspo2_writer')
    CREATE LOGIN hrspo2_writer WITH PASSWORD = N'<DOI_MAT_KHAU_WRITER>', CHECK_POLICY = ON;
IF NOT EXISTS (SELECT 1 FROM sys.sql_logins WHERE name = N'hrspo2_reader')
    CREATE LOGIN hrspo2_reader WITH PASSWORD = N'<DOI_MAT_KHAU_READER>', CHECK_POLICY = ON;
GO
USE HRSpO2Db;
GO
IF USER_ID(N'hrspo2_writer') IS NULL CREATE USER hrspo2_writer FOR LOGIN hrspo2_writer;
IF USER_ID(N'hrspo2_reader') IS NULL CREATE USER hrspo2_reader FOR LOGIN hrspo2_reader;
ALTER ROLE db_datareader ADD MEMBER hrspo2_writer;
ALTER ROLE db_datawriter ADD MEMBER hrspo2_writer;
ALTER ROLE db_datareader ADD MEMBER hrspo2_reader;
GO
