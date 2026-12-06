from flask import Flask, render_template, jsonify, request
from src.collector import check_website
from src.database import init_db, save_check
from src.analyzer import build_report


app = Flask(__name__)
init_db()
DEFAULT_TARGET = "https://example.com"
APPROVED_TARGETS = (DEFAULT_TARGET, "https://www.google.com")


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