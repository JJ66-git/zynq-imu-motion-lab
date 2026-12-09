import math
from statistics import mean, pstdev
from xml.sax.saxutils import escape

TASKS = {"pan": "运镜防抖", "still": "静止参考", "digit": "数字空写"}
RULESET = "P2-质量规则 1.0"
HEADER = "origin,seq,ms,ax_mg,ay_mg,az_mg,gx_dps,gy_dps,gz_dps,fx_mg,fy_mg,state,candidate,command,page,detail"


def window_rest(rows):
    if len(rows) < 70:
        return False
    cols = list(zip(*[r[2:8] for r in rows]))
    centre = [mean(c) for c in cols]
    spreads = []
    for c in cols:
        v = sorted(c)
        spreads.append(v[int(.95*(len(v)-1))] - v[int(.05*(len(v)-1))])
    return (850 <= math.hypot(*centre[:3]) <= 1150 and math.hypot(*centre[3:]) < 12
            and max(spreads[:3]) <= 45 and max(spreads[3:]) <= 4)


def lowpass(rows, cutoff=1.5):
    """逐点处理 Z 轴角速度。旁路或数据断开时，用本次输入重新起算。"""
    output = []
    previous = None
    for row in rows:
        current = float(row[7])
        dt_ms = 0 if previous is None else row[1] - previous[1]
        continuous = previous is not None and row[0] == previous[0] + 1 and 0 < dt_ms <= 20
        if cutoff == 0 or not continuous:
            filtered = current
        else:
            gain = -math.expm1(-2 * math.pi * cutoff * dt_ms / 1000)
            filtered += gain * (current - filtered)
        output.append(filtered)
        previous = row
    return output


def trace(rows, count=240, all_axes=False):
    if not rows:
        return []
    filtered = lowpass(rows)
    # Preserve local Z-gyro extremes when reducing a long take for the browser.
    tracked=range(2,8) if all_axes else [7]
    step = max(1, math.ceil(len(rows)/(count/(2*len(tracked)))))
    indices = {0, len(rows)-1}
    breaks=set()
    for i in range(1,len(rows)):
        if rows[i][0] != rows[i-1][0]+1:
            breaks.add(i)
            indices.update((i-1,i))
    for i in range(0, len(rows), step):
        inds = range(i, min(i+step, len(rows)))
        for col in tracked:
            indices.update((min(inds, key=lambda k: rows[k][col]), max(inds, key=lambda k: rows[k][col])))
        indices.update((min(inds,key=lambda k:filtered[k]),max(inds,key=lambda k:filtered[k])))
    return [[round((rows[i][1]-rows[0][1])/1000, 3), *rows[i][2:8], round(filtered[i], 2), rows[i][0],i in breaks] for i in sorted(indices)]


def sustained(values, threshold, length=12):
    run = 0
    for v in values:
        run = run+1 if v > threshold else 0
        if run >= length:
            return True
    return False


def assessment(rows, trial, issues, marks, observed_hz=None):
    checks = []
    def add(label, ok, detail, essential=True):
        checks.append(dict(label=label, ok=bool(ok), detail=detail, essential=essential))
    task = trial["task"]
    n = len(rows)
    seconds = (rows[-1][1]-rows[0][1]+10)/1000 if rows else 0
    gaps = sum(max(0,b[0]-a[0]-1) for a,b in zip(rows,rows[1:]))
    bad_dt = sum(b[1]-a[1] != 10*(b[0]-a[0]) for a,b in zip(rows,rows[1:]))
    add("记录完整", n>0 and not gaps and not bad_dt and not issues,
        "、".join(issues) if issues else f"{n} 组，缺号 {gaps}，时间异常 {bad_dt}")
    add("记录时长", n>=400, f"{seconds:.2f} s；基础 4 s，优质 8 s")
    near = sum(any(abs(v)>=1980 for v in r[2:5]) or any(abs(v)>=248 for v in r[5:8]) for r in rows)
    add("传感器量程", near <= n*.01 and n>0, f"{near} 组接近 ±2 g 或 ±250 °/s；超过 1% 建议减小幅度")
    base = rows[:100]
    still_start = window_rest(base)
    g0 = [mean(r[i] for r in base) if base else 0 for i in (5,6,7)]
    add("起始静止", still_start, "检查首 1 s 的重力模长、角速度和三轴波动；录制后先停 2 s")
    if task != "still":
        gravity = [mean(r[i] for r in base) if base else 0 for i in (2,3,4)]
        add("起始姿态", abs(gravity[0]) < .8*math.hypot(*gravity), "模块 X 轴沿小臂，开始时小臂接近水平，供电脑回放校零")
    speed = [math.hypot(*(r[5+i]-g0[i] for i in range(3))) for r in rows]
    z = [r[7]-g0[2] for r in rows]
    if task == "still":
        good = sum(window_rest(rows[i:i+100]) for i in range(0,n-99,100))
        blocks = n//100
        add("静止覆盖", bool(blocks) and good>=.9*blocks and (not speed or max(speed)<15),
            f"{good}/{blocks} 个完整秒满足静止条件，偏置修正后峰值 {max(speed,default=0):.1f} °/s")
    elif task == "pan":
        pos = sustained(z,12)
        neg = sustained([-v for v in z],12)
        add("有效转动", pos or neg, "Z 轴相对起始均值超过 12 °/s，连续至少 0.12 s")
        add("双向运镜", pos and neg, "分别检查正、反方向的持续转动",False)
    else:
        add("书写动作", sustained(speed,12), "三轴合角速度相对起始均值超过 12 °/s，连续至少 0.12 s")
        add("目标数字", trial.get("digit","") in list("0123456789"), "采用录制前选定的真值；识别正误另行统计")
    add("结束停稳", window_rest(rows[-80:]), "末尾留约 1 s 静止",False)
    add("优质时长", n>=800, f"{seconds:.2f} s，建议至少 8 s",False)
    add("量程余量", near==0, "整段无接近满量程的样本",False)
    if observed_hz is not None:
        add("发布速率", 90<=observed_hz<=110, f"按板端文件发布时间和样本增量估计 {observed_hz:.1f} 组/s",False)
    result = None
    pair = marks.get("begin"), marks.get("end")
    if task == "pan":
        indices = [i for i,r in enumerate(rows) if None not in pair and pair[0] <= r[0] < pair[1]]
        enough = len(indices)>=50
        add("轻抖区间标注", enough, f"标注内 {len(indices)} 组，需至少 0.5 s 才比较 RMS",False)
        if enough:
            y = lowpass(rows)
            raw = [rows[i][7] for i in indices]
            before = pstdev(raw)
            after = pstdev(y[i] for i in indices)
            centre=mean(raw)
            side=0; reversals=0
            for value in raw:
                new=1 if value>centre+2 else -1 if value<centre-2 else side
                if side and new!=side: reversals+=1
                side=new
            add("标注段有可见波动",before>=3 and reversals>=2,
                f"原始 Z 轴交流 RMS {before:.1f} °/s，跨过均值 ±2 °/s 的往返换向 {reversals} 次；优质要求 RMS ≥3 且换向 ≥2 次",False)
            result = {"raw":round(before,3), "filtered":round(after,3), "n":len(indices),
                      "change":round(100*(1-after/before),1) if before>=1 else None}
    grade = ("建议重采" if any(not c["ok"] and c["essential"] for c in checks) else
             "合格" if any(not c["ok"] for c in checks) else "优质")
    return dict(grade=grade, checks=checks, n=n, seconds=round(seconds,3), gaps=gaps, near=near,
                observed_hz=observed_hz, rms=result, rules=RULESET, task_name=TASKS[task],
                peak=round(max(speed,default=0),1))


def svg_chart(rows, result, marks):
    w,h = 1000,355
    p=['<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="355" viewBox="0 0 1000 355">',
       '<rect width="100%" height="100%" fill="white"/><g font-family="Microsoft YaHei, sans-serif" fill="#24384b">',
       '<text x="72" y="28" font-size="18">Z 轴角速度与 1.5 Hz 低通输出</text>',
       '<text x="72" y="53" font-size="13">角速度 (°/s)</text>']
    points = trace(rows, 1600)
    if points:
        span=max(1,points[-1][0])
        amp=max(5,math.ceil(max(max(abs(q[6]),abs(q[7])) for q in points)/5)*5)
        x=lambda t:76+870*t/span
        y=lambda v:170-93*v/amp
        if marks.get("end") is not None and marks.get("begin") is not None:
            marked=[r for r in rows if marks["begin"]<=r[0]<marks["end"]]
            if marked:
                a,b=(x((r[1]-rows[0][1])/1000) for r in (marked[0],marked[-1]))
                p.append(f'<rect x="{a:.1f}" y="72" width="{max(1,b-a):.1f}" height="197" fill="#fff0d4"/>')
        for v in [-amp,0,amp]:
            p.append(f'<path d="M76 {y(v)} H946" stroke="#d6dee5"/><text x="66" y="{y(v)+5}" text-anchor="end">{v}</text>')
        for i in range(6):
            t=span*i/5
            p.append(f'<text x="{x(t):.1f}" y="291" text-anchor="middle">{t:.1f}</text>')
        for idx,color in ((6,"#946432"),(7,"#007d70")):
            # Draw separate paths across missing sequence numbers.
            segments=[]
            for i,q in enumerate(points):
                segments.append(f'{"M" if i==0 or q[9] else "L"}{x(q[0]):.2f} {y(q[idx]):.2f}')
            p.append(f'<path d="{" ".join(segments)}" fill="none" stroke="{color}" stroke-width="1.6"/>')
    p += ['<text x="507" y="316" text-anchor="middle">采样时间 (s)</text>',
          '<text x="72" y="340" font-size="13" fill="#946432">原始 Z</text><text x="151" y="340" font-size="13" fill="#007d70">一阶低通</text>',
          f'<text x="947" y="340" text-anchor="end" font-size="13">{escape(result["task_name"])} · {result["n"]} 组 · 100 Hz 标称采样</text></g></svg>']
    return "".join(p)
