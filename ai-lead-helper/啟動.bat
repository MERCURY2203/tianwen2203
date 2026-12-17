@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo 找不到 Python。請先到 https://www.python.org/downloads/ 安裝 Python 3.10 以上版本，
  echo 安裝時記得勾選 "Add python.exe to PATH"，裝好後再雙擊本文件。
  pause
  exit /b
)
if not exist .venv (
  echo 第一次運行，正在準備環境，需要幾分鐘…
  python -m venv .venv
)
call .venv\Scripts\activate.bat
pip install -r requirements.txt -q -i https://pypi.tuna.tsinghua.edu.cn/simple
echo.
echo 程序已啟動，瀏覽器會自動打開 http://127.0.0.1:5000
echo 使用期間請不要關閉這個黑色視窗。
python app.py
pause
