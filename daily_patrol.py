# -*- coding: utf-8 -*-
"""
校园网格化治理平台 —— 每日网格日巡查（零报告）自动脚本
流程：CAS 统一身份认证登录（自动过天爱滑块） -> 读取今日巡查任务 -> 对未提交项一键零报告。
已提交的任务绝不重复提交。
"""
import base64, json, os, subprocess, sys, time, datetime, urllib.request, urllib.error
import requests
from playwright.sync_api import sync_playwright

BASE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(BASE, "config.json"), encoding="utf-8"))
if not os.path.isabs(CFG["log_file"]):
    CFG["log_file"] = os.path.join(BASE, CFG["log_file"])


def log(msg):
    line = "[%s] %s" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    with open(CFG["log_file"], "a", encoding="utf-8") as f:
        f.write(line + "\n")


SOLVER_HEALTH = CFG["solver_url"].rsplit("/", 1)[0] + "/health"


def _solver_online():
    try:
        urllib.request.urlopen(SOLVER_HEALTH, timeout=2)
        return True
    except urllib.error.HTTPError:
        # 有 HTTP 响应即说明服务进程已起来
        return True
    except Exception:
        return False


def ensure_solver():
    """确保本地 ONNX 识别服务在 8799 端口运行。

    返回本次新拉起的进程句柄；若服务原本已在线则返回 None。
    """
    if _solver_online():
        return None
    log("启动本地识别服务 ...")
    solver_py = CFG.get("solver_py") or sys.executable
    solver_script = CFG.get("solver_script") or os.path.join(BASE, "solve_server.py")
    solver_log = os.path.join(BASE, "solver.log")
    sl = open(solver_log, "ab")
    no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        [solver_py, solver_script],
        cwd=BASE,
        env=os.environ.copy(),
        creationflags=no_window | getattr(subprocess, "DETACHED_PROCESS", 0),
        close_fds=True,
        stdout=sl,
        stderr=subprocess.STDOUT,
    )
    for _ in range(60):
        time.sleep(1)
        if proc.poll() is not None:
            sl.close()
            tail = ""
            try:
                with open(solver_log, "r", encoding="utf-8", errors="replace") as f:
                    tail = f.read()[-800:]
            except Exception:
                pass
            raise RuntimeError("识别服务进程已退出，日志：%s" % tail)
        if _solver_online():
            sl.close()
            return proc
    raise RuntimeError("识别服务 60 秒内未启动")


def stop_solver(proc):
    """结束本次任务拉起的识别服务进程树；原本就存在的服务不动。"""
    if proc is None:
        return
    try:
        if proc.poll() is None:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True,
            )
            log("识别服务已关闭")
    except Exception as e:
        log("关闭识别服务失败: %s" % e)


def call_solver(bg_b64, pv_b64):
    body = json.dumps({"bg": bg_b64, "pv": pv_b64}).encode()
    req = urllib.request.Request(CFG["solver_url"], data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def read_images_js():
    """在页面内把背景/拼图读到 300x180 / 55x180 画布，返回 base64。"""
    return """
    async () => {
        const toB64 = (src, w, h, type) => new Promise(res => {
            const i = new Image();
            i.onload = () => {
                const c = document.createElement('canvas');
                c.width = w; c.height = h;
                c.getContext('2d').drawImage(i, 0, 0, w, h);
                res(c.toDataURL(type).split(',')[1]);
            };
            i.src = src;
        });
        const bg = document.getElementById('tianai-captcha-slider-bg-img');
        const pv = document.getElementById('tianai-captcha-slider-move-img');
        if (!bg || !pv) return null;
        const b = await toB64(bg.src, 300, 180, 'image/jpeg');
        const p = await toB64(pv.src, 55, 180, 'image/png');
        return {bg: b, pv: p};
    }
    """


def solve_slider(page):
    """等待验证码出现 -> 识别 -> 拖动。返回是否成功离开 CAS。"""
    page.wait_for_selector("#tianai-captcha-slider-bg-img", timeout=15000)
    for attempt in range(1, CFG["max_slider_attempts"] + 1):
        time.sleep(0.6)
        imgs = page.evaluate(read_images_js())
        if not imgs:
            continue
        try:
            res = call_solver(imgs["bg"], imgs["pv"])
        except Exception as e:
            log("识别调用失败: %s" % e)
            continue
        dist = res.get("x")
        conf = res.get("conf", 0)
        log("第 %d 次识别: dist=%s conf=%s" % (attempt, dist, round(conf, 3)))
        if dist is None or conf < CFG["min_confidence"]:
            # 置信度不足，刷新换图
            page.evaluate("document.getElementById('tianai-captcha-slider-refresh-btn').click()")
            time.sleep(0.8)
            continue

        btn = page.locator("#tianai-captcha-slider-move-btn")
        box = btn.bounding_box()
        if not box:
            continue
        x0 = box["x"] + box["width"] / 2
        y0 = box["y"] + box["height"] / 2
        x1 = x0 + dist
        steps = 18
        page.mouse.move(x0, y0)
        page.mouse.down()
        for i in range(1, steps + 1):
            x = x0 + (x1 - x0) * i / steps
            y = y0 + (1.5 if i % 2 else -1.5)
            page.mouse.move(x, y, steps=1)
            time.sleep(0.016)
        page.mouse.up()
        time.sleep(2.2)
        if "jsjb.ayit.edu.cn" in page.url or "authserver" not in page.url:
            return True
        # 失败 -> 刷新重试
        if page.query_selector("#tianai-captcha-slider-refresh-btn"):
            page.evaluate("document.getElementById('tianai-captcha-slider-refresh-btn').click()")
    return False


def login(page):
    page.goto(CFG["cas_login_url"])
    page.wait_for_selector('input[name="username"]')
    page.fill('input[name="username"]', CFG["account"])
    page.fill('input[type="password"]', CFG["password"])
    # 点登录触发验证码
    page.locator('button:has-text("登录"), button[type=submit]').first.click()
    ok = solve_slider(page)
    if not ok:
        raise RuntimeError("滑块多次尝试未通过")
    page.wait_for_url("**/portal**", timeout=15000)
    time.sleep(1.0)
    token = page.evaluate("localStorage.getItem('token')")
    role = page.evaluate("localStorage.getItem('active_role')")
    if not token:
        raise RuntimeError("登录后未取到 token")
    return token, role


def api_request(token, role, method, path, body=None):
    headers = {"Authorization": "Bearer " + token, "Accept": "application/json"}
    if role:
        headers["X-Role-Context"] = role
    url = CFG["api_base"] + path
    r = requests.request(method, url, headers=headers, json=body, timeout=15, verify=False)
    r.raise_for_status()
    return r.json().get("data")


def main():
    import urllib3
    urllib3.disable_warnings()
    solver_proc = ensure_solver()
    try:
        today = datetime.date.today().strftime("%Y-%m-%d")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=CFG["headless"])
            page = browser.new_page()
            token, role = login(page)
            browser.close()

        overview = api_request(token, role, "GET", "/grid/patrol/overview?date=" + today)
        tasks = overview.get("myTasks", [])
        pending = [t for t in tasks if t.get("taskStatus") == "pending"]
        log("今日应报 %d，已报 %d，待报 %d" % (
            overview["mySummary"]["total"], overview["mySummary"]["submitted"], len(pending)))

        if not pending:
            log("今日巡查已完成，无需重复提交。")
            return

        for t in pending:
            tid = t["id"]
            api_request(token, role, "POST", "/grid/patrol/%d/zero-report" % tid, {})
            log("已提交零报告: 任务 %s / %s（%s）" % (tid, t.get("nodeName"), t.get("nodePath", "")))

        final = api_request(token, role, "GET", "/grid/patrol/overview?date=" + today)
        s = final["mySummary"]
        log("完成率 %s%%，零报告 %d，异常 %d" % (s["completionRate"], s["normal"], s["abnormal"]))
    finally:
        stop_solver(solver_proc)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log("出错: %s" % e)
        sys.exit(1)
