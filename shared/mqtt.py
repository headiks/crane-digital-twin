import os
import paho.mqtt.client as mqtt


def make_client(role, on_message=None):
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"crane-{role}",
        manual_ack=role == "monitor",
    )
    client.username_pw_set(role, os.getenv("MQTT_PASSWORD", f"{role}-local-demo"))
    client.reconnect_delay_set(1, 10)
    client.max_queued_messages_set(1000)
    if on_message:
        client.on_message = on_message

    def connected(c, userdata, flags, reason, props):
        if role == "monitor" and not reason.is_failure:
            c.subscribe("factory/cranes/+/+", qos=1)

    client.on_connect = connected
    client.connect_async(
        os.getenv("MQTT_HOST", "localhost"), int(os.getenv("MQTT_PORT", "1883")), 15
    )
    client.loop_start()
    return client
