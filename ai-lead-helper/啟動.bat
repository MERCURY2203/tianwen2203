@echo off
chcp 65001 >nul
title AI 獲客助手（使用期間請不要關閉）
cd /d "%~dp0"
set PYTHONUTF8=1
set PLAYWRIGHT_DOWNLOAD_HOST=https://npmmirror.com/mirrors/playwright

python -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
if errorlevel 1 (
  echo [錯誤] 找不到可用的 Python（需要 3.9 以上）。
  echo 請到 https://www.python.org/downloads/ 下載安裝，安裝時勾選 "Add python.exe to PATH"，
  echo 裝好後重新雙擊本文件。
  pause
  exit /b
)

if exist .venv\Scripts\python.exe goto venv_ok
echo 第一次運行，正在準備環境…
if exist .venv rmdir /s /q .venv
python -m venv .venv
if errorlevel 1 (
  echo [錯誤] 建立運行環境失敗。請把這個視窗截圖發給 Claude。
  pause
  exit /b
)
:venv_ok

echo 正在檢查需要的組件…
.venv\Scripts\python.exe -m pip install -r requirements.txt -q --disable-pip-version-check -i https://pypi.tuna.tsinghua.edu.cn/simple
if errorlevel 1 (
  echo 鏡像源安裝失敗，改用官方源重試…
  .venv\Scripts\python.exe -m pip install -r requirements.txt -q --disable-pip-version-check
)
if errorlevel 1 (
  echo [錯誤] 組件安裝失敗，請檢查網絡，或把這個視窗截圖發給 Claude。
  pause
  exit /b
)

.venv\Scripts\python.exe app.py
echo.
echo 程序已結束。如果上面有紅字或錯誤，請截圖發給 Claude。
pause
