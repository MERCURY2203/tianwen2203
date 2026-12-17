"""AI 把關：用 DeepSeek 理解視頻/筆記的主題和評論的意思，只留下真正可能是客戶的人。"""
import json, requests

API = "https://api.deepseek.com/chat/completions"

RULES = """判斷標準（必須嚴格）：
- 只有評論者「本人」明確表現出相關需求、困擾、詢問價格/地點/推薦、或打算購買時，才算潛在客戶
- 必須結合視頻/筆記主題理解評論的真實意思，注意反話、玩笑、網絡用語
- 以下一律不算：廣告、同行或商家引流、機器人灌水、單純誇讚或表情、跟主題無關的閒聊、只是幫別人@的人
- 拿不準的時候判為不符合，寧缺毋濫"""


def _ask(api_key, model, prompt):
    r = requests.post(API, timeout=90, headers={"Authorization": f"Bearer {api_key}"},
                      json={"model": model, "temperature": 0,
                            "response_format": {"type": "json_object"},
                            "messages": [{"role": "user", "content": prompt}]})
    r.raise_for_status()
    return json.loads(r.json()["choices"][0]["message"]["content"])


def judge_posts(posts, desc, api_key, model, log):
    """返回跟目標客戶相關的視頻/筆記。"""
    if not posts:
        return []
    lines = "\n".join(f"{i}. {p['title'] or '（無標題）'}" for i, p in enumerate(posts))
    prompt = (f"我的目標客戶：{desc}\n\n以下是搜索到的視頻/筆記標題和文案。"
              f"請判斷哪些內容的評論區「很可能」有我的目標客戶。內容主題無關、"
              f"或明顯是廣告的不要選。\n{lines}\n\n"
              '只輸出 JSON：{"keep":[編號,...]}')
    try:
        keep = set(int(i) for i in _ask(api_key, model, prompt).get("keep", []))
        return [p for i, p in enumerate(posts) if i in keep]
    except Exception as e:
        log(f"AI 判斷視頻相關性失敗，改為全部查看：{e}")
        return posts


def judge_comments(comments, post_title, desc, api_key, model, log):
    """返回 [(評論, 分數, 理由, 開場白)]，只包含符合條件的。"""
    out = []
    for s in range(0, len(comments), 15):
        batch = comments[s:s + 15]
        lines = "\n".join(f"{i}. {c['content']}" for i, c in enumerate(batch))
        prompt = (f"我的目標客戶：{desc}\n\n這些評論來自一個視頻/筆記，主題是：{post_title or '（無標題）'}\n\n"
                  f"{RULES}\n\n評論：\n{lines}\n\n"
                  '逐條判斷，只輸出 JSON：{"results":[{"i":編號,"match":true或false,'
                  '"score":0到100的把握程度,"reason":"一句話說明這人想要什麼",'
                  '"opener":"如果match，寫一句自然、針對他評論內容、不硬推銷的開場白"}]}')
        try:
            for x in _ask(api_key, model, prompt).get("results", []):
                i = int(x.get("i", -1))
                if 0 <= i < len(batch) and x.get("match") is True:
                    out.append((batch[i], int(x.get("score", 0)),
                                str(x.get("reason", "")), str(x.get("opener", ""))))
        except Exception as e:
            log(f"AI 判斷評論失敗，這一批跳過：{e}")
    return out
