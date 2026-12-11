#!/bin/sh
set -eu
mosquitto_passwd -b -c /mosquitto/config/passwords emulator "$EMULATOR_MQTT_PASSWORD"
mosquitto_passwd -b /mosquitto/config/passwords monitor "$MONITOR_MQTT_PASSWORD"
chown mosquitto:mosquitto /mosquitto/config/passwords
chmod 600 /mosquitto/config/passwords
exec /docker-entrypoint.sh /usr/sbin/mosquitto -c /mosquitto/config/mosquitto.conf
