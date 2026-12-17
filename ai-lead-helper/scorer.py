"""AI 部分：規劃搜索詞、挑選視頻、理解評論。用 DeepSeek。"""
import json, requests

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

def plan_keywords(ai, platform_name, regions, seeds, good, bad, log):
    """理解客戶描述，按層次規劃搜索詞。good/bad 是以前跑過的有效/無效詞。"""
    region_txt = "、".join(regions) if regions else "不限"
    prompt = f"""你是做社交平台獲客的專家。我要在「{platform_name}」上，通過搜索找到相關視頻/筆記，再從評論區找潛在客戶。

我對目標客戶的描述（請理解意思，不要照抄原句）：
{ai['desc']}

目標地區：{region_txt}
我自己想到的詞：{('、'.join(seeds)) or '無'}
以前驗證過有效的詞：{('、'.join(good)) or '無'}
以前驗證過無效的詞（不要再用，也不要用意思幾乎一樣的）：{('、'.join(bad)) or '無'}

請先想清楚：這些客戶是什麼人、在什麼處境下、遇到什麼問題時會去刷相關內容並在評論區留言。
然後規劃搜索詞，像真實用戶在平台搜索框裡會打的那樣，短（2–10 個字）、口語化。按這幾類各想幾個：
1. 痛點詞：他們遇到的問題、困擾
2. 求助/決策詞：求推薦、哪家好、多少錢、避坑、測評、對比
3. 場景詞、人群詞
4. 品類詞、競品或同行常用的說法
如果目標地區不是「不限」，其中一部分詞要自然地帶上地名（省或主要城市）。
把最可能找到客戶的排在前面。

只輸出 JSON：{{"thinking":"一兩句話說明你對客戶的理解","keywords":[{{"kw":"搜索詞","type":"痛點/求助/場景/品類"}}]}}，共 15–20 個。"""
    try:
        d = _ask(ai, prompt, temperature=0.5)
        if d.get("thinking"):
            log("AI 對客戶的理解：" + str(d["thinking"])[:150])
        kws = [x.get("kw") if isinstance(x, dict) else x for x in d.get("keywords", [])]
        return _clean_words(kws, set(bad), 20)
    except Exception as e:
        log(f"AI 規劃搜索詞失敗：{e}")
        return []


def pick_suggestions(ai, suggestions, used, log):
    """從平台的聯想詞裡挑出跟客戶相關的。"""
    cands = _clean_words(suggestions, used, 40)
    if not cands:
        return []
    prompt = (f"目標客戶：{ai['desc']}\n\n以下是平台搜索框給出的聯想詞（真實用戶常搜的說法）：\n"
              + "\n".join(cands) +
              "\n\n挑出搜索後「評論區很可能有這類客戶」的詞，最多 5 個，無關的不要。"
              '只輸出 JSON：{"keep":["詞",...]}')
    try:
        return _clean_words(_ask(ai, prompt).get("keep", []), used, 5)
    except Exception as e:
        log(f"AI 挑選聯想詞失敗：{e}")
        return []


def learn_keywords(ai, lead_texts, used, log):
    """看已找到的客戶原話，想出新的搜索詞。"""
    if not lead_texts:
        return []
    prompt = (f"目標客戶：{ai['desc']}\n\n以下是已經找到的真實潛在客戶的評論原話：\n"
              + "\n".join(f"- {t[:80]}" for t in lead_texts[:15]) +
              "\n\n已經搜過的詞：" + "、".join(list(used)[:60]) +
              "\n\n參考這些人的用詞和處境，想出 5 個新的、沒搜過的搜索詞，能找到更多同類的人。"
              '只輸出 JSON：{"keywords":["詞",...]}')
    try:
        return _clean_words(_ask(ai, prompt, temperature=0.5).get("keywords", []), used, 5)
    except Exception as e:
        log(f"AI 學習新搜索詞失敗：{e}")
        return []


# ---------------- 視頻和評論 ----------------

def judge_posts(ai, posts, regions, log):
    """返回值得打開的視頻/筆記（已按可能性排序）。"""
    if not posts:
        return []
    region_txt = "、".join(regions) if regions else "不限"
    lines = []
    for i, p in enumerate(posts):
        extra = []
        if p.get("comments") is not None:
            extra.append(f"評論{p['comments']}條")
        if p.get("place"):
            extra.append(f"定位:{p['place']}")
        lines.append(f"{i}. {p['title'] or '（無標題）'}" + (f"（{'，'.join(extra)}）" if extra else ""))
    prompt = (f"目標客戶：{ai['desc']}\n目標地區：{region_txt}\n\n以下是搜索到的視頻/筆記：\n"
              + "\n".join(lines) +
              "\n\n挑出評論區「很可能」有這類客戶的內容，按可能性從高到低排列。"
              "主題無關的、明顯是廣告的、有定位但明顯不在目標地區的，都不要選。"
              '只輸出 JSON：{"keep":[編號,...]}')
    try:
        keep = [int(i) for i in _ask(ai, prompt).get("keep", [])]
        return [posts[i] for i in keep if 0 <= i < len(posts)]
    except Exception as e:
        log(f"AI 判斷視頻相關性失敗，改為全部查看：{e}")
        return posts


def _cat_rule(ai):
    cats = ai.get("categories") or []
    if not cats:
        return ""
    return ("客戶類型只能從這些裡選一個（意思最接近的）：" + "、".join(cats) +
            "。都不像就填「其他」。\n")


def _examples(ai):
    good, bad = ai.get("examples") or ([], [])
    t = ""
    if good:
        t += "以下是我確認過的【好客戶】評論例子，判斷時參考：\n" + "\n".join(f"- {x[:80]}" for x in good) + "\n"
    if bad:
        t += "以下是我確認過的【不是客戶】的評論例子，類似的要排除：\n" + "\n".join(f"- {x[:80]}" for x in bad) + "\n"
    return t


def judge_comments(ai, comments, post_title):
    """返回 [(評論, 分數, 理由, 開場白, 類型)]，只包含符合條件的。出錯時拋出異常。"""
    out = []
    for s in range(0, len(comments), 15):
        batch = comments[s:s + 15]
        lines = "\n".join(f"{i}. {c['content']}" for i, c in enumerate(batch))
        prompt = (f"我的目標客戶（說明書）：\n{ai['desc']}\n\n這些評論來自一個視頻/筆記，主題是：{post_title or '（無標題）'}\n\n"
                  f"{RULES}\n\n{_examples(ai)}{_cat_rule(ai)}\n評論：\n{lines}\n\n"
                  '逐條判斷，只輸出 JSON：{"results":[{"i":編號,"match":true或false,'
                  '"score":0到100的把握程度,"category":"客戶類型","reason":"一句話說明這人想要什麼",'
                  '"opener":"如果match，寫一句自然、針對他評論內容、不硬推銷的開場白"}]}')
        d = _ask(ai, prompt)
        for x in d.get("results", []):
            i = int(x.get("i", -1))
            if 0 <= i < len(batch) and x.get("match") is True:
                out.append((batch[i], int(x.get("score", 0)), str(x.get("reason", "")),
                            str(x.get("opener", "")), _fix_cat(ai, x.get("category"))))
    return out


def _fix_cat(ai, cat):
    cats = ai.get("categories") or []
    cat = str(cat or "").strip()
    if not cats:
        return cat or "其他"
    if cat in cats:
        return cat
    for c in cats:  # AI 寫得稍有不同時，對回最接近的
        if c in cat or cat in c:
            return c
    return "其他"


def classify(ai, leads):
    """給已有的客戶補上類型。返回 [(id, 類型)]。"""
    out = []
    for s in range(0, len(leads), 20):
        batch = leads[s:s + 20]
        lines = "\n".join(f"{i}. {l['content'][:100]}（AI 之前的判斷：{l.get('reason') or ''}）"
                           for i, l in enumerate(batch))
        prompt = (f"我的目標客戶說明書：\n{ai['desc']}\n\n{_cat_rule(ai)}\n以下是已經找到的客戶評論：\n{lines}\n\n"
                  '給每條歸類，只輸出 JSON：{"results":[{"i":編號,"category":"類型"}]}')
        d = _ask(ai, prompt)
        for x in d.get("results", []):
            i = int(x.get("i", -1))
            if 0 <= i < len(batch):
                out.append((batch[i]["id"], _fix_cat(ai, x.get("category"))))
    return out


def polish(ai, text):
    """把大白話整理成結構化的客戶說明書。"""
    prompt = f"""你是做社交平台評論區獲客的專家。用戶用大白話描述了他想找什麼客戶，請整理成一份清楚、具體、
可以直接給 AI 篩選評論用的「客戶說明書」。

要求：
- 理解他的意思並補全合理的細節，但不要編造他的產品功能、價格等事實；不確定的地方放進「建議補充」
- 「常說的話」要寫成真實評論區口吻的例句（8–12 句）
- 「客戶類型」分 3–6 類，每類一個 2–6 字的短名稱，以及怎麼認出這類人
- 「要排除的人」要具體
- 用繁體中文

用戶的描述：
{text}

只輸出 JSON：
{{"template":"完整的說明書文字，用以下標題分段：【我賣什麼】【目標客戶】【他們的處境和痛點】【他們在評論區常說的話】【客戶類型】【要排除的人】【其他條件】",
"categories":["類型名稱1","類型名稱2"],
"suggestions":["建議用戶補充的資訊1","..."]}}"""
    d = _ask(ai, prompt, temperature=0.4, timeout=120)
    return {"template": str(d.get("template", "")).strip(),
            "categories": [str(c).strip() for c in d.get("categories", []) if str(c).strip()][:8],
            "suggestions": [str(x) for x in d.get("suggestions", [])][:6]}
