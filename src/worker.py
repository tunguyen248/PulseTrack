import json
import logging
from uuid import UUID

from src.collector import check_website
from src.database import init_db, save_check
from src.messaging import QUEUE, connect_broker
from src.targets import InvalidTarget, normalize_target

logger = logging.getLogger(__name__)


def handle_message(channel, method, properties, body):
    try:
        event = json.loads(body)
        if not isinstance(event, dict):
            raise ValueError("Expected a JSON object")

        url = normalize_target(event.get("url"))
        event_id = str(UUID(str(event.get("event_id"))))
        if event.get("event") != "monitoring.requested":
            raise ValueError("Unexpected event type")
    except (ValueError, UnicodeError):
        logger.warning("Rejected an invalid monitoring event")
        channel.basic_reject(delivery_tag=method.delivery_tag, requeue=False)
        return

    try:
        # DNS may have changed since publishing. The collector validates and pins it again.
        result = check_website(url)
    except InvalidTarget:
        logger.warning("Rejected a monitoring event for a non-public target")
        channel.basic_reject(delivery_tag=method.delivery_tag, requeue=False)
        return
    save_check(url, result, event_id=event_id)
    channel.basic_ack(delivery_tag=method.delivery_tag)
    logger.info("Processed monitoring event %s", event_id)


def main():
    logging.basicConfig(level=logging.INFO)
    init_db()

    with connect_broker() as connection:
        channel = connection.channel()
        channel.queue_declare(queue=QUEUE, durable=True)
        channel.basic_qos(prefetch_count=1)
        channel.basic_consume(
            queue=QUEUE,
            on_message_callback=handle_message,
            auto_ack=False,
        )
        logger.info("Waiting for monitoring requests")
        channel.start_consuming()


if __name__ == "__main__":
    main()
