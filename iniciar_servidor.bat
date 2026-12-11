@echo off
setlocal
title Escape Room - Backoffice e API (porta 8000)
cd /d "%~dp0"

echo ============================================================
echo   Escape Room Gestao em Saude - Backoffice + API Unity
echo ============================================================
echo.

rem --- Encontrar o Python ---------------------------------------
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo [ERRO] Python nao encontrado.
    echo Instale o Python 3.10 ou superior em https://www.python.org/downloads/
    echo e marque a opcao "Add python.exe to PATH" durante a instalacao.
    pause
    exit /b 1
)

rem --- Criar ambiente virtual na primeira execucao --------------
if not exist ".venv\Scripts\python.exe" (
    echo [1/3] A criar ambiente virtual .venv ...
    %PY% -m venv .venv
    if errorlevel 1 (
        echo [ERRO] Nao foi possivel criar o ambiente virtual.
        pause
        exit /b 1
    )
) else (
    echo [1/3] Ambiente virtual encontrado.
)
set "VPY=.venv\Scripts\python.exe"

rem --- Instalar dependencias apenas se faltarem -----------------
"%VPY%" -c "import fastapi, uvicorn, jinja2, multipart" >nul 2>nul
if errorlevel 1 (
    echo [2/3] A instalar dependencias ^(so na primeira vez^) ...
    "%VPY%" -m pip install --disable-pip-version-check -q -r requirements.txt
    if errorlevel 1 (
        echo [ERRO] Falha ao instalar as dependencias. Verifique a ligacao a Internet.
        pause
        exit /b 1
    )
) else (
    echo [2/3] Dependencias ja instaladas.
)

rem --- Abrir o browser e arrancar o servidor --------------------
echo [3/3] A arrancar o servidor em http://localhost:8000
echo.
echo   Jogo WebGL:  http://localhost:8000
echo   Backoffice:  http://localhost:8000/backoffice
echo   API (docs):  http://localhost:8000/docs
echo.
echo   Para parar o servidor: feche esta janela ou prima Ctrl+C.
echo ============================================================
start "" /min cmd /c "timeout /t 3 /nobreak >nul & start http://localhost:8000/backoffice"
"%VPY%" -m uvicorn main:app --host 127.0.0.1 --port 8000

echo.
echo O servidor parou.
pause
