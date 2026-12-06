# Prototype hardware setup

The supported development board is the LoLin NodeMCU V3 ESP8266 with a CH340 USB serial interface and a three-pin DHT11 module.

| DHT11 module pin | NodeMCU pin |
| --- | --- |
| Data | D2 (GPIO4) |
| Power | 3.3V |
| Ground | GND |

Check the pin labels on the sensor module before wiring. Connect a data-capable Micro-USB cable. On Linux the serial port is commonly `/dev/ttyUSB0`. Use the `nodemcuv2` PlatformIO environment and a 115200 baud serial monitor.

## Configure the device

Install [PlatformIO Core](https://docs.platformio.org/en/latest/core/installation/index.html). Update the ignored `firmware/include/secrets.h` using [secrets.example.h](../firmware/include/secrets.example.h) as a template. Keep your existing Wi-Fi credentials.

- Register `DEVICE_ID` using the [backend setup](../README.md) and put the generated token in `DEVICE_AUTH_TOKEN`. If the device is already registered and you need a new token, use the `rotate` command.
- Set `API_URL` to `http://<PC_LAN_IP>:8080/api/v1/telemetry`. Use the PC's address on your trusted LAN.
- The defaults are DHT11 and one sample per minute. To use a DHT22, set `DOGHOUSE_SENSOR_TYPE` to `DHT22`. Override `DOGHOUSE_SAMPLE_INTERVAL_MS` or `DOGHOUSE_NTP_SERVER` in `secrets.h` if needed.

From the repository root, start the migrated backend on your PC's LAN address:

```bash
./backend/scripts/start-api.sh --host <PC_LAN_IP>
```

The ESP8266 sends its device token over plain HTTP. Keep this endpoint on your trusted LAN.

## Build and check delivery

From `firmware/`, build with `pio run -e nodemcuv2`. To program your connected board, run `pio run -e nodemcuv2 -t upload`. Open `pio device monitor` to see Wi-Fi, NTP, queue, and acknowledgment status.

For a build with placeholders, run from `firmware/`:

```bash
PLATFORMIO_BUILD_FLAGS="-D DOGHOUSE_BUILD_WITH_PLACEHOLDERS" pio run -e nodemcuv2
```

For the outage check, leave the ESP8266 powered and stop the API until the serial monitor reports an unconfirmed reading. Restart the API and look for `Accepted` with the same reading ID.

The firmware uses a five-second HTTP idle timeout. An HTTP 200 from the telemetry endpoint acknowledges a committed reading or an identical retry. Connection failures and other statuses leave the reading queued.

The device retains up to 16 pending readings in RAM. When the queue fills, it drops the oldest pending reading and logs the reading ID and total dropped count. Restarting the device clears the queue. Readings taken before NTP sync retain an unknown measurement time even when uploaded later. The API records receipt time independently.
