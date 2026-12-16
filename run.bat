@echo off
setlocal
cd /d "%~dp0"
if not defined PYTHON set "PY=python"
"%PY%" -m chatwheel2 %*
