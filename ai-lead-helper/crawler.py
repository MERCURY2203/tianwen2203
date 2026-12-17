"""抓取程序：打開你自己的瀏覽器，像人一樣慢慢瀏覽，讀取頁面本來就會加載的評論數據。
不破解平台加密，不繞過驗證碼。遇到驗證碼時請你在瀏覽器裡手動完成。"""
import os, sys, time, random, subprocess
from contextlib import contextmanager
from urllib.parse import quote
from playwright.sync_api import sync_playwright

import db

BASE = os.path.dirname(os.path.abspath(__file__))
MAX_POSTS = 25  # 每次最多打開多少個視頻/筆記

# 繁體 → 簡體（平台顯示的 IP 屬地是簡體字）
_T2S = str.maketrans("內遼龍蘇東廣慶貴雲陝肅寧灣門臺", "内辽龙苏东广庆贵云陕肃宁湾门台")


def norm_region(s):
    s = (s or "").translate(_T2S).replace("IP属地", "").replace("：", "").replace(":", "").strip()
    for suf in ("维吾尔自治区", "壮族自治区", "回族自治区", "自治区", "特别行政区", "省", "市"):
        if s.endswith(suf):
            s = s[:-len(suf)]
    return s


def region_ok(ip_location, regions):
    """regions 為空 = 不限地區；沒有 IP 屬地的評論在限定地區時排除。"""
    if not regions:
        return True
    loc = norm_region(ip_location)
    return bool(loc) and any(r and (r in loc or loc in r) for r in regions)


def _sleep(a, b, stop):
    end = time.time() + random.uniform(a, b)
    while time.time() < end:
        if stop():
            return
        time.sleep(0.3)


def _json(resp):
    try:
        return resp.json()
    except Exception:
        return None


# ---------------- 各平台設定 ----------------

def douyin_search_url(kw):
    return f"https://www.douyin.com/search/{quote(kw)}?type=video"


def douyin_parse_search(url, data):
    out = []
    if "/aweme/v1/web/search/" not in url or not isinstance(data, dict):
        return out
    for it in data.get("data") or []:
        a = (it or {}).get("aweme_info") or {}
        if a.get("aweme_id"):
            out.append({"id": a["aweme_id"], "title": (a.get("desc") or "")[:60],
                        "url": f"https://www.douyin.com/video/{a['aweme_id']}"})
    return out


def douyin_parse_comments(url, data, post):
    out = []
    if "/aweme/v1/web/comment/list/" not in url or "reply" in url or not isinstance(data, dict):
        return out
    for c in data.get("comments") or []:
        u = c.get("user") or {}
        uid = u.get("sec_uid") or u.get("uid") or ""
        if not c.get("cid") or not uid:
            continue
        out.append({
            "comment_id": str(c["cid"]), "user_id": uid,
            "nickname": u.get("nickname", ""),
            "user_url": f"https://www.douyin.com/user/{u.get('sec_uid')}" if u.get("sec_uid") else "",
            "content": c.get("text", ""), "ip_location": c.get("ip_label", ""),
            "comment_time": int(c.get("create_time") or 0),
        })
    return out


def xhs_search_url(kw):
    return f"https://www.xiaohongshu.com/search_result?keyword={quote(kw)}&source=web_search_result_notes"


def xhs_parse_search(url, data):
    out = []
    if "/api/sns/web/v1/search/notes" not in url or not isinstance(data, dict):
        return out
    for it in (data.get("data") or {}).get("items") or []:
        if it.get("model_type") not in (None, "note") or not it.get("id"):
            continue
        card = it.get("note_card") or {}
        tok = it.get("xsec_token", "")
        out.append({"id": it["id"], "title": (card.get("display_title") or "")[:60],
                    "url": f"https://www.xiaohongshu.com/explore/{it['id']}?xsec_token={quote(tok)}&xsec_source=pc_search"})
    return out


def xhs_parse_comments(url, data, post):
    out = []
    if "/api/sns/web/v2/comment/page" not in url or not isinstance(data, dict):
        return out
    for c in (data.get("data") or {}).get("comments") or []:
        u = c.get("user_info") or {}
        uid = u.get("user_id", "")
        if not c.get("id") or not uid:
            continue
        t = int(c.get("create_time") or 0)
        if t > 10**12:  # 小紅書用毫秒
            t //= 1000
        out.append({
            "comment_id": str(c["id"]), "user_id": uid, "nickname": u.get("nickname", ""),
            "user_url": f"https://www.xiaohongshu.com/user/profile/{uid}",
            "content": c.get("content", ""), "ip_location": c.get("ip_location", ""),
            "comment_time": t,
        })
    return out


PLATFORMS = {
    "douyin": {"name": "抖音", "home": "https://www.douyin.com/",
               "search_url": douyin_search_url, "parse_search": douyin_parse_search,
               "parse_comments": douyin_parse_comments},
    "xhs": {"name": "小紅書", "home": "https://www.xiaohongshu.com/explore",
            "search_url": xhs_search_url, "parse_search": xhs_parse_search,
            "parse_comments": xhs_parse_comments},
}


# ---------------- 瀏覽器 ----------------

HEADLESS = os.environ.get("LEAD_HEADLESS") == "1"  # 只用於測試


def _install_chromium(log):
    log("找不到可用的 Edge 瀏覽器，正在下載程序自帶的瀏覽器（只需要一次，約 150MB，請稍等幾分鐘）…")
    env = dict(os.environ)
    env.setdefault("PLAYWRIGHT_DOWNLOAD_HOST", "https://npmmirror.com/mirrors/playwright")
    r = subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"],
                       env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("瀏覽器下載失敗，請檢查網絡後再試。詳細：" + (r.stderr or r.stdout)[-300:])
    log("瀏覽器下載完成。")


@contextmanager
def browser_session(platform, log):
    """打開瀏覽器，用完一定會關閉（就算中途出錯）。"""
    profile = os.path.join(BASE, "browser_profile", platform)
    os.makedirs(profile, exist_ok=True)
    kw = dict(user_data_dir=profile, headless=HEADLESS, viewport=None,
              args=["--start-maximized", "--disable-blink-features=AutomationControlled"])
    log("正在打開瀏覽器…")
    with sync_playwright() as p:
        ctx, errors = None, []
        for attempt in ("msedge", "chromium", "install"):
            try:
                if attempt == "msedge":
                    ctx = p.chromium.launch_persistent_context(channel="msedge", **kw)
                else:
                    if attempt == "install":
                        _install_chromium(log)
                    ctx = p.chromium.launch_persistent_context(**kw)
                break
            except Exception as e:
                errors.append(str(e))
                if "user data directory is already in use" in str(e).lower() or "ProcessSingleton" in str(e):
                    raise RuntimeError("上一次打開的瀏覽器視窗還沒關閉，請先把它關掉再試。")
        if ctx is None:
            raise RuntimeError("打不開瀏覽器：" + errors[-1][:300])
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.set_default_timeout(45000)
            yield ctx, page
        finally:
            try:
                ctx.close()
            except Exception:
                pass


def login(platform, log, stop):
    cfg = PLATFORMS[platform]
    with browser_session(platform, log) as (ctx, page):
        try:
            page.goto(cfg["home"])
        except Exception:
            pass  # 網頁慢也沒關係，你可以在瀏覽器裡自己刷新
        log(f"已打開{cfg['name']}，請在瀏覽器裡登入（建議用小號）。登入完成後直接關閉瀏覽器視窗，或按「停止」。")
        end = time.time() + 20 * 60
        while time.time() < end and not stop():
            if page.is_closed() or not ctx.pages:
                break
            time.sleep(0.5)
    log("登入狀態已保存。現在可以按「開始找客戶」。")


def crawl(platform, keyword, max_days, target, ai, log, stop, regions=None):
    """ai = {"desc","key","model","min_score"}。返回新保存的線索編號列表。"""
    import scorer
    cfg = PLATFORMS[platform]
    cutoff = int(time.time()) - int(float(max_days) * 86400)
    regions = [norm_region(r) for r in (regions or []) if norm_region(r)]
    responses = []
    saved_ids, seen_posts = [], set()

    with browser_session(platform, log) as (ctx, page):
        page.on("response", lambda r: responses.append(r)
                if ("/aweme/v1/web/" in r.url or "/api/sns/web/" in r.url) else None)
        user_closed = lambda: page.is_closed()
        _stop = stop
        stop = lambda: _stop() or user_closed()

        def drain():
            items = list(responses)
            responses.clear()
            out = []
            for r in items:
                d = _json(r)
                if d is not None:
                    out.append((r.url, d))
            return out

        # 1. 搜索
        log(f"在{cfg['name']}搜索「{keyword}」…")
        try:
            page.goto(cfg["search_url"](keyword))
        except Exception as e:
            log(f"搜索頁打開太慢或失敗，繼續嘗試讀取已加載的內容（{str(e)[:80]}）")
        _sleep(5, 8, stop)
        posts = []
        for _ in range(4):
            for url, d in drain():
                for post in cfg["parse_search"](url, d):
                    if post["id"] not in seen_posts:
                        seen_posts.add(post["id"])
                        posts.append(post)
            if len(posts) >= MAX_POSTS * 2 or stop():
                break
            try:
                page.mouse.wheel(0, 2500)
            except Exception:
                break
            _sleep(3, 5, stop)

        if not posts:
            log("沒有找到搜索結果。可能是：未登入、出現驗證碼、或平台改版。"
                "如果瀏覽器裡出現驗證碼，請手動完成後再試一次。")
            return saved_ids

        # 2. AI 先篩掉無關的視頻/筆記
        log(f"搜到 {len(posts)} 個內容，AI 正在判斷哪些跟你的客戶有關…")
        posts = scorer.judge_posts(posts, ai["desc"], ai["key"], ai["model"], log)[:MAX_POSTS]
        log(f"AI 認為有 {len(posts)} 個值得看評論。")

        # 3. 逐個打開，讀評論，AI 理解後只保存符合的
        for i, post in enumerate(posts, 1):
            if stop() or len(saved_ids) >= target:
                break
            log(f"[{i}/{len(posts)}] {(post['title'] or post['id'])[:50]}")
            drain()
            try:
                page.goto(post["url"])
            except Exception as e:
                if stop():
                    break
                log(f"    這個頁面打開失敗，跳過（{str(e)[:80]}）")
                continue
            _sleep(5, 8, stop)
            fresh, old, far, seen_c = [], 0, 0, set()
            for _ in range(6):  # 慢慢往下滾，讓評論加載
                if stop():
                    break
                try:
                    page.mouse.move(random.randint(900, 1300), random.randint(350, 650))
                    page.mouse.wheel(0, random.randint(800, 1500))
                except Exception:
                    break
                _sleep(2, 4, stop)
                for url, d in drain():
                    if "/api/sns/web/v1/feed" in url and isinstance(d, dict):
                        # 小紅書筆記正文，讓 AI 更懂這篇筆記在講什麼
                        try:
                            card = d["data"]["items"][0]["note_card"]
                            post["title"] = f"{card.get('title', '')} {card.get('desc', '')}"[:300]
                        except Exception:
                            pass
                    for c in cfg["parse_comments"](url, d, post):
                        if c["comment_id"] in seen_c:
                            continue
                        seen_c.add(c["comment_id"])
                        if c["comment_time"] < cutoff:
                            old += 1
                        elif not region_ok(c.get("ip_location"), regions):
                            far += 1
                        elif not (db.is_rejected(platform, c["user_id"])
                                  or db.exists(platform, c["comment_id"])):
                            fresh.append(c)
                if stop():
                    break
            if fresh:
                hits = scorer.judge_comments(fresh, post["title"], ai["desc"],
                                             ai["key"], ai["model"], log)
                for c, sc, reason, opener in hits:
                    if sc < ai["min_score"] or len(saved_ids) >= target:
                        continue
                    c.update(platform=platform, post_url=post["url"],
                             post_title=post["title"], keyword=keyword)
                    lid = db.add_lead(c)
                    if lid:
                        db.set_score(lid, sc, reason, opener)
                        saved_ids.append(lid)
                log(f"    讀了 {len(fresh)} 條符合時間的評論，AI 判定 {len(hits)} 條是潛在客戶"
                    f"（跳過：{old} 條太舊、{far} 條不在指定地區）。目前共 {len(saved_ids)} 人")
            else:
                log(f"    沒有符合條件的新評論（{old} 條太舊、{far} 條不在指定地區）")
            _sleep(4, 9, stop)  # 每個內容之間休息一下

        closed_by_user = page.is_closed()  # 在程序關閉瀏覽器之前判斷
    if closed_by_user:
        log("瀏覽器視窗被關閉，已停止。")
    elif _stop():
        log("已手動停止。")
    log(f"完成：本次找到 {len(saved_ids)} 位潛在客戶。")
    return saved_ids
