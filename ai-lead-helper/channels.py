"""視頻號：沒有網頁版，只能在電腦版微信裡看。
程序像人一樣操作你已經打開的「視頻號」視窗：截圖 → 在你電腦本地識別文字 → 移動滑鼠點擊、滾動。
不破解微信、不改動微信的任何文件、不攔截網絡數據；截圖不上傳，只在本機識別。
運行時會佔用滑鼠：把滑鼠移到螢幕左上角可以緊急停止；你動了滑鼠，程序會自動暫停。"""
import os, re, json, time, random, hashlib
from collections import namedtuple
from contextlib import contextmanager

import crawler, db
from crawler import Runner, _sleep, region_ok, meaningful, DIAG
from i18n import T

BASE = crawler.BASE
CALIB_FILE = os.path.join(BASE, "channels_calib.json")   # 自檢時記下的按鈕位置
USAGE_FILE = os.path.join(BASE, "channels_usage.json")   # 今天打開了幾個視頻
DEBUG_DIR = os.path.join(BASE, "視頻號調試")              # 出問題時的截圖，方便調整程序

CH_MAX_POSTS = 30      # 一次運行最多打開幾個視頻
CH_DAILY_MAX = 60      # 每天最多打開幾個視頻（保護微信號）
CH_REST_EVERY = 8      # 每看幾個視頻休息一次
CH_REST = (60, 120)    # 休息幾秒
CH_MAX_ROUNDS = 40     # 每個視頻最多滾幾次評論
RESULT_PAGES = 2       # 搜索結果看幾屏

Box = namedtuple("Box", "x0 y0 x1 y1 t")

# 微信提示這些字，代表操作太多了：立刻停下
RISK_WORDS = ("操作频繁", "操作过于频繁", "稍后再试", "安全验证", "环境异常", "账号异常", "行为异常",
              "拖动滑块", "完成验证", "存在风险")
TIME_RE = re.compile(r"^(刚刚|\d{1,2}分钟前|\d{1,2}小时前|昨天|前天|\d{1,2}天前|\d{1,2}周前|"
                     r"\d{4}[-/年.]\d{1,2}[-/月.]\d{1,2}日?|\d{1,2}[-/月]\d{1,2}日?)")
EXPAND_RE = re.compile(r"^(展开|查看)(全部)?\d*条?(更多)?(的)?(回复|评论)")
END_RE = re.compile(r"没有更多|暂无评论|到底了|已经到底|还没有评论")
COUNT_RE = re.compile(r"(\d+(?:\.\d+)?万?)\s*条评论|评论\s*[（(]?\s*(\d+(?:\.\d+)?万?)")
HEAD_RE = re.compile(r"^((全部|精选|热门)?评论[（(]?\d*(\.\d+)?万?[)）]?|共?\d+(\.\d+)?万?条评论)$")
NOISE_LINE = re.compile(r"^(回复|赞|作者|置顶|写评论.*|说点什么.*|发送|表情|收起|收起回复|热门|最新|"
                        r"\d+(\.\d+)?[万wW]?|[\W_]+)$")
PROVINCES = ("内蒙古", "黑龙江", "北京", "天津", "上海", "重庆", "河北", "山西", "辽宁", "吉林", "江苏", "浙江",
             "安徽", "福建", "江西", "山东", "河南", "湖北", "湖南", "广东", "海南", "四川", "贵州", "云南",
             "陕西", "甘肃", "青海", "台湾", "广西", "西藏", "宁夏", "新疆", "香港", "澳门")
UI_WORDS = ("搜索", "视频号", "综合", "视频", "直播", "账号", "话题", "音乐", "关注", "推荐", "朋友", "附近",
            "全部", "最热", "最新", "筛选")


def norm(s):
    return re.sub(r"[\s\W_]+", "", s or "")


def fix_ocr(s):
    """文字識別常見的看錯：「天」→「大/夭」。"""
    return re.sub(r"(\d)[大夭]前", r"\1天前", (s or "").replace(" ", ""))


def parse_time(s, now=None):
    """把「3天前」「昨天」「12-05」之類換成時間戳；看不懂返回 None。"""
    now = now or time.time()
    s = fix_ocr(s)
    m = TIME_RE.match(s)
    if not m:
        return None
    t = m.group(1)
    n = re.match(r"\d+", t)
    n = int(n.group()) if n else 0
    if t == "刚刚":
        return int(now)
    if t.endswith("分钟前"):
        return int(now - n * 60)
    if t.endswith("小时前"):
        return int(now - n * 3600)
    if t == "昨天":
        return int(now - 86400)
    if t == "前天":
        return int(now - 2 * 86400)
    if t.endswith("天前"):
        return int(now - n * 86400)
    if t.endswith("周前"):
        return int(now - n * 7 * 86400)
    nums = [int(x) for x in re.findall(r"\d+", t)]
    lt = time.localtime(now)
    try:
        if len(nums) == 3:
            y, mo, d = nums
        else:
            y, (mo, d) = lt.tm_year, nums
        ts = time.mktime((y, mo, d, 12, 0, 0, 0, 0, -1))
        if len(nums) == 2 and ts > now + 86400:   # 「12-28」在 1 月看到 = 去年
            ts = time.mktime((y - 1, mo, d, 12, 0, 0, 0, 0, -1))
        return int(ts)
    except (ValueError, OverflowError):
        return None


def parse_place(s):
    """時間行裡的地區（視頻號評論會顯示 IP 屬地，例如「3天前 广东 回复」）。"""
    rest = TIME_RE.sub("", fix_ocr(s), count=1)
    rest = re.sub(r"\d{1,2}:\d{2}", "", rest)
    rest = rest.replace("IP属地", "").replace("回复", "").replace("·", "").replace("来自", "").strip("：: ")
    for p in PROVINCES:
        if p in rest:
            return p
    m = re.match(r"^[\u4e00-\u9fff]{2,6}$", rest)
    return m.group() if m else ""


def is_noise(t):
    return not t.strip() or bool(NOISE_LINE.match(t.replace(" ", "")))


def rows(boxes):
    """同一行的幾個文字框合併成一行（從左到右）。"""
    out = []
    for b in sorted(boxes, key=lambda b: ((b.y0 + b.y1) / 2, b.x0)):
        h = max(8, b.y1 - b.y0)
        if out and abs((out[-1].y0 + out[-1].y1) / 2 - (b.y0 + b.y1) / 2) < h * 0.5 and b.x0 - out[-1].x1 < h * 3:
            a = out[-1]
            out[-1] = Box(a.x0, min(a.y0, b.y0), max(a.x1, b.x1), max(a.y1, b.y1), a.t + b.t)
        else:
            out.append(b)
    return out


def parse_comments(boxes, now=None):
    """從一屏文字裡認出評論：「暱稱 → 內容（可多行）→ 時間 地區 回复」。
    返回 (評論列表, 評論欄中間的 x 座標)；認不出返回 ([], None)。"""
    # 「128条评论」「全部评论」這一行以上是作者和視頻簡介（簡介也有發佈時間），不當評論
    heads = [b for b in boxes if HEAD_RE.match(b.t.replace(" ", ""))]
    if heads:
        top = min(heads, key=lambda b: b.y0).y1
        boxes = [b for b in boxes if b.y0 > top]
    times = [b for b in boxes if TIME_RE.match(fix_ocr(b.t))]
    if not times:
        return [], None
    col = min(b.x0 for b in times)                     # 一級評論的左邊
    right = max(b.x1 for b in boxes if b.x0 >= col - 12)
    lines = rows([b for b in boxes if b.x0 >= col - 12 and not is_noise(b.t)
                  and not EXPAND_RE.match(b.t.replace(" ", "")) and not END_RE.search(b.t)])
    out, block = [], []
    for ln in lines:
        txt = fix_ocr(ln.t)
        # 時間行（「3天前 广东 回复」）是一條評論的結尾；時間看錯了也按「回复」結尾認出來，避免兩條黏在一起
        if TIME_RE.match(txt) or (txt.endswith("回复") and 2 < len(txt) <= 16):
            # 第一段可能混進了評論欄上方的標題：只取最後一次大空隙之後的行
            if not out and block:
                h = max(8, block[-1].y1 - block[-1].y0)
                for i in range(len(block) - 1, 0, -1):
                    if block[i].y0 - block[i - 1].y1 > h * 2.2:
                        block = block[i:]
                        break
            if len(block) >= 2:
                nick = re.sub(r"(作者|置顶)$", "", block[0].t.strip()).strip()
                content = "".join(b.t.strip() for b in block[1:])
                ts = parse_time(txt, now)
                if nick and content and ts:
                    out.append({"nickname": nick, "content": content, "comment_time": ts,
                                "ip_location": parse_place(txt), "is_reply": block[0].x0 > col + 25,
                                "_y": block[0].y0})
            block = []
        else:
            block.append(ln)
    return out, (col + right) / 2


def same_seen(found, prev, c):
    """同一條評論在相鄰兩屏可能被認成稍有不同的暱稱：上一屏有內容相同、暱稱相近的，就當作同一條。
    （只跟上一屏比，因為不同的人也可能寫一樣的話，例如「同問多少錢」。）"""
    from difflib import SequenceMatcher
    k = norm(c["nickname"]) + "|" + norm(c["content"])
    if k in found:
        return True
    ct, nk = norm(c["content"]), norm(c["nickname"])
    for o in prev:
        if norm(o["content"]) == ct and SequenceMatcher(None, norm(o["nickname"]), nk).ratio() >= 0.5:
            return True
    return False


def drop_cut(cs):
    """畫面頂部被切掉一半的評論會被誤認成另一條：如果它的「暱稱+內容」只是別的評論內容的一部分，就丟掉。"""
    keys = [(c, norm(c["nickname"] + c["content"]), norm(c["content"])) for c in cs]
    out = []
    for c, full, _ in keys:
        if any(o is not c and len(oc) > len(norm(c["content"])) and full and full in oc for o, _, oc in keys):
            continue
        out.append(c)
    return out


def parse_cards(boxes, top, kw):
    """搜索結果：一張卡片的標題（可能兩行）+ 下面的發佈時間。返回 [{title, x, y, time}]"""
    k = norm(kw)
    cand = [b for b in boxes if b.y0 > top and len(norm(b.t)) >= 5 and not is_noise(b.t)
            and not TIME_RE.match(fix_ocr(b.t)) and norm(b.t) != k and "搜索" not in b.t
            and norm(b.t) not in UI_WORDS]
    # 標題第二行可能很短（例如只剩一個字），只要緊貼在上一行下面就接上
    tail = [b for b in boxes if b.y0 > top and b not in cand and not is_noise(b.t)
            and not TIME_RE.match(fix_ocr(b.t)) and "搜索" not in b.t]
    groups = []
    for b in sorted(cand + tail, key=lambda b: (b.y0, b.x0)):
        h = max(8, b.y1 - b.y0)
        for g in groups:
            last = g[-1]
            if abs(last.x0 - b.x0) < 15 and 0 <= b.y0 - last.y1 < h * 0.9:
                g.append(b)
                break
        else:
            if b in cand:
                groups.append([b])
    times = [b for b in boxes if b.y0 > top and TIME_RE.match(fix_ocr(b.t))]
    out = []
    for g in groups:
        first, last = g[0], g[-1]
        h = max(8, first.y1 - first.y0)
        t = None
        for tb in times:
            if abs(tb.x0 - first.x0) < 40 + h * 4 and last.y1 - 2 <= tb.y0 <= last.y1 + h * 5:
                t = parse_time(tb.t)
                break
        out.append({"title": "".join(b.t.strip() for b in g)[:120],
                    "x": (first.x0 + first.x1) / 2, "y": (first.y0 + first.y1) / 2, "time": t})
    return out


def _json_load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _json_save(path, data):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception:
        pass


def used_today():
    d = _json_load(USAGE_FILE, {})
    return d.get("n", 0) if d.get("date") == time.strftime("%Y-%m-%d") else 0


def add_used(n=1):
    _json_save(USAGE_FILE, {"date": time.strftime("%Y-%m-%d"), "n": used_today() + n})


# ---------------- 文字識別 ----------------

class Ocr:
    """在你電腦本地識別截圖裡的文字（不上傳）。"""

    def __init__(self):
        from rapidocr import RapidOCR
        self.e = RapidOCR(params={"Global.log_level": "error"})

    def __call__(self, img):
        r = self.e(img)
        out = []
        if r is None or getattr(r, "boxes", None) is None:
            return out
        for box, t, s in zip(r.boxes, r.txts, r.scores):
            if s < 0.5 or not t.strip():
                continue
            xs, ys = [p[0] for p in box], [p[1] for p in box]
            out.append(Box(float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys)), t.strip()))
        return out


# ---------------- Windows 視窗與滑鼠鍵盤 ----------------

class WinBackend:
    EXES = ("weixin.exe", "wechat.exe", "wechatappex.exe")

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.ct, self.wt = ctypes, wintypes
        self.u, self.k = ctypes.windll.user32, ctypes.windll.kernel32
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)   # 座標按真實像素算，縮放 125%/150% 也準
        except Exception:
            try:
                self.u.SetProcessDPIAware()
            except Exception:
                pass
        H = wintypes.HWND
        self.u.IsWindowVisible.argtypes = [H]
        self.u.IsWindow.argtypes = [H]
        self.u.GetWindowTextLengthW.argtypes = [H]
        self.u.GetWindowTextW.argtypes = [H, wintypes.LPWSTR, ctypes.c_int]
        self.u.GetWindowThreadProcessId.argtypes = [H, ctypes.POINTER(wintypes.DWORD)]
        self.u.GetWindowRect.argtypes = [H, ctypes.POINTER(wintypes.RECT)]
        self.u.ShowWindow.argtypes = [H, ctypes.c_int]
        self.u.SetForegroundWindow.argtypes = [H]
        self.u.PostMessageW.argtypes = [H, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        self.u.GetForegroundWindow.restype = H
        import pyautogui, pyperclip
        pyautogui.FAILSAFE = True     # 滑鼠移到螢幕角落 = 緊急停止
        pyautogui.PAUSE = 0.05
        self.pg, self.clip = pyautogui, pyperclip

    def _exe(self, pid):
        h = self.k.OpenProcess(0x1000, False, pid)
        if not h:
            return ""
        try:
            buf = self.ct.create_unicode_buffer(520)
            size = self.wt.DWORD(520)
            if self.k.QueryFullProcessImageNameW(h, 0, buf, self.ct.byref(size)):
                return os.path.basename(buf.value).lower()
            return ""
        finally:
            self.k.CloseHandle(h)

    def windows(self):
        res = []
        proc = self.ct.WINFUNCTYPE(self.wt.BOOL, self.wt.HWND, self.wt.LPARAM)

        def cb(h, _):
            if not h or not self.u.IsWindowVisible(h):
                return True
            pid = self.wt.DWORD()
            self.u.GetWindowThreadProcessId(h, self.ct.byref(pid))
            exe = self._exe(pid.value)
            if exe in self.EXES:
                n = self.u.GetWindowTextLengthW(h)
                buf = self.ct.create_unicode_buffer(n + 1)
                self.u.GetWindowTextW(h, buf, n + 1)
                r = self.rect(h)
                if r and r[2] - r[0] > 200 and r[3] - r[1] > 200:
                    res.append({"hwnd": h, "title": buf.value, "exe": exe, "rect": r,
                                "area": (r[2] - r[0]) * (r[3] - r[1])})
            return True
        self.u.EnumWindows(proc(cb), 0)
        return res

    def rect(self, h):
        if not h or not self.u.IsWindow(h):
            return None
        r = self.wt.RECT()
        try:   # 不含陰影的真實邊框
            ok = self.ct.windll.dwmapi.DwmGetWindowAttribute(self.wt.HWND(h), 9, self.ct.byref(r),
                                                             self.ct.sizeof(r)) == 0
        except Exception:
            ok = False
        if not ok and not self.u.GetWindowRect(h, self.ct.byref(r)):
            return None
        return (r.left, r.top, r.right, r.bottom)

    def activate(self, h, maximize=False):
        self.u.ShowWindow(h, 3 if maximize else 9)
        if self.u.GetForegroundWindow() != h:
            self.u.keybd_event(0x12, 0, 0, 0)    # 先按一下 Alt，Windows 才允許切換到前台
            self.u.SetForegroundWindow(h)
            self.u.keybd_event(0x12, 0, 2, 0)
        time.sleep(0.4)

    def foreground(self):
        return self.u.GetForegroundWindow()

    def grab(self, r):
        import mss, numpy as np
        with mss.mss() as s:
            img = s.grab({"left": r[0], "top": r[1], "width": r[2] - r[0], "height": r[3] - r[1]})
        return np.ascontiguousarray(np.array(img)[:, :, :3])   # BGR

    def click(self, x, y):
        self.pg.moveTo(x, y, duration=random.uniform(0.2, 0.5))
        self.pg.click()

    def scroll(self, x, y, notches):
        self.pg.moveTo(x, y, duration=random.uniform(0.15, 0.35))
        self.pg.scroll(int(notches * 120))   # Windows 上 120 = 滾輪一格

    def key(self, *keys):
        if len(keys) == 1:
            self.pg.press(keys[0])
        else:
            self.pg.hotkey(*keys)

    def paste(self, text):
        try:
            old = self.clip.paste()
        except Exception:
            old = None
        self.clip.copy(text)
        self.pg.hotkey("ctrl", "v")
        time.sleep(0.4)
        if old is not None:
            try:
                self.clip.copy(old)   # 還原你剪貼簿裡原來的內容
            except Exception:
                pass

    def cursor(self):
        p = self.pg.position()
        return (p[0], p[1])

    def pressed(self, name):
        vk = {"f8": 0x77, "f9": 0x78, "esc": 0x1B}[name]
        return bool(self.u.GetAsyncKeyState(vk) & 0x8000)

    def close(self, h):
        self.u.PostMessageW(h, 0x0010, 0, 0)


def _failsafe(e):
    return type(e).__name__ == "FailSafeException"


# ---------------- 共用：截圖、識別、保存調試圖 ----------------

class Screen:
    def __init__(self, be, ocr, log):
        self.be, self.ocr, self.log = be, ocr, log
        self.hwnd = None
        self.last = None   # (圖片, 文字框) 最後一次截圖

    def shot(self, hwnd=None):
        """截圖並識別；返回 (文字框[螢幕座標], 視窗範圍)。"""
        h = hwnd or self.hwnd
        r = self.be.rect(h)
        if not r:
            return [], None
        img = self.be.grab(r)
        boxes = [Box(b.x0 + r[0], b.y0 + r[1], b.x1 + r[0], b.y1 + r[1], b.t) for b in self.ocr(img)]
        self.last = (img, boxes, r)
        return boxes, r

    def save_debug(self, tag):
        """把最後一次截圖和識別到的文字存進「視頻號調試」資料夾（只在本機，最多保留 30 張）。"""
        if not self.last:
            return ""
        try:
            from PIL import Image
            os.makedirs(DEBUG_DIR, exist_ok=True)
            files = sorted(os.listdir(DEBUG_DIR))
            for f in files[:-58]:
                os.remove(os.path.join(DEBUG_DIR, f))
            name = time.strftime("%m%d-%H%M%S") + "-" + tag
            img, boxes, r = self.last
            Image.fromarray(img[:, :, ::-1]).save(os.path.join(DEBUG_DIR, name + ".png"))
            with open(os.path.join(DEBUG_DIR, name + ".txt"), "w", encoding="utf-8") as f:
                f.write(f"視窗範圍 {r}\n")
                for b in sorted(boxes, key=lambda b: (b.y0, b.x0)):
                    f.write(f"({int(b.x0 - r[0])},{int(b.y0 - r[1])})-({int(b.x1 - r[0])},{int(b.y1 - r[1])}) {b.t}\n")
            return name
        except Exception:
            return ""


def find_window(be):
    """優先找標題有「视频号」的微信視窗，沒有就用最大的微信視窗。"""
    ws = be.windows()
    if not ws:
        return None, ws
    named = [w for w in ws if "视频号" in w["title"] or "視頻號" in w["title"] or "Channels" in w["title"]]
    return max(named or ws, key=lambda w: w["area"])["hwnd"], ws


def load_ocr(log):
    log(T("正在準備文字識別（第一次約需 10 秒）…"))
    try:
        return Ocr()
    except Exception as e:
        log("⚠ " + T("文字識別組件載入失敗：{err}。請關閉程序，重新雙擊「啟動.bat」安裝。", err=str(e)[:120]))
        return None


# ---------------- 自檢：找視窗、記下按鈕位置、試讀一次 ----------------

def _wait_key(be, stop, keys, seconds):
    end = time.time() + seconds
    while time.time() < end and not stop():
        for k in keys:
            if be.pressed(k):
                while be.pressed(k):
                    time.sleep(0.05)
                return k
        time.sleep(0.05)
    return None


def _ratio(be, hwnd, pos):
    r = be.rect(hwnd)
    if not r:
        return None
    return [round((pos[0] - r[0]) / max(1, r[2] - r[0]), 4), round((pos[1] - r[1]) / max(1, r[3] - r[1]), 4)]


def selfcheck(log, stop, be=None, ocr=None):
    """「視頻號自檢」按鈕：確認能找到微信視窗、能識別文字，並記下搜索框和評論按鈕的位置。"""
    try:
        be = be or WinBackend()
    except Exception as e:
        log("⚠ " + T("視頻號功能需要 Windows 電腦版微信：{err}", err=str(e)[:120]))
        return
    ocr = ocr or load_ocr(log)
    if not ocr:
        return
    hwnd, ws = find_window(be)
    if DIAG[0]:
        DIAG[0]("[診斷] 視頻號 微信視窗：" + "；".join(f"{w['exe']}「{w['title']}」{w['rect']}" for w in ws))
    if not hwnd:
        log("⚠ " + T("找不到電腦版微信的視窗。請先打開微信 → 發現 → 視頻號，再按一次「視頻號自檢」。"))
        return
    sc = Screen(be, ocr, log)
    sc.hwnd = hwnd
    try:
        be.activate(hwnd, maximize=True)
        time.sleep(1)
        boxes, r = sc.shot()
        sc.save_debug("自檢-首頁")
        log(T("已找到微信視窗，識別到 {n} 行文字。", n=len(boxes)))
        calib = _json_load(CALIB_FILE, {})

        log(T("第 1 步：請把滑鼠移到視頻號的「搜索框」上（不用點），然後按鍵盤 F8。（60 秒內）"))
        if _wait_key(be, stop, ["f8"], 60) == "f8":
            fg = be.foreground() or hwnd
            calib["search"] = _ratio(be, fg, be.cursor())
            log("  ✓ " + T("已記下搜索框位置。"))
        else:
            log("  " + T("沒有按 F8，跳過這一步（程序會自己找搜索框）。"))
        if stop():
            return

        log(T("第 2 步：請你自己搜索任意詞，點開一個視頻，讓評論顯示出來。"
              "如果評論要點按鈕才出現，把滑鼠移到那個按鈕上按 F8；評論本來就顯示的話按 F9。（2 分鐘內）"))
        k = _wait_key(be, stop, ["f8", "f9"], 120)
        fg = be.foreground() or hwnd
        if k == "f8":
            calib["comment"] = _ratio(be, fg, be.cursor())
            log("  ✓ " + T("已記下評論按鈕位置。正在試讀評論…"))
            be.click(*be.cursor())
            time.sleep(2.5)
        elif k == "f9":
            calib.pop("comment", None)
            log("  " + T("好的，評論本來就會顯示。正在試讀評論…"))
        else:
            log("  " + T("沒有按鍵，跳過這一步。"))
        _json_save(CALIB_FILE, calib)
        if k:
            boxes, r = sc.shot(fg)
            got, _ = parse_comments(boxes)
            sc.save_debug("自檢-評論")
            log(T("這個畫面讀到 {n} 條評論。", n=len(got)))
            for c in got[:3]:
                log(f"    · {c['nickname'][:12]}：{c['content'][:30]}" + (f"（{c['ip_location']}）" if c["ip_location"] else ""))
            if not got:
                log("  ⚠ " + T("沒認出評論。請把「視頻號調試」資料夾裡最新的兩張圖片和 .txt 檔發到和 Claude 的對話裡，以便按你的畫面調整程序。"))
        log(T("自檢完成。可以按「開始找客戶」了。運行時請不要動滑鼠；要緊急停止，把滑鼠移到螢幕左上角。"))
    except Exception as e:
        if _failsafe(e):
            log(T("滑鼠移到了螢幕角落，已緊急停止。"))
        else:
            raise


# ---------------- 找客戶 ----------------

class ChannelsRunner(Runner):
    CLOSED_MSG = "微信視窗被關閉，已停止。"

    def __init__(self, *a, backend=None, ocr=None, **kw):
        super().__init__(*a, **kw)
        self.be, self.ocr_obj = backend, ocr
        self.scr = None
        self.main = None
        self.calib = _json_load(CALIB_FILE, {})
        self.cur_kw, self.view = None, None
        self.halt, self.halt_msg = False, ""
        self.loc_seen, self.loc_none = 0, 0
        self.last_pos = None
        self.since_rest = 0

    # ---- 基本 ----
    @contextmanager
    def session(self):
        try:
            self.be = self.be or WinBackend()
        except Exception as e:
            raise RuntimeError(T("視頻號功能需要 Windows 電腦版微信：{err}", err=str(e)[:120]))
        self.ocr_obj = self.ocr_obj or load_ocr(self.log)
        if not self.ocr_obj:
            raise RuntimeError(T("文字識別不可用"))
        self.main, ws = find_window(self.be)
        if not self.main:
            raise RuntimeError(T("找不到電腦版微信的視窗。請先打開微信 → 發現 → 視頻號，再按一次「視頻號自檢」。"))
        left = CH_DAILY_MAX - used_today()
        if left <= 0:
            raise RuntimeError(T("今天已看了 {n} 個視頻號視頻，達到每天上限。為了保護你的微信號，請明天再繼續。", n=CH_DAILY_MAX))
        self.scr = Screen(self.be, self.ocr_obj, self.log)
        self.scr.hwnd = self.main
        self.be.activate(self.main, maximize=True)
        self.log(T("已接管視頻號視窗。運行時請不要動滑鼠；要緊急停止，把滑鼠移到螢幕左上角。"
                   "今天還可以看 {n} 個視頻。", n=left))
        try:
            yield
        finally:
            self.scr.hwnd = self.main

    def closed(self):
        return self.be is not None and self.main is not None and self.be.rect(self.main) is None

    def stop(self):
        return self._stop() or self.halt or self.closed()

    def done(self):
        return (len(self.saved) >= self.target or self.stop() or self.opened >= CH_MAX_POSTS
                or used_today() >= CH_DAILY_MAX)

    def run(self):
        try:
            saved = super().run()
        except Exception as e:
            if not _failsafe(e):
                raise
            self.log(T("滑鼠移到了螢幕角落，已緊急停止。"))
            saved = self.saved
        if self.halt_msg:
            self.log("⚠ " + self.halt_msg)
        if self.regions and self.loc_none and not self.loc_seen:
            self.log(T("提示：這次讀到的視頻號評論都沒有顯示地區，地區篩選沒有生效，只能靠 AI 判斷。"))
        if used_today() >= CH_DAILY_MAX:
            self.log(T("今天已看了 {n} 個視頻號視頻，達到每天上限。為了保護你的微信號，請明天再繼續。", n=CH_DAILY_MAX))
        return saved

    def wait(self, a, b):
        _sleep(a, b, self.stop)

    def guard(self):
        """你動了滑鼠就暫停，等你停手 8 秒再繼續。"""
        if self.last_pos is None:
            return
        p = self.be.cursor()
        if abs(p[0] - self.last_pos[0]) + abs(p[1] - self.last_pos[1]) < 40:
            return
        self.log("  ⏸ " + T("發現你在用滑鼠，已暫停。停手 8 秒後自動繼續（按「停止」可結束）。"))
        still, prev = 0, p
        while still < 8 and not self.stop():
            time.sleep(1)
            cur = self.be.cursor()
            still = still + 1 if abs(cur[0] - prev[0]) + abs(cur[1] - prev[1]) < 5 else 0
            prev = cur
        if not self.stop():
            self.be.activate(self.scr.hwnd or self.main)
            self.log("  ▶ " + T("繼續。"))
        self.last_pos = None

    def click(self, x, y):
        self.guard()
        x, y = x + random.uniform(-3, 3), y + random.uniform(-2, 2)
        self.be.click(x, y)
        self.last_pos = (x, y)

    def scroll(self, x, y, n):
        self.guard()
        self.be.scroll(x, y, n)
        self.last_pos = (x, y)

    def shot(self):
        boxes, r = self.scr.shot()
        text = "".join(b.t for b in boxes)
        for w in RISK_WORDS:
            if w in text:
                self.halt = True
                self.halt_msg = T("微信提示「{w}」。為了你的微信號安全，已自動停止，建議今天不要再跑視頻號。", w=w)
                self.scr.save_debug("微信提示")
                break
        return boxes, r

    def debug(self, tag, msg):
        name = self.scr.save_debug(tag)
        if DIAG[0]:
            DIAG[0](f"[診斷] 視頻號 {msg}（截圖：視頻號調試/{name}）")

    def at(self, key, r):
        c = self.calib.get(key)
        if not c or not r:
            return None
        return (r[0] + c[0] * (r[2] - r[0]), r[1] + c[1] * (r[3] - r[1]))

    # ---- 搜索 ----
    def do_search(self, kw):
        """在視頻號裡搜索；成功返回 True。"""
        self.scr.hwnd = self.main
        self.be.activate(self.main)
        boxes, r = self.shot()
        if not r or self.stop():
            return False
        h = r[3] - r[1]
        pt = None
        for b in boxes:   # 空的搜索框顯示「搜索」；搜過之後顯示上一個搜索詞
            t = b.t.replace(" ", "")
            if b.y0 < r[1] + h * 0.3 and (t.startswith("搜索") or (self.cur_kw and norm(t) == norm(self.cur_kw))):
                pt = ((b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2)
                break
        pt = pt or self.at("found_search", r) or self.at("search", r)
        if not pt:
            self.debug("找不到搜索框", "找不到搜索框")
            self.log("    ⚠ " + T("找不到視頻號的搜索框：請按「視頻號自檢」，在第 1 步記下搜索框位置。"))
            self.halt = True
            return False
        self.calib["found_search"] = [(pt[0] - r[0]) / max(1, r[2] - r[0]), (pt[1] - r[1]) / max(1, h)]
        self.click(*pt)
        self.wait(0.8, 1.5)
        self.be.key("ctrl", "a")
        self.be.paste(kw)
        self.wait(0.5, 1.0)
        self.be.key("enter")
        self.wait(3, 5)
        boxes, r = self.shot()
        tab = [b for b in boxes if b.t.strip() == "视频" and b.y0 < r[1] + (r[3] - r[1]) * 0.35]
        if tab:   # 有「视频」分頁就切過去（只看視頻）
            self.click((tab[0].x0 + tab[0].x1) / 2, (tab[0].y0 + tab[0].y1) / 2)
            self.wait(2, 3)
        self.cur_kw, self.view = kw, "results"
        return True

    def results_top(self, boxes, r):
        """搜索框下面才是結果。"""
        top = r[1] + (r[3] - r[1]) * 0.08
        for b in boxes:
            if b.y1 < r[1] + (r[3] - r[1]) * 0.3 and (b.t.strip() in UI_WORDS or "搜索" in b.t):
                top = max(top, b.y1 + 2)
        return top

    def search(self, kw):
        if not self.do_search(kw):
            return [], []
        posts, seen = [], set()
        for page in range(RESULT_PAGES):
            if self.stop():
                break
            boxes, r = self.shot()
            for c in parse_cards(boxes, self.results_top(boxes, r), kw):
                key = norm(c["title"])[:20]
                if key in seen or key in self.seen_posts:
                    continue
                seen.add(key)
                posts.append({"id": hashlib.sha1(c["title"].encode()).hexdigest()[:16], "title": c["title"],
                              "url": "", "comments": None, "time": c["time"], "kind": "video", "page": page})
            if page + 1 < RESULT_PAGES:
                self.scroll((r[0] + r[2]) / 2, r[1] + (r[3] - r[1]) * 0.6, -random.randint(5, 7))
                self.wait(2, 3)
        if not posts:
            self.debug("搜索結果為空", f"搜索「{kw}」沒認出結果")
        self.view = "results"
        return posts, []

    # ---- 打開視頻 ----
    def find_title(self, boxes, title):
        t = norm(title)
        for b in boxes:
            n = norm(b.t)
            if len(n) >= 5 and (n[:10] in t or t[:10] in n):
                return ((b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2)
        return None

    def open_post(self, post):
        """在搜索結果裡找到這個視頻並點開；找不到就重新搜索一次再找。"""
        for attempt in range(2):
            if attempt or self.view != "results":
                if not self.do_search(self.cur_kw):
                    return False
            for i in range(post.get("page", 0) + 3):
                if self.stop():
                    return False
                boxes, r = self.shot()
                if not r:
                    return False
                pt = self.find_title([b for b in boxes if b.y0 > self.results_top(boxes, r)], post["title"])
                if pt:
                    before = self.be.foreground()
                    self.click(*pt)
                    self.wait(3, 5)
                    fg = self.be.foreground()
                    # 視頻可能在新視窗打開
                    self.scr.hwnd = fg if fg and fg != self.main and fg != before and self.be.rect(fg) else self.main
                    self.view = "video"
                    return True
                self.scroll((r[0] + r[2]) / 2, r[1] + (r[3] - r[1]) * 0.6, -random.randint(4, 6))
                self.wait(1.5, 2.5)
            self.view = "lost"
        return False

    def back(self):
        if self.scr.hwnd != self.main and self.be.rect(self.scr.hwnd):
            self.be.close(self.scr.hwnd)
        else:
            self.be.key("esc")
        self.wait(1.5, 2.5)
        self.scr.hwnd = self.main
        self.view = "results"     # 一般會回到搜索結果；找不到視頻時會自動重新搜索

    def open_panel(self, boxes, r):
        """評論沒顯示：點「评论」字樣，或自檢時記下的評論按鈕。"""
        for b in boxes:
            s = b.t.replace(" ", "")
            if re.match(r"^(\d+(\.\d+)?万?)?(条)?评论(\d+)?$", s):
                self.click((b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2)
                return True
        pt = self.at("comment", r)
        if pt:
            self.click(*pt)
            return True
        return False

    # ---- 讀評論 ----
    def read_comments(self, post):
        st = {"old": 0, "far": 0, "noise": 0, "judged": 0, "seen": 0, "replies": 0,
              "expected": None, "blue": []}
        if self.since_rest >= CH_REST_EVERY:
            self.since_rest = 0
            secs = random.randint(*CH_REST)
            self.log("    ☕ " + T("已連續看了 {n} 個視頻，休息 {sec} 秒，保護微信號…", n=CH_REST_EVERY, sec=secs))
            self.wait(secs, secs)
        if self.stop() or not self.open_post(post):
            if not self.stop():
                self.log("      " + T("在畫面上找不到這個視頻，跳過"))
            return [], st
        self.seen_posts.add(norm(post["title"])[:20])
        self.opened += 1
        self.since_rest += 1
        add_used()
        found, prev, idle, expanded, tried_panel, col_x = {}, [], 0, 0, False, None
        for rnd in range(CH_MAX_ROUNDS):
            if self.stop():
                break
            boxes, r = self.shot()
            if not r:
                break
            if st["expected"] is None:
                for b in boxes:
                    m = COUNT_RE.search(b.t.replace(" ", ""))
                    if m:
                        v = m.group(1) or m.group(2)
                        st["expected"] = int(float(v.rstrip("万")) * (10000 if v.endswith("万") else 1))
                        post["comments"] = st["expected"]
                        break
            got, cx = parse_comments(boxes)
            col_x = cx or col_x
            if not got and not found and not tried_panel and rnd <= 1:
                tried_panel = True
                if self.open_panel(boxes, r):
                    self.wait(1.5, 2.5)
                    continue
            new = 0
            for c in got:
                if not same_seen(found, prev, c):
                    found[norm(c["nickname"]) + "|" + norm(c["content"])] = c
                    new += 1
            prev = got or prev
            end = any(END_RE.search(b.t) for b in boxes)
            # 點開「展开N条回复」（每個視頻最多 12 次）
            for b in boxes:
                if expanded >= 12:
                    break
                if EXPAND_RE.match(b.t.replace(" ", "")) and (col_x is None or b.x0 >= col_x - (r[2] - r[0]) * 0.4):
                    self.click((b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2)
                    expanded += 1
                    new += 1           # 展開了就再看一輪
                    self.wait(1, 1.8)
                    break
            idle = 0 if new else idle + 1
            exp = st["expected"]
            if (exp and len(found) >= exp * 0.95) or (end and idle >= 1) or (idle >= 3 and rnd >= 2):
                break
            x = col_x or (r[0] + (r[2] - r[0]) * 0.75)
            self.scroll(x, r[1] + (r[3] - r[1]) * 0.6, -random.randint(3, 4))
            self.wait(1.2, 2.2)
        cs = drop_cut(list(found.values()))
        if not cs:
            self.debug("沒讀到評論", f"「{post['title'][:20]}」沒認出評論")
        self.back()
        fresh = []
        for c in cs:
            key = hashlib.sha1((post["id"] + "|" + norm(c["nickname"]) + "|" + norm(c["content"])).encode()).hexdigest()[:20]
            c.update(comment_id="wx" + key, user_id="wx:" + c["nickname"], user_url="", account=c["nickname"])
            c.pop("_y", None)
            if c["is_reply"]:
                st["replies"] += 1
            if c["ip_location"]:
                self.loc_seen += 1
            else:
                self.loc_none += 1
            if c["comment_time"] < self.cutoff:
                st["old"] += 1
            elif c["ip_location"] and not region_ok(c["ip_location"], self.regions):
                st["far"] += 1      # 沒顯示地區的不排除，交給 AI
            elif not meaningful(c["content"]):
                st["noise"] += 1
            elif db.is_rejected(self.platform, c["user_id"]) or db.exists(self.platform, c["comment_id"]):
                pass
            elif db.is_judged(self.platform, c["comment_id"]):
                st["judged"] += 1
            else:
                fresh.append(c)
        st["seen"] = len(cs)
        return fresh, st
