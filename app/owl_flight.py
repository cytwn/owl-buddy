"""飛行引擎（12-03 第二版）：路線、速度、拍翅與滑翔、起飛與降落。

12-03 改版原因：第一版飛得太快、動作單一、不夠自然。第一版最快每秒 864 像素、
兩張角度不同的飛行圖每 0.14 秒硬切、路線永遠沿螢幕邊緣一圈、轉身瞬間翻面、沒有起飛降落。

這一版：
- 速度：巡航每秒 245～280 像素、最快 310，起飛慢慢加速、降落慢慢減速；往下飛快一點、往上飛慢一點。
- 翅膀：拍 3～4 下（每下 0.46 秒，上→平→下→平四格接續）→ 張開平展滑翔 1.4～2.4 秒 → 再拍；
  往上爬時一定拍、往下時多滑翔；身體隨拍翅上下起伏，再加一點隨機的風。
- 轉身（要自然、有貓頭鷹飛行的優雅感）：在弧線轉折前就開始，
  先停拍、張翅滑翔，0.65～0.75 秒內「側面 → 正面朝你 → 另一側」轉過去，身體順著彎道傾斜；不再壓扁翻面。
  路線上短短的反向擺動不整個轉身，而是轉成正面「回頭看你」、滑過去再轉回來，不會倒著飛。
- 起飛先蹲一下、翅膀舉起再起身；降落前換成「身體立起、翅膀前張、腳伸出」煞車，落下後身體壓一下再彈回。
- 六種路線隨機挑（不連續重複），方向、大小、高度也隨機。

這個檔不碰 Qt，只做數學：每一格呼叫 Flight.step(dt) 拿到「這一格要畫什麼」（Frame）。
座標是螢幕邏輯像素；位置指「眼睛」那一點：坐姿和飛行姿勢都以眼睛對齊，換圖時頭不會跳。
"""
from __future__ import annotations

import bisect
import math
import random
from dataclasses import dataclass

FLY_UP, FLY_DOWN = "05_fly_up", "05_fly_down"
FLY_GLIDE, FLY_FRONT, FLY_FLARE = "14_fly_glide", "15_fly_front", "16_fly_flare"   # 12-03 補的三張
SIT, BLINK = "01_idle", "09_blink"
FLY_POSES = (FLY_UP, FLY_DOWN, FLY_GLIDE, FLY_FRONT, FLY_FLARE)
NO_MIRROR = {FLY_FRONT}  # 正面圖左右對稱：往左飛也不翻，轉身時翻面藏在它後面

# 畫圖用的對齊點（佔圖片的比例）＝兩眼琥珀色的整體重心；這個量法重現第一版目視驗過的
# up (0.543,0.432)／down (0.599,0.355)，誤差 0.001。坐姿和其他大圖對齊 (0.5, 0.33)。
FLY_ANCHOR = {FLY_UP: (0.543, 0.432), FLY_DOWN: (0.599, 0.355), FLY_GLIDE: (0.561, 0.444),
              FLY_FRONT: (0.499, 0.458), FLY_FLARE: (0.539, 0.403)}
SIT_EYE = (0.5, 0.33)
FLY_SCALE = 1.2          # 飛行圖的頭比坐姿小一點：放大 1.2 倍，頭看起來一樣大
# 各張飛行圖放大多少，頭才和「翅膀下」那張一樣大（臉盤＋眼睛面積量的；翅膀張開的圖頭比較小）。
# 正面那張面積量法得 1.556，對齊眼睛排在一起看頭明顯偏大，目視定 1.40。
FLY_FIX = {FLY_UP: 0.262 / 0.255, FLY_DOWN: 1.0, FLY_GLIDE: 1.385, FLY_FRONT: 1.40, FLY_FLARE: 1.18}

V_CRUISE = (245.0, 280.0)   # 巡航速度（像素/秒），每次飛行隨機
SLOPE_GAIN = 0.10           # 往下飛快 10%、往上飛慢 10%
V_MAX = 310.0               # 不管怎樣都不超過（第一版最快 864）
V_TAKEOFF = 55.0            # 起飛時的初速
V_LAND = 28.0               # 落地前最後的速度
ACCEL = 230.0               # 加速度（像素/秒²）：約 1.2 秒到巡航速度
DECEL = 190.0               # 減速度：降落前約 1.5 秒開始放慢
FLAP_PERIOD = 0.46          # 拍一下（上＋下）幾秒；第一版 0.28
TAKEOFF_PERIOD = 0.34       # 剛起飛那幾下比較用力、比較快
TAKEOFF_FLAPS = 3
FLAPS = (3, 4)              # 每一輪拍幾下
GLIDE = (1.4, 2.4)          # 每一輪滑翔幾秒
CLIMB_VY, DIVE_VY = -45.0, 55.0   # 垂直速度超過這兩個值算「往上爬」「往下滑」
TURN_TIME = 0.75            # 轉身多久（側面 → 正面 → 另一側）；前面往另一邊的路比較短時加快，最快 0.65
TURN_COOLDOWN = 0.0         # 轉完隔多久才能再轉（反向太短的會改成「回頭看」，所以不用再等）
TURN_MIN_RUN = 0.6          # 前面往另一邊的路至少要飛這麼多秒（也至少 150 像素）才整個轉身
PEEK_MIN_RUN = 30.0         # 比上面短、但超過這麼多像素的反向擺動：轉成正面「回頭看你」再轉回來，不倒著飛
BANK_GAIN, MAX_BANK = 0.06, 12.0   # 正面時身體順著彎道傾斜：每秒轉 100 度傾 6 度，最多 12 度
CROUCH_TIME = 0.24
LIFT_TIME = 0.30
LAND_TIME = 0.30
SETTLE_TIME = 0.38
FLARE_DIST = 85.0           # 離終點這麼近就張翅煞車
PERCH_TIME = 1.9
MAX_TILT = 14.0
TILT_LAG = 0.35             # 傾斜跟上路線的時間常數（秒），越大越柔
MARGIN = (120, 125, 120, 100)   # 路線離螢幕邊的距離：左、上、右、下（上面多留：翅膀舉高時圖比較高）
OVERSHOOT = 20                  # 曲線轉彎可以稍微超出上面的範圍多少

ROUTES = ("arc", "figure8", "wave", "spiral", "perch", "edge")
ROUTE_NAMES = {"arc": "大弧線巡航", "figure8": "8 字盤旋", "wave": "波浪滑翔", "spiral": "盤旋上升",
               "perch": "停一下看看", "edge": "繞螢幕一圈"}

Pt = tuple[float, float]


# ---------------------------------------------------------------- 曲線

def _cr_point(p0: Pt, p1: Pt, p2: Pt, p3: Pt, u: float) -> Pt:
    """向心 Catmull-Rom：穿過 p1、p2 的平滑曲線，不會打結或過衝。"""
    def tj(ti, a, b):
        return ti + max(math.dist(a, b), 1e-3) ** 0.5

    t0 = 0.0
    t1 = tj(t0, p0, p1)
    t2 = tj(t1, p1, p2)
    t3 = tj(t2, p2, p3)
    t = t1 + (t2 - t1) * u

    def lerp(a, b, ta, tb):
        k = (t - ta) / (tb - ta)
        return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)

    a1, a2, a3 = lerp(p0, p1, t0, t1), lerp(p1, p2, t1, t2), lerp(p2, p3, t2, t3)
    b1, b2 = lerp(a1, a2, t0, t2), lerp(a2, a3, t1, t3)
    return lerp(b1, b2, t1, t2)


def smooth(points: list[Pt], per_seg: int = 24) -> list[Pt]:
    pts = [p for i, p in enumerate(points) if i == 0 or math.dist(p, points[i - 1]) > 1.0]
    if len(pts) < 2:
        return pts * 2
    ext = [pts[0]] + pts + [pts[-1]]
    out = [pts[0]]
    for i in range(1, len(ext) - 2):
        for k in range(1, per_seg + 1):
            out.append(_cr_point(ext[i - 1], ext[i], ext[i + 1], ext[i + 2], k / per_seg))
    return out


class Path:
    """折線＋累積長度：用「走了幾像素」查位置和方向。"""

    def __init__(self, pts: list[Pt]):
        self.p = pts
        self.acc = [0.0]
        for a, b in zip(pts, pts[1:]):
            self.acc.append(self.acc[-1] + math.dist(a, b))
        self.length = self.acc[-1]

    def at(self, s: float) -> tuple[float, float, float, float]:
        s = min(max(s, 0.0), self.length)
        i = min(max(bisect.bisect_right(self.acc, s) - 1, 0), len(self.p) - 2)
        seg = self.acc[i + 1] - self.acc[i] or 1e-9
        f = (s - self.acc[i]) / seg
        (ax, ay), (bx, by) = self.p[i], self.p[i + 1]
        tx, ty = (bx - ax) / seg, (by - ay) / seg
        return ax + (bx - ax) * f, ay + (by - ay) * f, tx, ty


# ---------------------------------------------------------------- 路線

def inner_box(area: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    l, t, r, b = area
    ml, mt, mr, mb = MARGIN
    return l + ml, t + mt, r - mr, b - mb


def _clamp(p: Pt, box) -> Pt:
    l, t, r, b = box
    return (min(max(p[0], l), r), min(max(p[1], t), b))


def pick_route(rng: random.Random, last: str | None = None) -> str:
    return rng.choice([r for r in ROUTES if r != last])


def plan_route(kind: str, area, start: Pt, rng: random.Random) -> list[list[Pt]]:
    """回傳一段或兩段航線（每段是途經點，第一點是起點、最後一點是終點）；「停一下看看」有兩段。"""
    box = inner_box(area)
    l, t, r, b = box
    W, H = r - l, b - t
    cx, cy = (l + r) / 2, (t + b) / 2
    d = rng.choice((-1, 1))
    sx, sy = start
    toward = 1 if sx < cx else -1          # 往螢幕中間的方向

    def ring(points):
        return [start] + [_clamp(p, box) for p in points] + [start]

    if kind == "arc":
        ex, ey = cx + rng.uniform(-0.06, 0.06) * W, cy + rng.uniform(-0.08, 0.04) * H
        rx, ry = W * rng.uniform(0.36, 0.45), H * rng.uniform(0.30, 0.40)
        a0 = math.atan2((sy - ey) / ry, (sx - ex) / rx)
        return [ring([(ex + rx * math.cos(a0 + d * 2 * math.pi * k / 10),
                       ey + ry * math.sin(a0 + d * 2 * math.pi * k / 10)) for k in range(1, 10)])]
    if kind == "figure8":
        a, bb = W * rng.uniform(0.26, 0.34), H * rng.uniform(0.20, 0.27)
        fx, fy = cx + rng.uniform(-0.05, 0.05) * W, cy - rng.uniform(0.0, 0.08) * H
        curve = [(fx + a * math.sin(u), fy + bb * math.sin(2 * u)) for u in
                 (2 * math.pi * k / 16 for k in range(16))]
        k0 = min(range(16), key=lambda k: math.dist(curve[k], start))
        return [ring([curve[(k0 + d * k) % 16] for k in range(17)])]
    if kind == "wave":
        far = l if sx > cx else r
        y1, y2 = t + rng.uniform(0.08, 0.30) * H, t + rng.uniform(0.58, 0.85) * H
        amp = H * rng.uniform(0.07, 0.11)
        x0 = min(max(sx, l), r)
        xs = [x0 + (far - x0) * k / 6 for k in range(7)]
        out = [(xs[k], y1 + (amp if k % 2 else -amp)) for k in range(1, 7)]
        turn = [(far, (y1 + y2) / 2)]
        back = [(xs[k], y2 + (-amp if k % 2 else amp)) for k in range(6, 0, -1)]
        return [ring(out + turn + back)]
    if kind == "spiral":
        r0 = rng.uniform(150, 190)
        c0 = _clamp((sx + toward * rng.uniform(170, 250), sy - rng.uniform(170, 230)),
                    (l + r0, t + r0 + 200, r - r0, b - r0))
        rise = rng.uniform(170, 230)
        th = math.atan2(sy - c0[1], sx - c0[0])
        loop = []
        for k in range(1, 17):
            rad = r0 * (1 - 0.3 * k / 16)
            cyk = c0[1] - rise * k / 16
            loop.append((c0[0] + rad * math.cos(th + d * 2 * math.pi * k / 8),
                         cyk + rad * math.sin(th + d * 2 * math.pi * k / 8)))
        mid = ((loop[-1][0] + sx) / 2 + toward * 120, (loop[-1][1] + sy) / 2 - 40)
        return [ring(loop + [mid])]
    if kind == "perch":
        lo, hi = l + 0.12 * W, r - 0.12 * W
        cands = [x for x in (rng.uniform(lo, hi) for _ in range(30)) if abs(x - sx) >= 0.35 * W]
        px = cands[0] if cands else (l + 0.2 * W if sx > cx else r - 0.2 * W)
        perch = (px, t + rng.uniform(0.10, 0.40) * H)
        m1 = _clamp(((sx + perch[0]) / 2, min(sy, perch[1]) - rng.uniform(0.10, 0.20) * H), box)
        m2 = _clamp(((sx + perch[0]) / 2, max(sy, perch[1]) - rng.uniform(-0.05, 0.10) * H), box)
        return [[start, m1, perch], [perch, m2, start]]
    if kind == "edge":
        e = rng.uniform(0, 60)
        el, et, er, eb = l + e, t + e, r - e, b - e
        loop = [(el, et), ((el + er) / 2, et), (er, et), (er, (et + eb) / 2),
                (er, eb), ((el + er) / 2, eb), (el, eb), (el, (et + eb) / 2)]
        k0 = min(range(8), key=lambda k: math.dist(loop[k], start))
        return [ring([loop[(k0 + d * k) % 8] for k in range(1, 9)])]
    raise ValueError(f"不認得的路線：{kind}")


def hop_legs(start: Pt, end: Pt) -> list[list[Pt]]:
    """飛到畫面中間（或飛回家）：中間抬高的一道弧線。"""
    dist = math.dist(start, end)
    mid = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2 - max(110.0, 0.22 * dist))
    return [[start, mid, end]]


# ---------------------------------------------------------------- 每一格的樣子

@dataclass
class Layer:
    pose: str
    alpha: float
    size: float          # 這張圖的邊長（飛行圖另外乘 FLY_FIX，由畫的人處理）


@dataclass
class Frame:
    x: float             # 眼睛位置
    y: float
    layers: list[Layer]  # 由下往上畫
    tilt: float = 0.0    # 度，順時針為正
    sx: float = 1.0      # 左右縮放（保留給畫的人；目前飛行時固定 1）
    sy: float = 1.0      # 上下縮放（蹲、落地壓一下）
    mirror: bool = False   # 往左飛：側面飛行圖左右翻（坐姿圖、正面圖不翻）
    phase: str = ""
    speed: float = 0.0
    done: bool = False


def placement(layer: Layer, mirror: bool) -> tuple[float, float, float, bool]:
    """這一層實際要畫多大、對齊點在哪、要不要左右翻：回傳 (邊長, ax, ay, 翻不翻)。
    畫的人把原點移到眼睛位置後，從 (-ax*邊長, -ay*邊長) 開始畫一張邊長×邊長的圖。"""
    if layer.pose in FLY_ANCHOR:
        ax, ay = FLY_ANCHOR[layer.pose]
        return layer.size * FLY_FIX[layer.pose], ax, ay, mirror and layer.pose not in NO_MIRROR
    return layer.size, SIT_EYE[0], SIT_EYE[1], False


def _ease(u: float) -> float:
    u = min(max(u, 0.0), 1.0)
    return u * u * (3 - 2 * u)


def mix(a: list[Layer], b: list[Layer], k: float) -> list[Layer]:
    """從 a 換到 b（k 0→1）：底下那組不透明、上面那組淡入，中途不會透出背景。"""
    k = min(max(k, 0.0), 1.0)
    if k <= 0.0:
        return list(a)
    if k >= 1.0:
        return list(b)
    if k < 0.5:
        return list(a) + [Layer(l.pose, l.alpha * 2 * k, l.size) for l in b]
    return list(b) + [Layer(l.pose, l.alpha * 2 * (1 - k), l.size) for l in a]


def blend(a: str, b: str, k: float, size_a: float, size_b: float) -> list[Layer]:
    return mix([Layer(a, 1.0, size_a)], [Layer(b, 1.0, size_b)], k)


def front_weight(t: float, dur: float) -> float:
    """轉身開始後 t 秒（整段 dur 秒），正面圖佔多少：側面 → 淡成正面 → 停在正面 → 淡回側面。
    開頭 0.165 秒還是側面（翅膀先回到平展），0.165～0.30 秒淡成正面，結尾對稱。"""
    a0, a1, b0, b1 = 0.165, 0.30, dur - 0.30, dur - 0.165
    if t < a0 or t > b1:
        return 0.0
    if t < a1:
        return _ease((t - a0) / (a1 - a0))
    if t <= b0:
        return 1.0
    return 1.0 - _ease((t - b0) / (b1 - b0))


def _crossings(p0: float, p1: float, mark: float) -> bool:
    """相位從 p0 走到 p1（可能繞過 1）時，有沒有經過 mark。"""
    k = math.floor(p0 - mark) + 1
    return mark + k <= p1


class Flight:
    """一次飛行：起飛 → 一段或多段航線（中間停一下看看）→ 降落。"""

    def __init__(self, legs: list[list[Pt]], rng: random.Random, *, sit_size: float, fly_size: float,
                 start_pose: str = SIT, start_size: float | None = None, end_pose: str = SIT,
                 end_size: float | None = None, crouch: bool = True, cruise: float | None = None,
                 land_time: float = LAND_TIME, area=None):
        box = inner_box(area) if area else None
        self.paths = []
        for leg in legs:
            pts = smooth(leg)
            if box:      # 曲線轉彎時可能稍微超出：拉回來（起點、終點不動）
                o = OVERSHOOT
                pts = [pts[0]] + [_clamp(p, (box[0] - o, box[1] - o, box[2] + o, box[3] + o))
                                  for p in pts[1:-1]] + [pts[-1]]
            self.paths.append(Path(pts))
        self.rng = rng
        self.sit, self.fly = float(sit_size), float(fly_size)
        self.k_fly = self.fly / self.sit
        self.start_pose, self.start_size = start_pose, float(start_size or sit_size)
        self.end_pose, self.end_size = end_pose, float(end_size or sit_size)
        self.cruise = cruise or rng.uniform(*V_CRUISE)
        self.land_time = land_time
        self.wind = [rng.uniform(0, 2 * math.pi) for _ in range(4)]
        self.leg = 0
        self.T = 0.0
        self.t = 0.0
        self.phase = "crouch" if crouch else "lift"
        self.x, self.y = self.paths[0].at(0)[:2]
        self.s, self.v = 0.0, 0.0
        self.vx = self.vy = 0.0
        self.tilt = 0.0
        self.facing = self._leg_facing(0)
        self._reset_wings(takeoff=True)
        self.sy = 1.0
        self.bob = 0.0
        self.max_speed = 0.0
        self.turns = 0
        self.frame = self._sit_frame(self.start_pose, self.start_size)

    def _leg_facing(self, leg: int) -> int:
        """起飛時就面向要飛的方向：看前 140 像素整體往左還往右（一開始只往右偏一點點、
        馬上折向左的路線，要朝左起飛，不然一起飛就得轉身）。"""
        p = self.paths[leg]
        x0 = p.at(0)[0]
        dx = p.at(min(140.0, p.length))[0] - x0
        if abs(dx) < 20:
            dx = p.at(min(140.0, p.length))[2]
        return -1 if dx < 0 else 1

    # ---- 翅膀
    def _reset_wings(self, takeoff: bool):
        self.wmode = "flap"
        self.phi = 0.0 if takeoff else 0.75   # 0＝翅膀最高，0.25／0.75＝平展，0.5＝最低；起飛先舉翅
        self.w = 0.5 + 0.5 * math.cos(2 * math.pi * self.phi)
        self.flaps_left = TAKEOFF_FLAPS if takeoff else self.rng.randint(*FLAPS)
        self.takeoff_left = TAKEOFF_FLAPS if takeoff else 0
        self.period = FLAP_PERIOD
        self.glide_left = 0.0
        self.glide_pending = False
        self.flare = False
        self.flare_k = 0.0
        self.turn_u: float | None = None
        self.turn_dur = TURN_TIME
        self.turn_flip = True
        self.turn_to = self.facing if hasattr(self, "facing") else 1
        self.turn_cool = 0.0
        self.heading: float | None = None
        self.bank = 0.0

    def _start_glide(self, seconds: float):
        self.wmode = "glide"
        self.glide_pending = False
        self.glide_left = max(self.glide_left, seconds)

    def _wings(self, dt: float):
        climbing, diving = self.vy < CLIMB_VY, self.vy > DIVE_VY
        if self.flare:                    # 張翅煞車：換成降落那張（翅膀先回到平展再淡換）
            self.flare_k = min(1.0, self.flare_k + dt / 0.28)
            self.w += (0.5 - self.w) * min(1.0, dt / 0.12)
            return
        if self.wmode == "glide":
            self.glide_left -= dt
            if (self.glide_left <= 0 or self.vy < CLIMB_VY - 25) and self.turn_u is None:
                self.wmode, self.phi = "flap", 0.75          # 從翅膀平展、正要往上抬的那一刻接回拍翅
                self.flaps_left = self.rng.randint(*FLAPS)
            tau = 0.10 if self.turn_u is not None else 0.15
            self.w += (0.5 - self.w) * min(1.0, dt / tau)
            return
        period = TAKEOFF_PERIOD if self.takeoff_left > 0 else self.period
        p0, p1 = self.phi, self.phi + dt / period
        if _crossings(p0, p1, 0.5):       # 翅膀拍到最低＝拍完一下
            self.flaps_left -= 1
            if self.takeoff_left:
                self.takeoff_left -= 1
            self.period = FLAP_PERIOD * self.rng.uniform(0.93, 1.08)
            if self.flaps_left <= 0:
                if climbing:
                    self.flaps_left = 1          # 還在往上爬：多拍一下
                else:
                    self.glide_pending = True
        self.phi = p1 % 1.0
        if self.glide_pending and _crossings(p0, p1, 0.75):    # 等翅膀回到平展才開始滑翔，不會一下子跳
            self._start_glide(self.rng.uniform(*GLIDE) * (1.3 if diving else 1.0))
            self.w = 0.5
            return
        self.w = 0.5 + 0.5 * math.cos(2 * math.pi * self.phi)

    def _wing_layers(self, size: float) -> list[Layer]:
        """翅膀位置 w（1＝最高、0.5＝平展、0＝最低）→ 上、平、下三張圖，相鄰兩張之間淡換。"""
        w = self.w
        up, level, down = [Layer(FLY_UP, 1.0, size)], [Layer(FLY_GLIDE, 1.0, size)], [Layer(FLY_DOWN, 1.0, size)]
        if w >= 0.78:
            return up
        if w > 0.62:
            return mix(level, up, (w - 0.62) / 0.16)
        if w >= 0.38:
            return level
        if w > 0.22:
            return mix(down, level, (w - 0.22) / 0.16)
        return down

    def _fly_layers(self, size: float) -> list[Layer]:
        lay = self._wing_layers(size)
        if self.flare_k > 0:
            lay = mix(lay, [Layer(FLY_FLARE, 1.0, size)], _ease(self.flare_k))
        if self.turn_u is not None:
            lay = mix(lay, [Layer(FLY_FRONT, 1.0, size)], self._front_w())
        return lay

    def _bob(self, dt: float) -> float:
        """身體上下起伏：拍翅時跟著翅膀一上一下，滑翔時慢慢飄。兩種之間平滑銜接，不會突然跳一下。"""
        if self.flare:
            target = 0.0
        elif self.wmode == "glide":
            target = 0.018 * self.fly * math.sin(2 * math.pi * self.T / 2.3)
        else:
            target = -0.042 * self.fly * math.sin(2 * math.pi * self.phi)
        self.bob += (target - self.bob) * min(1.0, dt / 0.06) if dt > 0 else 0.0
        return self.bob

    # ---- 轉身與傾斜
    def _front_w(self) -> float:
        return front_weight(self.turn_u * self.turn_dur, self.turn_dur) if self.turn_u is not None else 0.0

    def _exit_side(self) -> tuple[int, bool]:
        """正面停留快結束時：接下來確定要往哪邊長飛？回傳 (方向, 確定了沒)。"""
        path = self.paths[self.leg]
        tx = path.at(self.s)[2]
        if abs(tx) < 0.25:
            return self.facing, False
        cur = 1 if tx > 0 else -1
        run = self._run_length(path, self.s, cur)
        to_end = self.s + run >= path.length - 1
        return cur, run >= max(150.0, max(self.v, 60.0) * TURN_MIN_RUN) or to_end

    def _update_turn(self, dt: float):
        if self.turn_u is not None:
            t0 = self.turn_u * self.turn_dur
            t1 = t0 + dt
            hold_end = self.turn_dur - 0.30
            if t0 <= hold_end < t1 and self.phase == "fly":
                side, settled = self._exit_side()
                if not settled and self.turn_dur < 3.0:
                    self.turn_dur += t1 - hold_end + 1e-6   # 前面還在左右擺：繼續正面朝你滑過去
                else:
                    self.turn_to = side                     # 轉向接下來要長飛的那一邊（翻面藏在正面圖後面）
                    self.facing = side
            self.turn_u = t1 / self.turn_dur
            if self.turn_u >= 0.5 and self.turn_flip:
                self.facing = self.turn_to       # 這時只看得到正面圖，翻面藏在它後面
            if self.turn_u >= 1.0:
                self.turn_u, self.turn_cool = None, TURN_COOLDOWN
            return
        self.turn_cool = max(0.0, self.turn_cool - dt)
        if self.turn_cool > 0 or self.flare or self.phase != "fly" or dt <= 0:
            return
        path = self.paths[self.leg]
        remaining = path.length - self.s
        if remaining < 25:
            return
        v = max(self.v, 60.0)
        want = -self.facing
        # 多遠以後路線會往另一邊（看前面 0.55 秒的路；已經在往另一邊＝0）
        d_rev = None
        d = 0.0
        while d <= v * 0.55:
            if path.at(self.s + d)[2] * want > 0.05:
                d_rev = d
                break
            d += 8.0
        if d_rev is None:
            return
        run = 8.0 + self._run_length(path, self.s + d_rev + 8.0, want)
        to_end = self.s + d_rev + run >= path.length - 1    # 一路通到降落點：要面向降落的方向
        if not to_end and remaining < FLARE_DIST * 0.5 + self.v * TURN_TIME * 0.5:   # 轉到一半就落地了：不轉
            return
        if run >= max(150.0, v * TURN_MIN_RUN) or (to_end and run >= PEEK_MIN_RUN):
            flip, dur = True, max(0.65, min(TURN_TIME, run / v * 0.9))         # 整個轉身
            lead = dur / 2                                                       # 翻面那一刻＝路線反轉那一刻
        elif run >= PEEK_MIN_RUN:
            flip, dur = False, max(0.65, min(1.4, run / v + 0.6))              # 回頭看你：正面滑過這一小段
            lead = 0.30                                                          # 反轉時正面已經完全轉過來
        else:
            return
        if d_rev / v > lead:          # 還早：等一下再開始，讓正面剛好對上反轉的地方
            return
        self.turn_flip, self.turn_dur = flip, dur
        self.turn_u, self.turn_to = 0.0, want
        self.turns += 1
        self._start_glide(self.turn_dur + self.rng.uniform(0.4, 1.0))   # 停拍、張翅滑翔著轉過去

    @staticmethod
    def _run_length(path: Path, s0: float, sign: int, limit: float = 420.0, step: float = 15.0) -> float:
        """從 s0 往前，路線一直往 sign 那一邊（左或右）走了多長。"""
        d = 0.0
        while d < limit and s0 + d < path.length:
            if path.at(s0 + d)[2] * sign <= 0.05:
                break
            d += step
        return d

    def _tilt_target(self, dt: float) -> float:
        pitch = math.degrees(math.atan2(self.vy, abs(self.vx) + 1.0)) * 0.5
        nose = (-4.0 if self.flare else max(-MAX_TILT, min(MAX_TILT, pitch))) * self.facing
        if self.v > 20 and dt > 0:            # 彎道有多急：路線方向每秒轉幾度
            h = math.atan2(self.vy, self.vx)
            if self.heading is None:
                self.heading = h
            d = (h - self.heading + math.pi) % (2 * math.pi) - math.pi
            self.heading = h
            want = max(-MAX_BANK, min(MAX_BANK, math.degrees(d / dt) * BANK_GAIN))
            self.bank += (want - self.bank) * (1 - math.exp(-dt / 0.25))
        fw = self._front_w()
        return (1 - fw) * nose + fw * self.bank   # 側面：頭跟著上下坡；正面：身體順著彎道傾斜

    def _tilt_to(self, target: float, dt: float):
        self.tilt += (target - self.tilt) * (1 - math.exp(-dt / TILT_LAG))

    # ---- 畫面
    def _sit_frame(self, pose: str, size: float, sy: float = 1.0, phase: str = "") -> Frame:
        return Frame(self.x, self.y, [Layer(pose, 1.0, size)], self.tilt, 1.0, sy, False, phase or self.phase, 0.0)

    def _wind(self) -> tuple[float, float, float]:
        k = min(1.0, self.v / 120.0)
        p = self.wind
        dx = 3.0 * math.sin(1.13 * self.T + p[0]) + 1.6 * math.sin(2.71 * self.T + p[1])
        dy = 2.2 * math.sin(1.57 * self.T + p[2])
        return dx * k, dy * k, 1.4 * math.sin(0.83 * self.T + p[3]) * k

    # ---- 主迴圈
    def step(self, dt: float) -> Frame:
        while dt > 1e-9:            # 一次最多算 1/30 秒，加速測試時也穩定
            d = min(dt, 1 / 30)
            self.frame = self._step(d)
            dt -= d
        return self.frame

    def _move(self, dt: float):
        path = self.paths[self.leg]
        remaining = path.length - self.s
        _x, _y, tx, ty = path.at(self.s)
        cap = math.sqrt(V_LAND ** 2 + 2 * DECEL * max(0.0, remaining))
        target = min(self.cruise * (1 + SLOPE_GAIN * ty), cap, V_MAX)
        if self.v < target:
            self.v = min(target, self.v + ACCEL * dt)
        else:
            self.v = max(target, self.v - DECEL * 1.6 * dt)
        self.s = min(path.length, self.s + self.v * dt)
        nx, ny, tx, ty = path.at(self.s)
        self.vx, self.vy = tx * self.v, ty * self.v
        self.x, self.y = nx, ny
        self.max_speed = max(self.max_speed, self.v)
        if remaining < FLARE_DIST:
            self.flare = True

    def _flying_frame(self, dt: float, layers=None) -> Frame:
        self._update_turn(dt)
        if layers is None:
            self._wings(dt)
        target = self._tilt_target(dt)
        wdx, wdy, wtilt = self._wind()
        self._tilt_to(target + wtilt, dt)
        lay = layers if layers is not None else self._fly_layers(self.fly)
        return Frame(self.x + wdx, self.y + self._bob(dt) + wdy, lay, self.tilt, 1.0, self.sy,
                     self.facing < 0, self.phase, self.v)

    def _next(self, phase: str):
        self.phase, self.t = phase, 0.0

    def _step(self, dt: float) -> Frame:
        self.T += dt
        self.t += dt
        ph = self.phase
        if ph == "crouch":                       # 起飛前蹲一下
            u = self.t / CROUCH_TIME
            self.sy = 1 - 0.09 * _ease(u)
            self._tilt_to(0.0, dt)
            if u >= 1:
                self._next("lift")
            return self._sit_frame(self.start_pose, self.start_size, self.sy)
        if ph == "lift":                         # 起身：坐姿淡出、舉起的翅膀淡入，開始往前飛
            u = min(1.0, self.t / LIFT_TIME)
            if self.v < V_TAKEOFF:
                self.v = V_TAKEOFF
            self._move(dt)
            self.sy = 0.91 + 0.09 * _ease(u) + 0.04 * math.sin(math.pi * u)
            k = _ease(u)
            sit_sz = self.start_size + (self.fly / self.k_fly - self.start_size) * k
            self._wings(dt)
            lay = mix([Layer(self.start_pose, 1.0, sit_sz)], self._wing_layers(sit_sz * self.k_fly), k)
            fr = self._flying_frame(0.0, lay)
            if u >= 1:
                self.sy = 1.0
                self._next("fly")
            return fr
        if ph == "fly":
            self._move(dt)
            fr = self._flying_frame(dt)
            if self.s >= self.paths[self.leg].length - 0.5:
                self.v = 0.0
                self._next("land")
            return fr
        if ph == "land":                         # 落地：降落圖淡出、換成坐姿（或提醒用的大圖），慢慢變成該有的大小
            last = self.leg == len(self.paths) - 1
            pose, size = (self.end_pose, self.end_size) if last else (SIT, self.sit)
            dur = self.land_time if last else LAND_TIME
            u = min(1.0, self.t / dur)
            k = _ease(u)
            eq = self.fly / self.k_fly + (size - self.fly / self.k_fly) * k
            lay = blend(FLY_FLARE, pose, k, eq * self.k_fly, eq)
            if self.turn_u is not None:          # 落地時轉身還沒轉完：正面圖照樣淡出，不會突然跳圖
                self._update_turn(dt)
                lay = mix(lay, [Layer(FLY_FRONT, 1.0, eq * self.k_fly)], self._front_w() * (1 - k))
            self._tilt_to(0.0, dt * 3)
            fr = Frame(self.x, self.y, lay, self.tilt, 1.0, 1.0, self.facing < 0, ph, 0.0)
            if u >= 1:
                self._next("settle")
            return fr
        if ph == "settle":                       # 落地後身體壓一下再彈回
            last = self.leg == len(self.paths) - 1
            pose, size = (self.end_pose, self.end_size) if last else (SIT, self.sit)
            u = min(1.0, self.t / SETTLE_TIME)
            sy = 1 - 0.08 * math.sin(math.pi * min(1.0, u * 1.4)) * (1 - u) + 0.015 * math.sin(math.pi * u)
            self.tilt = 0.0
            if u >= 1:
                if last:
                    self._next("done")
                else:
                    self._next("perch")
            return self._sit_frame(pose, size, sy)
        if ph == "perch":                        # 停一下：眨眨眼、歪頭左右看
            u = self.t
            pose = BLINK if 0.55 <= u < 0.70 else SIT
            look = 6.0 * math.sin(2 * math.pi * (u - 0.9) / 1.0) if 0.9 <= u < 1.9 else 0.0
            self.tilt = look
            if u >= PERCH_TIME:
                self.tilt = 0.0
                self.leg += 1
                self.s, self.v = 0.0, 0.0
                self.x, self.y = self.paths[self.leg].at(0)[:2]
                self.facing = self._leg_facing(self.leg)
                self._reset_wings(takeoff=True)
                self.start_pose, self.start_size = SIT, self.sit
                self._next("crouch")
            return Frame(self.x, self.y, [Layer(pose, 1.0, self.sit)], self.tilt, 1.0, 1.0, False, ph, 0.0)
        # done
        f = self._sit_frame(self.end_pose, self.end_size, 1.0, "done")
        f.tilt = 0.0
        f.done = True
        return f

    def total_length(self) -> float:
        return sum(p.length for p in self.paths)
