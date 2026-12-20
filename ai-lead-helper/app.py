"""AI 獲客助手：本地網頁界面。運行後在瀏覽器打開 http://127.0.0.1:5000"""
import os, sys, json, hashlib, socket, threading, time, traceback, webbrowser
from flask import Flask, request, jsonify, Response, send_file

import db, crawler, i18n
from i18n import T

VERSION = "4.4"
BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(BASE, "config.json")
LOGFILE = os.path.join(BASE, "運行日誌.txt")
DEFAULT = {"api_key": "", "model": "deepseek-chat", "desc": "", "min_score": 70, "keep_days": 30,
           "min_comments": 3, "profile_name": "", "learn": False,
           "lang": "zh-Hant", "opener_lang": "comment"}

app = Flask(__name__)
job = {"running": False, "name": "", "logs": [], "stop": False, "started": 0}
lock = threading.Lock()


def load_cfg():
    cfg = dict(DEFAULT)
    if os.path.exists(CONFIG):
        try:
            with open(CONFIG, encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass
    i18n.set_lang(cfg.get("lang"))
    return cfg


def log(msg):
    line = time.strftime("%H:%M:%S ") + str(msg)
    job["logs"].append(line)
    job["logs"] = job["logs"][-300:]
    try:
        with open(LOGFILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d ") + line + "\n")
    except Exception:
        pass


def diag(text):
    """只寫進運行日誌檔案。"""
    try:
        with open(LOGFILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except Exception:
        pass


crawler.DIAG[0] = diag


def run_job(name, fn):
    with lock:
        if job["running"]:
            return False
        job.update(running=True, name=name, stop=False, logs=[], started=time.time())

    def wrap():
        try:
            fn()
        except Exception as e:
            log(T("出錯了：{err}", err=e))
            try:
                with open(LOGFILE, "a", encoding="utf-8") as f:
                    f.write(traceback.format_exc() + "\n")
            except Exception:
                pass
        finally:
            job.update(running=False, name="")
    threading.Thread(target=wrap, daemon=True).start()
    return True


def fail(msg, code=200):
    return jsonify(ok=False, msg=msg), code


# 任何意外錯誤都用文字告訴網頁，不會「按了沒反應」
@app.errorhandler(Exception)
def on_error(e):
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException):
        return e
    log(T("程序內部錯誤：{err}", err=e))
    return fail(T("程序出錯：{err}", err=e), 500)


# 不讓瀏覽器緩存舊頁面（更新程序後馬上生效）
@app.after_request
def no_cache(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


def body():
    return request.get_json(silent=True) or {}


@app.get("/")
def index():
    lang = load_cfg()["lang"]
    with open(os.path.join(BASE, "ui.html"), encoding="utf-8") as f:
        html = f.read().replace("{{VERSION}}", VERSION).replace("{{LANG}}", lang)
    return Response(i18n.translate_html(html, lang), mimetype="text/html")


@app.get("/api/settings")
def get_settings():
    return jsonify(load_cfg())


@app.post("/api/settings")
def save_settings():
    cfg = load_cfg()
    b = body()
    cfg.update({k: v for k, v in b.items() if k in DEFAULT})
    try:
        cfg["min_score"] = max(0, min(100, int(float(cfg["min_score"]))))
        cfg["keep_days"] = max(1, int(float(cfg["keep_days"])))
        cfg["min_comments"] = max(0, int(float(cfg["min_comments"])))
        cfg["learn"] = bool(cfg["learn"])
        cfg["profile_name"] = str(cfg.get("profile_name") or "").strip()[:20]
        cfg["lang"] = cfg["lang"] if cfg.get("lang") in i18n.LANGS else "zh-Hant"
        cfg["opener_lang"] = "ui" if cfg.get("opener_lang") == "ui" else "comment"
    except (TypeError, ValueError):
        return fail(T("最低分數和保存天數要填數字"))
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    i18n.set_lang(cfg["lang"])
    if cfg["desc"].strip():
        db.upsert_profile(profile_id(cfg), profile_name(cfg))
    return jsonify(ok=True)


@app.post("/api/login")
def login():
    platform = body().get("platform")
    if platform not in crawler.PLATFORMS:
        return fail(T("請選擇平台"))
    if platform == "channels":
        import channels
        ok = run_job(T("視頻號自檢"), lambda: channels.selfcheck(log, lambda: job["stop"]))
    else:
        ok = run_job(T("登入"), lambda: crawler.login(platform, log, lambda: job["stop"]))
    return jsonify(ok=True) if ok else fail(T("正在{name}，請等它完成或先按「停止」", name=job["name"]))


def profile_id(cfg):
    """每份客戶說明書的編號：內容一改，編號就變，舊的搜索詞和例子不再混用。"""
    return hashlib.sha1(" ".join(cfg.get("desc", "").split()).encode()).hexdigest()[:12]


def profile_name(cfg):
    """畫像名稱；沒填就用說明書開頭幾個字。"""
    if cfg.get("profile_name"):
        return cfg["profile_name"]
    t = " ".join(cfg.get("desc", "").replace("【我賣什麼】", "").split())
    return (t[:12] + "…") if len(t) > 12 else (t or T("未命名畫像"))


def make_ai(cfg):
    ai = {"desc": cfg["desc"], "key": cfg["api_key"], "model": cfg["model"],
          "min_score": cfg["min_score"],
          "examples": ([], []), "profile": profile_id(cfg), "opener_lang": cfg.get("opener_lang", "comment")}
    if cfg.get("learn"):
        ai["examples"] = db.get_examples(ai["profile"], 12)
    return ai


@app.post("/api/polish")
def polish():
    import scorer
    b, cfg = body(), load_cfg()
    text = str(b.get("text", "")).strip()
    key = str(b.get("api_key") or cfg["api_key"]).strip()
    if not text:
        return fail(T("請先用自己的話寫一下你想找什麼客戶"))
    if not key:
        return fail(T("請先填寫 DeepSeek API Key"))
    try:
        r = scorer.polish({"key": key, "model": cfg["model"]}, text)
    except Exception as e:
        return fail(T("AI 潤色失敗：{err}", err=e))
    if not r["template"]:
        return fail(T("AI 沒有返回內容，請再試一次"))
    return jsonify(ok=True, **r)


@app.get("/api/feedback")
def feedback():
    g, b = db.feedback_counts(profile_id(load_cfg()))
    return jsonify(good=g, bad=b)


@app.post("/api/feedback/clear")
def feedback_clear():
    db.clear_feedback(profile_id(load_cfg()))
    return jsonify(ok=True)


@app.post("/api/start")
def start():
    b = body()
    cfg = load_cfg()
    if not cfg["api_key"] or not cfg["desc"].strip():
        return fail(T("請先到「設定」填寫 DeepSeek API Key 和目標客戶描述，並按「保存設定」"))
    platform = b.get("platform")
    if platform not in crawler.PLATFORMS:
        return fail(T("請選擇平台"))
    seeds = [k.strip() for k in str(b.get("keywords", "")).replace("，", ",").replace("、", ",").split(",")
             if k.strip()]
    try:
        days = float(b.get("days", 3))
        target = int(float(b.get("target", 50)))
    except (TypeError, ValueError):
        return fail(T("有效天數和人數要填數字"))
    if days <= 0 or target <= 0:
        return fail(T("有效天數和人數要大於 0"))
    regions = [r.strip() for r in str(b.get("regions", "")).replace("，", ",").replace("、", ",").split(",")
               if r.strip()]
    ai = make_ai(cfg)

    def task():
        db.upsert_profile(ai["profile"], profile_name(cfg))
        log(T("使用的客戶畫像：「{name}」", name=profile_name(cfg)))
        if cfg.get("learn"):
            g, bd = ai["examples"]
            log(T("已開啟「從標記中學習」：參考 {g} 個好例子、{b} 個壞例子。", g=len(g), b=len(bd)))
        if regions:
            log(T("只看地區：") + "、".join(regions) + T("（評論按 IP 屬地篩選，省級）"))
        n = db.cleanup(cfg["keep_days"])
        if n:
            log(T("已自動刪除 {n} 條超過 {d} 天的舊資料。", n=n, d=cfg["keep_days"]))
        if platform == "channels":
            import channels
            R = channels.ChannelsRunner
        else:
            R = crawler.Runner
        R(platform, ai, days, regions, target, seeds, bool(b.get("xhs_local")),
          cfg.get("min_comments", 3), log, lambda: job["stop"]).run()
    ok = run_job(T("找客戶"), task)
    return jsonify(ok=True) if ok else fail(T("正在{name}，請等它完成或先按「停止」", name=job["name"]))


@app.get("/api/keywords")
def keywords():
    return jsonify(db.keyword_table(profile_id(load_cfg())))


@app.post("/api/keywords/reset")
def keywords_reset():
    db.clear_bad_keywords(profile_id(load_cfg()))
    return jsonify(ok=True)


@app.post("/api/profile/clear_old")
def clear_old():
    k, f = db.clear_old_profiles(profile_id(load_cfg()))
    return jsonify(ok=True, msg=T("已刪除舊說明書的 {k} 個搜索詞記錄、{f} 個學習例子", k=k, f=f))


@app.post("/api/stop")
def stop():
    if not job["running"]:
        return jsonify(ok=True, msg=T("目前沒有在運行的任務"))
    job["stop"] = True
    log(T("收到停止指令，正在收尾（最多幾秒）…"))
    return jsonify(ok=True)


@app.get("/api/status")
def status():
    return jsonify(running=job["running"], name=job["name"], logs=job["logs"], version=VERSION)


@app.get("/api/leads")
def leads():
    g = request.args.get
    status = g("status", "new")
    try:
        page, size = max(1, int(g("page", 1))), min(100, max(5, int(g("size", 20))))
    except ValueError:
        page, size = 1, 20
    total, items = db.leads_page(status, g("profile") or None, (g("q") or "").strip(),
                                 g("sort", "score"), page, size)
    all_n, groups = db.lead_groups(status)
    for g_ in groups:
        if g_["id"] == "__none__":
            g_["name"] = T("舊資料（未記錄畫像）")
    return jsonify(items=items, total=total, all=all_n, groups=groups, page=page,
                   pages=max(1, -(-total // size)), current=profile_id(load_cfg()))


@app.get("/api/export")
def export():
    import exporter
    g = request.args.get
    status = g("status", "new")
    profile = g("profile") or None
    ids = [int(i) for i in (g("ids") or "").split(",") if i.isdigit()]
    leads = db.leads_for_export(status, profile, (g("q") or "").strip(), ids or None)
    if not leads:
        return fail(T("沒有可以匯出的客戶"))
    if ids:
        title = T("已勾選的{n}位客戶", n=len(leads))
    elif profile and profile != "__none__":
        title = leads[0].get("profile_name") or T("客戶名單")
    elif profile == "__none__":
        title = T("舊資料")
    else:
        title = T("全部畫像")
    safe = "".join(ch for ch in title if ch.isalnum() or ch in " _-")[:30].strip() or T("客戶名單")
    name = f"{T('客戶名單')}_{safe}_{time.strftime('%Y%m%d_%H%M')}.xlsx"
    return send_file(exporter.build(leads, title), as_attachment=True, download_name=name,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.post("/api/leads/batch")
def leads_batch():
    b = body()
    ids = [int(i) for i in b.get("ids", []) if str(i).isdigit()][:500]
    action = b.get("action")
    if action not in ("contacted", "bad", "delete"):
        return fail(T("未知操作"))
    pid = profile_id(load_cfg())
    for lid in ids:
        lead = db.get_lead(lid)
        if not lead:
            continue
        if action in ("contacted", "bad"):
            db.add_feedback("good" if action == "contacted" else "bad", lead["content"], lead["post_title"],
                            lead.get("profile") or pid)
        if action == "contacted":
            db.set_status(lid, "contacted")
        else:
            db.delete_lead(lid)
    return jsonify(ok=True, n=len(ids))


@app.post("/api/lead/<int:lid>")
def update_lead(lid):
    action = body().get("action")
    lead = db.get_lead(lid)
    if lead and action in ("contacted", "bad"):
        # 記下好/壞例子（只存評論文字），開啟「學習」時給 AI 參考
        db.add_feedback("good" if action == "contacted" else "bad", lead["content"], lead["post_title"],
                        lead.get("profile") or profile_id(load_cfg()))
    if action in ("delete", "bad"):
        db.delete_lead(lid)
    elif action in ("contacted", "rejected", "new"):
        db.set_status(lid, action)
    else:
        return fail(T("未知操作"))
    return jsonify(ok=True)


def disable_quick_edit():
    """Windows 黑色視窗被滑鼠點到時會「暫停」整個程序，導致網頁按鈕全部沒反應。這裡把它關掉。"""
    if os.name != "nt":
        return
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-10)
        mode = ctypes.c_uint()
        if k.GetConsoleMode(h, ctypes.byref(mode)):
            k.SetConsoleMode(h, (mode.value & ~0x0040) | 0x0080)
    except Exception:
        pass


def free_port(start=5000):
    for port in range(start, start + 50):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return start


if __name__ == "__main__":
    disable_quick_edit()
    if os.name == "nt":
        try:   # 按真實像素計算座標（視頻號功能要用），螢幕縮放 125%/150% 也不會點歪
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass
    db.init()
    port = free_port()
    url = f"http://127.0.0.1:{port}"
    print(f"\n  AI Lead Helper v{VERSION}: {url}\n  AI 獲客助手已啟動，使用期間請不要關閉這個視窗。\n")
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    import logging
    logging.getLogger("werkzeug").setLevel(logging.ERROR)  # 不刷屏
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True)
