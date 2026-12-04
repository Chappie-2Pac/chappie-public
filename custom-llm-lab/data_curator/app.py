from flask import Flask, render_template, request, Response
import threading
import time
import json
import os

from classify_llm import classify_item

app = Flask(__name__)

progress = {
    "running": False,
    "current": 0,
    "total": 0,
    "last": "",
    "start_time": None
}

# -------------------------
# Background worker
# -------------------------

def run_classification(path):
    global progress

    progress["running"] = True
    progress["current"] = 0
    progress["start_time"] = time.time()

    with open(path, "r", encoding="utf-8") as f:
        progress["total"] = sum(1 for _ in f)

    with open(path, "r", encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            item = json.loads(line)
            item = classify_item(item)

            progress["current"] = i
            progress["last"] = item.get("name", "")

    progress["running"] = False


# -------------------------
# Routes
# -------------------------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/start", methods=["POST"])
def start():
    path = request.form["data_file"]

    if progress["running"]:
        return "Already running", 400

    if not os.path.exists(path):
        return f"File not found: {path}", 404

    thread = threading.Thread(target=run_classification, args=(path,))
    thread.daemon = True
    thread.start()

    return "Started"


@app.route("/stream")
def stream():
    def event_stream():
        while True:
            yield f"data: {json.dumps(progress)}\n\n"
            time.sleep(1)

    return Response(event_stream(), mimetype="text/event-stream")


if __name__ == "__main__":
    app.run(debug=True, threaded=True)
