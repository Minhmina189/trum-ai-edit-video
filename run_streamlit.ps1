$env:PATH = [System.Environment]::GetEnvironmentVariable("PATH","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("PATH","User")
Set-Location $PSScriptRoot
python -m streamlit run app.py --server.port 8501 --server.headless true
