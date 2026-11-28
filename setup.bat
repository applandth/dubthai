@echo off
cd /d "%~dp0"
if not exist .venv python -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\pip install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cu124
.venv\Scripts\pip install -r requirements.txt
rem natural Thai voice (F5-TTS-THAI) + voice remover (Demucs) live in their own environment
if not exist .venv_f5 python -m venv .venv_f5
.venv_f5\Scripts\python -m pip install --upgrade pip
.venv_f5\Scripts\pip install torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124
.venv_f5\Scripts\pip install f5-tts-th soundfile
echo.
echo Setup finished. Double-click dub_browser.bat to start.
pause
