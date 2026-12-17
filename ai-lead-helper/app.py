"""AI 獲客助手：本地網頁界面。運行後在瀏覽器打開 http://127.0.0.1:5000"""
import os, json, threading, time, webbrowser
from flask import Flask, request, jsonify, Response

import db, crawler

BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(BASE, "config.json")
DEFAULT = {"api_key": "", "model": "deepseek-chat", "desc": "", "min_score": 70, "keep_days": 30}

app = Flask(__name__)
job = {"running": False, "logs": [], "stop": False}


def load_cfg():
    cfg = dict(DEFAULT)
    if os.path.exists(CONFIG):
        try:
            cfg.update(json.load(open(CONFIG, encoding="utf-8")))
        except Exception:
            pass
    return cfg


def log(msg):
    job["logs"].append(time.strftime("%H:%M:%S ") + msg)
    job["logs"] = job["logs"][-300:]


def run_job(fn):
    if job["running"]:
        return False
    job.update(running=True, stop=False, logs=[])

    def wrap():
        try:
            fn()
        except Exception as e:
            log(f"出錯了：{e}")
        finally:
            job["running"] = False
    threading.Thread(target=wrap, daemon=True).start()
    return True


@app.get("/")
def index():
    return Response(open(os.path.join(BASE, "ui.html"), encoding="utf-8").read(),
                    mimetype="text/html")


@app.get("/api/settings")
def get_settings():
    return jsonify(load_cfg())


@app.post("/api/settings")
def save_settings():
    cfg = load_cfg()
    cfg.update({k: v for k, v in request.json.items() if k in DEFAULT})
    cfg["min_score"] = int(cfg["min_score"])
    cfg["keep_days"] = int(cfg["keep_days"])
    json.dump(cfg, open(CONFIG, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return jsonify(ok=True)


@app.post("/api/login")
def login():
    platform = request.json["platform"]
    ok = run_job(lambda: crawler.login(platform, log))
    return jsonify(ok=ok, msg="" if ok else "已有任務在運行")


@app.post("/api/start")
def start():
    b = request.json
    cfg = load_cfg()
    if not cfg["api_key"] or not cfg["desc"].strip():
        return jsonify(ok=False, msg="請先到「設定」填寫 DeepSeek API Key 和目標客戶描述")
    ai = {"desc": cfg["desc"], "key": cfg["api_key"], "model": cfg["model"],
          "min_score": cfg["min_score"]}

    regions = [r.strip() for r in b.get("regions", "").replace("，", ",").replace("、", ",").split(",")
               if r.strip()]

    def task():
        if regions:
            log("只看地區：" + "、".join(regions) + "（按評論的 IP 屬地，省級）")
        n = db.cleanup(cfg["keep_days"])
        if n:
            log(f"已自動刪除 {n} 條超過 {cfg['keep_days']} 天的舊資料。")
        for kw in [k.strip() for k in b["keywords"].replace("，", ",").split(",") if k.strip()]:
            if job["stop"]:
                break
            crawler.crawl(b["platform"], kw, float(b["days"]), int(b["target"]), ai,
                          log, lambda: job["stop"], regions)
    ok = run_job(task)
    return jsonify(ok=ok, msg="" if ok else "已有任務在運行")


@app.post("/api/stop")
def stop():
    job["stop"] = True
    return jsonify(ok=True)


@app.get("/api/status")
def status():
    return jsonify(running=job["running"], logs=job["logs"])


@app.get("/api/leads")
def leads():
    return jsonify(db.get_leads(request.args.get("status", "new")))


@app.post("/api/lead/<int:lid>")
def update_lead(lid):
    action = request.json["action"]
    if action == "delete":
        db.delete_lead(lid)
    else:
        db.set_status(lid, action)
    return jsonify(ok=True)


if __name__ == "__main__":
    db.init()
    threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:5000")).start()
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
