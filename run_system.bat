@echo off
REM Gece dongusu [1-06]: delayed expansion ".env" degerlerindeki "!" karakterlerini
REM sessizce yutar (sifre bozulmasi). Bat'ta "!degisken!" kullanimi yok — düz expansion yeterli.
setlocal
title Agentic Framework Arena - Unified Runner

echo ===============================================================================
echo               AGENTIC FRAMEWORK ARENA - UNIFIED LAUNCHER
echo ===============================================================================
echo  One Task. One Model. Ten Native Frameworks.
echo  Architecture: Dual-Plane Control & Isolated Execution (ADR 0001 - 0016)
echo ===============================================================================
echo.

set "ROOT_DIR=%~dp0"
cd /d "%ROOT_DIR%"

:: Load .env (if present) so ARENA_PROVIDER_API_KEY / ARENA_DESIGN_* reach the API process
if exist "%ROOT_DIR%.env" (
    echo [*] Loading environment from .env ...
    for /f "usebackq eol=# tokens=1,* delims==" %%a in ("%ROOT_DIR%.env") do (
        if not "%%a"=="" if not "%%b"=="" set "%%a=%%b"
    )
) else (
    echo [!] No .env found. Copy .env.example to .env and add your API key:
    echo     ARENA_PROVIDER_API_KEY=sk-...     ^(benchmark LLM calls^)
    echo     ARENA_DESIGN_API_KEY=sk-...       ^(task design / spec generation^)
)
if defined ARENA_PROVIDER_API_KEY (
    echo [*] Provider key detected - benchmark workers will call the real model.
) else (
    echo [!] ARENA_PROVIDER_API_KEY not set - benchmark workers fall back to the mock model.
    echo [!] Ipucu: saglayici secimi, anahtar girisi ve canli dogrulamayi tek komutta
    echo     yapmak icin su komutu calistirin ^(yeni depoda 1 dakikada kurulum^):
    echo         uv run --package arena-cli arena setup     ^(veya^: python -m arena_cli setup^)
    echo     Saglayici tablosu ve anahtar kaynaklari: docs\providers.md
)

:: Configure PYTHONPATH for all kernel, contracts, SDKs, and services
set "PYTHONPATH=%ROOT_DIR%packages\kernel\src;%ROOT_DIR%packages\contracts\python\src;%ROOT_DIR%packages\worker-sdk\python\src;%ROOT_DIR%packages\shared-tool-sdk\src;%ROOT_DIR%services\experiment_controller\src;%ROOT_DIR%services\model_gateway\src;%ROOT_DIR%services\tool_broker\src;%ROOT_DIR%services\builder\src;%ROOT_DIR%services\telemetry\src;%ROOT_DIR%services\evaluation\src;%ROOT_DIR%services\recommendation\src;%ROOT_DIR%services\artifact_exporter\src;%ROOT_DIR%apps\api\src;%ROOT_DIR%apps\cli\src"

echo [*] Checking Python environment...
where python >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [ERROR] Python not found in PATH! Please install Python 3.12+.
    pause
    exit /b 1
)

echo [*] Checking Node.js environment...
where npm >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [ERROR] Node/npm not found in PATH! Please install Node.js 18+.
    pause
    exit /b 1
)

REM --- Gece dongusu [1-01] P0: bagimlilik on-kontrolu (taze klon yolu) ---
if not exist "%ROOT_DIR%.venv\Scripts\python.exe" (
    echo [*] .venv bulunamadi - bagimliliklar kuruluyor ^(uv sync^) ...
    where uv >nul 2>&1
    if %ERRORLEVEL% equ 0 (
        pushd "%ROOT_DIR%"
        uv sync
        popd
    ) else (
        python -m uv sync
    )
)
if not exist "%ROOT_DIR%.venv\Scripts\python.exe" (
    echo [ERROR] .venv kurulamadi. Manuel kurulum:
    echo     pip install uv
    echo     uv sync
    echo     npx pnpm install
    echo Ardindan run_system.bat'i tekrar calistirin.
    pause
    exit /b 1
)
if not exist "%ROOT_DIR%apps\web\node_modules" (
    echo [*] Web bagimliliklari kuruluyor ^(pnpm install^) ...
    pushd "%ROOT_DIR%apps\web"
    call npx pnpm install
    popd
)

echo [*] Starting FastAPI Backend on http://127.0.0.1:8080 (supervised: health-probe + auto-restart + logs\api.log) ...
REM Gece dongusu [1-01]: API cocugu VENV yorumlayicisiyla baslatilir — sistem
REM python'u bagimsizliksiz olabilir; supervisor cocugu sys.executable ile uretir.
start "Agentic Arena - API (Port 8080)" cmd /k "cd /d "%ROOT_DIR%" && set "PYTHONPATH=%PYTHONPATH%" && "%ROOT_DIR%.venv\Scripts\python.exe" scripts\supervise_api.py"

echo [*] Starting Vite Web UI on http://127.0.0.1:3000 ...
start "Agentic Arena - Web UI (Port 3000)" cmd /k "cd /d "%ROOT_DIR%apps\web" && npm run dev -- --host 127.0.0.1 --port 3000"

echo [*] Waiting for API health (http://127.0.0.1:8080/healthz) ...
set /a HEALTH_TRIES=0
:wait_health
set /a HEALTH_TRIES+=1
if %HEALTH_TRIES% gtr 90 goto :health_failed
timeout /t 2 /nobreak >nul
if %HEALTH_TRIES% EQU 15 echo [*] ... 30 sn (heavy first-time imports; cold boot can take 1-3 min)
if %HEALTH_TRIES% EQU 30 echo [*] ... 60 sn (still waiting)
if %HEALTH_TRIES% EQU 45 echo [*] ... 90 sn (still waiting)
if %HEALTH_TRIES% EQU 60 echo [*] ... 120 sn (still waiting; the supervisor keeps retrying on its own)
if %HEALTH_TRIES% EQU 75 echo [*] ... 150 sn (still waiting)
curl.exe -s -o NUL -w "%%{http_code}" http://127.0.0.1:8080/healthz | findstr "200" >nul
if %ERRORLEVEL% neq 0 goto :wait_health
goto :health_ok

:health_failed
echo.
echo [ERROR] API 180 saniye icinde saglikli hale gelmedi. Teşhis icin:
echo     logs\api.log        ^(API cikti izi^)
echo     logs\supervisor.log ^(supervizor yeniden baslatma kayitlari^)
echo [!] Not: ilk baslatmada agir importlar (fastapi, tiktoken) + antivirus taramasi
echo     boot sureni 1-3 dakikaya cikarabilir; supervizor yine de API'yi ayakta tutar.
echo [!] Tarayici acilmadi; "SYSTEM RUNNING" bildirimi YALANDIR ve artik basilmaz.
pause
exit /b 1

:health_ok
echo [*] API saglikli - tarayici aciliyor ...
start http://localhost:3000

echo.
echo ===============================================================================
echo                     SYSTEM RUNNING SUCCESSFULLY!
echo ===============================================================================
echo  Web UI:        http://localhost:3000
echo  API Docs:      http://localhost:8080/docs
echo  OpenAPI Spec:  http://localhost:8080/openapi.json
echo.
echo  Quick Commands (run in a new terminal):
echo    - Run E2E Benchmark across 10 frameworks:
echo        python scripts\demo_benchmark.py
echo.
echo    - Run full automated test suite:
echo        pytest tests -q
echo.
echo  To shut down services, close the opened backend and web UI terminal windows.
echo ===============================================================================
echo.
pause
