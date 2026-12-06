from fastapi.testclient import TestClient

from doghouse.main import app


def test_prototype_accepts_firmware_payload() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/telemetry",
            json={
                "device_id": "synthetic-device",
                "sensor_model": "DHT11",
                "temperature_celsius": 24.2,
                "humidity_percent": 65.0,
            },
        )

    assert response.status_code == 200
    assert response.json() == {"accepted": True}
