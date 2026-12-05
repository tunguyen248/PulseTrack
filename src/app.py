from flask import Flask, render_template, jsonify, request
from src.collector import check_website
from src.database import init_db, save_check

app = Flask(__name__)
init_db()

@app.post("/api/check")
def run_check():
    url = "https://example.com" 
    result = check_website(url)
    save_check(url, result)
    return jsonify(result)

@app.route("/", methods = ["GET", "POST"])
def index():
    selected_url = request.form.get("url","")
    return render_template("index.html", selected_url=selected_url)


@app.route("/health")
def health():
    return jsonify({"status": "healthy"}), 200


if __name__ == "__main__":
    app.run(debug=True)