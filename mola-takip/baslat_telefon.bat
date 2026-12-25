@echo off
chcp 65001 >nul
title Mola Takip Sistemi
cd /d "%~dp0"

echo.
echo   Mola Takip Sistemi baslatiliyor...
echo.

call :python_bul
if defined PY goto kutuphane

echo   Bilgisayarda Python bulunamadi. Simdi otomatik kurulacak (internet gerekir).
echo.
where winget >nul 2>nul
if errorlevel 1 goto elle_kur
winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
call :python_bul
if defined PY goto kutuphane

:elle_kur
echo.
echo   Python otomatik kurulamadi. Lutfen elle kurun:
echo     1) https://www.python.org/downloads adresinden Python'u indirin
echo     2) Kurulumun ilk ekraninda "Add python.exe to PATH" kutusunu isaretleyin
echo     3) Kurulum bitince baslat.bat dosyasina tekrar cift tiklayin
echo.
start "" https://www.python.org/downloads/
pause
exit /b 1

:kutuphane
"%PY%" -c "import flask, qrcode, cryptography" >nul 2>nul
if not errorlevel 1 goto calistir
echo   Gerekli kutuphaneler kuruluyor, ilk seferde biraz surebilir...
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo   Kutuphaneler kurulamadi. Internet baglantinizi kontrol edin.
  pause
  exit /b 1
)

:calistir
echo.
echo   TELEFON MODU: ayni Wi-Fi agindaki telefonlar baglanabilir. Adres asagida yazacak.
echo   Sadece guvendiginiz bir agda kullanin.
echo   Kapatmak icin bu pencereyi kapatin.
echo.
"%PY%" app.py --telefon
pause
exit /b 0

rem ---------------------------------------------------------------
rem Calisan bir Python arar. (Microsoft Store kisayolu sahte "python"
rem oldugu icin, surumunu gercekten yazdirabiliyor mu diye kontrol edilir.)
:python_bul
set PY=
python --version >nul 2>nul && set "PY=python" && goto :eof
py -3 --version >nul 2>nul && set "PY=py" && goto :eof
for /d %%D in ("%LocalAppData%\Programs\Python\Python3*") do (
  if exist "%%D\python.exe" set "PY=%%D\python.exe"
)
if defined PY goto :eof
for /d %%D in ("%ProgramFiles%\Python3*") do (
  if exist "%%D\python.exe" set "PY=%%D\python.exe"
)
goto :eof
