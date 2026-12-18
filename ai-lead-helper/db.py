"""本地資料庫：保存抓到的評論、記錄拒絕過你的人。"""
import sqlite3, time, hashlib, os

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.db")


def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init():
    with conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS leads(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            platform TEXT, comment_id TEXT, user_id TEXT, nickname TEXT,
            user_url TEXT, content TEXT, ip_location TEXT, comment_time INTEGER,
            post_url TEXT, post_title TEXT, keyword TEXT,
            score INTEGER, reason TEXT, opener TEXT,
            status TEXT DEFAULT 'new', created_at INTEGER,
            UNIQUE(platform, comment_id))""")
        # 舊版資料庫補上「客戶類型」欄
        cols = [r[1] for r in c.execute("PRAGMA table_info(leads)")]
        if "category" not in cols:
            c.execute("ALTER TABLE leads ADD COLUMN category TEXT")
        if "account" not in cols:  # 抖音號 / 小紅書號
            c.execute("ALTER TABLE leads ADD COLUMN account TEXT")
        if "profile" not in cols:  # 這位客戶是哪一份客戶畫像找到的
            c.execute("ALTER TABLE leads ADD COLUMN profile TEXT")
        c.execute("""CREATE TABLE IF NOT EXISTS profiles(
            id TEXT PRIMARY KEY, name TEXT, updated_at INTEGER)""")
        # 你標記的好/壞例子（只存評論文字，用來讓 AI 學習）；profile = 屬於哪一份客戶說明書
        c.execute("""CREATE TABLE IF NOT EXISTS feedback(
            id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, content TEXT, post_title TEXT,
            created_at INTEGER, profile TEXT DEFAULT '')""")
        if "profile" not in [r[1] for r in c.execute("PRAGMA table_info(feedback)")]:
            c.execute("ALTER TABLE feedback ADD COLUMN profile TEXT DEFAULT ''")
        # 已經讓 AI 判斷過的評論（只存編號），下次直接跳過，省時間也省 AI 費用
        c.execute("""CREATE TABLE IF NOT EXISTS judged(
            key TEXT PRIMARY KEY, created_at INTEGER)""")
        # 每個搜索詞的成效（每份客戶說明書各記各的）
        kcols = [r[1] for r in c.execute("PRAGMA table_info(keywords)")]
        if kcols and "profile" not in kcols:
            c.execute("ALTER TABLE keywords RENAME TO keywords_v20")
        c.execute("""CREATE TABLE IF NOT EXISTS keywords(
            profile TEXT, platform TEXT, keyword TEXT, runs INTEGER DEFAULT 0, leads INTEGER DEFAULT 0,
            last_run INTEGER, PRIMARY KEY(profile, platform, keyword))""")
        if kcols and "profile" not in kcols:
            # 舊記錄歸到「舊說明書」，不會再影響新說明書
            c.execute("""INSERT INTO keywords(profile,platform,keyword,runs,leads,last_run)
                SELECT '', platform, keyword, runs, leads, last_run FROM keywords_v20""")
            c.execute("DROP TABLE keywords_v20")
        # 拒絕名單只存加密後的帳號編號，不存其他資料
        c.execute("""CREATE TABLE IF NOT EXISTS rejected(
            user_hash TEXT PRIMARY KEY, created_at INTEGER)""")


def user_hash(platform, user_id):
    return hashlib.sha256(f"{platform}:{user_id}".encode()).hexdigest()


def is_rejected(platform, user_id):
    with conn() as c:
        return c.execute("SELECT 1 FROM rejected WHERE user_hash=?",
                         (user_hash(platform, user_id),)).fetchone() is not None


def exists(platform, comment_id):
    with conn() as c:
        return c.execute("SELECT 1 FROM leads WHERE platform=? AND comment_id=?",
                         (platform, comment_id)).fetchone() is not None


def add_lead(d):
    with conn() as c:
        cur = c.execute("""INSERT OR IGNORE INTO leads(platform,comment_id,user_id,nickname,
            user_url,content,ip_location,comment_time,post_url,post_title,keyword,created_at,profile,account)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (d["platform"], d["comment_id"], d["user_id"], d["nickname"], d["user_url"],
             d["content"], d.get("ip_location", ""), d["comment_time"], d["post_url"],
             d["post_title"], d["keyword"], int(time.time()), d.get("profile"), d.get("account") or ""))
        return cur.lastrowid if cur.rowcount else None


def set_score(lead_id, score, reason, opener):
    with conn() as c:
        c.execute("UPDATE leads SET score=?, reason=?, opener=? WHERE id=?",
                  (score, reason, opener, lead_id))


def upsert_profile(pid, name):
    with conn() as c:
        c.execute("""INSERT INTO profiles(id,name,updated_at) VALUES(?,?,?)
            ON CONFLICT(id) DO UPDATE SET name=excluded.name, updated_at=excluded.updated_at""",
                  (pid, name, int(time.time())))


def get_lead(lead_id):
    with conn() as c:
        r = c.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()
        return dict(r) if r else None


def add_feedback(kind, content, post_title, profile):
    with conn() as c:
        c.execute("INSERT INTO feedback(kind,content,post_title,created_at,profile) VALUES(?,?,?,?,?)",
                  (kind, content, post_title, int(time.time()), profile))
        # 每種只留最近 200 條
        c.execute("""DELETE FROM feedback WHERE kind=? AND id NOT IN
            (SELECT id FROM feedback WHERE kind=? ORDER BY id DESC LIMIT 200)""", (kind, kind))


def get_examples(profile, n=12):
    with conn() as c:
        good = [r["content"] for r in c.execute(
            "SELECT content FROM feedback WHERE kind='good' AND profile=? ORDER BY id DESC LIMIT ?", (profile, n))]
        bad = [r["content"] for r in c.execute(
            "SELECT content FROM feedback WHERE kind='bad' AND profile=? ORDER BY id DESC LIMIT ?", (profile, n))]
    return good, bad


def feedback_counts(profile):
    with conn() as c:
        rows = c.execute("SELECT kind, COUNT(*) n FROM feedback WHERE profile=? GROUP BY kind",
                         (profile,)).fetchall()
    d = {r["kind"]: r["n"] for r in rows}
    return d.get("good", 0), d.get("bad", 0)


def clear_feedback(profile):
    with conn() as c:
        c.execute("DELETE FROM feedback WHERE profile=?", (profile,))


def get_leads(status):
    with conn() as c:
        rows = c.execute("""SELECT l.*, p.name AS profile_name FROM leads l
            LEFT JOIN profiles p ON p.id = l.profile WHERE l.status=?
            ORDER BY COALESCE(l.score,-1) DESC, l.comment_time DESC""", (status,)).fetchall()
        return [dict(r) for r in rows]


def get_by_ids(ids):
    if not ids:
        return []
    with conn() as c:
        q = ",".join("?" * len(ids))
        return [dict(r) for r in c.execute(f"SELECT * FROM leads WHERE id IN ({q})", ids)]


def set_status(lead_id, status):
    with conn() as c:
        row = c.execute("SELECT platform,user_id FROM leads WHERE id=?", (lead_id,)).fetchone()
        if not row:
            return
        if status == "rejected":
            # 對方拒絕：加入拒絕名單，並刪除這個人的所有資料
            c.execute("INSERT OR IGNORE INTO rejected VALUES(?,?)",
                      (user_hash(row["platform"], row["user_id"]), int(time.time())))
            c.execute("DELETE FROM leads WHERE platform=? AND user_id=?",
                      (row["platform"], row["user_id"]))
        else:
            c.execute("UPDATE leads SET status=? WHERE id=?", (status, lead_id))


def delete_lead(lead_id):
    with conn() as c:
        c.execute("DELETE FROM leads WHERE id=?", (lead_id,))


def cleanup(keep_days):
    """超過保存天數的資料自動刪除。"""
    cutoff = int(time.time()) - int(keep_days) * 86400
    with conn() as c:
        n = c.execute("DELETE FROM leads WHERE created_at<?", (cutoff,)).rowcount
        c.execute("DELETE FROM judged WHERE created_at<?", (cutoff,))
    return n


def record_keyword(platform, keyword, leads, profile):
    with conn() as c:
        c.execute("""INSERT INTO keywords(profile,platform,keyword,runs,leads,last_run) VALUES(?,?,?,1,?,?)
            ON CONFLICT(profile,platform,keyword) DO UPDATE SET runs=runs+1, leads=leads+excluded.leads,
            last_run=excluded.last_run""", (profile, platform, keyword, leads, int(time.time())))


def keyword_history(platform, profile):
    """只看這一份客戶說明書的記錄。返回 (有效詞, 無效詞)。"""
    with conn() as c:
        rows = c.execute("SELECT keyword,runs,leads FROM keywords WHERE platform=? AND profile=? "
                         "ORDER BY leads*1.0/runs DESC", (platform, profile)).fetchall()
    good = [r["keyword"] for r in rows if r["leads"] > 0]
    bad = [r["keyword"] for r in rows if r["leads"] == 0]
    return good, bad


def keyword_table(profile):
    with conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM keywords WHERE profile=? ORDER BY leads DESC, last_run DESC LIMIT 200", (profile,))]


def clear_bad_keywords(profile):
    with conn() as c:
        c.execute("DELETE FROM keywords WHERE leads=0 AND profile=?", (profile,))


def clear_old_profiles(profile):
    """刪除其他（舊）說明書的搜索詞和學習例子。"""
    with conn() as c:
        a = c.execute("DELETE FROM keywords WHERE profile<>?", (profile,)).rowcount
        b = c.execute("DELETE FROM feedback WHERE profile<>?", (profile,)).rowcount
    return a, b


def _lead_filter(status, profile, q):
    where, args = ["l.status=?"], [status]
    if profile == "__none__":
        where.append("(l.profile IS NULL OR l.profile NOT IN (SELECT id FROM profiles))")
    elif profile:
        where.append("l.profile=?")
        args.append(profile)
    if q:
        where.append("(l.nickname LIKE ? OR l.content LIKE ? OR l.reason LIKE ?)")
        args += [f"%{q}%"] * 3
    return " AND ".join(where), args


def leads_page(status, profile=None, q="", sort="score", page=1, size=20):
    """分頁取客戶，篩選都在資料庫裡做，記錄再多也快。"""
    where, args = _lead_filter(status, profile, q)
    order = {"score": "COALESCE(l.score,-1) DESC, l.comment_time DESC",
             "new": "l.comment_time DESC",
             "found": "l.created_at DESC, l.id DESC"}.get(sort, "COALESCE(l.score,-1) DESC")
    with conn() as c:
        total = c.execute(f"SELECT COUNT(*) FROM leads l WHERE {where}", args).fetchone()[0]
        rows = c.execute(f"""SELECT l.*, p.name AS profile_name FROM leads l
            LEFT JOIN profiles p ON p.id=l.profile WHERE {where} ORDER BY {order}
            LIMIT ? OFFSET ?""", args + [size, (max(1, page) - 1) * size]).fetchall()
    return total, [dict(r) for r in rows]


def lead_groups(status):
    """每個畫像有多少人（給左邊列表用）。"""
    with conn() as c:
        rows = c.execute("""SELECT p.id, p.name, COUNT(l.id) n, MAX(l.created_at) last
            FROM leads l JOIN profiles p ON p.id=l.profile WHERE l.status=?
            GROUP BY p.id ORDER BY last DESC""", (status,)).fetchall()
        none = c.execute("""SELECT COUNT(*) FROM leads l WHERE l.status=? AND
            (l.profile IS NULL OR l.profile NOT IN (SELECT id FROM profiles))""", (status,)).fetchone()[0]
        total = c.execute("SELECT COUNT(*) FROM leads WHERE status=?", (status,)).fetchone()[0]
    groups = [{"id": r["id"], "name": r["name"], "n": r["n"]} for r in rows]
    if none:
        groups.append({"id": "__none__", "name": "舊資料（未記錄畫像）", "n": none})
    return total, groups


def leads_for_export(status, profile=None, q="", ids=None):
    """匯出用：不分頁，取出符合條件的全部客戶。"""
    where, args = _lead_filter(status, profile, q)
    if ids:
        where += f" AND l.id IN ({','.join('?' * len(ids))})"
        args += list(ids)
    with conn() as c:
        rows = c.execute(f"""SELECT l.*, p.name AS profile_name FROM leads l
            LEFT JOIN profiles p ON p.id=l.profile WHERE {where}
            ORDER BY p.name, COALESCE(l.score,-1) DESC""", args).fetchall()
    return [dict(r) for r in rows]


def _jkey(platform, comment_id):
    return hashlib.sha1(f"{platform}:{comment_id}".encode()).hexdigest()


def is_judged(platform, comment_id):
    with conn() as c:
        return c.execute("SELECT 1 FROM judged WHERE key=?", (_jkey(platform, comment_id),)).fetchone() is not None


def mark_judged(platform, comment_ids):
    now = int(time.time())
    with conn() as c:
        c.executemany("INSERT OR IGNORE INTO judged VALUES(?,?)",
                      [(_jkey(platform, i), now) for i in comment_ids])


def clear_judged():
    with conn() as c:
        c.execute("DELETE FROM judged")
