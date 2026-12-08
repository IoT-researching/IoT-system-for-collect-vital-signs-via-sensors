import json
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

BROKER = "127.0.0.1"
PORT = 1883
TOPIC = "iot/health/esp32_tv2/measurement"

payload = {
    "device_id": "esp32_tv2",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "heart_rate_bpm": 75,
    "spo2_percent": 97,
    "signal_quality": 95,
    "measurement_valid": True,
    "sequence": 1001,
}

client = mqtt.Client(
    callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
    client_id="tv3_test_publisher",
    protocol=mqtt.MQTTv311,
)

client.connect(BROKER, PORT, keepalive=60)
client.loop_start()

try:
    info = client.publish(
        TOPIC,
        json.dumps(payload),
        qos=1,
    )

    info.wait_for_publish(timeout=10)

    print("Published successfully")
    print("Topic:", TOPIC)
    print("Payload:")
    print(json.dumps(payload, indent=2))

finally:
    client.disconnect()
    client.loop_stop()