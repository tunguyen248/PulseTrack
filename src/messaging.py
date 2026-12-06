import json
import os
from uuid import uuid4

import pika

QUEUE = "pulsetrack.monitoring"
DEFAULT_TARGET = "https://example.com"
APPROVED_TARGETS = (DEFAULT_TARGET, "https://www.google.com")


def is_approved_target(url):
    return isinstance(url, str) and url in APPROVED_TARGETS


def connect_broker():
    url = os.getenv("CLOUDAMQP_URL") or os.getenv("AMQP_URL")
    url = url or "amqp://guest:guest@127.0.0.1:5672/%2F"
    parameters = pika.URLParameters(url)
    parameters.socket_timeout = 5
    parameters.stack_timeout = 10
    parameters.blocked_connection_timeout = 10
    return pika.BlockingConnection(parameters)


def publish_monitoring_request(url):
    event = {
        "event": "monitoring.requested",
        "event_id": str(uuid4()),
        "url": url,
    }

    with connect_broker() as connection:
        channel = connection.channel()
        channel.queue_declare(queue=QUEUE, durable=True)
        channel.confirm_delivery()
        channel.basic_publish(
            exchange="",
            routing_key=QUEUE,
            body=json.dumps(event).encode("utf-8"),
            properties=pika.BasicProperties(
                content_type="application/json",
                delivery_mode=2,
                message_id=event["event_id"],
            ),
            mandatory=True,
        )

    return event["event_id"]