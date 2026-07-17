@echo off
title Trum AI Edit Video
cd /d "%~dp0"

echo Dang khoi dong Trum AI Edit Video...
start "" http://localhost:8501

python -m streamlit run app.py --server.port 8501 --server.headless true

pause
