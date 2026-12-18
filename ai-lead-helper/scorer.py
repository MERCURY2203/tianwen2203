"""AI 部分：規劃搜索詞、挑選視頻、理解評論。用 DeepSeek。"""
import json, requests
from i18n import T, ai_lang_name, current

API = "https://api.deepseek.com/chat/completions"

RULES = """判斷標準（必須嚴格）：
- 只有評論者「本人」明確表現出相關需求、困擾、詢問價格/地點/推薦、或打算購買時，才算潛在客戶
- 必須結合視頻/筆記主題理解評論的真實意思，注意反話、玩笑、網絡用語
- 以下一律不算：廣告、同行或商家引流、機器人灌水、單純誇讚或表情、跟主題無關的閒聊、只是幫別人@的人
- 拿不準的時候判為不符合，寧缺毋濫"""


def _ask(ai, prompt, temperature=0, timeout=90):
    r = requests.post(API, timeout=timeout, headers={"Authorization": f"Bearer {ai['key']}"},
                      json={"model": ai["model"], "temperature": temperature,
                            "response_format": {"type": "json_object"},
                            "messages": [{"role": "user", "content": prompt}]})
    r.raise_for_status()
    return json.loads(r.json()["choices"][0]["message"]["content"])


def _clean_words(words, used, limit):
    out = []
    for w in words or []:
        w = str(w).strip().strip("#").strip()
        if 1 < len(w) <= 20 and w not in used and w not in out:
            out.append(w)
    return out[:limit]


# ---------------- 搜索詞 ----------------

def extract_anchor(ai, log):
    """從客戶說明書提取「錨點」：核心詞和排除主題。之後所有新搜索詞都要對照它，避免越搜越偏。"""
    prompt = f"""以下是我的客戶說明書：
{ai['desc']}

請提取：
- core：說明這門生意的核心詞 4–8 個（產品/服務本身、它解決的問題、目標人群），簡體中文、每個 2–6 字
- exclude：容易被誤搜到、但其實無關的相鄰主題 3–6 個（例如同一個詞的另一種意思、只是看熱鬧的娛樂內容、同行教程）
- summary：一句話說清楚「誰、在什麼處境下、需要什麼」，用{ai_lang_name()}寫
只輸出 JSON：{{"core":[...],"exclude":[...],"summary":"..."}}"""
    try:
        d = _ask(ai, prompt)
        anchor = {"core": _clean_words(d.get("core"), set(), 8),
                  "exclude": _clean_words(d.get("exclude"), set(), 6),
                  "summary": str(d.get("summary", ""))[:120]}
        if anchor["summary"]:
            log(T("AI 對客戶的理解：") + anchor["summary"])
        if anchor["core"]:
            log(T("核心詞：") + "、".join(anchor["core"]) + ("　" + T("排除：") + "、".join(anchor["exclude"]) if anchor["exclude"] else ""))
        return anchor
    except Exception as e:
        log(T("AI 提取核心詞失敗：{err}", err=e))
        return {"core": [], "exclude": [], "summary": ""}


def _anchor_txt(ai):
    a = ai.get("anchor") or {}
    t = ""
    if a.get("core"):
        t += "核心詞（搜索詞必須圍繞這些）：" + "、".join(a["core"]) + "\n"
    if a.get("exclude"):
        t += "排除主題（碰到這些意思的詞一律不要）：" + "、".join(a["exclude"]) + "\n"
    return t


def gate_keywords(ai, words, log, min_score=75):
    """相關度閘門：每個候選詞都跟「客戶說明書」核對（不是跟上一個詞比），分數夠高才准搜。
    返回 [(詞, 分數)]，按分數從高到低。"""
    words = [w for w in dict.fromkeys(words) if w]
    if not words:
        return []
    prompt = (f"客戶說明書：\n{ai['desc']}\n\n{_anchor_txt(ai)}\n"
              "以下是候選的抖音/小紅書搜索詞。請想像用這個詞搜索後，排在前面的視頻和它的評論區："
              "評論區裡會有多少「說明書描述的那種客戶」？按 0–100 打分：\n"
              "- 90+：搜出來的內容幾乎都是這門生意的主題，評論區很可能有人問價格、求推薦\n"
              "- 70–89：大部分相關\n"
              "- 40–69：只是沾邊，或詞太大太泛（例如只有一個大類詞），搜出來雜亂\n"
              "- 0–39：跑題、屬於排除主題、或是同一個字的另一種意思\n\n"
              + "\n".join(f"{i}. {w}" for i, w in enumerate(words)) +
              '\n\n只輸出 JSON：{"scores":[{"i":編號,"score":分數}]}')
    try:
        d = _ask(ai, prompt)
        sc = {int(x.get("i", -1)): int(x.get("score", 0)) for x in d.get("scores", [])}
        kept = sorted(((w, sc.get(i, 0)) for i, w in enumerate(words) if sc.get(i, 0) >= min_score),
                      key=lambda x: -x[1])
        dropped = [w for i, w in enumerate(words) if sc.get(i, 0) < min_score]
        if dropped:
            log("    " + T("相關度不夠、不搜：") + "、".join(dropped[:12]))
        return kept
    except Exception as e:
        log(T("AI 核對搜索詞失敗，這批詞不使用：{err}", err=e))
        return []


def plan_keywords(ai, platform_name, regions, seeds, good, bad, log):
    """理解客戶描述，按抖音/小紅書用戶真實的搜索場景規劃搜索詞。good/bad 是以前跑過的有效/無效詞。"""
    region_txt = "、".join(regions) if regions else "不限"
    prompt = f"""你是做社交平台評論區獲客的專家。我要在「{platform_name}」上搜索視頻/筆記，再從評論區找潛在客戶。

客戶說明書（理解意思，不要照抄原句）：
{ai['desc']}

{_anchor_txt(ai)}目標地區：{region_txt}
我自己想到的詞：{('、'.join(seeds)) or '無'}
以前驗證過有效的詞：{('、'.join(good)) or '無'}
以前驗證過無效的詞（不要再用，也不要用意思幾乎一樣的）：{('、'.join(bad)) or '無'}

平台用戶搜索有幾種典型場景，請按場景規劃，每類 3–5 個：
1. 問題詞（搜問題）：客戶遇到困擾時會搜的問題，例如「XX 怎麼辦」「XX 有用嗎」
2. 決策詞（搜商品／服務）：準備花錢時會搜的，例如「XX 多少錢」「XX 哪家好」「XX 推薦」「XX 避坑」「XX 測評」
3. 場景／人群詞：帶上具體人群或使用場景，例如「上班族 XX」「新手 XX」
4. 地域詞：目標地區不是「不限」時，用「城市或區域＋核心詞＋服務」的組合
5. 品牌／競品詞：同行、替代方案的常用叫法

要求：
- 每個詞都必須明顯圍繞核心詞，看到詞就知道是這門生意的主題；不要只寫一個寬泛的大類詞
- 以 3–8 個字的中長尾詞為主，口語化，像真實用戶在搜索框裡打的
- 碰到排除主題的意思一律不要
- 最可能找到客戶的排在前面

搜索詞一定用簡體中文；"thinking" 用{ai_lang_name()}寫。
只輸出 JSON：{{"thinking":"一兩句話說明你對客戶的理解","keywords":[{{"kw":"搜索詞","type":"問題/決策/場景/地域/品牌"}}]}}，共 15–20 個。"""
    try:
        d = _ask(ai, prompt, temperature=0.4)
        kws = [x.get("kw") if isinstance(x, dict) else x for x in d.get("keywords", [])]
        return _clean_words(kws, set(bad), 20)
    except Exception as e:
        log(T("AI 規劃搜索詞失敗：{err}", err=e))
        return []


def pick_suggestions(ai, suggestions, used, log):
    """從平台的聯想詞裡挑出跟客戶相關的。"""
    cands = _clean_words(suggestions, used, 40)
    if not cands:
        return []
    prompt = (f"目標客戶：{ai['desc']}\n{_anchor_txt(ai)}\n以下是平台搜索框給出的聯想詞（真實用戶常搜的說法）：\n"
              + "\n".join(cands) +
              "\n\n挑出搜索後「評論區很可能有這類客戶」的詞，最多 5 個，無關的不要。"
              '只輸出 JSON：{"keep":["詞",...]}')
    try:
        return _clean_words(_ask(ai, prompt).get("keep", []), used, 5)
    except Exception as e:
        log(T("AI 挑選聯想詞失敗：{err}", err=e))
        return []


def learn_keywords(ai, lead_texts, used, log):
    """看已找到的客戶原話，想出新的搜索詞。"""
    if not lead_texts:
        return []
    prompt = (f"目標客戶：{ai['desc']}\n{_anchor_txt(ai)}\n以下是已經找到的真實潛在客戶的評論原話：\n"
              + "\n".join(f"- {t[:80]}" for t in lead_texts[:15]) +
              "\n\n已經搜過的詞：" + "、".join(list(used)[:60]) +
              "\n\n參考這些人的用詞和處境，想出 5 個新的、沒搜過的搜索詞，能找到更多同類的人。"
              "新詞必須圍繞核心詞，不能借題發揮到別的主題。"
              '只輸出 JSON：{"keywords":["詞",...]}')
    try:
        return _clean_words(_ask(ai, prompt, temperature=0.5).get("keywords", []), used, 5)
    except Exception as e:
        log(T("AI 學習新搜索詞失敗：{err}", err=e))
        return []


# ---------------- 視頻和評論 ----------------

def _short(p):
    """標題太短，打開前看不出內容（小紅書文字帖常見）。"""
    return len((p.get("title") or "").strip()) < 8


def judge_posts(ai, posts, regions, log):
    """返回值得打開的視頻/筆記（已按可能性排序）。
    標題太短、AI 判斷不了的帖子不會被丟掉，會穿插排在前面，打開後再看正文。"""
    if not posts:
        return []
    region_txt = "、".join(regions) if regions else "不限"
    lines = []
    for i, p in enumerate(posts):
        extra = ["圖文帖" if p.get("kind") == "text" else "視頻帖"]
        if p.get("comments") is not None:
            extra.append(f"評論{p['comments']}條")
        if p.get("place"):
            extra.append(f"定位:{p['place']}")
        lines.append(f"{i}. {p['title'] or '（無標題）'}（{'，'.join(extra)}）")
    prompt = (f"目標客戶：{ai['desc']}\n目標地區：{region_txt}\n\n以下是搜索到的視頻/筆記（只有標題，正文要打開才看得到）：\n"
              + "\n".join(lines) +
              "\n\n分三類：\n"
              "- keep：評論區「很可能」有這類客戶的，按可能性從高到低排\n"
              "- unsure：標題太短、沒有標題、看不出內容的（圖文帖常見），不要因為資訊不足就排除，放這裡\n"
              "- 其他（主題明顯無關、明顯是廣告、有定位但明顯不在目標地區的）不用列出\n"
              '只輸出 JSON：{"keep":[編號,...],"unsure":[編號,...]}')
    try:
        d = _ask(ai, prompt)
        keep = [int(i) for i in d.get("keep", []) if 0 <= int(i) < len(posts)]
        unsure = [int(i) for i in d.get("unsure", []) if 0 <= int(i) < len(posts) and int(i) not in keep]
    except Exception as e:
        log(T("AI 判斷視頻相關性失敗，改為全部查看：{err}", err=e))
        return posts
    # 保險：標題太短的帖子，AI 沒明確選的，也當作「不確定」
    for i, p in enumerate(posts):
        if _short(p) and i not in keep and i not in unsure:
            unsure.append(i)
    # 穿插：每 2 個「很可能」後面放 1 個「不確定」，讓沒標題的文字帖也有機會被打開
    order, u = [], list(unsure)
    for n, i in enumerate(keep, 1):
        order.append(i)
        if n % 2 == 0 and u:
            order.append(u.pop(0))
    order += u
    return [posts[i] for i in order]


def _examples(ai):
    good, bad = ai.get("examples") or ([], [])
    t = ""
    if good:
        t += "以下是我確認過的【好客戶】評論例子，判斷時參考：\n" + "\n".join(f"- {x[:80]}" for x in good) + "\n"
    if bad:
        t += "以下是我確認過的【不是客戶】的評論例子，類似的要排除：\n" + "\n".join(f"- {x[:80]}" for x in bad) + "\n"
    return t


def _opener_lang(ai):
    if ai.get("opener_lang") == "ui":
        return f"用{ai_lang_name()}寫"
    return "用評論者本人使用的語言寫（他用中文就用中文，用英語就用英語）"


def judge_comments(ai, comments, post_title):
    """返回 [(評論, 分數, 理由, 開場白)]，只包含符合條件的。出錯時拋出異常。"""
    out = []
    for s in range(0, len(comments), 30):
        batch = comments[s:s + 30]
        lines = "\n".join(f"{i}. {c['content']}" for i, c in enumerate(batch))
        prompt = (f"我的目標客戶（說明書）：\n{ai['desc']}\n\n這些評論來自一個視頻/筆記，主題是：{post_title or '（無標題）'}\n\n"
                  f"{RULES}\n\n{_examples(ai)}\n評論：\n{lines}\n\n"
                  '逐條判斷，只輸出 JSON：{"results":[{"i":編號,"match":true或false,'
                  '"score":0到100的把握程度,"reason":"一句話說明這人想要什麼",'
                  '"opener":"如果match，寫一句自然、針對他評論內容、不硬推銷的開場白"}]}\n'
                  f'語言要求："reason" 用{ai_lang_name()}寫；"opener" {_opener_lang(ai)}。')
        d = _ask(ai, prompt)
        for x in d.get("results", []):
            i = int(x.get("i", -1))
            if 0 <= i < len(batch) and x.get("match") is True:
                out.append((batch[i], int(x.get("score", 0)), str(x.get("reason", "")),
                            str(x.get("opener", ""))))
    return out


def polish(ai, text):
    """把大白話整理成結構化的客戶說明書。"""
    prompt = f"""你是做社交平台評論區獲客的專家。用戶用大白話描述了他想找什麼客戶，請整理成一份清楚、具體、
可以直接給 AI 篩選評論用的「客戶說明書」。

要求：
- 理解他的意思並補全合理的細節，但不要編造他的產品功能、價格等事實；不確定的地方放進「建議補充」
- 「常說的話」要寫成真實評論區口吻的例句（8–12 句）
- 另外給這份畫像起一個 4–10 字的短名稱，方便用戶區分不同畫像找到的客戶
- 「要排除的人」要具體
- 用{ai_lang_name()}寫（說明書裡引用的評論例句可以保留中文原話）

用戶的描述：
{text}

只輸出 JSON：
{{"template":"完整的說明書文字，用以下標題分段：【我賣什麼】【目標客戶】【他們的處境和痛點】【他們在評論區常說的話】【要排除的人】【其他條件】（標題也用{ai_lang_name()}）",
"name":"畫像短名稱",
"suggestions":["建議用戶補充的資訊1","..."]}}"""
    d = _ask(ai, prompt, temperature=0.4, timeout=120)
    return {"template": str(d.get("template", "")).strip(),
            "name": str(d.get("name", "")).strip()[:20],
            "suggestions": [str(x) for x in d.get("suggestions", [])][:6]}
