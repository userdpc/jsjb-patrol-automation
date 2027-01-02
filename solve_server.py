# -*- coding: utf-8 -*-
"""天爱滑块缺口本地求解服务（ONNX 深度学习识别，OpenCV DNN 推理）

思路：把拼图按原位贴到背景左侧合成一张截图，single_cls 模型同时检出
滑块框与缺口框，再按形状（宽/高/中线高）匹配出真正的缺口框；
距离 = 缺口左缘 - 滑块左缘。失败时回退 multi_cls 纯背景缺口检测。
"""
import base64, os, json
from http.server import BaseHTTPRequestHandler, HTTPServer
import cv2
import numpy as np
from captcha_recognizer.recognizer import Recognizer

REC = Recognizer()
DEBUG_DIR = os.path.join(os.environ['TEMP'], 'capimg')
os.makedirs(DEBUG_DIR, exist_ok=True)


def decode_b64(s, mode):
    arr = np.frombuffer(base64.b64decode(s), np.uint8)
    return cv2.imdecode(arr, mode)


def paste_piece(bg, pv):
    h, w = bg.shape[:2]
    comp = bg.copy()
    if pv is None or pv.shape[2] != 4:
        return comp, None
    alpha = pv[:, :, 3:4].astype(np.float32) / 255.0
    ph, pw = pv.shape[:2]
    ph, pw = min(ph, h), min(pw, w)
    roi = comp[:ph, :pw].astype(np.float32)
    comp[:ph, :pw] = (pv[:ph, :pw, :3].astype(np.float32) * alpha[:ph, :pw] + roi * (1 - alpha[:ph, :pw])).astype(np.uint8)
    ys, xs = np.where(pv[:, :, 3] > 20)
    pv_left = int(xs.min()) if len(xs) else 0
    return comp, pv_left


def solve(bg, pv):
    # 1) 合成截图 + single_cls 双框识别
    comp, pv_left = paste_piece(bg, pv)
    dets = REC.predict(model=REC.single_cls_model, source=comp)
    if dets:
        dets.sort(key=lambda d: d['box'][0])
        slider = dets[0]
        others = dets[1:]
        if others:
            gap = min(others, key=lambda d: REC.calculate_difference(slider, d))
            dist = int(gap['box'][0] - slider['box'][0])
            return {'x': dist, 'box': [int(v) for v in gap['box']],
                    'slider': [int(v) for v in slider['box']],
                    'conf': round(float(gap['confidence']), 3),
                    'pv_left': pv_left if pv_left is not None else 0,
                    'mode': 'composite'}

    # 2) 回退：multi_cls 纯背景缺口检测，取最高置信
    box, conf = REC.identify_gap(bg, is_single=False)
    if box:
        return {'x': int(box[0]) - (pv_left or 0), 'box': [int(v) for v in box],
                'conf': round(float(conf), 3), 'pv_left': pv_left or 0,
                'mode': 'multi-fallback'}
    return {'x': None, 'box': None, 'conf': 0.0, 'mode': 'none'}


class H(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def do_GET(self):
        body = b'ok'
        self.send_response(200)
        self._cors()
        self.send_header('Content-Type', 'text/plain')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(200)
        self._cors()
        self.end_headers()

    def do_POST(self):
        n = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(n).decode()
        try:
            data = json.loads(body)
            bg = decode_b64(data['bg'], cv2.IMREAD_COLOR)
            pv = decode_b64(data['pv'], cv2.IMREAD_UNCHANGED) if data.get('pv') else None
            res = solve(bg, pv)
            cv2.imwrite(os.path.join(DEBUG_DIR, 'latest_bg.png'), bg)
            out = json.dumps(res).encode()
            self.send_response(200)
            self._cors()
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(out)))
            self.end_headers()
            self.wfile.write(out)
        except Exception as e:
            out = json.dumps({'error': str(e)}).encode()
            self.send_response(500)
            self._cors()
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    def log_message(self, *a):
        pass


if __name__ == '__main__':
    HTTPServer(('127.0.0.1', 8799), H).serve_forever()
