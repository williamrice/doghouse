# Prototype hardware setup

The supported development board is the LoLin NodeMCU V3 ESP8266 with a CH340 USB serial interface and a three-pin DHT11 module.

| DHT11 module pin | NodeMCU pin |
| --- | --- |
| Data | D2 (GPIO4) |
| Power | 3.3V |
| Ground | GND |

Check the pin labels on the sensor module before wiring. Connect a data-capable Micro-USB cable. On Linux the serial port is commonly `/dev/ttyUSB0`. Use the `nodemcuv2` PlatformIO environment and a 115200 baud serial monitor.

Install [PlatformIO Core](https://docs.platformio.org/en/latest/core/installation/index.html). Start the backend on its trusted LAN address using the [README](../README.md). From `firmware/`, copy `include/secrets.example.h` to the ignored `include/secrets.h` and fill in your Wi-Fi credentials and the backend LAN URL, ending in `/api/v1/telemetry`. Build with `pio run -e nodemcuv2`. To program your connected board, run `pio run -e nodemcuv2 -t upload`. Then use `pio device monitor` to see Wi-Fi and HTTP status. A successful submission produces HTTP 200 and a reading in the backend console.

For a build with placeholders and no hardware or local secrets, run from `firmware/`:

```bash
PLATFORMIO_BUILD_FLAGS="-D DOGHOUSE_BUILD_WITH_PLACEHOLDERS" pio run -e nodemcuv2
```
