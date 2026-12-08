"""Convenience entry point; MQTT subscriber is run separately."""
from app.logging_config import configure_logging

def main():
    configure_logging()
    print("Backend scaffold ready. Start MQTT with: python -m app.mqtt_subscriber")
    print("Start API with: uvicorn app.api:app --reload")

if __name__ == "__main__":
    main()
