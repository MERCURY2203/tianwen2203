"""多語言：繁中（原文）、簡中（自動轉換）、英語、日語。
程序裡所有給人看的文字都用繁中原文當「鑰匙」，這裡查對應的翻譯。"""
import re

LANGS = {"zh-Hant": "繁體中文", "zh-Hans": "简体中文", "en": "English", "ja": "日本語"}
AI_LANG = {"zh-Hant": "繁體中文", "zh-Hans": "簡體中文", "en": "英語", "ja": "日語"}
_lang = "zh-Hant"


def set_lang(lang):
    global _lang
    _lang = lang if lang in LANGS else "zh-Hant"


def current():
    return _lang


def ai_lang_name():
    """告訴 AI 用什麼語言寫。"""
    return AI_LANG[_lang]


def _to_hans(s):
    try:
        import zhconv
        return zhconv.convert(s, "zh-cn")
    except Exception:
        return s


def T(s, **kw):
    lang = _lang
    if lang == "zh-Hans":
        out = _to_hans(s)
    elif lang in ("en", "ja"):
        pair = TR.get(s)
        out = pair[0 if lang == "en" else 1] if pair else s
    else:
        out = s
    if kw:
        try:
            return out.format(**kw)
        except (KeyError, IndexError, ValueError):
            return s.format(**kw)
    return out


def translate_html(html, lang):
    """把界面頁面整頁翻譯好再送給瀏覽器。"""
    if lang == "zh-Hans":
        return _to_hans(html).replace('<html lang="zh-Hant">', '<html lang="zh-Hans">')
    if lang not in ("en", "ja"):
        return html
    i = 0 if lang == "en" else 1
    for k in sorted(UI, key=len, reverse=True):
        html = html.replace(k, UI[k][i])
    html = html.replace('<html lang="zh-Hant">', f'<html lang="{lang}">')
    return html


# ---------------- 程序訊息（運行記錄、錯誤提示、Excel）----------------
# 鑰匙: (English, 日本語)
TR = {
    # 平台與篩選
    "抖音": ("Douyin", "Douyin"),
    "小紅書": ("Xiaohongshu", "小紅書"),
    "一天内": ("Past day", "1日以内"),
    "一周内": ("Past week", "1週間以内"),
    "半年内": ("Past 6 months", "半年以内"),
    "最多评论": ("Most comments", "コメント数順"),
    "同城": ("Same city", "同じ都市"),
    # 瀏覽器
    "正在打開瀏覽器…": ("Opening the browser…", "ブラウザを起動しています…"),
    "找不到可用的 Edge 瀏覽器，正在下載程序自帶的瀏覽器（只需要一次，約 150MB，請稍等幾分鐘）…":
        ("Edge was not found. Downloading the built-in browser (one time only, about 150 MB, may take a few minutes)…",
         "Edge が見つからないため、内蔵ブラウザをダウンロードしています（初回のみ・約 150MB、数分かかります）…"),
    "瀏覽器下載失敗，請檢查網絡後再試。詳細：": ("Browser download failed. Check your network and try again. Details: ",
                                    "ブラウザのダウンロードに失敗しました。ネットワークを確認して再試行してください。詳細："),
    "瀏覽器下載完成。": ("Browser downloaded.", "ブラウザのダウンロードが完了しました。"),
    "上一次打開的瀏覽器視窗還沒關閉，請先把它關掉再試。":
        ("The browser window from last time is still open. Please close it and try again.",
         "前回開いたブラウザがまだ開いています。閉じてから再試行してください。"),
    "打不開瀏覽器：": ("Could not open the browser: ", "ブラウザを開けません："),
    "已打開{name}，請在瀏覽器裡登入（建議用小號）。登入完成後直接關閉瀏覽器視窗，或按「停止」。":
        ("{name} is open. Please log in in the browser (a secondary account is recommended). When done, close the browser window or press Stop.",
         "{name} を開きました。ブラウザでログインしてください（サブアカウント推奨）。完了したらブラウザを閉じるか「停止」を押してください。"),
    "登入狀態已保存。現在可以按「開始找客戶」。": ("Login saved. You can now press Find customers.",
                                     "ログイン状態を保存しました。「顧客を探す」を押せます。"),
    "瀏覽器視窗被關閉，已停止。": ("The browser window was closed. Stopped.", "ブラウザが閉じられたため停止しました。"),
    # 搜索過程
    "AI 正在理解你的客戶描述，規劃搜索詞…": ("AI is reading your customer profile and planning search terms…",
                               "AI が顧客プロフィールを読み、検索ワードを計画しています…"),
    "AI 對客戶的理解：": ("AI’s understanding of your customers: ", "AI の顧客理解："),
    "跳過以前驗證無效的詞 {n} 個。": ("Skipping {n} search terms that found nobody before.", "以前成果がなかった {n} 個の検索ワードをスキップします。"),
    "沒有可用的搜索詞。請檢查 API Key，或在「關鍵詞」欄自己填幾個。":
        ("No search terms available. Check your API key, or type a few keywords yourself.",
         "使える検索ワードがありません。API キーを確認するか、キーワードを入力してください。"),
    "搜索詞計劃（{n} 個）：": ("Search plan ({n} terms): ", "検索計画（{n} 個）："),
    "【{i}】搜索「{kw}」": ("[{i}] Searching “{kw}”", "【{i}】「{kw}」を検索"),
    "搜索頁打開太慢（{err}），繼續讀取已加載內容": ("Search page is slow ({err}); continuing with what has loaded",
                                      "検索ページの読み込みが遅いため（{err}）、読み込み済みの内容で続行します"),
    "已套用小紅書篩選：": ("Xiaohongshu filters applied: ", "小紅書のフィルターを適用："),
    "沒點到小紅書的篩選按鈕（可能改版），改用天數在程序裡過濾":
        ("Could not click Xiaohongshu’s filter (the site may have changed); filtering by days inside the program instead",
         "小紅書のフィルターを押せませんでした（仕様変更の可能性）。日数でプログラム側で絞り込みます"),
    "已套用抖音篩選：發佈時間{label}": ("Douyin filter applied: posted {label}", "Douyin のフィルターを適用：投稿日 {label}"),
    "抖音的時間篩選可能沒生效，改用天數在程序裡過濾": ("Douyin’s date filter may not have worked; filtering by days inside the program instead",
                                   "Douyin の日付フィルターが効いていない可能性があります。日数でプログラム側で絞り込みます"),
    "沒有合適的內容（{old} 個太舊、{few} 個評論太少），換下一個詞":
        ("No suitable posts ({old} too old, {few} with too few comments). Trying the next term",
         "適した投稿がありません（古い {old} 件、コメントが少ない {few} 件）。次のワードへ"),
    "搜到 {n} 個，排除太舊 {old}、評論太少 {few}，AI 認為 {k} 個值得看":
        ("Found {n}; excluded {old} too old and {few} with few comments; AI picked {k} worth opening",
         "{n} 件ヒット。古い {old} 件・コメントが少ない {few} 件を除外し、AI が {k} 件を選びました"),
    "都跟你的客戶無關，換下一個詞": ("None are relevant to your customers. Trying the next term", "顧客と関係ある投稿がありません。次のワードへ"),
    "畫面上讀到 {dom} 個、後台數據讀到 {api} 個帖子": ("Posts found: {dom} read from the screen, {api} from loaded data",
                                       "画面から {dom} 件、読み込みデータから {api} 件の投稿を取得"),
    "後台數據讀到 0：已把診斷記錄寫進資料夾裡的「運行日誌.txt」，可以發給 Claude 調整":
        ("Loaded data: 0. A diagnostic note was written to 運行日誌.txt in the program folder — you can send it to Claude",
         "読み込みデータが 0 件：診断記録をフォルダ内の「運行日誌.txt」に書き込みました。Claude に送って調整できます"),
    "讀到 {seen} 條評論（含回覆 {rep} 條）": ("Read {seen} comments (incl. {rep} replies)", "コメント {seen} 件を取得（返信 {rep} 件を含む）"),
    "，約佔應有的 {pct}%": (", about {pct}% of the total", "、全体の約 {pct}%"),
    "沒有需要判斷的新評論（太舊 {old}、地區外 {far}、無意義 {noise}、以前判斷過 {judged}）":
        ("No new comments to check (too old {old}, outside region {far}, no content {noise}, already checked {judged})",
         "判定する新しいコメントなし（古い {old}・地域外 {far}・内容なし {noise}・判定済み {judged}）"),
    "「{title}」：AI 判斷 {n} 條 → {got} 位客戶（另跳過 太舊 {old}、地區外 {far}、無意義 {noise}、以前判斷過 {judged}）":
        ("“{title}”: AI checked {n} → {got} customers (skipped: too old {old}, outside region {far}, no content {noise}, already checked {judged})",
         "「{title}」：AI 判定 {n} 件 → 顧客 {got} 人（除外：古い {old}・地域外 {far}・内容なし {noise}・判定済み {judged}）"),
    "核心詞：": ("Core terms: ", "コアワード："),
    "排除：": ("Excluded: ", "除外："),
    "AI 提取核心詞失敗：{err}": ("AI failed to extract core terms: {err}", "AI によるコアワード抽出に失敗：{err}"),
    "相關度不夠、不搜：": ("Not relevant enough, skipped: ", "関連性が低いため検索しない："),
    "AI 核對搜索詞失敗，這批詞不使用：{err}": ("AI could not check these search terms, so they are not used: {err}",
                                     "AI による検索ワード確認に失敗したため、これらは使いません：{err}"),
    "（擴充詞）": (" (expanded term)", "（拡張ワード）"),
    "擴充詞連續 2 個沒效果，停止擴充，回到原計劃的搜索詞": ("Two expanded terms in a row found nobody — expansion stopped, back to the planned terms",
                                          "拡張ワードが 2 回続けて成果なし。拡張を止め、計画したワードに戻ります"),
    "平台提示登入後才能看更多評論：請按「登入平台」重新登入一次": ("The site says you must log in to see more comments — press Log in to platform and log in again",
                                       "ログインしないと続きのコメントが見られないようです。「ログイン」から再ログインしてください"),
    "這個詞有效，繼續深挖…": ("This term works — digging deeper…", "このワードは有効です。さらに掘り下げます…"),
    "「{kw}」找到 {n} 位。累計 {total}/{target}": ("“{kw}” found {n}. Total {total}/{target}", "「{kw}」で {n} 人。合計 {total}/{target}"),
    "新增搜索詞（優先）：": ("New search terms (tried first): ", "新しい検索ワード（優先）："),
    "「{kw}」沒找到人，換下一個詞": ("“{kw}” found nobody. Trying the next term", "「{kw}」では見つかりませんでした。次のワードへ"),
    "（{n}條評論）": (" ({n} comments)", "（コメント {n} 件）"),
    "打開失敗，跳過（{err}）": ("Failed to open, skipped ({err})", "開けなかったためスキップ（{err}）"),
    "沒有符合條件的新評論（{old} 條太舊、{far} 條不在地區內）":
        ("No new matching comments ({old} too old, {far} outside the region)",
         "条件に合う新しいコメントなし（古い {old} 件、地域外 {far} 件）"),
    "AI 判斷失敗，跳過這個視頻：{err}": ("AI check failed, skipping this video: {err}", "AI 判定に失敗したため、この動画をスキップ：{err}"),
    "「{title}」：{n} 條新評論 → {got} 位客戶（另跳過 {old} 條太舊、{far} 條不在地區內）":
        ("“{title}”: {n} new comments → {got} customers (also skipped {old} too old, {far} outside the region)",
         "「{title}」：新しいコメント {n} 件 → 顧客 {got} 人（ほかに古い {old} 件・地域外 {far} 件を除外）"),
    "已手動停止。": ("Stopped manually.", "手動で停止しました。"),
    "已試完 {n} 個搜索詞。": ("Tried all {n} search terms.", "{n} 個の検索ワードをすべて試しました。"),
    "完成：本次找到 {n} 位潛在客戶。": ("Done: found {n} potential customers this run.", "完了：今回 {n} 人の見込み客が見つかりました。"),
    "AI 規劃搜索詞失敗：{err}": ("AI failed to plan search terms: {err}", "AI による検索ワード計画に失敗：{err}"),
    "AI 挑選聯想詞失敗：{err}": ("AI failed to pick suggested terms: {err}", "AI による候補ワード選択に失敗：{err}"),
    "AI 學習新搜索詞失敗：{err}": ("AI failed to learn new search terms: {err}", "AI による新ワード学習に失敗：{err}"),
    "AI 判斷視頻相關性失敗，改為全部查看：{err}": ("AI relevance check failed; opening all posts instead: {err}",
                                    "AI の関連性判定に失敗したため、すべて確認します：{err}"),
    # 主程序
    "出錯了：{err}": ("Error: {err}", "エラー：{err}"),
    "程序內部錯誤：{err}": ("Internal error: {err}", "内部エラー：{err}"),
    "程序出錯：{err}": ("Program error: {err}", "プログラムエラー：{err}"),
    "最低分數和保存天數要填數字": ("Minimum score and keep-days must be numbers", "最低スコアと保存日数は数字で入力してください"),
    "請選擇平台": ("Please choose a platform", "プラットフォームを選んでください"),
    "登入": ("Login", "ログイン"),
    "找客戶": ("Find customers", "顧客を探す"),
    "正在{name}，請等它完成或先按「停止」": ("Busy with “{name}”. Wait for it to finish or press Stop first",
                              "「{name}」を実行中です。終わるまで待つか、先に「停止」を押してください"),
    "未命名畫像": ("Untitled profile", "無題のプロフィール"),
    "請先用自己的話寫一下你想找什麼客戶": ("First describe in your own words what customers you want",
                             "まず、どんな顧客を探したいか自分の言葉で書いてください"),
    "請先填寫 DeepSeek API Key": ("Please enter your DeepSeek API key first", "先に DeepSeek API キーを入力してください"),
    "AI 潤色失敗：{err}": ("AI polishing failed: {err}", "AI による整形に失敗：{err}"),
    "AI 沒有返回內容，請再試一次": ("The AI returned nothing. Please try again", "AI から結果が返りませんでした。もう一度お試しください"),
    "請先到「設定」填寫 DeepSeek API Key 和目標客戶描述，並按「保存設定」":
        ("Go to Settings, fill in your DeepSeek API key and customer profile, then press Save settings",
         "「設定」で DeepSeek API キーと顧客プロフィールを入力し、「設定を保存」を押してください"),
    "有效天數和人數要填數字": ("Days and number of people must be numbers", "日数と人数は数字で入力してください"),
    "有效天數和人數要大於 0": ("Days and number of people must be greater than 0", "日数と人数は 0 より大きくしてください"),
    "使用的客戶畫像：「{name}」": ("Customer profile in use: “{name}”", "使用中の顧客プロフィール：「{name}」"),
    "已開啟「從標記中學習」：參考 {g} 個好例子、{b} 個壞例子。":
        ("“Learn from my marks” is on: using {g} good and {b} bad examples.",
         "「マークから学習」がオン：良い例 {g} 件、悪い例 {b} 件を参考にします。"),
    "只看地區：": ("Regions only: ", "対象地域："),
    "（評論按 IP 屬地篩選，省級）": (" (comments filtered by IP location, province level)", "（コメントを IP 所在地で絞り込み・省単位）"),
    "已自動刪除 {n} 條超過 {d} 天的舊資料。": ("Automatically deleted {n} records older than {d} days.",
                                  "{d} 日を過ぎた古いデータ {n} 件を自動削除しました。"),
    "已刪除舊說明書的 {k} 個搜索詞記錄、{f} 個學習例子": ("Deleted {k} search-term records and {f} learning examples from old profiles",
                                        "古いプロフィールの検索ワード記録 {k} 件と学習例 {f} 件を削除しました"),
    "目前沒有在運行的任務": ("Nothing is running right now", "実行中のタスクはありません"),
    "收到停止指令，正在收尾（最多幾秒）…": ("Stop received, finishing up (a few seconds at most)…", "停止を受け付けました。数秒で終了します…"),
    "沒有可以匯出的客戶": ("No customers to export", "エクスポートできる顧客がいません"),
    "未知操作": ("Unknown action", "不明な操作"),
    "已勾選的{n}位客戶": ("{n} selected customers", "選択した {n} 人の顧客"),
    "客戶名單": ("Customer list", "顧客リスト"),
    "舊資料": ("Older records", "旧データ"),
    "舊資料（未記錄畫像）": ("Older records (no profile)", "旧データ（プロフィール未記録）"),
    "全部畫像": ("All profiles", "すべてのプロフィール"),
    # Excel
    "（共 {n} 人，匯出時間 {t}）": (" ({n} people, exported {t})", "（計 {n} 人、出力日時 {t}）"),
    "對方表示拒絕或不想被打擾，請立即停止聯繫，並在「對方拒絕」欄填「是」交回。":
        ("If the person declines or does not want to be contacted, stop immediately and mark “Yes” in the Declined column.",
         "相手が断った・連絡を望まない場合は直ちに連絡をやめ、「拒否」欄に「はい」と記入して返却してください。"),
    "序號": ("No.", "番号"), "客戶畫像": ("Profile", "プロフィール"), "平台": ("Platform", "プラットフォーム"),
    "暱稱": ("Nickname", "ニックネーム"), "抖音號/小紅書號": ("Douyin / RED ID", "Douyin ID／小紅書 ID"),
    "主頁連結": ("Profile link", "プロフィールリンク"), "評論原話": ("Comment", "コメント原文"),
    "評論時間": ("Comment time", "コメント日時"), "IP屬地": ("IP location", "IP 所在地"),
    "AI 判斷": ("AI assessment", "AI の判断"), "開場白建議": ("Suggested opener", "最初の一言（提案）"),
    "原視頻/筆記": ("Original post", "元の投稿"), "平台用戶編號": ("Platform user ID", "プラットフォームのユーザー番号"),
    "是否聯繫上": ("Reached?", "連絡できた？"), "跟進結果": ("Follow-up result", "フォロー結果"),
    "對方拒絕": ("Declined", "拒否"), "備註": ("Notes", "備考"),
    "打開主頁": ("Open profile", "プロフィールを開く"), "打開": ("Open", "開く"),
    "是": ("Yes", "はい"), "否": ("No", "いいえ"),
    "使用說明": ("Instructions", "使い方"),
    "1. 點「主頁連結」欄的「打開主頁」可直接打開對方的主頁；也可以用「抖音號/小紅書號」搜索。":
        ("1. Click “Open profile” in the Profile link column to open the person’s page, or search by their Douyin / RED ID.",
         "1. 「プロフィールリンク」列の「プロフィールを開く」で相手のページを開けます。ID で検索することもできます。"),
    "2. 「開場白建議」是 AI 根據對方評論寫的，請按實際情況自然調整，不要群發同一句話。":
        ("2. The suggested opener was written by AI from their comment. Adjust it naturally — never mass-send the same message.",
         "2. 「最初の一言」は AI がコメントをもとに書いたものです。状況に合わせて自然に調整し、同じ文を一斉送信しないでください。"),
    "3. 黃色欄位請推銷人員填寫：是否聯繫上、跟進結果、對方拒絕、備註。":
        ("3. Sales staff fill in the yellow columns: Reached?, Follow-up result, Declined, Notes.",
         "3. 黄色の列は営業担当が記入します：連絡できた？・フォロー結果・拒否・備考。"),
    "4. 對方拒絕或表示不想被打擾，請立即停止聯繫，在「對方拒絕」填「是」。":
        ("4. If the person declines or does not want to be contacted, stop immediately and mark “Yes” under Declined.",
         "4. 相手が断った・連絡を望まない場合は直ちにやめ、「拒否」に「はい」と記入してください。"),
    "5. 表格交回後，請在 AI 獲客助手裡把拒絕的人按「對方拒絕了」，以後就不會再出現。":
        ("5. When the sheet comes back, press “They declined” for those people in AI Lead Helper so they never appear again.",
         "5. 返却後、拒否した人を AI 集客アシスタントで「断られた」にすると、今後表示されなくなります。"),
    "6. 名單包含他人的個人信息，只用於本次跟進，請勿轉發或外傳，用完請刪除。":
        ("6. This list contains personal information. Use it only for this follow-up, do not forward or share it, and delete it afterwards.",
         "6. このリストには個人情報が含まれます。今回のフォローにのみ使用し、転送・共有せず、使用後は削除してください。"),
    '視頻號': ('WeChat Channels', 'WeChat チャンネル'),
    '微信視窗被關閉，已停止。': ('The WeChat window was closed. Stopped.', 'WeChat のウィンドウが閉じられたため停止しました。'),
    '今天已看了 {n} 個視頻號視頻，達到每天上限。為了保護你的微信號，請明天再繼續。': ('Already viewed {n} Channels videos today — the daily limit. To protect your WeChat account, please continue tomorrow.', '今日はすでに {n} 本のチャンネル動画を見て、1 日の上限に達しました。WeChat アカウント保護のため、続きは明日にしてください。'),
    '在畫面上找不到這個視頻，跳過': ("Couldn't find this video on screen, skipping", '画面上でこの動画が見つからないため、スキップします'),
    '好的，評論本來就會顯示。正在試讀評論…': ('OK, comments show by default. Trying to read them…', '了解しました。コメントは最初から表示されます。試しに読み取っています…'),
    '已找到微信視窗，識別到 {n} 行文字。': ('Found the WeChat window and recognized {n} lines of text.', 'WeChat のウィンドウを見つけ、{n} 行の文字を認識しました。'),
    '已接管視頻號視窗。運行時請不要動滑鼠；要緊急停止，把滑鼠移到螢幕左上角。今天還可以看 {n} 個視頻。': ("Now controlling the Channels window. Don't touch the mouse while it runs; to stop immediately, move the mouse to the top-left corner of the screen. {n} more videos allowed today.", 'チャンネルのウィンドウを操作中です。実行中はマウスに触らないでください。緊急停止するには、マウスを画面の左上隅へ移動します。今日はあと {n} 本見られます。'),
    '已記下搜索框位置。': ('Search box position saved.', '検索ボックスの位置を記録しました。'),
    '已記下評論按鈕位置。正在試讀評論…': ('Comment button position saved. Trying to read comments…', 'コメントボタンの位置を記録しました。試しにコメントを読み取っています…'),
    '已連續看了 {n} 個視頻，休息 {sec} 秒，保護微信號…': ('Viewed {n} videos in a row; resting {sec} seconds to protect your WeChat account…', '{n} 本続けて見たので、WeChat アカウント保護のため {sec} 秒休憩します…'),
    '微信提示「{w}」。為了你的微信號安全，已自動停止，建議今天不要再跑視頻號。': ('WeChat showed “{w}”. Stopped automatically to keep your WeChat account safe; better not to run Channels again today.', 'WeChat に「{w}」と表示されました。アカウント保護のため自動停止しました。今日はチャンネルをもう実行しないことをおすすめします。'),
    '找不到視頻號的搜索框：請按「視頻號自檢」，在第 1 步記下搜索框位置。': ("Can't find the Channels search box. Press “Channels self-check” and record the search box in step 1.", 'チャンネルの検索ボックスが見つかりません。「チャンネル自己チェック」を押し、ステップ 1 で検索ボックスの位置を記録してください。'),
    '找不到電腦版微信的視窗。請先打開微信 → 發現 → 視頻號，再按一次「視頻號自檢」。': ("Can't find the WeChat desktop window. Open WeChat → Discover → Channels first, then press “Channels self-check” again.", 'PC 版 WeChat のウィンドウが見つかりません。WeChat →「発見」→「チャンネル」を開いてから、もう一度「チャンネル自己チェック」を押してください。'),
    '提示：這次讀到的視頻號評論都沒有顯示地區，地區篩選沒有生效，只能靠 AI 判斷。': ('Note: none of the Channels comments read this time showed a region, so the region filter had no effect; only the AI could judge it.', '注意：今回読んだチャンネルのコメントには地域の表示がなく、地域フィルターは効きませんでした。AI の判断のみです。'),
    '文字識別不可用': ('Text recognition unavailable', '文字認識が使えません'),
    '文字識別組件載入失敗：{err}。請關閉程序，重新雙擊「啟動.bat」安裝。': ('Failed to load text recognition: {err}. Close the program and double-click “啟動.bat” again to install it.', '文字認識の読み込みに失敗しました：{err}。プログラムを閉じ、「啟動.bat」をもう一度ダブルクリックしてインストールしてください。'),
    '正在準備文字識別（第一次約需 10 秒）…': ('Preparing text recognition (about 10 seconds the first time)…', '文字認識を準備中です（初回は約 10 秒）…'),
    '沒有按 F8，跳過這一步（程序會自己找搜索框）。': ("F8 wasn't pressed; skipping this step (the program will look for the search box itself).", 'F8 が押されなかったため、この手順をスキップします（検索ボックスは自動で探します）。'),
    '沒有按鍵，跳過這一步。': ('No key pressed; skipping this step.', 'キーが押されなかったため、この手順をスキップします。'),
    '沒認出評論。請把「視頻號調試」資料夾裡最新的兩張圖片和 .txt 檔發到和 Claude 的對話裡，以便按你的畫面調整程序。': ('No comments recognized. Please send the newest two images and .txt files from the “視頻號調試” folder in your chat with Claude so the program can be adjusted to your screen.', 'コメントを認識できませんでした。「視頻號調試」フォルダの最新の画像 2 枚と .txt ファイルを Claude との会話に送ってください。画面に合わせてプログラムを調整します。'),
    '滑鼠移到了螢幕角落，已緊急停止。': ('The mouse was moved to a screen corner — emergency stop.', 'マウスが画面の隅に移動されたため、緊急停止しました。'),
    '發現你在用滑鼠，已暫停。停手 8 秒後自動繼續（按「停止」可結束）。': ("You're using the mouse, so it paused. It continues after 8 seconds without movement (press “Stop” to end).", 'マウス操作を検知したため一時停止しました。8 秒間操作がなければ再開します（終了するには「停止」）。'),
    '第 1 步：請把滑鼠移到視頻號的「搜索框」上（不用點），然後按鍵盤 F8。（60 秒內）': ("Step 1: move the mouse over the Channels search box (don't click), then press F8 on the keyboard. (within 60 seconds)", 'ステップ 1：マウスをチャンネルの検索ボックスの上に置き（クリック不要）、キーボードの F8 を押してください。（60 秒以内）'),
    '第 2 步：請你自己搜索任意詞，點開一個視頻，讓評論顯示出來。如果評論要點按鈕才出現，把滑鼠移到那個按鈕上按 F8；評論本來就顯示的話按 F9。（2 分鐘內）': ('Step 2: search any word yourself, open a video and get the comments to show. If a button has to be clicked for comments, put the mouse over that button and press F8; if comments already show, press F9. (within 2 minutes)', 'ステップ 2：自分で好きな言葉を検索して動画を開き、コメントを表示させてください。コメントを出すのにボタンが必要なら、そのボタンにマウスを置いて F8、最初から表示されるなら F9 を押してください。（2 分以内）'),
    '繼續。': ('Resuming.', '再開します。'),
    '自檢完成。可以按「開始找客戶」了。運行時請不要動滑鼠；要緊急停止，把滑鼠移到螢幕左上角。': ("Self-check done. You can press “Start finding customers” now. Don't touch the mouse while it runs; to stop immediately, move the mouse to the top-left corner.", '自己チェック完了。「顧客探しを開始」を押せます。実行中はマウスに触らないでください。緊急停止はマウスを画面左上隅へ。'),
    '視頻號功能需要 Windows 電腦版微信：{err}': ('The Channels feature needs WeChat for Windows: {err}', 'チャンネル機能には Windows 版 WeChat が必要です：{err}'),
    '視頻號自檢': ('Channels self-check', 'チャンネル自己チェック'),
    '這個畫面讀到 {n} 條評論。': ('Read {n} comments on this screen.', 'この画面で {n} 件のコメントを読み取りました。'),
}

# ---------------- 界面頁面 ----------------
# 鑰匙必須和 ui.html 裡的原文一字不差。英文裡不要用 ' " ` 這三種引號（會弄壞頁面程式）。
UI = {
    "AI 獲客助手": ("AI Lead Helper", "AI 集客アシスタント"),
    "連不上程序。請確認黑色視窗還開著；如果關了，請重新雙擊「啟動.bat」。":
        ("Cannot reach the program. Make sure the black window is still open; if it was closed, double-click 啟動.bat again.",
         "プログラムに接続できません。黒いウィンドウが開いているか確認し、閉じた場合は「啟動.bat」をもう一度ダブルクリックしてください。"),
    "搜索詞成效": ("Search terms", "検索ワード成果"),
    "找客戶": ("Find customers", "顧客を探す"),
    "待聯繫": ("To contact", "未連絡"),
    "標記為已聯繫": ("mark as contacted", "連絡済みにする"),
    "標記已聯繫": ("Mark contacted", "連絡済みにする"),
    "已聯繫": ("Contacted", "連絡済み"),
    "設定": ("Settings", "設定"),
    "抖音": ("Douyin", "Douyin"),
    "小紅書只看「同城」內容（平台按你登入帳號所在的城市判斷）":
        ("Xiaohongshu: same-city posts only (the site uses the city of your logged-in account)",
         "小紅書は「同じ都市」の投稿のみ（ログイン中アカウントの都市で判定）"),
    "小紅書": ("Xiaohongshu", "小紅書"),
    "評論有效時間（最近幾天）": ("Comments from the last (days)", "コメントの対象期間（直近の日数）"),
    "這次總共找幾人": ("How many people this run", "今回探す人数"),
    "你想先試的關鍵詞（選填，多個用逗號分隔）": ("Keywords to try first (optional, comma-separated)",
                                 "最初に試すキーワード（任意・カンマ区切り）"),
    "不填也可以：AI 會根據「設定」裡的客戶描述自己規劃搜索詞":
        ("Optional: AI plans search terms from the customer profile in Settings",
         "空欄でも可：AI が「設定」の顧客プロフィールから検索ワードを計画します"),
    "AI 會理解你的客戶描述，規劃一批搜索詞，一個詞沒效果就自動換下一個，有效的詞會繼續深挖。":
        ("AI reads your customer profile and plans search terms. A term that finds nobody is dropped automatically; terms that work are explored further.",
         "AI が顧客プロフィールを理解して検索ワードを計画します。成果のないワードは自動で次へ、効果のあるワードはさらに掘り下げます。"),
    "只看地區（選填，多個用逗號分隔）": ("Regions only (optional, comma-separated)", "対象地域（任意・カンマ区切り）"),
    "例如：廣東，廣西　不填＝不限地區": ("e.g. 廣東, 廣西 — leave empty for any region", "例：廣東，廣西　空欄＝地域を限定しない"),
    "評論按 IP 屬地篩選（只能到省份）；AI 也會在搜索詞裡帶上地名，並排除定位在外地的視頻。":
        ("Comments are filtered by IP location (province level only). AI also adds place names to search terms and skips videos tagged elsewhere.",
         "コメントは IP 所在地で絞り込みます（省単位まで）。AI は検索ワードに地名を加え、他地域の位置情報付き動画を除外します。"),
    "第一次使用某個平台，請先點「登入平台」。程序運行時會打開一個瀏覽器視窗，請不要操作它；出現驗證碼時再手動完成。":
        ("Using a platform for the first time? Press Log in to platform first. While running, a browser window opens — do not touch it, except to solve a captcha.",
         "初めて使うプラットフォームは、先に「ログイン」を押してください。実行中はブラウザが開きます。操作せず、認証画面が出たときだけ手動で対応してください。"),
    "登入平台": ("Log in to platform", "ログイン"),
    "開始找客戶": ("Find customers", "顧客を探す"),
    "停止": ("Stop", "停止"),
    "<b>運行記錄</b>": ("<b>Activity log</b>", "<b>実行ログ</b>"),
    "程序會記住每個搜索詞的成效。找到過客戶的詞下次優先用；從沒找到人的詞下次自動跳過。":
        ("The program remembers how each search term performed. Terms that found customers are used first next time; terms that never found anyone are skipped.",
         "検索ワードごとの成果を記録します。顧客が見つかったワードは次回優先し、成果のなかったワードは自動でスキップします。"),
    "這裡只顯示<b>目前這份客戶說明書</b>的記錄。": ("Only records for the <b>current customer profile</b> are shown here.",
                                       "ここには<b>現在の顧客プロフィール</b>の記録だけを表示します。"),
    "清除「無效詞」記錄（讓它們下次重新試）": ("Clear “no result” terms (try them again next time)", "成果なしワードの記録を消去（次回また試す）"),
    "刪除舊說明書的記錄": ("Delete records of old profiles", "古いプロフィールの記録を削除"),
    "① 用你自己的話說說想找什麼客戶": ("① Describe the customers you want, in your own words", "① 探したい顧客を自分の言葉で説明"),
    "大白話就行，例如：我賣××，想找最近想買或者在比價的人，不要同行和商家":
        ("Plain words are fine, e.g. I sell X; looking for people who want to buy soon or are comparing prices; no competitors or businesses",
         "普段の言葉で OK。例：〇〇を販売。最近買いたい人や比較中の人を探したい。同業者や業者は除外"),
    "AI 幫我潤色成說明書": ("Let AI turn this into a profile", "AI でプロフィールに整える"),
    "② 客戶說明書（AI 靠它規劃搜索詞、判斷和分類客戶；可以直接修改）":
        ("② Customer profile (AI uses it to plan searches and judge comments; you can edit it)",
         "② 顧客プロフィール（AI が検索計画と判定に使います。直接編集できます）"),
    "可以用上面的「AI 潤色」自動生成，也可以自己寫": ("Generate it with the AI button above, or write it yourself",
                                         "上の AI ボタンで自動生成するか、自分で書いてください"),
    "畫像名稱（找到的客戶會按畫像分組顯示）": ("Profile name (customers are grouped by profile)", "プロフィール名（見つかった顧客はプロフィールごとに表示）"),
    "例如：想學日語的上班族　不填就用說明書開頭幾個字": ("e.g. Office workers learning Japanese — leave empty to use the start of the profile",
                                          "例：日本語を学びたい会社員　空欄ならプロフィールの冒頭を使用"),
    "<b>從我的標記中學習</b>：「標記已聯繫」當好例子，「不合適」當壞例子，給 AI 參考":
        ("<b>Learn from my marks</b>: Mark contacted = good example, Not suitable = bad example, given to the AI as reference",
         "<b>マークから学習</b>：「連絡済み」を良い例、「不適切」を悪い例として AI の参考にします"),
    "清空學習例子": ("Clear learning examples", "学習例を消去"),
    "每份說明書的搜索詞記錄和學習例子是分開的：改了說明書並保存後，程序就按新說明書重新規劃，不會沿用舊的。":
        ("Each profile keeps its own search-term records and learning examples. After you change and save the profile, planning starts fresh — nothing from the old one is reused.",
         "検索ワードの記録と学習例はプロフィールごとに別々です。プロフィールを変更して保存すると、古いものは使わず新しく計画します。"),
    "AI 模型": ("AI model", "AI モデル"),
    "deepseek-chat（快、便宜）": ("deepseek-chat (fast, cheap)", "deepseek-chat（速い・安い）"),
    "deepseek-reasoner（更仔細、較慢）": ("deepseek-reasoner (more careful, slower)", "deepseek-reasoner（より丁寧・遅め）"),
    "最低把握分數（0–100）": ("Minimum confidence (0–100)", "最低スコア（0–100）"),
    "越高越精準，但找到的人越少。建議 70。": ("Higher = more precise but fewer people. 70 recommended.", "高いほど正確ですが人数は減ります。推奨 70。"),
    "視頻最少評論數": ("Minimum comments per video", "動画の最低コメント数"),
    "評論少於這個數的視頻不打開，省時間。建議 3–10。": ("Videos with fewer comments are skipped to save time. 3–10 recommended.",
                                          "これより少ない動画は開かずに時間を節約します。推奨 3–10。"),
    "資料保存天數": ("Keep data for (days)", "データ保存日数"),
    "超過天數的資料自動刪除。": ("Older data is deleted automatically.", "期間を過ぎたデータは自動削除されます。"),
    "保存設定": ("Save settings", "設定を保存"),
    "開場白語言": ("Opener language", "最初の一言の言語"),
    "跟隨對方評論的語言（推薦）": ("Same as the commenter (recommended)", "相手のコメントと同じ言語（推奨）"),
    "跟隨界面語言": ("Same as the interface", "画面の言語と同じ"),
    "開場白是發給客戶看的，建議用對方的語言。": ("The opener is for the customer, so their language is usually best.",
                                   "最初の一言は顧客向けなので、相手の言語がおすすめです。"),
    # 腳本裡的文字
    "處理中…": ("Working…", "処理中…"),
    "程序回應異常（": ("Unexpected response (", "異常な応答（"),
    "提醒：設定有修改還沒保存": ("Note: settings have unsaved changes", "注意：設定の変更が保存されていません"),
    "目前有 ${f.good} 個好例子、${f.bad} 個壞例子（AI 每次參考最近的 12 個）。":
        ("${f.good} good and ${f.bad} bad examples so far (the AI uses the latest 12 of each).",
         "現在、良い例 ${f.good} 件・悪い例 ${f.bad} 件（AI は直近 12 件ずつを参考にします）。"),
    "確定清空所有學習例子？": ("Clear all learning examples?", "学習例をすべて消去しますか？"),
    "已清空": ("Cleared", "消去しました"),
    "潤色結果會替換下面現有的說明書和畫像名稱，確定？": ("This will replace the current profile and profile name below. Continue?",
                                          "下の現在のプロフィールと名前が置き換わります。よろしいですか？"),
    "<b>建議補充（寫進上面的大白話再潤色一次，或直接改說明書）：</b>":
        ("<b>Suggested additions (add them to your description and polish again, or edit the profile directly):</b>",
         "<b>追加するとよい情報（上の説明に書き足して再度整えるか、プロフィールを直接編集）：</b>"),
    "已生成，檢查一下沒問題就按「保存設定」": ("Generated. Check it, then press Save settings", "生成しました。確認して「設定を保存」を押してください"),
    "已保存": ("Saved", "保存しました"),
    "刪除以前其他說明書留下的搜索詞記錄和學習例子？（現在這份不受影響）":
        ("Delete search-term records and learning examples left by other, older profiles? (The current one is not affected)",
         "以前の他のプロフィールの検索ワード記録と学習例を削除しますか？（現在のプロフィールには影響しません）"),
    "瀏覽器正在打開，請看下方運行記錄": ("Opening the browser — see the log below", "ブラウザを開いています。下のログをご覧ください"),
    "「設定」裡有修改還沒保存，程序會用舊的說明書。": ("Settings have unsaved changes, so the old profile would be used.",
                                         "設定に未保存の変更があるため、古いプロフィールが使われます。"),
    "按「確定」先自動保存再開始，按「取消」返回。": ("Press OK to save and start, or Cancel to go back.", "「OK」で保存して開始、「キャンセル」で戻ります。"),
    "請填寫有效天數": ("Please enter a valid number of days", "有効な日数を入力してください"),
    "已開始，請看下方運行記錄": ("Started — see the log below", "開始しました。下のログをご覧ください"),
    "（${s.name}中…）": ("(${s.name}…)", "（${s.name} 実行中…）"),
    "（空閒）": ("(idle)", "（待機中）"),
    "（未連接）": ("(not connected)", "（未接続）"),
    "搜索畫像名稱": ("Search profiles", "プロフィールを検索"),
    "搜索暱稱、評論內容…": ("Search nickname or comment…", "ニックネームやコメントを検索…"),
    "按分數": ("By score", "スコア順"),
    "按評論時間（新→舊）": ("By comment time (newest)", "コメント日時（新しい順）"),
    "按找到時間（新→舊）": ("By time found (newest)", "発見日時（新しい順）"),
    "條/頁": ("per page", "件/ページ"),
    "本頁全選": ("Select page", "このページを全選択"),
    "（已選 ${sel.size} 人）": (" (${sel.size} selected)", "（${sel.size} 人選択）"),
    "已選 ${sel.size} 人": ("${sel.size} selected", "${sel.size} 人選択"),
    "不合適，刪除": ("Not suitable, delete", "不適切・削除"),
    "全部：": ("All: ", "すべて："),
    "共 ${d.total} 人": ("${d.total} people", "計 ${d.total} 人"),
    "（搜索結果）": (" (search results)", "（検索結果）"),
    "匯出 Excel": ("Export to Excel", "Excel に出力"),
    "沒有符合搜索的客戶": ("No customers match the search", "検索に合う顧客がいません"),
    "暫時沒有資料": ("Nothing here yet", "まだデータがありません"),
    "首頁": ("First", "最初"),
    "上一頁": ("Previous", "前へ"),
    "第 ${st.page} / ${d.pages} 頁": ("Page ${st.page} / ${d.pages}", "${st.page} / ${d.pages} ページ"),
    "下一頁": ("Next", "次へ"),
    "末頁": ("Last", "最後"),
    "客戶畫像（${d.groups.length}）": ("Customer profiles (${d.groups.length})", "顧客プロフィール（${d.groups.length}）"),
    "沒有符合的畫像": ("No matching profiles", "該当するプロフィールがありません"),
    " ·目前": (" · current", " ·使用中"),
    "舊資料（未記錄畫像）": ("Older records (no profile)", "旧データ（プロフィール未記録）"),
    "舊資料": ("Older records", "旧データ"),
    "對方主頁": ("Profile", "プロフィール"),
    "原視頻": ("Post", "元の投稿"),
    "收起": ("Hide", "閉じる"),
    "AI 判斷 / 開場白": ("AI notes / opener", "AI の判断／最初の一言"),
    "標記為拒絕後，這個人的資料會被刪除，以後也不會再出現。確定？":
        ("After marking as declined, this person’s data is deleted and they will never appear again. Continue?",
         "拒否にすると、この人のデータは削除され、今後も表示されません。よろしいですか？"),
    "對方拒絕了": ("They declined", "断られた"),
    "不合適": ("Not suitable", "不適切"),
    "<b>AI 判斷：</b>": ("<b>AI assessment: </b>", "<b>AI の判断：</b>"),
    "<b>開場白：</b>": ("<b>Opener: </b>", "<b>最初の一言：</b>"),
    "複製": ("Copy", "コピー"),
    "來自：": ("From: ", "出典："),
    "（搜索詞：": (" (search term: ", "（検索ワード："),
    "刪除（當作不合適）": ("delete (as not suitable)", "削除（不適切として）"),
    "確定把選中的 ${n} 人${word}？": ("Really ${word} for the ${n} selected people?", "選択した ${n} 人を${word}しますか？"),
    "已處理 ${n} 人": ("Done: ${n} people", "${n} 人を処理しました"),
    "勾選的": ("the selected", "選択した"),
    "「${cur.name}」的": ("“${cur.name}”", "「${cur.name}」の"),
    "全部畫像的": ("all profiles’", "すべてのプロフィールの"),
    "匯出${what} ${n} 位客戶到 Excel？": ("Export ${what} ${n} customers to Excel?", "${what} ${n} 人の顧客を Excel に出力しますか？"),
    "（只匯出目前搜索結果）": ("(only the current search results)", "（現在の検索結果のみ出力）"),
    "提醒：名單含他人的個人信息，只交給負責跟進的人，對方拒絕就不要再聯繫。":
        ("Reminder: the list contains personal information. Give it only to the people doing follow-up, and never contact anyone who declined again.",
         "注意：リストには個人情報が含まれます。担当者にのみ渡し、断った人には二度と連絡しないでください。"),
    "正在下載 Excel…": ("Downloading Excel…", "Excel をダウンロード中…"),
    "找到人數": ("People found", "見つかった人数"),
    "搜過幾次": ("Times searched", "検索回数"),
    "搜索詞": ("Search term", "検索ワード"),
    "狀態": ("Status", "状態"),
    "✓ 有效": ("✓ Works", "✓ 有効"),
    "✗ 無效": ("✗ No result", "✗ 成果なし"),
    "還沒有記錄": ("No records yet", "まだ記録がありません"),
    "已清除": ("Cleared", "消去しました"),
    "已複製": ("Copied", "コピーしました"),
    "請手動複製：": ("Please copy manually:", "手動でコピーしてください："),
    "頁面出錯：": ("Page error: ", "ページエラー："),
    "全部": ("All", "すべて"),
    "平台": ("Platform", "プラットフォーム"),
    "語言": ("Language", "言語"),
    '視頻號': ('WeChat Channels', 'WeChat チャンネル'),
    '視頻號自檢': ('Channels self-check', 'チャンネル自己チェック'),
    '視頻號沒有網頁版：請先打開電腦版微信 → 發現 → 視頻號，讓視窗保持打開。第一次使用請按「視頻號自檢」，按運行記錄的提示做兩步。運行時程序會操作你的滑鼠，請不要動電腦；要緊急停止，把滑鼠移到螢幕左上角。為保護微信號，每天最多看 60 個視頻，每看 8 個會休息一下。': ("Channels has no web version: open WeChat for Windows → Discover → Channels and keep that window open. The first time, press “Channels self-check” and follow the two steps in the run log. While running, the program controls your mouse, so don't use the computer; to stop immediately, move the mouse to the top-left corner of the screen. To protect your WeChat account, it views at most 60 videos a day and rests after every 8.", 'チャンネルには Web 版がありません。PC 版 WeChat →「発見」→「チャンネル」を開き、ウィンドウを開いたままにしてください。初回は「チャンネル自己チェック」を押し、実行ログの指示に従って 2 つの手順を行ってください。実行中はプログラムがマウスを操作するので、パソコンに触らないでください。緊急停止はマウスを画面左上隅へ。WeChat アカウント保護のため、1 日最大 60 本、8 本ごとに休憩します。'),
    '請看下方運行記錄，按提示操作': ('See the run log below and follow the prompts', '下の実行ログを見て、指示に従ってください'),
}

# 簡單自檢：翻譯裡的 {變數} 要和原文一致
for _k, _v in list(TR.items()) + list(UI.items()):
    _need = set(re.findall(r"\{(\w+)\}", _k)) | set(re.findall(r"\$\{([^}]*)\}", _k))
    for _t in _v:
        _have = set(re.findall(r"\{(\w+)\}", _t)) | set(re.findall(r"\$\{([^}]*)\}", _t))
        assert _need == _have or not _need, (_k, _t)
