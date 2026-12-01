@echo off
rem Запуск монитора вакансий без консольного окна.
rem Используется ярлыком в shell:startup или Планировщиком заданий.
rem Пути подставьте свои (см. AUTOSTART_WINDOWS.md).

set PROJECT_DIR=%~dp0
if exist "%PROJECT_DIR%.venv\Scripts\pythonw.exe" (
    start "" "%PROJECT_DIR%.venv\Scripts\pythonw.exe" main.py
) else (
    start "" pythonw.exe main.py
)
