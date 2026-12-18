"""抓取程序：打開你自己的瀏覽器，像人一樣慢慢瀏覽，讀取頁面本來就會加載的評論數據。
不破解平台加密，不繞過驗證碼。遇到驗證碼時請你在瀏覽器裡手動完成。"""
import os, re, sys, time, random, subprocess
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from urllib.parse import quote
from playwright.sync_api import sync_playwright

import db
from i18n import T

BASE = os.path.dirname(os.path.abspath(__file__))
MAX_KEYWORDS = 25      # 一次運行最多試多少個搜索詞
MAX_SCROLLS = 80       # 每個視頻最多滾多少次（評論讀完或連續幾次沒新評論就提早停）
GATE_SCORE = 75        # 新搜索詞跟客戶說明書的相關度，低於這個分數不搜
MAX_POSTS_TOTAL = 80   # 一次運行最多打開多少個視頻/筆記
PROBE_POSTS = 4        # 每個詞先看幾個，一個客戶都沒有就換詞
KW_MAX_POSTS = 12      # 有效的詞最多看幾個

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


SLEEP_SCALE = 1.0   # 只用於測試時加速
DIAG = [None]       # 寫診斷記錄的函數（由主程序設定，只寫進運行日誌檔案，不顯示在網頁上）
_PUMP = [None]      # 等待時用瀏覽器自己的「等待」，期間網頁傳來的數據才會被收到


def _sleep(a, b, stop):
    end = time.time() + random.uniform(a, b) * SLEEP_SCALE
    while time.time() < end:
        if stop():
            return
        pump = _PUMP[0]
        if pump:
            try:
                pump(300)
                continue
            except Exception:
                pass
        time.sleep(0.3)


def _json(resp):
    try:
        return resp.json()
    except Exception:
        return None


def _num(v):
    """把 "1.2万"、"356"、356 轉成數字；不知道就返回 None。"""
    if v is None or v == "":
        return None
    try:
        t = str(v).strip()
        if t.endswith("万") or t.endswith("萬") or t.endswith("w"):
            return int(float(t[:-1]) * 10000)
        return int(float(t))
    except ValueError:
        return None


def _time_option(days):
    """把天數換成平台篩選的檔位。"""
    if days <= 1:
        return 1, "一天内"
    if days <= 7:
        return 7, "一周内"
    return 180, "半年内"


# ---------------- 各平台設定 ----------------

def douyin_search_url(kw, days=None):
    url = f"https://www.douyin.com/search/{quote(kw)}?type=video"
    if days:
        url += f"&publish_time={_time_option(days)[0]}&sort_type=0"
    return url


def douyin_parse_search(url, data):
    out = []
    if "/aweme/v1/web/" not in url or "search" not in url or "sug" in url or not isinstance(data, (dict, list)):
        return out
    seen = set()
    for it in _walk(data):
        a = it.get("aweme_info") if isinstance(it.get("aweme_info"), dict) else None
        if not a or not a.get("aweme_id") or a["aweme_id"] in seen:
            continue
        seen.add(a["aweme_id"])
        poi = a.get("poi_info") or {}
        city = (poi.get("address_info") or {}).get("city_name") or ""
        place = " ".join(x for x in (city, poi.get("poi_name") or "") if x)
        out.append({"id": a["aweme_id"], "title": (a.get("desc") or "")[:120], "kind": "video",
                    "url": f"https://www.douyin.com/video/{a['aweme_id']}",
                    "time": int(a.get("create_time") or 0),
                    "comments": _num((a.get("statistics") or {}).get("comment_count")),
                    "place": place})
    return out


def _douyin_account(u):
    """抖音號：優先用自定義的，沒有就用數字號；都沒有返回空。"""
    for k in ("unique_id", "short_id"):
        v = str(u.get(k) or "").strip()
        if v and v != "0":
            return v
    return ""


def douyin_parse_comments(url, data, post):
    """讀評論和回覆（回覆裡常有「多少錢」「求連結」）。"""
    out, seen = [], set()
    if "/aweme/v1/web/comment/list" not in url or not isinstance(data, (dict, list)):
        return out
    for c in _walk(data):
        u = c.get("user")
        if not c.get("cid") or "text" not in c or not isinstance(u, dict) or c["cid"] in seen:
            continue
        uid = u.get("sec_uid") or u.get("uid") or ""
        if not uid:
            continue
        seen.add(c["cid"])
        out.append({
            "comment_id": str(c["cid"]), "user_id": uid,
            "nickname": u.get("nickname", ""),
            "account": _douyin_account(u),  # 抖音號
            "user_url": f"https://www.douyin.com/user/{u.get('sec_uid')}" if u.get("sec_uid") else "",
            "content": c.get("text", ""), "ip_location": c.get("ip_label", ""),
            "comment_time": int(c.get("create_time") or 0),
            "is_reply": "reply" in url or str(c.get("reply_id") or "0") not in ("0", ""),
        })
    return out


def xhs_search_url(kw, days=None):
    return f"https://www.xiaohongshu.com/search_result?keyword={quote(kw)}&source=web_search_result_notes"


def _walk(obj, depth=0):
    """把 JSON 裡所有的字典都找出來（不管它藏在第幾層）。"""
    if depth > 8:
        return
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk(v, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v, depth + 1)


def _is_xhs_search(url):
    return "/api/sns/web/" in url and "search" in url and "recommend" not in url


def xhs_parse_search(url, data):
    """寬鬆讀法：只要數據裡有帶 note_card 的帖子就收，不要求固定地址和層級。"""
    out, seen = [], set()
    if not _is_xhs_search(url) or not isinstance(data, (dict, list)):
        return out
    for it in _walk(data):
        card = it.get("note_card")
        nid = it.get("id") or it.get("note_id") or (card or {}).get("note_id")
        if not isinstance(card, dict) or not nid or nid in seen:
            continue
        if it.get("model_type") not in (None, "note"):
            continue
        seen.add(nid)
        tok = it.get("xsec_token") or card.get("xsec_token") or ""
        title = card.get("display_title") or card.get("title") or ""
        out.append({"id": nid, "title": str(title).strip()[:120],
                    "url": f"https://www.xiaohongshu.com/explore/{nid}?xsec_token={quote(tok)}&xsec_source=pc_search",
                    "kind": "video" if card.get("type") == "video" else "text",  # 圖文帖 / 視頻帖
                    "time": 0,
                    "comments": _num((card.get("interact_info") or {}).get("comment_count")),
                    "place": ""})
    return out


def douyin_parse_sug(url, data):
    if "/aweme/v1/web/search/sug" not in url or not isinstance(data, dict):
        return []
    return [x.get("content", "") for x in data.get("sug_list") or [] if isinstance(x, dict)]


def xhs_parse_sug(url, data):
    if "/api/sns/web/v1/search/recommend" not in url or not isinstance(data, dict):
        return []
    items = (data.get("data") or {}).get("sug_items") or []
    return [x.get("text", "") for x in items if isinstance(x, dict)]


def xhs_parse_comments(url, data, post):
    """讀評論，以及評論裡附帶的回覆（sub_comments）和「展開回覆」加載的回覆。"""
    out, seen = [], set()
    if "/api/sns/web/v2/comment/" not in url or not isinstance(data, (dict, list)):
        return out
    for c in _walk(data):
        u = c.get("user_info")
        if not c.get("id") or "content" not in c or not isinstance(u, dict) or c["id"] in seen:
            continue
        uid = u.get("user_id", "")
        if not uid:
            continue
        seen.add(c["id"])
        t = int(c.get("create_time") or 0)
        if t > 10**12:  # 小紅書用毫秒
            t //= 1000
        out.append({
            "comment_id": str(c["id"]), "user_id": uid, "nickname": u.get("nickname", ""),
            "account": str(u.get("red_id") or ""),  # 小紅書號（數據裡有才有）
            "user_url": f"https://www.xiaohongshu.com/user/profile/{uid}",
            "content": c.get("content", ""), "ip_location": c.get("ip_location", ""),
            "comment_time": t,
            "is_reply": "/sub/" in url or bool(c.get("target_comment")),
        })
    return out


_NOISE = re.compile(r"\[[^\]]{1,8}\]|@\S+|[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]|\s")


def meaningful(text):
    """純表情、只有一兩個字、只是 @ 人的評論，不送去 AI。"""
    t = _NOISE.sub("", text or "")
    return len(t) >= 2 and re.search(r"[\w\u4e00-\u9fff]", t) is not None


PLATFORMS = {
    "douyin": {"name": "抖音", "home": "https://www.douyin.com/",
               "search_url": douyin_search_url, "parse_search": douyin_parse_search,
               "parse_comments": douyin_parse_comments, "parse_sug": douyin_parse_sug,
               "search_api": "/aweme/v1/web/search/"},
    "xhs": {"name": "小紅書", "home": "https://www.xiaohongshu.com/explore",
            "search_url": xhs_search_url, "parse_search": xhs_parse_search,
            "parse_comments": xhs_parse_comments, "parse_sug": xhs_parse_sug,
            "search_api": "/api/sns/web/v1/search/notes"},
    "channels": {"name": "視頻號"},   # 在電腦版微信裡操作，見 channels.py
}


# ---------------- 瀏覽器 ----------------

HEADLESS = os.environ.get("LEAD_HEADLESS") == "1"  # 只用於測試


def _install_chromium(log):
    log(T("找不到可用的 Edge 瀏覽器，正在下載程序自帶的瀏覽器（只需要一次，約 150MB，請稍等幾分鐘）…"))
    env = dict(os.environ)
    env.setdefault("PLAYWRIGHT_DOWNLOAD_HOST", "https://npmmirror.com/mirrors/playwright")
    r = subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"],
                       env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(T("瀏覽器下載失敗，請檢查網絡後再試。詳細：") + (r.stderr or r.stdout)[-300:])
    log(T("瀏覽器下載完成。"))


@contextmanager
def browser_session(platform, log):
    """打開瀏覽器，用完一定會關閉（就算中途出錯）。"""
    profile = os.path.join(BASE, "browser_profile", platform)
    os.makedirs(profile, exist_ok=True)
    kw = dict(user_data_dir=profile, headless=HEADLESS, viewport=None,
              args=["--start-maximized", "--disable-blink-features=AutomationControlled"])
    log(T("正在打開瀏覽器…"))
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
                    raise RuntimeError(T("上一次打開的瀏覽器視窗還沒關閉，請先把它關掉再試。"))
        if ctx is None:
            raise RuntimeError(T("打不開瀏覽器：") + errors[-1][:300])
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
        log(T("已打開{name}，請在瀏覽器裡登入（建議用小號）。登入完成後直接關閉瀏覽器視窗，或按「停止」。", name=T(cfg["name"])))
        end = time.time() + 20 * 60
        while time.time() < end and not stop():
            if page.is_closed() or not ctx.pages:
                break
            time.sleep(0.5)
    log(T("登入狀態已保存。現在可以按「開始找客戶」。"))


# ---------------- 主流程 ----------------

# 只讀這些數據（其他請求一律不碰，避免卡住）
WATCH = ("/aweme/v1/web/search/item", "/aweme/v1/web/general/search", "/aweme/v1/web/search/single",
         "/aweme/v1/web/comment/list/", "/aweme/v1/web/comment/list/reply/", "/aweme/v1/web/search/sug",
         "/api/sns/web/v1/search/notes", "/api/sns/web/v2/comment/page", "/api/sns/web/v2/comment/sub/page",
         "/api/sns/web/v1/feed",
         "/api/sns/web/v1/search/recommend")

class Runner:
    """一次運行：一個瀏覽器，按搜索詞隊列逐個試，無效就換詞。"""

    def __init__(self, platform, ai, days, regions, target, seeds, xhs_local, min_comments, log, stop):
        import scorer
        self.sc = scorer
        self.platform, self.cfg = platform, PLATFORMS[platform]
        self.ai, self.days, self.target = ai, float(days), int(target)
        self.regions_raw = [r for r in regions if r.strip()]
        self.regions = [norm_region(r) for r in self.regions_raw if norm_region(r)]
        self.seeds, self.xhs_local, self.min_comments = seeds, xhs_local, int(min_comments)
        self.log, self._stop = log, stop
        self.cutoff = int(time.time()) - int(self.days * 86400)
        self.responses, self.seen_posts = [], set()
        self.saved, self.lead_texts = [], []
        self.opened = 0
        self.pool = ThreadPoolExecutor(max_workers=4)  # 一邊瀏覽一邊讓 AI 判斷
        self.page = None
        self.diag, self.diag_on, self.diag_written = [], False, False
        self.blue = []          # 有效視頻上讀到的「大家都在搜」詞
        self.depth = {}         # 搜索詞的來源：0＝原計劃，1＝從有效詞擴充（不能再擴）
        self.exp_fail = 0       # 擴充詞連續失敗次數
        self.expand_off = False
        self.login_warned = False
        self.cov_diag = False

    # ---- 收數據 ----
    def on_request(self, q):
        url = q.url
        if any(w in url for w in WATCH) or (("/api/sns/web/" in url or "/aweme/v1/web/" in url) and "search" in url):
            self.responses.append(q)
        if self.diag_on and ("xiaohongshu.com" in url or "douyin.com" in url) and \
                q.resource_type in ("xhr", "fetch", "document"):
            self.diag.append(q)

    def write_diag(self, kw):
        """後台數據讀到 0 時，把搜索期間的網頁請求摘要寫進運行日誌（只有地址和數據結構，不含個人信息）。"""
        lines = [f"[診斷] {self.platform} 搜索「{kw}」：後台數據 0，以下是搜索期間的網頁請求"]
        for q in self.diag[-40:]:
            try:
                r = q.response()
                path = q.url.split("?")[0]
                info = f"{q.method} {path} 狀態={r.status if r else '?'} 類型={q.resource_type}"
                d = _json(r) if r and q.resource_type != "document" else None
                if d is not None:
                    if isinstance(d, dict):
                        keys = list(d.keys())[:8]
                        inner = d.get("data")
                        if isinstance(inner, dict):
                            keys.append("data:" + ",".join(list(inner.keys())[:10]))
                        info += " JSON=" + ";".join(map(str, keys))
                        flat = str(d)[:20000]
                        info += f" 含note_card={'note_card' in flat} 含aweme_info={'aweme_info' in flat}"
                lines.append("    " + info)
            except Exception as e:
                lines.append(f"    {q.url.split('?')[0]} （讀取失敗：{str(e)[:60]}）")
        if DIAG[0]:
            DIAG[0]("\n".join(lines))

    # ---- 小工具 ----
    CLOSED_MSG = "瀏覽器視窗被關閉，已停止。"

    @contextmanager
    def session(self):
        """打開瀏覽器；視頻號會換成「找到已打開的微信視窗」。"""
        with browser_session(self.platform, self.log) as (ctx, page):
            self.page = page
            _PUMP[0] = page.wait_for_timeout
            # 只收「已經完整下載完」的請求，半途取消的不會收，讀取時就不會卡住
            page.on("requestfinished", self.on_request)
            try:
                yield
            finally:
                _PUMP[0] = None

    def closed(self):
        return self.page is not None and self.page.is_closed()

    def stop(self):
        return self._stop() or self.closed()

    def done(self):
        return len(self.saved) >= self.target or self.stop() or self.opened >= MAX_POSTS_TOTAL

    def drain(self):
        items, out = list(self.responses), []
        self.responses.clear()
        for q in items:
            try:
                r = q.response()
            except Exception:
                r = None
            d = _json(r) if r is not None else None
            if d is not None:
                out.append((r, d))
        return out

    def click_text(self, text, timeout=4000):
        try:
            self.page.get_by_text(text, exact=True).first.click(timeout=timeout)
            return True
        except Exception:
            return False

    # ---- 搜索 ----
    def read_suggestions(self, kw):
        """在搜索框裡打字，讀取平台的聯想詞。"""
        sugs = []
        try:
            box = self.page.locator("input[type='search'], input[data-e2e='searchbar-input'], "
                                    "#search-input, input[placeholder*='搜索']").first
            box.click(timeout=3000)
            box.fill("")
            box.type(kw, delay=random.randint(90, 160))
            _sleep(1.5, 2.5, self.stop)
            for r, d in self.drain():
                sugs += self.cfg["parse_sug"](r.url, d)
            self.page.keyboard.press("Escape")
        except Exception:
            pass
        return sugs

    def search(self, kw):
        """搜索並套用平台篩選。返回 (視頻列表, 聯想詞)。"""
        cfg, page = self.cfg, self.page
        self.responses.clear()  # 換頁前直接丟掉，不讀舊頁面的數據
        self.diag, self.diag_on = [], True
        try:
            page.goto(cfg["search_url"](kw, self.days))
        except Exception as e:
            self.log("    " + T("搜索頁打開太慢（{err}），繼續讀取已加載內容", err=str(e)[:60]))
        _sleep(3, 5, self.stop)
        label = _time_option(self.days)[1]

        if self.platform == "xhs":
            # 小紅書：點「篩選」→ 發佈時間、最多評論、（可選）同城
            got = []
            if self.click_text("筛选"):
                _sleep(0.8, 1.5, self.stop)
                self.responses.clear()  # 丟掉篩選前的結果
                for t in [label, "最多评论"] + (["同城"] if self.xhs_local else []):
                    if self.click_text(t):
                        got.append(t)
                        _sleep(1.5, 2.5, self.stop)
                try:
                    page.keyboard.press("Escape")
                except Exception:
                    pass
            if not hasattr(self, "_filter_logged"):
                self._filter_logged = True
                if got:
                    self.log("    " + T("已套用小紅書篩選：") + "、".join(T(x) for x in got))
                else:
                    self.log("    ⚠ " + T("沒點到小紅書的篩選按鈕（可能改版），改用天數在程序裡過濾"))

        posts, results = [], self.drain()
        if self.platform == "douyin" and not hasattr(self, "_filter_logged"):
            self._filter_logged = True
            urls = [r.url for r, d in results if cfg["search_api"] in r.url]
            if any("publish_time=" in u for u in urls):
                self.log("    " + T("已套用抖音篩選：發佈時間{label}", label=T(label)))
            elif urls:
                self.log("    ⚠ " + T("抖音的時間篩選可能沒生效，改用天數在程序裡過濾"))
        # 小步慢滑：每滑一段，同時讀「後台數據」和「畫面上看得到的帖子卡片」，兩邊合併去重
        n_api = n_dom = 0
        idle = 0
        for _ in range(10):
            before = len(posts)
            for r, d in results:
                for p in cfg["parse_search"](r.url, d):
                    if p["id"] not in self.seen_posts:
                        self.seen_posts.add(p["id"])
                        posts.append(p)
                        n_api += 1
            for p in self.scan_screen():
                if p["id"] not in self.seen_posts:
                    self.seen_posts.add(p["id"])
                    posts.append(p)
                    n_dom += 1
            idle = idle + 1 if len(posts) == before else 0
            if len(posts) >= 40 or idle >= 3 or self.stop():  # 夠了、或連續滑幾下都沒新內容（到底了）
                break
            try:
                page.mouse.move(*self.list_area())
                page.mouse.wheel(0, random.randint(700, 1100))
            except Exception:
                break
            _sleep(1.5, 2.5, self.stop)
            results = self.drain()
        self.log("    " + T("畫面上讀到 {dom} 個、後台數據讀到 {api} 個帖子", dom=n_dom, api=n_api))
        self.diag_on = False
        if n_api == 0 and n_dom > 0 and not self.diag_written:
            self.write_diag(kw)
            self.diag_written = True
            self.log("    " + T("後台數據讀到 0：已把診斷記錄寫進資料夾裡的「運行日誌.txt」，可以發給 Claude 調整"))
        sugs = self.read_suggestions(kw)
        return posts, sugs

    # 從畫面上直接讀帖子卡片（第一屏內容有時不經後台加載，只讀後台數據會漏）
    SCAN_JS = r"""(plat) => {
      const pat = plat === 'xhs'
        ? /\/(explore|search_result|discovery\/item)\/([0-9a-f]{24})/
        : /\/(video|note)\/(\d{8,})/;
      const best = new Map();
      for (const a of document.querySelectorAll('a[href]')) {
        const m = a.href.match(pat);
        if (!m) continue;
        const id = m[2];
        const card = a.closest('section, li, [class*="card"], [class*="item"]') || a;
        const r = card.getBoundingClientRect();
        if (r.width < 30 || r.height < 30) continue;
        const tEl = card.querySelector('[class*="title"]');
        const raw = (tEl && tEl.innerText.trim()) ? tEl.innerText : (plat === 'xhs' ? '' : card.innerText);
        const text = (raw || '').replace(/\s+/g, ' ').trim().slice(0, 150);
        const video = plat === 'xhs' ? !!card.querySelector('[class*="play"], video') : m[1] === 'video';
        const token = a.href.includes('xsec_token');
        const old = best.get(id);
        if (!old || (token && !old.token)) best.set(id, {id, href: a.href, text, video, token});
      }
      return [...best.values()];
    }"""

    def scan_screen(self):
        try:
            items = self.page.evaluate(self.SCAN_JS, self.platform)
        except Exception:
            return []
        out = []
        for it in items:
            if self.platform == "xhs":
                url = it["href"] if it["token"] else f"https://www.xiaohongshu.com/explore/{it['id']}"
            else:
                url = f"https://www.douyin.com/{'video' if it['video'] else 'note'}/{it['id']}"
            out.append({"id": it["id"], "title": it["text"][:120], "url": url,
                        "kind": "video" if it["video"] else "text", "time": 0, "comments": None,
                        "place": "", "from_screen": True})
        return out

    def list_area(self):
        """滑鼠放在畫面中間偏上（搜索結果列表）。"""
        vp = self.page.viewport_size or self.page.evaluate("({width: innerWidth, height: innerHeight})")
        return vp["width"] * random.uniform(0.35, 0.6), vp["height"] * random.uniform(0.4, 0.6)

    def prefilter(self, posts):
        """不用打開就能判斷的：太舊、評論太少。"""
        keep, old, few = [], 0, 0
        for p in posts:
            if p.get("time") and p["time"] < self.cutoff:
                old += 1
            elif p.get("comments") is not None and p["comments"] < self.min_comments:
                few += 1
            else:
                keep.append(p)
        return keep, old, few

    # ---- 讀評論 ----
    # 點開「展開 N 條回覆」「展開更多回覆」（只點畫面上看得到的，一次最多 8 個）
    EXPAND_JS = r"""() => {
      let n = 0;
      const re = /^(展开|展開|查看)(全部)?\s*\d*\s*(条|條)?\s*(更多)?\s*(回复|回覆)/;
      for (const el of document.querySelectorAll('button, span, div, p, a')) {
        if (n >= 12) break;
        if (el.children.length > 3 || el.dataset.lhDone) continue;
        const t = (el.innerText || '').trim();
        if (!t || t.length > 24 || !re.test(t)) continue;
        const r = el.getBoundingClientRect();
        if (r.width < 4 || r.height < 4 || r.bottom < 0 || r.top > innerHeight) continue;
        el.dataset.lhDone = '1'; el.click(); n++;
      }
      return n;
    }"""

    # 讀「大家都在搜」小藍詞等平台推薦的搜索詞（平台確認的真實搜索）
    BLUE_JS = r"""() => {
      const out = new Set();
      for (const a of document.querySelectorAll('a[href]')) {
        const h = a.getAttribute('href') || '';
        if (!/\/search\/|search_result\?keyword|\/search\?/.test(h)) continue;
        if (a.closest('header, nav')) continue;
        const t = (a.innerText || '').replace(/^[#\s]+|[\s>›]+$/g, '').trim();
        if (t.length >= 2 && t.length <= 20) out.add(t);
        if (out.size >= 12) break;
      }
      return [...out];
    }"""

    # 找到真正裝著評論的那一欄（用已讀到的評論文字在頁面上反查位置，不依賴網頁的內部名稱），
    # 直接滾動那一欄，並把最後一條評論捲到可見處，觸發「加載更多」
    SCROLL_JS = r"""({texts, dy}) => {
      const scrollable = el => {
        if (!el || el === document.body || el === document.documentElement) return false;
        const s = getComputedStyle(el);
        return /(auto|scroll|overlay)/.test(s.overflowY) && el.scrollHeight > el.clientHeight + 20;
      };
      const desc = el => el ? (el.tagName + (el.id ? '#' + el.id : '') +
        (el.getAttribute('data-e2e') ? '[e2e=' + el.getAttribute('data-e2e') + ']' : '') +
        '.' + String(el.className || '').slice(0, 40)) : 'window';
      let anchor = null;
      if (texts.length) {
        const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        let n;
        while ((n = w.nextNode())) {
          const v = n.nodeValue;
          if (v && v.length > 1 && texts.some(t => v.includes(t))) anchor = n.parentElement;
        }
      }
      if (!anchor) {
        const sel = document.querySelectorAll('[data-e2e="comment-item"], [data-e2e="comment-list"], .comment-item, .parent-comment, .comments-container, .note-scroller');
        if (sel.length) anchor = sel[sel.length - 1];
      }
      let target = null, e = anchor;
      while (e) { if (scrollable(e)) { target = e; break; } e = e.parentElement; }
      if (!target && !anchor) {   // 還沒讀到任何評論時，才退而求其次找最大的滾動欄
        let best = 0;
        for (const el of document.querySelectorAll('div, section, ul, main, aside')) {
          if (!scrollable(el)) continue;
          const r = el.getBoundingClientRect(), a = r.width * r.height;
          if (a > best) { best = a; target = el; }
        }
      }
      if (target) target.scrollTop += dy; else window.scrollBy(0, dy);   // 評論不在獨立欄裡：滾整頁
      let rect = null;
      if (target) {
        const r = target.getBoundingClientRect();
        rect = {x: r.left + r.width / 2, y: r.top + Math.min(r.height, innerHeight - r.top) / 2};
      }
      const txt = document.body.innerText || '';
      return {rect, target: desc(target), anchor: desc(anchor),
              login: /登录后查看更多评论|登录后查看全部|登录查看更多|登录即可查看/.test(txt)};
    }"""

    # 評論欄沒打開時，點「評論」把它打開
    OPEN_JS = r"""() => {
      const c = document.querySelector('[data-e2e="feed-comment-icon"], [data-e2e="video-comment-icon"]');
      if (c) { c.click(); return true; }
      for (const el of document.querySelectorAll('span, div, button')) {
        const t = (el.innerText || '').trim();
        if (/^(评论|評論)(\s*\d+)?$/.test(t) && el.children.length <= 2) {
          const r = el.getBoundingClientRect();
          if (r.width > 4 && r.height > 4) { el.click(); return true; }
        }
      }
      return false;
    }"""

    def scroll_comments(self, texts, dy):
        """滾動評論欄。返回頁面上的位置資訊（給診斷用）。"""
        page = self.page
        try:
            info = page.evaluate(self.SCROLL_JS, {"texts": texts, "dy": dy}) or {}
        except Exception:
            info = {}
        rect = info.get("rect")
        try:
            vp = page.viewport_size or page.evaluate("({width: innerWidth, height: innerHeight})")
            if rect and 0 < rect["x"] < vp["width"] and 0 < rect["y"] < vp["height"]:
                x, y = rect["x"] + random.uniform(-40, 40), rect["y"] + random.uniform(-60, 60)
            else:
                x, y = self.comment_area()
            page.mouse.move(x, y)
            page.mouse.wheel(0, dy)
        except Exception:
            pass
        return info

    def read_comments(self, post):
        """返回 (待判斷的評論, 統計)。按評論數自動滾，連回覆一起讀。"""
        cfg, page = self.cfg, self.page
        st = {"old": 0, "far": 0, "noise": 0, "judged": 0, "seen": 0, "replies": 0,
              "expected": post.get("comments"), "blue": []}
        self.responses.clear()  # 換頁前直接丟掉，不讀舊頁面的數據
        try:
            page.goto(post["url"])
        except Exception as e:
            if not self.stop():
                self.log("      " + T("打開失敗，跳過（{err}）", err=str(e)[:60]))
            return [], st
        self.opened += 1
        _sleep(3, 5, self.stop)
        try:
            st["blue"] = page.evaluate(self.BLUE_JS) or []
        except Exception:
            pass
        fresh, seen, idle, recent, last_info = [], set(), 0, [], {}
        exp = st["expected"]
        for rnd in range(MAX_SCROLLS):
            if self.stop():
                break
            new = 0
            for r, d in self.drain():
                url = r.url
                if "/api/sns/web/v1/feed" in url and isinstance(d, dict):
                    try:
                        card = d["data"]["items"][0]["note_card"]
                        post["title"] = f"{card.get('title', '')} {card.get('desc', '')}"[:300]
                    except Exception:
                        pass
                for c in cfg["parse_comments"](url, d, post):
                    if c["comment_id"] in seen:
                        continue
                    seen.add(c["comment_id"])
                    new += 1
                    t = re.sub(r"\[[^\]]{1,8}\]", "", c["content"] or "").strip()
                    if len(t) >= 4 and not c.get("is_reply"):
                        recent.append(t[:12])   # 用來在頁面上找到評論欄
                    if c.get("is_reply"):
                        st["replies"] += 1
                    if c["comment_time"] < self.cutoff:
                        st["old"] += 1
                    elif not region_ok(c.get("ip_location"), self.regions):
                        st["far"] += 1
                    elif not meaningful(c["content"]):
                        st["noise"] += 1
                    elif db.is_rejected(self.platform, c["user_id"]) or db.exists(self.platform, c["comment_id"]):
                        pass
                    elif db.is_judged(self.platform, c["comment_id"]):
                        st["judged"] += 1
                    else:
                        fresh.append(c)
            idle = 0 if new else idle + 1
            if rnd == 1 and not seen:
                # 兩輪都沒讀到任何評論：評論欄可能沒打開，點一下「評論」
                try:
                    if page.evaluate(self.OPEN_JS):
                        _sleep(1.5, 2.5, self.stop)
                except Exception:
                    pass
            far_from_done = exp and len(seen) < exp * 0.8
            if (exp and len(seen) >= exp * 0.95) or (idle >= (6 if far_from_done else 3) and rnd >= 3):
                break  # 讀完了，或連續幾次都沒有新評論（到底了）
            # 一直沒新評論但明顯還沒讀完：滾遠一點，觸發加載
            dy = random.randint(900, 1500) * (3 if idle and far_from_done else 1)
            info = self.scroll_comments(recent[-6:], dy)
            last_info = info or last_info
            if info.get("login") and not self.login_warned:
                self.login_warned = True
                self.log("      ⚠ " + T("平台提示登入後才能看更多評論：請按「登入平台」重新登入一次"))
            try:
                page.evaluate(self.EXPAND_JS)
            except Exception:
                pass
            _sleep(1.2, 2.2, self.stop)
        st["seen"] = len(seen)
        if exp and exp >= 30 and len(seen) < exp * 0.3 and not self.cov_diag and DIAG[0]:
            self.cov_diag = True   # 讀得太少：把評論欄的位置資訊寫進運行日誌，方便調整
            DIAG[0](f"[診斷] {self.platform} 評論讀取偏少：{len(seen)}/{exp} 條，{rnd + 1} 輪；"
                    f"滾動對象={last_info.get('target')} 參考位置={last_info.get('anchor')} 網址={post['url']}")
        return fresh, st

    COMMENT_BOX = {"xhs": [".note-scroller", "#noteContainer .interaction-container", ".comments-container"],
                   "douyin": ["[data-e2e='comment-list']", ".comment-mainContent"]}

    def comment_area(self):
        """找到評論欄的位置（滑鼠要放在上面滾，評論才會繼續加載）。找不到就用螢幕右半邊。"""
        for sel in self.COMMENT_BOX.get(self.platform, []):
            try:
                box = self.page.locator(sel).first.bounding_box(timeout=800)
                if box and box["width"] > 50 and box["height"] > 50:
                    return (box["x"] + box["width"] * random.uniform(0.3, 0.7),
                            box["y"] + min(box["height"], 600) * random.uniform(0.4, 0.7))
            except Exception:
                continue
        vp = self.page.viewport_size or self.page.evaluate("({width: innerWidth, height: innerHeight})")
        return vp["width"] * random.uniform(0.6, 0.8), vp["height"] * random.uniform(0.45, 0.65)

    def save_hits(self, post, kw, hits):
        n = 0
        for c, score, reason, opener in hits:
            if score < self.ai["min_score"] or len(self.saved) >= self.target:
                continue
            c.update(platform=self.platform, post_url=post["url"], post_title=post["title"][:120], keyword=kw,
                     profile=self.ai["profile"])
            lid = db.add_lead(c)
            if lid:
                db.set_score(lid, score, reason, opener)
                self.saved.append(lid)
                self.lead_texts.append(c["content"])
                n += 1
        return n

    def work_posts(self, kw, posts):
        """打開一批視頻，邊看邊讓 AI 判斷。返回這批找到的人數。"""
        jobs = []
        for post in posts:
            if self.done():
                break
            self.log(f"    ▸ {(post['title'] or post['id'])[:40]}"
                     + (T("（{n}條評論）", n=post["comments"]) if post.get("comments") is not None else ""))
            fresh, st = self.read_comments(post)
            self.blue += [w for w in st["blue"] if w not in self.blue]
            exp = st["expected"]
            self.log("      " + T("讀到 {seen} 條評論（含回覆 {rep} 條）", seen=st["seen"], rep=st["replies"])
                     + (T("，約佔應有的 {pct}%", pct=min(100, round(st["seen"] * 100 / exp))) if exp else ""))
            if fresh:
                jobs.append((post, fresh, st,
                             self.pool.submit(self.sc.judge_comments, self.ai, fresh, post["title"])))
            else:
                self.log("      " + T("沒有需要判斷的新評論（太舊 {old}、地區外 {far}、無意義 {noise}、以前判斷過 {judged}）",
                                      old=st["old"], far=st["far"], noise=st["noise"], judged=st["judged"]))
            _sleep(2, 4, self.stop)
        found = 0
        for post, fresh, st, fut in jobs:
            try:
                hits = fut.result(timeout=240)
            except Exception as e:
                self.log("      " + T("AI 判斷失敗，跳過這個視頻：{err}", err=str(e)[:80]))
                continue
            db.mark_judged(self.platform, [c["comment_id"] for c in fresh])
            got = self.save_hits(post, kw, hits)
            found += got
            self.log("      " + T("「{title}」：AI 判斷 {n} 條 → {got} 位客戶（另跳過 太舊 {old}、地區外 {far}、無意義 {noise}、以前判斷過 {judged}）",
                                  title=(post["title"] or "")[:16], n=len(fresh), got=got, old=st["old"],
                                  far=st["far"], noise=st["noise"], judged=st["judged"]))
        return found

    # ---- 主循環 ----
    def expand(self, kw, sugs):
        """只從「直接找到客戶的原計劃詞」擴充新詞；新詞都要通過相關度閘門，而且不能再擴。"""
        if self.expand_off or self.depth.get(kw, 0) > 0:
            return []
        used = self.used | set(self.queue)
        cands = self.sc.pick_suggestions(self.ai, sugs, used, self.log)
        cands += [w for w in self.blue if w not in used and w not in cands][:8]
        if self.productive % 2 == 1:
            cands += self.sc.learn_keywords(self.ai, self.lead_texts, used | set(cands), self.log)
        self.blue = []
        cands = [w for w in dict.fromkeys(cands) if w not in used]   # 去重、去掉已搜過或已排隊的
        kept = [w for w, _ in self.sc.gate_keywords(self.ai, cands, self.log, GATE_SCORE)]
        kept = [w for w in dict.fromkeys(kept) if w not in used][:5]
        for w in kept:
            self.depth[w] = 1
        return kept

    # ---- 主循環 ----
    def run(self):
        name = self.cfg["name"]
        good, bad = db.keyword_history(self.platform, self.ai["profile"])
        if bad:
            self.log(T("跳過以前驗證無效的詞 {n} 個。", n=len(bad)))
        self.log(T("AI 正在理解你的客戶描述，規劃搜索詞…"))
        self.ai["anchor"] = self.sc.extract_anchor(self.ai, self.log)
        planned = self.sc.plan_keywords(self.ai, name, self.regions_raw, self.seeds, good, bad, self.log)
        planned = [w for w, _ in self.sc.gate_keywords(self.ai, [w for w in planned if w not in self.seeds],
                                                       self.log, GATE_SCORE)]
        self.queue, self.used = [], set(bad)
        for k in self.seeds + good[:5] + planned:   # 你自己填的詞和以前有效的詞直接用
            if k not in self.queue and k not in bad:
                self.queue.append(k)
                self.depth.setdefault(k, 0)
        if not self.queue:
            self.log(T("沒有可用的搜索詞。請檢查 API Key，或在「關鍵詞」欄自己填幾個。"))
            return []
        self.log(T("搜索詞計劃（{n} 個）：", n=len(self.queue)) + "、".join(self.queue))
        self.productive = 0

        with self.session():
            tried = 0
            while self.queue and tried < MAX_KEYWORDS and not self.done():
                kw = self.queue.pop(0)
                self.used.add(kw)
                tried += 1
                self.blue = []
                self.log(T("【{i}】搜索「{kw}」", i=tried, kw=kw)
                         + (T("（擴充詞）") if self.depth.get(kw, 0) > 0 else ""))
                posts, sugs = self.search(kw)
                posts, old, few = self.prefilter(posts)
                found = 0
                if not posts:
                    self.log("    ✗ " + T("沒有合適的內容（{old} 個太舊、{few} 個評論太少），換下一個詞", old=old, few=few))
                else:
                    picked = self.sc.judge_posts(self.ai, posts, self.regions_raw, self.log)
                    self.log("    " + T("搜到 {n} 個，排除太舊 {old}、評論太少 {few}，AI 認為 {k} 個值得看",
                                          n=len(posts) + old + few, old=old, few=few, k=len(picked)))
                    if not picked:
                        self.log("    ✗ " + T("都跟你的客戶無關，換下一個詞"))
                    else:
                        found = self.work_posts(kw, picked[:PROBE_POSTS])
                        if found and not self.done():
                            self.log("    " + T("這個詞有效，繼續深挖…"))
                            found += self.work_posts(kw, picked[PROBE_POSTS:KW_MAX_POSTS])
                if found or not self.stop():   # 中途停下的詞不算「無效」
                    db.record_keyword(self.platform, kw, found, self.ai["profile"])
                if found:
                    self.productive += 1
                    if self.depth.get(kw, 0) > 0:
                        self.exp_fail = 0
                    self.log("    ✓ " + T("「{kw}」找到 {n} 位。累計 {total}/{target}", kw=kw, n=found, total=len(self.saved), target=self.target))
                    extra = self.expand(kw, sugs) if not self.done() else []
                    if extra:
                        self.log("    " + T("新增搜索詞（優先）：") + "、".join(extra))
                        self.queue = extra + self.queue
                else:
                    self.log("    ✗ " + T("「{kw}」沒找到人，換下一個詞", kw=kw))
                    if self.depth.get(kw, 0) > 0:
                        self.exp_fail += 1
                        if self.exp_fail >= 2 and not self.expand_off:
                            self.expand_off = True
                            self.queue = [w for w in self.queue if self.depth.get(w, 0) == 0]
                            self.log("    " + T("擴充詞連續 2 個沒效果，停止擴充，回到原計劃的搜索詞"))
            closed = self.closed()
        self.pool.shutdown(wait=False)

        if closed:
            self.log(T(self.CLOSED_MSG))
        elif self._stop():
            self.log(T("已手動停止。"))
        elif len(self.saved) < self.target:
            self.log(T("已試完 {n} 個搜索詞。", n=tried))
        self.log(T("完成：本次找到 {n} 位潛在客戶。", n=len(self.saved)))
        return self.saved
