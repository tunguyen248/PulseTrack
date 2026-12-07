import json
import logging
import os
from threading import Lock
from time import perf_counter

from flask import Flask, render_template, jsonify, request, g, redirect, url_for
from src.collector import check_website
from src.database import init_db, save_check
from src.analyzer import build_report

from pika.exceptions import AMQPError

from src.messaging import publish_monitoring_request
from src.targets import DEFAULT_TARGET, InvalidTarget, TargetResolutionError, normalize_target


app = Flask(__name__)
init_db()

app.logger.setLevel(logging.INFO)

_metrics_lock = Lock()
_request_count = 0
_server_error_count = 0


@app.post("/api/check-jobs")
def create_check_job():
    payload = request.get_json(silent=True)
    try:
        url = normalize_target(payload.get("url") if isinstance(payload, dict) else None)
        event_id = publish_monitoring_request(url)
    except (InvalidTarget, TargetResolutionError) as error:
        return jsonify(error=str(error)), 400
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


def run_and_save_check(url):
    result = check_website(url)
    save_check(url, result)
    return result

@app.get("/api/report")
def get_report():
    try:
        url = normalize_target(request.args.get("url", DEFAULT_TARGET))
    except InvalidTarget as error:
        return jsonify(error=str(error)), 400

    return jsonify(build_report(url))

@app.get("/api/checks")
def list_checks():
    try:
        url = normalize_target(request.args.get("url", DEFAULT_TARGET))
    except InvalidTarget as error:
        return jsonify(error=str(error)), 400

    report = build_report(url)
    return jsonify(url=url, checks=report["recent_checks"])

@app.post("/api/checks")
def create_check():
    payload = request.get_json(silent=True)
    try:
        url = normalize_target(payload.get("url") if isinstance(payload, dict) else None)
        result = run_and_save_check(url)
    except InvalidTarget as error:
        return jsonify(error=str(error)), 400
    return jsonify(url=url, **result), 201

@app.post("/api/check")
def run_check():
    submitted_url = request.form.get("url", "")
    try:
        url = normalize_target(submitted_url)
        if request.form.get("action") == "report":
            return redirect(url_for("index", url=url), code=303)
        run_and_save_check(url)
    except InvalidTarget as error:
        try:
            current_url = normalize_target(request.form.get("current_url", DEFAULT_TARGET))
        except InvalidTarget:
            current_url = DEFAULT_TARGET
        return render_template(
            "index.html", selected_url=current_url, report=build_report(current_url),
            submitted_url=submitted_url, form_error=str(error),
        ), 400
    # POST/redirect/GET prevents refreshing the page from repeating a check.
    return redirect(url_for("index", url=url), code=303)

@app.get("/")
def index():
    submitted_url = request.args.get("url", DEFAULT_TARGET)
    try:
        url = normalize_target(submitted_url)
    except InvalidTarget as error:
        return render_template(
            "index.html", selected_url=DEFAULT_TARGET, report=build_report(DEFAULT_TARGET),
            submitted_url=submitted_url, form_error=str(error),
        ), 400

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
