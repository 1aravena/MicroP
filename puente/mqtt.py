"""MQTT 5 permite comprobar PUBACK, incluida una denegación de ACL."""
import logging
import threading

import paho.mqtt.client as mqtt

log = logging.getLogger(__name__)


class Mqtt:
    def __init__(self, settings, username, password, callback=None, topic=None, will=None):
        self.connected = threading.Event()
        self.subscribed = threading.Event()
        self.ack_lock = threading.Lock()
        self.acks = {}
        client_id = f"{settings.team}-{settings.host}-{username}"
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id,
                                  protocol=mqtt.MQTTv5, manual_ack=bool(callback))
        self.client.username_pw_set(username, password)
        if will:
            self.client.will_set(*will, qos=1, retain=True)

        def on_connect(client, userdata, flags, reason, properties):
            if reason.is_failure:
                log.error("MQTT %s: %s", username, reason)
                return
            if topic:
                client.subscribe(topic, qos=1)
            self.connected.set()

        def on_disconnect(*_args):
            self.connected.clear()
            self.subscribed.clear()

        def on_message(client, userdata, message):
            try:
                callback(message.topic, bytes(message.payload))
            except Exception:
                log.exception("Error guardando mensaje MQTT")
                client.disconnect()  # Conservar el mensaje pendiente en la sesión del broker.
                return
            client.ack(message.mid, message.qos)

        def on_publish(client, userdata, mid, reason, properties):
            with self.ack_lock:
                entry = self.acks.get(mid)
                if entry:
                    entry[1] = not reason.is_failure
                    entry[0].set()

        self.client.on_connect = on_connect
        self.client.on_disconnect = on_disconnect
        self.client.on_message = on_message
        self.client.on_publish = on_publish

        def on_subscribe(client, userdata, mid, reasons, properties):
            if reasons and not any(reason.is_failure for reason in reasons):
                self.subscribed.set()

        self.client.on_subscribe = on_subscribe
        props = mqtt.Properties(mqtt.PacketTypes.CONNECT)
        props.SessionExpiryInterval = 7 * 24 * 3600 if topic else 0
        self.client.connect_async(settings.mqtt_host, settings.mqtt_port, keepalive=8,
                                  clean_start=False, properties=props)
        self.client.reconnect_delay_set(1, 4)

    def start(self):
        self.client.loop_start()

    def close(self):
        self.client.disconnect()
        self.client.loop_stop()

    def publish(self, topic, payload, retain=False, expiry=None):
        if not self.connected.is_set():
            return False
        props = None
        if expiry is not None:
            props = mqtt.Properties(mqtt.PacketTypes.PUBLISH)
            props.MessageExpiryInterval = expiry
        entry = [threading.Event(), False]
        with self.ack_lock:
            info = self.client.publish(topic, payload, qos=1, retain=retain, properties=props)
            if info.rc != mqtt.MQTT_ERR_SUCCESS:
                return False
            self.acks[info.mid] = entry
        try:
            return entry[0].wait(1.2) and entry[1]
        finally:
            with self.ack_lock:
                self.acks.pop(info.mid, None)
