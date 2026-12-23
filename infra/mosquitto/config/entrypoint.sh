#!/bin/sh
set -eu

: "${MQTT_USERNAME:?MQTT_USERNAME must be set}"
: "${MQTT_PASSWORD:?MQTT_PASSWORD must be set}"

if [ ! -f /mosquitto/data/passwd ]; then
    mosquitto_passwd -b -c /mosquitto/data/passwd "$MQTT_USERNAME" "$MQTT_PASSWORD"
    chmod 600 /mosquitto/data/passwd
fi

exec /usr/sbin/mosquitto -c /mosquitto/config/mosquitto.conf
