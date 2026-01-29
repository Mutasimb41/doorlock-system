@echo off
setlocal

set DATESTAMP=%DATE:~10,4%-%DATE:~4,2%-%DATE:~7,2%
set TIMEHH=%TIME:~0,2%
if "%TIMEHH:~0,1%"==" " set TIMEHH=0%TIMEHH:~1,1%
set TIMESTAMP=%DATESTAMP%_%TIMEHH%-%TIME:~3,2%

REM ===== EDIT THESE =====
set PGPASSWORD=EntryPass
set PG_BIN=C:\Program Files\PostgreSQL\16\bin
set PG_HOST=localhost
set PG_PORT=5433
set PG_USER=doorlock_user
set PG_DB=doorlock_db
set OUTDIR=C:\doorlock_backups
REM =======================

"%PG_BIN%\pg_dump.exe" -h %PG_HOST% -p %PG_PORT% -U %PG_USER% -F c -b -f "%OUTDIR%\%PG_DB%_%TIMESTAMP%.backup" %PG_DB%

if %ERRORLEVEL% NEQ 0 (
  echo Backup FAILED
  exit /b 1
)

echo Backup complete: %OUTDIR%\%PG_DB%_%TIMESTAMP%.backup
endlocal
