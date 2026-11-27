@echo off
chcp 65001 >nul
title Satis Mail Merkezi
cd /d "%~dp0"

REM ---- Python'u bul (normal kurulum veya Anaconda)
set "PY="
python --version >nul 2>&1 && set "PY=python"
if not defined PY py -3 --version >nul 2>&1 && set "PY=py -3"
if not defined PY for %%P in ("%USERPROFILE%\anaconda3\python.exe" "%LOCALAPPDATA%\anaconda3\python.exe" "C:\ProgramData\anaconda3\python.exe" "%USERPROFILE%\miniconda3\python.exe" "%LOCALAPPDATA%\miniconda3\python.exe" "C:\ProgramData\miniconda3\python.exe" "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" "%LOCALAPPDATA%\Programs\Python\Python310\python.exe") do (
    if not defined PY if exist %%P set "PY=%%~P"
)
if not defined PY (
    echo.
    echo [HATA] Python bulunamadi. https://www.python.org/downloads/ adresinden kurun
    echo        ^(kurulumda "Add python.exe to PATH" kutusunu isaretleyin^) ve bu dosyayi tekrar calistirin.
    pause
    exit /b 1
)

REM ---- Ilk calistirmada kurulum (sadece bir kez, birkac dakika surer)
if not exist ".venv\Scripts\python.exe" (
    echo Ilk kurulum yapiliyor, lutfen bekleyin...
    "%PY%" -m venv .venv 2>nul || %PY% -m venv .venv
    if not exist ".venv\Scripts\python.exe" (
        echo [HATA] Sanal ortam olusturulamadi.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [HATA] Paketler kurulamadi. Internet baglantisini kontrol edip tekrar deneyin.
        rmdir /s /q .venv
        pause
        exit /b 1
    )
)

REM ---- Guncellemeyle gelen yeni paketler varsa kur (zaten kuruluysa birkac saniye surer)
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt

REM ---- Bos port bul (8501 vb. baska programlarla cakismasin)
set "PORT="
for /f %%p in ('".venv\Scripts\python.exe" bos_port.py 8765') do set "PORT=%%p"
if not defined PORT set "PORT=8765"

REM ---- Arka plan servisi (otomatik gonderim, otomatik takip, gelen kutusu taramasi)
start "Satis Mail - ARKA PLAN SERVISI (kapatmayin)" /min ".venv\Scripts\python.exe" worker.py

REM ---- Tarayiciyi birkac saniye sonra ac
start "" cmd /c "timeout /t 6 >nul & start http://localhost:%PORT%"

echo.
echo  Satis Mail Merkezi calisiyor:  http://localhost:%PORT%
echo  Ekip ayni agdan:               http://%COMPUTERNAME%:%PORT%
echo  Kapatmak icin bu pencereyi ve "ARKA PLAN SERVISI" penceresini kapatin.
echo.
".venv\Scripts\python.exe" -m streamlit run app.py --server.port %PORT% --server.address 0.0.0.0 --server.headless true
pause
