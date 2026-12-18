"""把客戶名單匯出成 Excel，交給推銷人員跟進。"""
import io, time
from i18n import T
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils import get_column_letter

PN = {"douyin": "抖音", "xhs": "小紅書", "channels": "視頻號"}  # 顯示時再翻譯

# (標題, 欄寬)
COLS = [("序號", 6), ("客戶畫像", 16), ("平台", 7), ("暱稱", 16), ("抖音號/小紅書號", 16),
        ("主頁連結", 12), ("評論原話", 40), ("評論時間", 17), ("IP屬地", 8), ("AI 判斷", 28),
        ("開場白建議", 36), ("原視頻/筆記", 12), ("平台用戶編號", 20),
        ("是否聯繫上", 11), ("跟進結果", 24), ("對方拒絕", 10), ("備註", 20)]
FILL_COLS = {"是否聯繫上", "跟進結果", "對方拒絕", "備註"}  # 留給推銷人員填


def build(leads, title):
    wb = Workbook()
    ws = wb.active
    ws.title = T("客戶名單")[:30]
    thin = Side(style="thin", color="D0D5DD")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    # 標題
    ws.cell(row=1, column=1, value=title + T("（共 {n} 人，匯出時間 {t}）", n=len(leads), t=time.strftime('%Y-%m-%d %H:%M')))
    ws.cell(row=1, column=1).font = Font(bold=True, size=13)
    ws.cell(row=2, column=1, value="⚠ " + T("對方表示拒絕或不想被打擾，請立即停止聯繫，並在「對方拒絕」欄填「是」交回。"))
    ws.cell(row=2, column=1).font = Font(color="B91C1C")

    head_fill = PatternFill("solid", fgColor="1F2937")
    fill_fill = PatternFill("solid", fgColor="FEF9C3")
    for i, (name, width) in enumerate(COLS, 1):
        c = ws.cell(row=3, column=i, value=T(name))
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="92400E") if name in FILL_COLS else head_fill
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = border
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.row_dimensions[3].height = 22

    link_font = Font(color="2563EB", underline="single")
    for n, l in enumerate(leads, 1):
        r = n + 3
        values = [n, l.get("profile_name") or T("舊資料"), T(PN.get(l["platform"], l["platform"])),
                  l["nickname"], l.get("account") or "", T("打開主頁") if l.get("user_url") else "",
                  l["content"], time.strftime("%Y-%m-%d %H:%M", time.localtime(l["comment_time"] or 0)),
                  l.get("ip_location") or "", l.get("reason") or "", l.get("opener") or "",
                  T("打開") if l.get("post_url") else "", l["user_id"], "", "", "", ""]
        for i, v in enumerate(values, 1):
            c = ws.cell(row=r, column=i, value=v)
            c.border = border
            c.alignment = Alignment(vertical="top", wrap_text=COLS[i - 1][0] in
                                    ("評論原話", "AI 判斷", "開場白建議", "跟進結果", "備註"))
            if COLS[i - 1][0] in FILL_COLS:
                c.fill = fill_fill
        if l.get("user_url"):
            ws.cell(row=r, column=6).hyperlink = l["user_url"]
            ws.cell(row=r, column=6).font = link_font
        if l.get("post_url"):
            ws.cell(row=r, column=12).hyperlink = l["post_url"]
            ws.cell(row=r, column=12).font = link_font

    last = len(leads) + 3
    if leads:
        yn = DataValidation(type="list", formula1=f'"{T("是")},{T("否")}"', allow_blank=True)
        ws.add_data_validation(yn)
        for col in ("是否聯繫上", "對方拒絕"):
            letter = get_column_letter([c[0] for c in COLS].index(col) + 1)
            yn.add(f"{letter}4:{letter}{last}")
    ws.freeze_panes = "E4"  # 滾動時標題和暱稱固定
    ws.auto_filter.ref = f"A3:{get_column_letter(len(COLS))}{max(last, 3)}"
    ws.sheet_view.zoomScale = 110
    # 打印：橫向、整表縮到一頁寬、每頁重複標題列
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "3:3"
    ws.page_margins.left = ws.page_margins.right = 0.3

    # 第二頁：說明
    info = wb.create_sheet(T("使用說明")[:30])
    lines = ["使用說明",
             "1. 點「主頁連結」欄的「打開主頁」可直接打開對方的主頁；也可以用「抖音號/小紅書號」搜索。",
             "2. 「開場白建議」是 AI 根據對方評論寫的，請按實際情況自然調整，不要群發同一句話。",
             "3. 黃色欄位請推銷人員填寫：是否聯繫上、跟進結果、對方拒絕、備註。",
             "4. 對方拒絕或表示不想被打擾，請立即停止聯繫，在「對方拒絕」填「是」。",
             "5. 表格交回後，請在 AI 獲客助手裡把拒絕的人按「對方拒絕了」，以後就不會再出現。",
             "6. 名單包含他人的個人信息，只用於本次跟進，請勿轉發或外傳，用完請刪除。"]
    for i, t in enumerate(lines, 1):
        info.cell(row=i, column=1, value=T(t)).font = Font(bold=(i == 1), size=13 if i == 1 else 11)
    info.column_dimensions["A"].width = 100

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
