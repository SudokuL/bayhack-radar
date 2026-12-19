#!/usr/bin/env python3
"""LD6004 侧装标定：以 LD2450 为参照，拟合水平偏转角 + 平移（ICP 式最近邻配对 + Procrustes）。
用法: python3 calib6004_yaw.py captures/side1 captures/side2   （最好远近都有数据）
输出的 yaw / t 对应 radar_node.py 的 --ld6004-yaw 和 --ld6004-offset。"""
import json, math, sys, numpy as np
def load(run):
    rows=[]
    for l in open(run+"/events.jsonl"):
        e=json.loads(l); b=[t["raw"] for t in (e.get("ld6004") or {}).get("targets",[])]
        a=[(t["x"],t["y"]) for t in e["targets"]]
        if a and b: rows.append((a,b,e["t_rx"]))
    return rows
def apply(th,tx,ty,sx,raw):
    x,y=sx*raw[0],raw[1]; c,s=math.cos(th),math.sin(th)
    return c*x-s*y+tx, s*x+c*y+ty
def pairs(rows,p,gate=1.2):
    P=[];Q=[]
    for a,b,_ in rows:
        for raw in b:
            q=apply(*p,raw); d=[math.hypot(q[0]-ax,q[1]-ay) for ax,ay in a]; i=int(np.argmin(d))
            if d[i]<gate: P.append((p[3]*raw[0],raw[1])); Q.append(a[i])
    return np.array(P),np.array(Q)
def fit(rows,sx,iters=30,rot=True):
    p=[0.0,0.0,0.0,sx]
    for it in range(iters):
        gate=3.0 if it<5 else 1.0
        P,Q=pairs(rows,p,gate)
        if len(P)<20: break
        mp,mq=P.mean(0),Q.mean(0)
        if rot:
            H=(P-mp).T@(Q-mq); U,S,Vt=np.linalg.svd(H); Rm=Vt.T@U.T
            if np.linalg.det(Rm)<0: Vt[1]*=-1; Rm=Vt.T@U.T
            th=math.atan2(Rm[1,0],Rm[0,0])
        else: th=0; Rm=np.eye(2)
        t=mq-Rm@mp; p=[th,t[0],t[1],sx]
    return p
def err(rows,p,shift=0):
    ds=[]
    n=len(rows)
    for k,(a,b,_) in enumerate(rows):
        a2=rows[(k+shift)%n][0]
        for raw in b:
            q=apply(*p,raw); ds.append(min(math.hypot(q[0]-ax,q[1]-ay) for ax,ay in a2))
    return np.median(ds), len(ds)
sets={r:load(r) for r in sys.argv[1:]}
allrows=sum(sets.values(),[])
for rot in (False,True):
  for sx in (1,-1):
    p=fit(allrows,sx,rot=rot)
    print(f"rot={rot} sx={sx:+d}  yaw={math.degrees(p[0]):+.1f}° t=({p[1]:+.2f},{p[2]:+.2f})",
      " | ".join(f"{r.split('/')[-1]} {err(rows,p)[0]:.2f}m (错开{err(rows,p,len(rows)//3)[0]:.2f})" for r,rows in sets.items()))
