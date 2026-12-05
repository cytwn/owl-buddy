"""飛行引擎（owl_flight）的自動測試：python -I tests/test_flight.py（全部通過會印「全部通過」）。

用數字檢查 12-03 的設計要求有沒有做到：不要太快、拍翅與滑翔交替、轉身自然（經過正面、翻面藏在正面圖後、
不倒著飛、傾斜不抖）、起飛降落不跳、路線不單一（每次不同、不連續重複），而且一定飛回原位、不飛出螢幕。
"""
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import owl_flight as F  # noqa: E402

PASS = []
DT = 1 / 60


def check(name, cond):
    if not cond:
        raise AssertionError(name)
    PASS.append(name)


def run(fl, dt=DT, limit=90.0):
    frames, t = [], 0.0
    while t < limit:
        f = fl.step(dt)
        t += dt
        frames.append((t, f, fl.wmode, fl.v))
        if f.done:
            break
    return frames


def has_fly(f):
    return any(lay.pose in F.FLY_POSES and lay.alpha > 0.003 for lay in f.layers)


def side_visible(f):
    """看得到側面飛行圖（會因為往左飛而翻面的那幾張）。"""
    return any(lay.pose in F.FLY_POSES and lay.pose not in F.NO_MIRROR and lay.alpha > 0.02 for lay in f.layers)


SCREENS = {"主螢幕": (0, 0, 1920, 1032), "左邊副螢幕": (-1920, 0, 0, 1032), "筆電小螢幕": (0, 0, 1366, 728)}
STARTS = {"右下角": (0.88, 0.83), "正中間": (0.5, 0.5), "左上": (0.15, 0.2)}

# ---------------------------------------------------------------- 每條路線 × 每種螢幕 × 起點
worst = {"v": 0.0, "jump": 0.0, "tilt": 0.0, "dur": (99.0, 0.0), "dtilt": 0.0, "back": 0.0, "turns": 0}
for sname, area in SCREENS.items():
    l, t, r, b = area
    for pname, (fx, fy) in STARTS.items():
        start = (l + (r - l) * fx, t + (b - t) * fy)
        for kind in F.ROUTES:
            for seed in range(4):
                rng = random.Random(f"{sname}{pname}{kind}{seed}")
                fl = F.Flight(F.plan_route(kind, area, start, rng), rng, sit_size=130, fly_size=156, area=area)
                fr = run(fl)
                last = fr[-1][1]
                tag = f"{sname}／{pname}／{F.ROUTE_NAMES[kind]}#{seed}"
                check(f"{tag}：飛完", last.done)
                check(f"{tag}：回到原位", math.dist((last.x, last.y), start) < 1.0)
                check(f"{tag}：最後是坐姿、沒有傾斜", last.layers == [F.Layer(F.SIT, 1.0, 130)] and last.tilt == 0)
                dur = fr[-1][0]
                worst["dur"] = (min(worst["dur"][0], dur), max(worst["dur"][1], dur))
                check(f"{tag}：一趟 6～26 秒（{dur:.1f}）", 6 <= dur <= 26)
                vmax = max(v for *_x, v in fr)
                worst["v"] = max(worst["v"], vmax)
                check(f"{tag}：最快不超過每秒 {F.V_MAX:.0f} 像素", vmax <= F.V_MAX + 0.01)
                tilts = [abs(f.tilt) for _t, f, *_ in fr]
                worst["tilt"] = max(worst["tilt"], max(tilts))
                check(f"{tag}：傾斜不超過 16 度", max(tilts) <= 16)
                # 每一格移動量：最快 310 像素/秒 ÷ 60 格 ≈ 5.2，加上拍翅起伏（每格最多約 1.6）和風（約 0.5）不該超過 8；
                # 這一項抓的是「瞬間跳位」那種錯（例如換圖、換段時位置沒接上），不是限制正常起伏
                jumps = [math.dist((a.x, a.y), (c.x, c.y)) for (_1, a, *_2), (_3, c, *_4) in zip(fr, fr[1:])]
                worst["jump"] = max(worst["jump"], max(jumps))
                check(f"{tag}：每一格不會跳（最多 {max(jumps):.1f} 像素）", max(jumps) <= 8.0)
                # 不飛出螢幕：離起點 250 像素以外的位置，都要在螢幕內縮後的範圍裡
                bl, bt, br, bb = F.inner_box(area)
                o = F.OVERSHOOT + 9
                far = [(f.x, f.y) for _t, f, *_ in fr if math.dist((f.x, f.y), start) > 250]
                check(f"{tag}：不飛出螢幕", all(bl - o <= x <= br + o and bt - o <= y <= bb + o for x, y in far))
                # 轉身：側面圖換方向時，前後兩格不會都看得到側面（翻面藏在正面圖後面；
                # 換方向後下一格開始淡入的是新方向的側面，這不算看得到翻面）
                flips = [(a, c) for (_1, a, *_2), (_3, c, *_4) in zip(fr, fr[1:])
                         if a.mirror != c.mirror and has_fly(a) and has_fly(c)]
                check(f"{tag}：轉身時翻面藏在正面圖後面", all(not (side_visible(a) and side_visible(c))
                                                          for a, c in flips))
                fronts = sum(1 for (_1, a, *_2), (_3, c, *_4) in zip(fr, fr[1:])
                             if not any(l.pose == F.FLY_FRONT and l.alpha == 1 for l in a.layers)
                             and any(l.pose == F.FLY_FRONT and l.alpha == 1 for l in c.layers))
                check(f"{tag}：每次轉身都經過正面（轉 {fl.turns} 次）", fronts == fl.turns)
                worst["turns"] += fl.turns
                # 傾斜不抖：每一格最多變 1.5 度
                dt_max = max(abs(c.tilt - a.tilt) for (_1, a, *_2), (_3, c, *_4) in zip(fr, fr[1:])
                             if a.phase in ("fly", "lift") and c.phase in ("fly", "lift"))
                worst["dtilt"] = max(worst["dtilt"], dt_max)
                check(f"{tag}：傾斜每格最多變 1.5 度（{dt_max:.2f}）", dt_max <= 1.5)
                # 不倒著飛：橫向明顯在飛（每秒 80 像素以上）時，臉朝的方向要跟飛的方向一樣（轉身中不算）
                fly_fr = [(f, i) for i, (_t, f, *_x) in enumerate(fr) if f.phase == "fly" and side_visible(f)]
                xs = [f.x for _t, f, *_x in fr]
                back = [1 for f, i in fly_fr if 0 < i < len(fr) - 1 and abs(xs[i + 1] - xs[i - 1]) / (2 * DT) > 80
                        and ((xs[i + 1] - xs[i - 1] > 0) == f.mirror)]
                ratio = len(back) / max(1, len(fly_fr))
                worst["back"] = max(worst["back"], ratio)
                check(f"{tag}：幾乎不會倒著飛（{ratio:.1%}）", ratio <= 0.03)
                # 拍翅與滑翔：飛超過 8 秒就要滑翔過，而且會再拍
                modes = [m for _t, f, m, _v in fr if f.phase == "fly"]
                switches = sum(1 for a, c in zip(modes, modes[1:]) if a != c)
                fly_time = len(modes) * DT
                if fly_time > 8:
                    check(f"{tag}：拍翅和滑翔交替", "glide" in modes and switches >= 3)

print(f"最快 {worst['v']:.0f} 像素/秒｜每格最多移動 {worst['jump']:.1f} 像素｜最大傾斜 {worst['tilt']:.1f} 度"
      f"｜傾斜每格最多變 {worst['dtilt']:.2f} 度｜倒著飛最多 {worst['back']:.1%}｜轉身共 {worst['turns']} 次"
      f"｜一趟 {worst['dur'][0]:.1f}～{worst['dur'][1]:.1f} 秒")

# ---------------------------------------------------------------- 拍翅節奏
rng = random.Random(7)
area = SCREENS["主螢幕"]
fl = F.Flight(F.plan_route("edge", area, (1700, 860), rng), rng, sit_size=130, fly_size=156, area=area)
fr = run(fl)
def wings_down(f):
    return len(f.layers) == 1 and f.layers[0].pose == F.FLY_DOWN


downs = [t for (t, f, m, _v), (_t2, g, _m2, _v2) in zip(fr, fr[1:])
         if f.phase == "fly" and m == "flap" and not wings_down(f) and wings_down(g)]
gaps = [b - a for a, b in zip(downs, downs[1:]) if b - a < 1.0]
avg = sum(gaps) / len(gaps)
check(f"拍一下約 0.46 秒（量到 {avg:.2f}；第一版 0.28）", 0.38 <= avg <= 0.55)
mixed = sum(1 for _t, f, *_ in fr if f.phase == "fly" and len(f.layers) == 2)
check("相鄰兩張翅膀圖之間有淡換的格子", mixed > 20)
seen = {l.pose for _t, f, *_ in fr for l in f.layers}
check("上、平、下、正面、降落五張飛行圖都用到", set(F.FLY_POSES) <= seen)
order = []
for _t, f, m, _v in fr:
    if f.phase == "fly" and m == "flap" and len(f.layers) == 1 and f.layers[0].pose in (F.FLY_UP, F.FLY_GLIDE, F.FLY_DOWN):
        if not order or order[-1] != f.layers[0].pose:
            order.append(f.layers[0].pose)
jumps_ud = sum(1 for a, b in zip(order, order[1:]) if {a, b} == {F.FLY_UP, F.FLY_DOWN})
check(f"拍翅時上、下兩張中間一定經過平展那張（直接跳 {jumps_ud} 次）", jumps_ud == 0)
check("淡換時底圖不透明（不會透出背景）", all(f.layers[0].alpha == 1.0 for _t, f, *_ in fr))

# ---------------------------------------------------------------- 起飛、降落、停一下
fr_phases = [f.phase for _t, f, *_ in fr]
check("先蹲一下才起飛", fr_phases[0] == "crouch" and "lift" in fr_phases)
crouch = [f for _t, f, *_ in fr if f.phase == "crouch"]
check("蹲的時候身體壓低", min(f.sy for f in crouch) < 0.93)
settle = [f for _t, f, *_ in fr if f.phase == "settle"]
check("落地後身體壓一下再彈回", settle and min(f.sy for f in settle) < 0.97 and abs(settle[-1].sy - 1) < 0.03)
flare = [f for _t, f, *_ in fr if f.phase == "fly"][-15:]
check("降落前換成降落煞車的姿勢", all(f.layers == [F.Layer(F.FLY_FLARE, 1.0, 156)] for f in flare[-5:]))
land_v = max([v for _t, f, _m, v in fr if f.phase == "fly"][-13:-1])     # 落地前 0.2 秒內最快多快
check(f"落地前已經放慢（最後 0.2 秒最快 {land_v:.0f} 像素/秒；巡航約 260）", 0 < land_v < 90)

rng = random.Random(3)
fl = F.Flight(F.plan_route("perch", area, (1700, 860), rng), rng, sit_size=130, fly_size=156, area=area)
fr = run(fl)
ph = [f.phase for _t, f, *_ in fr]
check("「停一下看看」中途真的停下", "perch" in ph and ph.count("crouch") > 0 and
      ph.index("perch") < len(ph) - 1 - ph[::-1].index("crouch"))
perch = [f for _t, f, *_ in fr if f.phase == "perch"]
check("停下時會眨眼、歪頭看看", any(f.layers[0].pose == F.BLINK for f in perch) and max(abs(f.tilt) for f in perch) > 3)

# ---------------------------------------------------------------- 飛到中間變大（睡覺、定時提醒）
rng = random.Random(1)
hop = F.Flight(F.hop_legs((1700, 860), (960, 330)), rng, sit_size=130, fly_size=156, end_pose="08_bedtime_v2",
               end_size=240, cruise=F.V_MAX, land_time=0.8)
fr = run(hop)
last = fr[-1][1]
check("飛到中間：落在指定位置", math.dist((last.x, last.y), (960, 330)) < 1)
check("飛到中間：換成大圖", last.layers == [F.Layer("08_bedtime_v2", 1.0, 240)])
check(f"飛到中間：3～7 秒（{fr[-1][0]:.1f}；第一版 1.3 秒直線）", 3 <= fr[-1][0] <= 7)
# 弧線：離起點→終點那條直線最遠的地方，往上拱超過 60 像素（第一版是直線）
(x0, y0), (x1, y1) = (1700, 860), (960, 330)
L = math.dist((x0, y0), (x1, y1))
bulge = max(((x1 - x0) * (f.y - y0) - (y1 - y0) * (f.x - x0)) / L for _t, f, *_ in fr)
check(f"飛到中間：走往上拱的弧線（離直線 {bulge:.0f} 像素）", bulge > 60)
sizes = [max(lay.size for lay in f.layers if lay.pose == "08_bedtime_v2") for _t, f, *_ in fr
         if any(lay.pose == "08_bedtime_v2" for lay in f.layers)]
check("飛到中間：大圖慢慢變大，不是一下子跳大", all(b - a < 6 for a, b in zip(sizes, sizes[1:])))
home = F.Flight(F.hop_legs((960, 330), (1700, 860)), rng, sit_size=130, fly_size=156, start_pose="08_bedtime_v2",
                start_size=240, cruise=F.V_MAX)
fr = run(home)
first, last = fr[0][1], fr[-1][1]
check("飛回家：第一格還是大圖", first.layers[0].pose == "08_bedtime_v2" and first.layers[0].size == 240)
check("飛回家：落地縮回原本大小", last.layers == [F.Layer(F.SIT, 1.0, 130)] and math.dist((last.x, last.y), (1700, 860)) < 1)

# ---------------------------------------------------------------- 路線不單一
rng = random.Random(11)
seq, last_kind = [], None
for _ in range(300):
    last_kind = F.pick_route(rng, last_kind)
    seq.append(last_kind)
check("連續兩次不會飛同一種路線", all(a != b for a, b in zip(seq, seq[1:])))
check("六種路線都會出現", set(seq) == set(F.ROUTES))
paths = [F.plan_route("arc", area, (1700, 860), random.Random(s)) for s in range(5)]
check("同一種路線每次也不一樣（大小、方向隨機）", len({round(p[0][3][0]) for p in paths}) >= 3)

# ---------------------------------------------------------------- 加速（測試用）結果一樣
a = F.Flight(F.plan_route("wave", area, (1700, 860), random.Random(5)), random.Random(5), sit_size=130,
             fly_size=156, area=area)
fa = run(a)
b = F.Flight(F.plan_route("wave", area, (1700, 860), random.Random(5)), random.Random(5), sit_size=130,
             fly_size=156, area=area)
fb = run(b, dt=1.0)
check("一格算 1 秒（加速 60 倍）也能飛完、回到原位", fb[-1][1].done and math.dist((fb[-1][1].x, fb[-1][1].y),
                                                                        (fa[-1][1].x, fa[-1][1].y)) < 1)

print(f"全部通過（{len(PASS)} 項）")
