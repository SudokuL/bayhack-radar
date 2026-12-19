#!/usr/bin/env python3
"""对录制的每一帧跑 YOLOv8 人像检测，输出 detections.json。

用法: python3 detect_people.py captures/run1
"""

import json
import os
import sys

import cv2
import numpy as np

MODEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "yolov8s.onnx")


def detect(net, img, conf=0.35, nms=0.45):
    h, w = img.shape[:2]
    s = 640 / max(h, w)
    pad = np.full((640, 640, 3), 114, np.uint8)
    pad[: int(h * s), : int(w * s)] = cv2.resize(img, (int(w * s), int(h * s)))
    net.setInput(cv2.dnn.blobFromImage(pad, 1 / 255, (640, 640), swapRB=True))
    out = net.forward()[0].T  # 8400 x 84
    scores = out[:, 4]        # 第 0 类 = person
    keep = scores > conf
    boxes, sc = out[keep, :4], scores[keep]
    xywh = [[(cx - bw / 2) / s, (cy - bh / 2) / s, bw / s, bh / s] for cx, cy, bw, bh in boxes]
    idx = cv2.dnn.NMSBoxes(xywh, sc.tolist(), conf, nms)
    return [{"box": [round(float(v), 1) for v in xywh[i]], "conf": round(float(sc[i]), 3)} for i in np.array(idx).flatten()]


def main():
    run = sys.argv[1]
    net = cv2.dnn.readNetFromONNX(MODEL)
    frames = sorted(os.listdir(os.path.join(run, "frames")))
    res = {}
    for i, f in enumerate(frames):
        img = cv2.imread(os.path.join(run, "frames", f))
        res[f] = detect(net, img)
        if i % 100 == 0:
            print(i, f, len(res[f]), flush=True)
    json.dump(res, open(os.path.join(run, "detections.json"), "w"))
    n = [len(v) for v in res.values()]
    print("帧数", len(n), "平均每帧人数", round(sum(n) / len(n), 2), "最多", max(n))


if __name__ == "__main__":
    main()
