# Backend architecture v0

ESP32/Wokwi -> Wi-Fi -> MQTT Broker -> Paho Subscriber -> queue -> Pydantic validation
-> in-memory dedupe -> SQLite development repository -> (optional) FastAPI -> Streamlit.

For group integration, replace local SQLite with SQL Server after the team confirms the table schema,
ODBC Driver version, authentication method, and unique key `(device_id, sequence)`.

BIDMC PhysioNet is a research/reference dataset. It is not automatically the live input of the ESP32 pipeline.
Keep source provenance and licensing/citation requirements in research documentation.
