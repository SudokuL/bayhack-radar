"""树莓派摄像头 + YOLOv8n 人像检测（给 radar_node.py 用，可选）。

依赖: python3-picamera2、python3-opencv，模型 models/yolov8n.onnx
低帧率、低分辨率运行，CPU 占用小；摄像头或模型出错只影响视频，不影响雷达。
"""

from __future__ import annotations

import os
import threading
import time

import numpy as np


class Vision:
    def __init__(self, model: str, fps: float = 4, size=(640, 480), rotate: int = 180,
                 imgsz: int = 640, conf: float = 0.4, quality: int = 70):
        self.model, self.fps, self.size, self.rotate = model, fps, size, rotate
        self.imgsz, self.conf, self.quality = imgsz, conf, quality
        self.cond = threading.Condition()
        self.jpeg: bytes | None = None
        self.seq = 0
        self.people: list = []      # [{"box": [x, y, w, h] 0~1 归一化, "conf": 0.8}]
        self.t = 0.0
        self.infer_ms = 0.0
        self.real_fps = 0.0
        self.error: str | None = None
        threading.Thread(target=self._loop, daemon=True).start()

    def summary(self) -> dict:
        return {"t": self.t, "seq": self.seq, "people": self.people, "fps": round(self.real_fps, 1),
                "infer_ms": round(self.infer_ms), "error": self.error}

    def _detect(self, net, img):
        import cv2

        h, w = img.shape[:2]
        n = self.imgsz
        s = n / max(h, w)
        pad = np.full((n, n, 3), 114, np.uint8)
        pad[: int(h * s), : int(w * s)] = cv2.resize(img, (int(w * s), int(h * s)))
        net.setInput(cv2.dnn.blobFromImage(pad, 1 / 255, (n, n), swapRB=True))
        out = net.forward()[0].T
        keep = out[:, 4] > self.conf          # 第 0 类 = 人
        boxes, sc = out[keep, :4], out[keep, 4]
        xywh = [[float((cx - bw / 2) / s), float((cy - bh / 2) / s), float(bw / s), float(bh / s)]
                for cx, cy, bw, bh in boxes]
        idx = cv2.dnn.NMSBoxes(xywh, sc.tolist(), self.conf, 0.45)
        return [{"box": [round(xywh[i][0] / w, 4), round(xywh[i][1] / h, 4),
                         round(xywh[i][2] / w, 4), round(xywh[i][3] / h, 4)],
                 "conf": round(float(sc[i]), 2)} for i in np.array(idx).flatten()]

    def _loop(self):
        while True:
            cam = None
            try:
                import cv2
                from libcamera import Transform
                from picamera2 import Picamera2

                cv2.setNumThreads(2)   # 留 CPU 给雷达和网页
                net = cv2.dnn.readNetFromONNX(self.model) if os.path.exists(self.model) else None
                if net is None:
                    self.error = f"没有模型 {self.model}，只传视频不检测"
                cam = Picamera2()
                tf = Transform(hflip=1, vflip=1) if self.rotate == 180 else Transform()
                # RGB888 在 numpy 里是 BGR 顺序，正好给 OpenCV 用
                cam.configure(cam.create_video_configuration(main={"size": self.size, "format": "RGB888"},
                                                             raw={"size": (1640, 1232)},  # 全视野模式，和标定一致
                                                             transform=tf, buffer_count=2))
                cam.start()
                period, last = 1.0 / self.fps, 0.0
                while True:
                    wait = last + period - time.time()
                    if wait > 0:
                        time.sleep(wait)
                    now = time.time()
                    if last:
                        self.real_fps = 0.8 * self.real_fps + 0.2 / max(now - last, 1e-3)
                    last = now
                    img = cam.capture_array("main")
                    t = time.time()
                    people = []
                    if net is not None:
                        t1 = time.time()
                        people = self._detect(net, img)
                        self.infer_ms = (time.time() - t1) * 1000
                    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, self.quality])
                    with self.cond:
                        self.jpeg, self.people, self.t = buf.tobytes(), people, t
                        self.seq += 1
                        if net is not None:
                            self.error = None
                        self.cond.notify_all()
            except Exception as exc:  # noqa: BLE001  # 摄像头被占用、排线松了等：过几秒重试
                self.error = f"摄像头: {exc}"
                print(time.strftime("%H:%M:%S"), self.error, flush=True)
                try:
                    if cam:
                        cam.close()
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(5)
