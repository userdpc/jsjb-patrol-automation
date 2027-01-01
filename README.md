# 安阳工学院 校园网格化平台 · 每日零报告自动化

> 适配对象：安阳工学院统一身份认证（CAS，authserver.ayit.edu.cn）与校园网格化治理平台（jsjb.ayit.edu.cn）。
> 关键词：安阳工学院、AYIT、校园网格化、网格日巡查、零报告、CAS 自动登录、天爱滑块、Playwright、ONNX 缺口识别。

## 目标
每天自动登录安阳工学院统一身份认证（CAS），进入校园网格化治理平台，对本人「网格日巡查」任务提交零报告；已报的任务不重复提交。

## 目录结构
- `config.example.json`：配置模板，复制为 `config.json` 后填写学号密码（`config.json` 不入库）
- `daily_patrol.py`：主脚本（Playwright 登录过滑块 + 调业务接口零报告）
- `run_daily.bat`：手动启动脚本
- `solve_server.py`：本地 ONNX 滑块缺口识别服务（监听 127.0.0.1:8799）
- `requirements.txt`：Python 依赖

## 环境要求
- Windows 10/11
- Python 3.10+（推荐 3.12/3.15）

## 首次配置
在同一个 Python 环境里装好全部依赖即可（识别服务和主脚本共用环境）：
```
pip install -r requirements.txt
playwright install chromium
copy config.example.json config.json   # 然后填入学号和密码
```
- `solver_py` 留空时，识别服务用当前运行主脚本的同一个 Python 启动；`solver_script` 留空时默认为脚本同目录下的 `solve_server.py`，一般无需改动。
- 若识别服务单独装在另一个虚拟环境，再在 `config.json` 里填该环境的 `python.exe` 路径。

## 手动运行
在脚本目录下执行：
```
python daily_patrol.py
```
运行日志写入 `config.json` 里 `log_file` 指定的文件。

## 业务接口（已实测）
- 登录：CAS 统一认证，滑块通过后由 SSO 回调换取平台 token（存 localStorage）。
- `GET /api/grid/patrol/overview?date=YYYY-MM-DD`：今日巡查概览与本人任务列表。
  - 任务字段：`id`、`nodeName`、`nodePath`、`taskStatus`（`pending`/`submitted`）、`patrolResult`（`normal`/`abnormal`）。
- `POST /api/grid/patrol/{id}/zero-report`：对单个待报任务提交零报告，请求体为空。
- 请求头：`Authorization: Bearer <token>`、`X-Role-Context: <role>`。
- 仅对 `taskStatus == "pending"` 的任务发起提交；已报/异常任务不重复 POST。

## 定时运行（Windows 可选）
可用任务计划程序每天定时调用 `pythonw.exe daily_patrol.py`：无控制台窗口、Playwright 无头模式，不弹界面。需要已登录 Windows 会话。

## 注意
- 身份牌约 6 小时有效，脚本每次运行都会重新走 CAS 登录。
- 滑块识别依赖本地 ONNX 服务：把拼图贴到背景左侧合成截图，模型同时检出滑块框与缺口框，按形状匹配出真正缺口；检测不到时回退纯背景缺口检测。置信度低于阈值会自动换图重试，最多 `max_slider_attempts` 次。
- 若账号被临时冻结，脚本会在日志记录错误，需等解冻后再运行，不要短时间内反复提交。
- 本脚本仅适配本校当前的 CAS 页面结构与业务接口，页面改版后选择器/接口可能需要相应调整。
