@echo off
chcp 65001 >nul
cd /d %~dp0
py daily_patrol.py >> patrol.log 2>&1
