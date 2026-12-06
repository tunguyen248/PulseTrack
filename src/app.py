import json
import logging
import os
from threading import Lock
from time import perf_counter

from flask import Flask, render_template, jsonify, request, g
from src.collector import check_website
from src.database import init_db, save_check
from src.analyzer import build_report

from pika.exceptions import AMQPError

from src.messaging import (
    DEFAULT_TARGET,
    is_approved_target,
    publish_monitoring_request,
)


app = Flask(__name__)
init_db()
DEFAULT_TARGET = "https://example.com"
APPROVED_TARGETS = (DEFAULT_TARGET, "https://www.google.com")

app.logger.setLevel(logging.INFO)

_metrics_lock = Lock()
_request_count = 0
_server_error_count = 0


@app.post("/api/check-jobs")
def create_check_job():
    payload = request.get_json(silent=True)
    url = payload.get("url") if isinstance(payload, dict) else None

    if not is_approved_target(url):
        return jsonify(error="Send an approved website URL."), 400

    try:
        event_id = publish_monitoring_request(url)
    except (AMQPError, OSError):
        app.logger.exception("Could not publish monitoring request")
        return jsonify(error="Monitoring queue is unavailable."), 503

    return jsonify(event_id=event_id, status="queued"), 202

@app.before_request
def start_request_timer():
    g.request_started_at = perf_counter()


@app.after_request
def record_request(response):
    global _request_count, _server_error_count

    if request.endpoint == "get_metrics":
        return response

    is_server_error = response.status_code >= 500

    with _metrics_lock:
        _request_count += 1
        _server_error_count += int(is_server_error)

    route = request.url_rule.rule if request.url_rule else "unmatched"
    log = {
        "event": "request_completed",
        "method": request.method,
        "route": route,
        "status_code": response.status_code,
        "duration_ms": round((perf_counter() - g.request_started_at) * 1000, 2),
    }

    level = logging.ERROR if is_server_error else logging.INFO
    app.logger.log(level, json.dumps(log))
    return response


@app.get("/metrics")
def get_metrics():
    with _metrics_lock:
        return jsonify(
            worker_pid=os.getpid(),
            requests_total=_request_count,
            server_errors_total=_server_error_count,
        )


def is_approved_target(url):
    return isinstance(url, str) and url in APPROVED_TARGETS

def run_and_save_check(url):
    result = check_website(url)
    save_check(url, result)
    return result

@app.get("/api/report")
def get_report():
    url = request.args.get("url", DEFAULT_TARGET)

    if not is_approved_target(url):
        return jsonify(error="Unsupported website URL."), 400

    return jsonify(build_report(url))

@app.get("/api/checks")
def list_checks():
    url = request.args.get("url", DEFAULT_TARGET)

    if not is_approved_target(url):
        return jsonify(error="Unsupported website URL."), 400

    report = build_report(url)
    return jsonify(url=url, checks=report["recent_checks"])

@app.post("/api/checks")
def create_check():
    payload = request.get_json(silent=True)
    url = payload.get("url") if isinstance(payload, dict) else None

    if not is_approved_target(url):
        return jsonify(error="Send an approved website URL in the JSON body."), 400

    result = run_and_save_check(url)
    return jsonify(url=url, **result), 201

@app.post("/api/check")
def run_check():
    url = request.form.get("url")
    if url not in {"https://example.com", "https://www.google.com"}:
        return "Please select a supported website.", 400

    result = check_website(url)
    save_check(url, result)

    return render_template(
        "index.html",
        selected_url=url,
        report=build_report(url),
    )

@app.get("/")
def index():
    url = request.args.get("url", DEFAULT_TARGET)

    if not is_approved_target(url):
        return "Unsupported website URL.", 400

    return render_template(
        "index.html",
        selected_url=url,
        report=build_report(url),
    )


@app.route("/health")
def health():
    return jsonify({"status": "healthy"}), 200


if __name__ == "__main__":
    app.run(debug=True)