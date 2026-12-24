import logging
import os
import queue
import threading

import paho.mqtt.client as mqtt

logger = logging.getLogger(__name__)

# Single global MQTT client — imported by views, apps.py, etc.
_mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
_is_connected = False

# Thread-safe dictionary mapping topics -> list of (queue, include_topic)
_topic_listeners = {}
_lock = threading.Lock()


def subscribe_and_listen(topics, include_topic: bool = False) -> queue.Queue:
    """Subscribe to one or more MQTT topics and return a shared queue.

    ``topics`` can be a single topic string or a list of topic strings.
    When ``include_topic`` is true, queued messages are ``(topic, payload)``
    tuples instead of payload strings.
    If the broker is not connected the subscribe calls are skipped so the
    server can still start; the queue will simply never receive messages.
    """
    if isinstance(topics, str):
        topics = [topics]

    message_queue = queue.Queue()

    with _lock:
        for topic in topics:
            if topic not in _topic_listeners:
                _topic_listeners[topic] = []
            _topic_listeners[topic].append((message_queue, include_topic))

    if _is_connected:
        for topic in topics:
            _mqtt_client.subscribe(topic)
    else:
        logger.warning("[MQTT] Skipping subscribe to %s; broker not connected", topics)

    return message_queue


def unsubscribe_listeners(topic: str, message_queue: queue.Queue):
    """Clean up the queue after the view finishes execution."""
    with _lock:
        if topic in _topic_listeners:
            _topic_listeners[topic] = [
                listener
                for listener in _topic_listeners[topic]
                if listener[0] is not message_queue
            ]
            if not _topic_listeners[topic]:
                del _topic_listeners[topic]


def on_connect(client, userdata, flags, reason_code, properties):
    global _is_connected
    logger.info("[MQTT] Connected: %s", reason_code)
    _is_connected = True
    with _lock:
        topics = list(_topic_listeners.keys())
    for topic in topics:
        try:
            client.subscribe(topic)
            logger.info("[MQTT] Resubscribed to %s", topic)
        except Exception as exc:
            logger.error("[MQTT] Resubscribe failed for %s: %s", topic, exc)


def on_message(client, userdata, message):
    topic = message.topic
    payload = message.payload.decode()
    with _lock:
        listeners = []

        for subscribed_topic, topic_listeners in _topic_listeners.items():
            if mqtt.topic_matches_sub(subscribed_topic, topic):
                listeners.extend(topic_listeners)

    for message_queue, include_topic in listeners:
        message_queue.put((topic, payload) if include_topic else payload)


def on_subscribe(client, userdata, mid, reason_code_list, properties):
    logger.info("[MQTT] Subscription acknowledged by broker for mid=%s", mid)


def on_disconnect(client, userdata, disconnect_flags, reason_code, properties):
    global _is_connected
    _is_connected = False
    logger.warning("[MQTT] Disconnected: %s", reason_code)


# Register MQTT Event Callbacks
_mqtt_client.on_connect = on_connect
_mqtt_client.on_message = on_message
_mqtt_client.on_subscribe = on_subscribe
_mqtt_client.on_disconnect = on_disconnect


# Public API
def get_mqtt_client() -> mqtt.Client:
    """Return the single global MQTT client (already connected & looping)."""
    return _mqtt_client


def start_mqtt():
    """Connect and start the background network loop.

    The MQTT broker address can be overridden with the ``MQTT_BROKER_HOST`` environment
    variable.  If the connection fails (e.g., the broker is unreachable), we log the
    error and continue without raising this allows the Django server to start even
    when MQTT is unavailable.
    """
    if _is_connected:
        return

    # Resolve broker host/port with safe defaults.
    broker_host = os.getenv("MQTT_BROKER_HOST", "192.168.0.191")
    raw_port = os.getenv("MQTT_BROKER_PORT", "1883")
    try:
        broker_port = int(raw_port)
    except (TypeError, ValueError):
        logger.error(
            "[MQTT] Invalid MQTT_BROKER_PORT=%r; falling back to 1883", raw_port
        )
        broker_port = 1883
    try:
        _mqtt_client.connect(broker_host, broker_port, keepalive=60)
    except Exception as exc:  # Catch timeout, socket errors, etc.
        logger.error(
            "[MQTT] Connection failed to %s:%s %s", broker_host, broker_port, exc
        )
        logger.warning(
            "[MQTT] Running without broker; MQTT dependent features disabled"
        )
        return

    _mqtt_client.loop_start()
    logger.info("[MQTT] Client started")
