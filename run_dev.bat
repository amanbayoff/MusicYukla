@echo off
rem .exe yig'masdan, to'g'ridan-to'g'ri Python bilan ishga tushirish (build.bat bir marta ishlagan bo'lsa).
cd /d "%~dp0"
call ".venv\Scripts\activate.bat"
python main.py
