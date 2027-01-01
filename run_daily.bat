@echo off
chcp 65001 >nul
cd /d E:\jsjb_patrol
py E:\jsjb_patrol\daily_patrol.py >> E:\jsjb_patrol\patrol.log 2>&1
