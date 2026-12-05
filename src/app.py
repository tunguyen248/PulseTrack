from flask import Flask, render_template, jsonify, request
from src.collector import check_website

app = Flask(__name__)

@app.post("/api/check")
def run_check():
    return jsonify(check_website("https://example.com"))

@app.route("/", methods = ["GET", "POST"])
def index():
    selected_url = request.form.get("url","")
    return render_template("index.html", selected_url=selected_url)


@app.route("/health")
def health():
    return jsonify({"status": "healthy"}), 200


if __name__ == "__main__":
    app.run(debug=True)