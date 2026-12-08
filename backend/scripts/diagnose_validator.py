"""Quick diagnostic script for TV3 RawSignalPayload schema and validator."""
from pathlib import Path

import app.schemas
import app.validator
from app.schemas import RawSignalPayload
from app.validator import validate_payload

print("SCHEMAS LOADED FROM:", app.schemas.__file__)
print("VALIDATOR LOADED FROM:", app.validator.__file__)
print("TV2->TV3 SCHEMA FIELDS:", list(RawSignalPayload.model_fields.keys()))

sample_path = Path("samples/clean_75.json")
print("\nDIRECT VALIDATOR TEST (samples/clean_75.json):")
print(validate_payload(sample_path.read_bytes(), expected_device_id="esp32_tv2"))
