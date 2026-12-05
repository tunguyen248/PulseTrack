from flask import Flask, render_template, jsonify, request
from src.collector import check_website
from src.database import init_db, save_check
from src.analyzer import build_report


app = Flask(__name__)
init_db()
TARGET_URL = "https://example.com"

@app.get("/api/report")
def get_report():
    return jsonify(build_report(TARGET_URL))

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

@app.route("/", methods = ["GET", "POST"])
def index():
    selected_url = request.form.get("url","")
    return render_template("index.html", selected_url=selected_url)


@app.route("/health")
def health():
    return jsonify({"status": "healthy"}), 200


if __name__ == "__main__":
    app.run(debug=True)