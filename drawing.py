# -*- coding: utf-8 -*-
"""
枕包尺寸图绘制模块

按用户提供的《枕包尺寸图.pdf》版式直接绘制 A4 横向图纸：
正视图 / 侧视图 / 中封视图 / 插角视图 / 薄膜展开图 / 尺寸表 / 注意事项 / 标题栏。
外形和标注与参考图一致，计算所得尺寸写入对应标注位置。
"""
import math
import os
import re
import sys
from datetime import datetime
from dataclasses import replace

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas

from calculator import Calculator, InputParams, CalcResult

PAGE_W, PAGE_H = landscape(A4)          # 297 × 210 mm（point）
PAGE_W_MM, PAGE_H_MM = PAGE_W / mm, PAGE_H / mm

# 中文字体：优先用随包的 simhei.ttf, 其次系统字体, 最后回退 CID
_BUNDLE = getattr(sys, "_MEIPASS", None)
_APP = os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
_FONT_CANDIDATES = [
    os.path.join(_BUNDLE, "fonts", "simhei.ttf") if _BUNDLE else "",
    os.path.join(_APP, "fonts", "simhei.ttf"),
    "/system/fonts/NotoSansCJK-Regular.ttc",
    "/system/fonts/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
]
FONT = "Helvetica"
if "SimHei" not in pdfmetrics.getRegisteredFontNames():
    for _fp in _FONT_CANDIDATES:
        if _fp and os.path.exists(_fp):
            try:
                pdfmetrics.registerFont(TTFont("SimHei", _fp))
                FONT = "SimHei"
                break
            except Exception:
                continue
if FONT == "Helvetica":
    try:
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        FONT = "STSong-Light"
    except Exception:
        FONT = "Helvetica"

INK = (0, 0, 0)


class Painter:
    """以 mm 为坐标单位包装 reportlab canvas。"""

    def __init__(self, canvas_obj):
        self.c = canvas_obj

    def set_color(self, rgb=INK):
        self.c.setFillColorRGB(*rgb)
        self.c.setStrokeColorRGB(*rgb)

    def line(self, x1, y1, x2, y2, w=0.3, dash=None):
        self.c.setLineWidth(w * mm)
        if dash:
            self.c.setDash([d * mm for d in dash])
        else:
            self.c.setDash()
        self.c.line(x1 * mm, y1 * mm, x2 * mm, y2 * mm)
        self.c.setDash()

    def rect(self, x, y, w, h, fill=0, stroke=1, lw=0.3):
        self.c.setLineWidth(lw * mm)
        self.c.rect(x * mm, y * mm, w * mm, h * mm, fill=fill, stroke=stroke)

    def circle(self, cx, cy, r, w=0.35):
        self.c.setLineWidth(w * mm)
        self.c.circle(cx * mm, cy * mm, r * mm, stroke=1, fill=0)

    def text(self, x, y, txt, size=9, align="left", rotate=0):
        self.c.saveState()
        self.c.setFont(FONT, size)
        self.c.translate(x * mm, y * mm)
        if rotate:
            self.c.rotate(rotate)
        if align == "center":
            self.c.drawCentredString(0, 0, str(txt))
        elif align == "right":
            self.c.drawRightString(0, 0, str(txt))
        else:
            self.c.drawString(0, 0, str(txt))
        self.c.restoreState()

    def poly(self, points, close=False, w=0.3, fill=0):
        if not points:
            return
        self.c.setLineWidth(w * mm)
        path = self.c.beginPath()
        path.moveTo(points[0][0] * mm, points[0][1] * mm)
        for x, y in points[1:]:
            path.lineTo(x * mm, y * mm)
        if close:
            path.close()
        self.c.drawPath(path, stroke=1, fill=fill)

    def clipped_lines(self, x1, y1, x2, y2, draw_fn):
        """在矩形区域内绘制纹理（自动裁剪）。"""
        self.c.saveState()
        path = self.c.beginPath()
        path.rect(x1 * mm, y1 * mm, (x2 - x1) * mm, (y2 - y1) * mm)
        self.c.clipPath(path, stroke=0, fill=0)
        draw_fn()
        self.c.restoreState()

    def hdim(self, x1, x2, y, label, above=True, size=8):
        """水平尺寸标注。"""
        self.line(x1, y - 2, x1, y + 2, 0.25)
        self.line(x2, y - 2, x2, y + 2, 0.25)
        self.line(x1, y, x2, y, 0.3)
        for x, direction in ((x1, 1), (x2, -1)):
            self.line(x, y, x + direction * 1.6, y + 0.6, 0.3)
            self.line(x, y, x + direction * 1.6, y - 0.6, 0.3)
        ty = y + 1.8 if above else y - 4.2
        self.text((x1 + x2) / 2, ty, label, size, "center")

    def vdim(self, x, y1, y2, label, size=8):
        """竖直尺寸标注（文字旋转 90°）。"""
        self.line(x - 2, y1, x + 2, y1, 0.25)
        self.line(x - 2, y2, x + 2, y2, 0.25)
        self.line(x, y1, x, y2, 0.3)
        for y, direction in ((y1, 1), (y2, -1)):
            self.line(x, y, x + 0.6, y + direction * 1.6, 0.3)
            self.line(x, y, x - 0.6, y + direction * 1.6, 0.3)
        self.text(x - 2.5, (y1 + y2) / 2, label, size, "center", rotate=90)


# ============== 纹理与切刀 ==============
def draw_pattern(p: Painter, style: str, x1, y1, x2, y2):
    """在矩形区域绘制封合纹理（不画矩形边框，由调用方画线）。"""
    if x2 <= x1 or y2 <= y1:
        return

    def lines():
        if "网纹" in style and "平纹" not in style:
            step = 4.4  # 密度减半（原 2.2）
            n = int((x2 - x1 + y2 - y1) / step) + 4
            for i in range(-n, n + 1):
                sx, sy = x1 + i * step, y1
                p.line(sx, sy, sx + (y2 - y1), y2, 0.22)
                p.line(sx, sy, sx - (y2 - y1), y2, 0.22)
        elif "竖纹" in style:
            x = x1 + 1.2
            while x < x2:
                p.line(x, y1 + 0.4, x, y2 - 0.4, 0.25)
                x += 1.8
        elif "平纹" not in style:  # 直条纹 / 横条纹 / 压字
            y = y1 + 1.2
            while y < y2:
                p.line(x1 + 0.4, y, x2 - 0.4, y, 0.25)
                y += 1.8
        if "压字" in style:
            p.text((x1 + x2) / 2, (y1 + y2) / 2, "压字", 6, "center")

    p.clipped_lines(x1, y1, x2, y2, lines)


def draw_horizontal_seal(p: Painter, style: str, cutter: str,
                         x1, x2, y_bottom, y_top, up=True):
    """绘制一条横封带：切断口 + 2 根横线，共 3 根线示意（参照参考 PDF）。

    参考图横封带内部为空白，只用三条线示意：切断口线（锯齿/平切等）、
    中间一根横线、袋体边界横线；左右两端用竖线封闭成矩形。不画密集网纹，
    避免线条过多（横封纹理样式仅在中封/纵封带体现）。
    """
    h = y_top - y_bottom
    # 挂孔只在上封口（up=True）绘制；孔是冲切出的空洞，示意横线须在孔处断开，
    # 不能穿过孔内部。孔心与 draw_cutter 保持一致：cy = y_top - 4。
    hole_poly = None
    if up and _is_hole_style(cutter):
        hole_poly = hole_outline(cutter, (x1 + x2) / 2, y_top - 4)

    def hline(yy, w=0.3):
        segs = _segments_outside_hole(x1, x2, yy, hole_poly) if hole_poly else [(x1, x2)]
        for a, b in segs:
            if b - a > 0.01:
                p.line(a, yy, b, yy, w)

    if up:
        draw_cutter(p, cutter, x1, x2, y_top, up=True)
        # 2 根中间横线 + 1 根袋体边界线 = 共 3 根横线示意
        for t in (1 / 3, 2 / 3):
            hline(y_bottom + h * t)
        hline(y_bottom)                            # 袋体顶边，紧贴袋体
    else:
        draw_cutter(p, cutter, x1, x2, y_bottom, up=False)
        for t in (1 / 3, 2 / 3):
            yy = y_top - h * t
            p.line(x1, yy, x2, yy, 0.3)
        p.line(x1, y_top, x2, y_top, 0.3)         # 袋体底边，紧贴袋体
    # 左右两端轮廓线：把整个封口带封闭成矩形（参考图封口带两端有竖线）
    p.line(x1, y_bottom, x1, y_top, 0.35)
    p.line(x2, y_bottom, x2, y_top, 0.35)


def hole_kind(style: str) -> str:
    """从样式名识别挂孔孔型。样式名如「挂孔(圆孔)」，括号外的「挂孔」单独出现时默认蝴蝶孔。

    支持：round 圆孔 / oval 长圆孔 / boss 凸台孔 / boss_big 大凸台孔 /
    peak 山形孔 / trapezoid 梯形孔 / butterfly 蝴蝶孔 / cross 十字孔 /
    cross_big 双圆孔 / hex_ear 六边耳孔 / diamond 菱形孔 / airplane 飞机孔。
    """
    m = re.search(r"[（(]([^）)]+)[）)]", style)
    key = m.group(1) if m else style
    rules = [
        ("蝴蝶", "butterfly"), ("飞机", "airplane"),
        ("大凸台", "boss_big"), ("凸台", "boss"),
        ("山形", "peak"), ("梯形", "trapezoid"),
        ("六边", "hex_ear"), ("菱形", "diamond"),
        ("十字", "cross"), ("双圆", "cross_big"),
        ("长圆", "oval"), ("椭圆", "oval"), ("长孔", "oval"),
        ("圆孔", "round"),
    ]
    for kw, kind in rules:
        if kw in key:
            return kind
    return "butterfly"   # 通用「挂孔」默认蝴蝶孔


def _arc(cx, cy, rx, ry, a0, a1, n=12):
    """椭圆弧采样点（角度弧度），用于圆角轮廓。"""
    return [(cx + rx * math.cos(a0 + (a1 - a0) * i / n),
             cy + ry * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]


def _capsule(cx, cy, half_w, half_h, n=12):
    """长圆孔/圆角长条轮廓：左右两个半圆 + 上下直边（stadium 形）。"""
    r = half_h
    straight = half_w - r
    pts = []
    pts += _arc(cx + straight, cy, r, r, -math.pi / 2, math.pi / 2, n)   # 右半圆
    pts += _arc(cx - straight, cy, r, r, math.pi / 2, 3 * math.pi / 2, n)  # 左半圆
    return pts


def _bar_with_bump(cx, cy, half_w, half_h, bump):
    """圆角长条主体 + 顶部凸起。bump: 'round'/'big'/'peak'/'trap'。
    返回闭合轮廓点：从左端下沿顺时针（经底部→右端→顶部凸起→左端）。"""
    r = min(half_h, 1.4)
    straight = half_w - r
    top = cy + half_h
    bot = cy - half_h
    bw = {"round": 2.2, "big": 3.6, "peak": 3.2, "trap": 3.6}[bump]
    pts = []
    # 底部：左端 → 右端
    pts.append((cx - straight, bot))
    pts.append((cx + straight, bot))
    # 右端半圆（从 -90° 到 +90°）
    pts += _arc(cx + straight, cy, r, half_h, -math.pi / 2, math.pi / 2, 10)[1:]
    # 顶部：右端 → 凸起右肩
    pts.append((cx + bw, top))
    # 凸起
    if bump in ("round", "big"):
        # 凸起顶点控制在 y_top-0.8 以内（top=y_top-2.6，故 bh ≤1.8）
        bh = 1.4 if bump == "round" else 1.7
        pts += _arc(cx, top, bw, bh, 0, math.pi, 14)[1:]
    elif bump == "peak":  # 山形：三角尖顶
        pts += [(cx, top + 1.7)]
    else:  # trap 梯形屋顶：平顶
        pts += [(cx + bw * 0.55, top + 1.7),
                (cx - bw * 0.55, top + 1.7),
                (cx - bw, top)]
    # 顶部：凸起左肩 → 左端
    pts.append((cx - straight, top))
    # 左端半圆（+90° → +270°）
    pts += _arc(cx - straight, cy, r, half_h, math.pi / 2, 3 * math.pi / 2, 10)[1:]
    return pts


def _round_bar_outline(cx, cy, R, h, half_w, n=16):
    """中心圆 + 左右圆角横条的「合并外轮廓」（单一闭合路径，无内部交叉线）。

    R 中心圆半径，h 横条半高（< R，使圆上下凸出），half_w 横条外端半宽。
    圆与横条上边交于 x=±sqrt(R²-h²)；轮廓沿圆上弧→右条→右端半圆→
    圆下弧→左条→左端半圆闭合，交叉处不再保留内部线段。
    """
    xr = math.sqrt(max(R * R - h * h, 1e-6))
    straight = max(half_w - h, xr + 0.2)
    a = math.asin(min(h / R, 1.0))
    pts = _arc(cx, cy, R, R, math.pi - a, a, n)          # 圆上弧（经顶部）
    pts.append((cx + straight, cy + h))                   # 右条上边
    pts += _arc(cx + straight, cy, h, h, math.pi / 2, -math.pi / 2, n)[1:]
    pts.append((cx + xr, cy - h))                         # 右条下边
    pts += _arc(cx, cy, R, R, -a, -(math.pi - a), n)[1:]  # 圆下弧（经底部）
    pts.append((cx - straight, cy - h))                   # 左条下边
    pts += _arc(cx - straight, cy, h, h, -math.pi / 2, -3 * math.pi / 2, n)[1:]
    pts.append((cx - xr, cy + h))                         # 左条上边 → 回到起点
    return pts


def _hex_bar_outline(cx, cy, hw, hh, h, half_w, n=12):
    """中间六边形 + 左右圆角横条的合并外轮廓（单一闭合路径）。"""
    x_int = hw - (hw - hw * 0.55) * (h / hh)   # 六边形斜边与 y=±h 的交点 x
    straight = max(half_w - h, x_int + 0.2)
    pts = [
        (cx - hw * 0.55, cy + hh), (cx + hw * 0.55, cy + hh),  # 上平边
        (cx + x_int, cy + h), (cx + straight, cy + h),          # 右上斜 + 右条上边
    ]
    pts += _arc(cx + straight, cy, h, h, math.pi / 2, -math.pi / 2, n)[1:]
    pts += [
        (cx + x_int, cy - h), (cx + hw * 0.55, cy - hh),        # 右条下边 + 右下斜
        (cx - hw * 0.55, cy - hh), (cx - x_int, cy - h),        # 下平边 + 左下斜
        (cx - straight, cy - h),                                 # 左条下边
    ]
    pts += _arc(cx - straight, cy, h, h, -math.pi / 2, -3 * math.pi / 2, n)[1:]
    pts.append((cx - x_int, cy + h))
    return pts


def _airplane_outline(cx, cy, R, h, tip_x, tip_h, n=16):
    """中心圆 + 左右向外收尖机翼的合并外轮廓（单一闭合路径）。"""
    xr = math.sqrt(max(R * R - h * h, 1e-6))
    a = math.asin(min(h / R, 1.0))
    pts = _arc(cx, cy, R, R, math.pi - a, a, n)
    pts += [(cx + tip_x, cy + tip_h), (cx + tip_x, cy - tip_h), (cx + xr, cy - h)]
    pts += _arc(cx, cy, R, R, -a, -(math.pi - a), n)[1:]
    pts += [(cx - tip_x, cy - tip_h), (cx - tip_x, cy + tip_h), (cx - xr, cy + h)]
    return pts


def _is_hole_style(style: str) -> bool:
    """判断切刀样式是否为挂孔类（挂孔(...) 或自定义含孔型关键字的名字）。"""
    return "挂孔" in style or any(k in style for k in (
        "圆孔", "椭圆", "长圆", "长孔", "凸台", "山形", "梯形",
        "蝴蝶", "十字", "双圆", "六边", "菱形", "飞机"))


def hole_outline(style: str, cx, cy):
    """返回挂孔的闭合轮廓点列表。

    供绘制与「横线避让求交」共用：孔是单一闭合轮廓，且沿 x 方向单连通，
    任一水平线与轮廓最多交于左右两点，因此可据此把示意横线在孔处断开。
    """
    kind = hole_kind(style)
    if kind == "round":
        return _arc(cx, cy, 2.4, 2.4, 0, 2 * math.pi, 36)[:-1]   # 正圆（多边形近似）
    if kind == "oval":
        return _capsule(cx, cy, 5.2, 1.7)
    if kind in ("boss", "boss_big", "peak", "trapezoid"):
        bmap = {"boss": "round", "boss_big": "big", "peak": "peak", "trapezoid": "trap"}
        return _bar_with_bump(cx, cy, 5.4, 1.4, bmap[kind])
    if kind == "butterfly":
        straight, end_r, waist = 3.4, 1.8, 0.9
        pts = [
            (cx - straight, cy + end_r), (cx - 1.6, cy + waist),
            (cx + 1.6, cy + waist), (cx + straight, cy + end_r),
        ]
        pts += _arc(cx + straight, cy, end_r, end_r, math.pi / 2, -math.pi / 2, 12)[1:]
        pts += [(cx + 1.6, cy - waist), (cx - 1.6, cy - waist), (cx - straight, cy - end_r)]
        pts += _arc(cx - straight, cy, end_r, end_r, -math.pi / 2, -3 * math.pi / 2, 12)[1:]
        return pts
    if kind == "cross":
        return _round_bar_outline(cx, cy, 2.4, 0.8, 6.0)
    if kind == "cross_big":
        return _round_bar_outline(cx, cy, 3.0, 0.9, 6.8)
    if kind == "hex_ear":
        return _hex_bar_outline(cx, cy, 3.2, 2.6, 0.8, 6.9)
    if kind == "diamond":
        return [
            (cx - 5.4, cy), (cx - 2.4, cy + 2.2), (cx + 2.4, cy + 2.2),
            (cx + 5.4, cy), (cx + 2.4, cy - 2.2), (cx - 2.4, cy - 2.2),
        ]
    if kind == "airplane":
        return _airplane_outline(cx, cy, 1.7, 1.2, 5.6, 0.4)
    return _arc(cx, cy, 2.4, 2.4, 0, 2 * math.pi, 36)[:-1]


def _segments_outside_hole(x1, x2, yy, poly):
    """把水平线 [x1,x2] 在 y=yy 处按孔轮廓切成若干段，返回位于孔外的区间。

    孔沿 x 方向单连通：取水平线与轮廓交点的最左/最右，跳过这中间一段即可。
    """
    xs = []
    n = len(poly)
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        if (ay <= yy < by) or (by <= yy < ay):   # 半开区间，避免顶点重复计数
            t = (yy - ay) / (by - ay)
            xs.append(ax + t * (bx - ax))
    if len(xs) < 2:
        return [(x1, x2)]
    a, b = max(min(xs), x1), min(max(xs), x2)
    if b <= a:
        return [(x1, x2)]
    return [(x1, a), (b, x2)]


def draw_hole(p: Painter, style: str, cx, cy):
    """在 (cx, cy) 画单个挂孔（单一闭合轮廓），形态由 hole_kind(style) 决定。"""
    p.poly(hole_outline(style, cx, cy), close=True, w=0.35)


def draw_cutter(p: Painter, style: str, x1, x2, y, up=True):
    """绘制横封切刀边缘。up=True 齿尖朝上。

    易撕口（V形/U形）偏在一侧约 1/3 处（符合实际袋型）；挂孔为居中吊孔，
    需放在封口带正中间以便悬挂平衡；锯齿为整条切断刀，保持贯穿全宽。
    挂孔只出现在单侧（上）封口——袋子靠上封口的孔挂在货架挂钩上，
    另一侧（下封口）为普通平切，不设挂孔。挂孔孔型由 hole_kind 识别。
    """
    sign = 1 if up else -1
    notch_x = x1 + (x2 - x1) / 3       # 易撕口位置（偏一侧 1/3）
    center_x = (x1 + x2) / 2           # 挂孔位置（正中）
    if style == "平切" or "平切" in style:
        p.line(x1, y, x2, y, 0.35)
    elif "锯齿" in style:
        tooth = 3.2
        pts = [(x1, y)]
        x = x1
        while x + tooth < x2:
            pts.append((x + tooth / 2, y + 1.6 * sign))
            pts.append((x + tooth, y))
            x += tooth
        pts.append((x2, y))
        p.poly(pts, w=0.35)
    elif "V形" in style:
        # 易撕缺口：偏一侧 1/3；齿尖统一朝 +y，使上封口凸出袋外、下封口凹入袋内，上下咬合
        mid = notch_x
        p.poly([(x1, y), (mid - 3, y), (mid, y + 2.6),
                (mid + 3, y), (x2, y)], w=0.35)
    elif "U形" in style:
        mid = notch_x
        pts = [(x1, y), (mid - 3, y)]
        for i in range(9):
            a = math.pi * i / 8
            pts.append((mid - 3 + 6 * i / 8, y + math.sin(a) * 2.4))
        pts.extend([(mid + 3, y), (x2, y)])
        p.poly(pts, w=0.35)
    elif _is_hole_style(style):
        # 吊孔（挂孔）：封口带上冲出的单个孔，用于挂货架挂钩。
        # 孔型见 hole_kind（12 种）；横封示意横线已在 draw_horizontal_seal 中于孔处断开。
        # 只在单侧（上，up=True）封口画挂孔；另一侧（下）为普通平切。
        p.line(x1, y, x2, y, 0.35)
        if up:
            draw_hole(p, style, center_x, y - 4 * sign)  # 孔心落在封口带内侧
    else:
        p.line(x1, y, x2, y, 0.35)


# ============== 各视图 ==============
def _spec_text(params: InputParams) -> str:
    def n(v):
        return f"{v:g}"
    return f"{n(params.cd)}X{n(params.kd)}X{n(params.hd)}"


def draw_front_view(p: Painter, params, res, x=51, y0=132, y1=188, w=36):
    """正视图：梯形袋体 + 上下横封 + 切刀 + 尺寸标注。

    高 56mm，与侧视图、中封放大图一致，四周留出空白。
    """
    h_seal = 8
    x2 = x + w
    taper = 6
    body_top = y1 - h_seal - 5
    body_bot = y0 + h_seal + 5

    # 标题固定在图框横线 y=196 上方，与中封放大图标题同一行
    p.text((x + x2) / 2, 198, "正视图", 9, "center")
    # 袋体轮廓：上横封内侧 → 斜边收窄 → 直筒 → 斜边展开 → 下横封内侧
    p.line(x, y1 - h_seal, x + taper, body_top, 0.4)
    p.line(x + taper, body_top, x + taper, body_bot, 0.4)
    p.line(x + taper, body_bot, x, y0 + h_seal, 0.4)
    p.line(x2, y1 - h_seal, x2 - taper, body_top, 0.4)
    p.line(x2 - taper, body_top, x2 - taper, body_bot, 0.4)
    p.line(x2 - taper, body_bot, x2, y0 + h_seal, 0.4)
    p.line(x, (y0 + y1) / 2, x2, (y0 + y1) / 2, 0.25, dash=(3, 2))

    draw_horizontal_seal(p, params.horizontal_seal_style, params.cutter_style,
                         x, x2, y1 - h_seal, y1, up=True)
    draw_horizontal_seal(p, params.horizontal_seal_style, params.cutter_style,
                         x, x2, y0, y0 + h_seal, up=False)

    p.vdim(x - 7, y0, y1, f"L1（理论值）{res.display('L1')}", 8)
    p.hdim(x, x2, y0 - 7, f"W1（理论值）{res.display('W1')}", above=False, size=8)


def draw_side_view(p: Painter, params, res, x=115, y0=132, y1=188, w=10):
    """侧视图：与参考 PDF 一致——上下尖角的细长袋体，无纹理、无锯齿。

    高度与正视图、中封放大图统一（y0=132, y1=188，高 56mm），四周留出空白；
    宽度仅表示袋厚，保持窄形。
    """
    x2 = x + w
    mid = (x + x2) / 2
    shoulder = 9
    # 与参考图一致：侧视图不设独立标题，仅用 H1 标注
    # 上尖 -> 右肩 -> 右直边 -> 下尖 -> 左肩 -> 左直边 -> 上尖
    p.poly([(mid, y1), (x2, y1 - shoulder), (x2, y0 + shoulder),
            (mid, y0), (x, y0 + shoulder), (x, y1 - shoulder)],
           close=True, w=0.4)
    # 上下封口线：尖角顶点向上/下延伸的竖线（横封在侧视方向的投影，参考图如此）
    # 顶部延伸不宜越过图框横线 y=196，故缩短为 3mm
    seal_ext = 3
    p.line(mid, y1, mid, y1 + seal_ext, 0.4)
    p.line(mid, y0, mid, y0 - seal_ext, 0.4)
    p.hdim(x, x2, y1 + 1, f"H1（理论值）{res.display('H1')}", above=True, size=7.5)


def draw_center_seal_view(p: Painter, params, res, x=144, y0=132, y1=188, w=36):
    """中封放大图（背面图）：与正视图同形同尺寸，中封网纹带贯穿，上下横封带带锯齿切断口。

    高度、宽度均与正视图一致（y0=132, y1=188, w=36），四周留出空白。
    """
    h_seal = 8
    x2 = x + w
    taper = 6
    center_w = 8
    cx = (x + x2) / 2 - center_w / 2
    body_top = y1 - h_seal - 5
    body_bot = y0 + h_seal + 5

    # 标题放到图框顶部横线（y=196）上方，与正视图/插角视图标题同一行（y=198）
    p.text((x + x2) / 2, 198, "中封放大图（背面）", 9, "center")
    p.line(x, y1 - h_seal, x + taper, body_top, 0.4)
    p.line(x + taper, body_top, x + taper, body_bot, 0.4)
    p.line(x + taper, body_bot, x, y0 + h_seal, 0.4)
    p.line(x2, y1 - h_seal, x2 - taper, body_top, 0.4)
    p.line(x2 - taper, body_top, x2 - taper, body_bot, 0.4)
    p.line(x2 - taper, body_bot, x2, y0 + h_seal, 0.4)
    p.line(x, (y0 + y1) / 2, x2, (y0 + y1) / 2, 0.25, dash=(3, 2))

    draw_horizontal_seal(p, params.horizontal_seal_style, params.cutter_style,
                         x, x2, y1 - h_seal, y1, up=True)
    draw_horizontal_seal(p, params.horizontal_seal_style, params.cutter_style,
                         x, x2, y0, y0 + h_seal, up=False)

    # 中封（纵封）带贯穿袋身与横封带，纹理按选择绘制
    draw_pattern(p, params.vertical_seal_style, cx, y0, cx + center_w, y1)
    p.line(cx, y0, cx, y1, 0.4)
    p.line(cx + center_w, y0, cx + center_w, y1, 0.4)

    # 中封宽度标注：带箭头的水平尺寸线（参照 PDF）
    p.hdim(cx, cx + center_w, y1 + 2.5, "10-15mm", above=True, size=6.5)
    # 横封高度标注：带箭头的竖直尺寸线，标注在封口带外侧（参照 PDF）
    p.vdim(x - 6, y1 - h_seal, y1, "10±1", 7)
    p.vdim(x - 6, y0, y0 + h_seal, "10±1", 7)
    p.line(cx, body_top - 6, x + 7, body_top - 14, 0.25)
    p.text(x + 2, body_top - 16, f"中封{params.vertical_seal_style}", 7.5)


def draw_corner_view(p: Painter, params, res, x=220, y0=134, y1=192, w=34):
    """插角视图：参考图的插角表现为两条折角虚线 + 袋体上下折痕横线。"""
    h_seal = 8
    x2 = x + w
    taper = 5
    fold_top = y1 - h_seal - 13
    fold_bot = y0 + h_seal + 13
    p.text((x + x2) / 2, y1 + 6, "插角视图", 9, "center")
    p.poly([(x, y1 - h_seal), (x2, y1 - h_seal),
            (x2 - taper, fold_top), (x2 - taper, fold_bot), (x2, y0 + h_seal),
            (x2, y0 + h_seal), (x, y0 + h_seal),
            (x + taper, fold_bot), (x + taper, fold_top), (x, y1 - h_seal)],
           close=False, w=0.4)
    p.line(x + taper, fold_top, x + taper, fold_bot, 0.4)
    p.line(x2 - taper, fold_top, x2 - taper, fold_bot, 0.4)
    p.line(x + taper, fold_top, x2 - taper, fold_top, 0.4)
    p.line(x + taper, fold_bot, x2 - taper, fold_bot, 0.4)
    p.line(x, y1 - h_seal, x2, y1 - h_seal, 0.4)
    p.line(x, y0 + h_seal, x2, y0 + h_seal, 0.4)
    p.line(x, y1 - h_seal, x + taper, fold_top, 0.4)
    p.line(x2, y1 - h_seal, x2 - taper, fold_top, 0.4)
    p.line(x, y0 + h_seal, x + taper, fold_bot, 0.4)
    p.line(x2, y0 + h_seal, x2 - taper, fold_bot, 0.4)

    draw_horizontal_seal(p, params.horizontal_seal_style, params.cutter_style,
                         x, x2, y1 - h_seal, y1, up=True)
    draw_horizontal_seal(p, params.horizontal_seal_style, params.cutter_style,
                         x, x2, y0, y0 + h_seal, up=False)

    # 插角折线（虚线）：从横封带内侧向下/向上收拢到袋体折痕处
    for side in (0, 1):
        if side == 0:
            top_x = x + 3
            bot_x = x + 3
            fold_x = x + taper + 1.5
        else:
            top_x = x2 - 3
            bot_x = x2 - 3
            fold_x = x2 - taper - 1.5
        p.line(top_x, y1 - h_seal, fold_x, fold_top - 4, 0.3, dash=(2, 1.5))
        p.line(bot_x, y0 + h_seal, fold_x, fold_bot + 4, 0.3, dash=(2, 1.5))
    p.hdim(x, x2, y0 - 7, f"插角W1 {res.display('W1')}", above=False, size=8)


def draw_film_view(p: Painter, params, res, x=51, y0=59, y1=100, w=36):
    """薄膜展开图：波浪边 + 4 个色标黑点 + L/W 标注。

    位置在正视图正下方，与正视图同宽同中心（x=51, w=36）。

    L（色标间距）标注的是左侧上下两个色标点之间的竖向距离，
    不是整张膜的高度（参考图）。
    """
    x2 = x + w
    p.text((x + x2) / 2, y1 + 6, "薄膜展开图", 9, "center")
    top = [(x + w * i / 24, y1 + 1.8 * math.sin(i * math.pi / 6)) for i in range(25)]
    bot = [(x + w * i / 24, y0 - 1.8 * math.sin(i * math.pi / 6)) for i in range(25)]
    p.poly(top + list(reversed(bot)), close=True, w=0.4)

    mark_top_y = y1 - 6
    mark_bot_y = y0 + 4
    for yy in (mark_bot_y, mark_top_y):
        p.rect(x, yy, 3, 2, fill=1, stroke=0)
        p.rect(x2 - 3, yy, 3, 2, fill=1, stroke=0)

    p.hdim(x, x2, (y0 + y1) / 2, f"W（膜宽）{res.display('W')}", above=True, size=7.5)
    p.vdim(x - 7, mark_bot_y + 1, mark_top_y + 1,
           f"L（色标间距）{res.display('L')}", size=7.5)


# ============== 表格与文字区 ==============
def _fit_text(p: Painter, cx, cy, txt, max_w, size, align="center"):
    """按可用列宽自动缩小字号，保证文字不越出单元格。"""
    s = float(size)
    while s > 4.0 and pdfmetrics.stringWidth(str(txt), FONT, s) > max_w * mm:
        s -= 0.3
    p.text(cx, cy, txt, s, align)


def draw_table(p: Painter, params, res, config, x=165, y=48, w=124, h=68):
    """枕包袋尺寸/膜材尺寸表（两行：无干燥剂 / 带干燥剂）。

    版式参照参考 PDF：标题行 + 两级表头。上层「枕包袋尺寸」横跨
    L1/无插角W1/插角W1/H1，「薄膜尺寸」横跨 L/W；其余列（序号、药板名称、
    包装尺寸、数量、备注）跨两级表头。数量列写明"无干燥剂/带干燥剂"。
    所有单元格文字按列宽自动缩放，防止越界。
    """
    cfg_formulas = config.get("formulas") if config else None
    cfg_tol = config.get("tolerance") if config else None
    cfg_round = config.get("rounding", "round") if config else "round"
    calc = Calculator(formulas=cfg_formulas, tolerance=cfg_tol, rounding=cfg_round)
    r0 = calc.compute(replace(params, has_dryer=False))
    r1 = calc.compute(replace(params, has_dryer=True))

    title_h = 7
    head1_h = 7        # 上层表头
    head2_h = 9        # 下层表头
    row_h = 11.25
    n_rows = 4

    p.rect(x, y, w, h, fill=0, stroke=1, lw=0.4)
    title_line_y = y + h - title_h
    p.line(x, title_line_y, x + w, title_line_y, 0.35)
    _fit_text(p, x + w / 2, title_line_y + 2.3, "枕包袋尺寸/膜材尺寸表",
              w - 2, 9.5, "center")

    # 11 列：序号/药板名称/包装尺寸/数量/L1/无插角W1/插角W1/H1/L/W/备注
    widths = [9, 20, 20, 17, 11, 11, 11, 10, 10, 10, 15]
    scale = w / sum(widths)
    widths = [c * scale for c in widths]
    col_x = [x]
    for cw in widths:
        col_x.append(col_x[-1] + cw)

    h1_top = title_line_y            # 上层表头顶边
    h1_bot = h1_top - head1_h        # 上下层表头分界
    h2_bot = h1_bot - head2_h        # 下层表头底边

    # --- 竖线：下层表头 + 数据区，所有内部列边界 ---
    for cx_line in col_x[1:-1]:
        p.line(cx_line, h1_bot, cx_line, y, 0.3)
    # --- 上层表头竖线：合并区内部边界不画 ---
    # 「枕包袋尺寸」跨列 4..7，「薄膜尺寸」跨列 8..9
    for i in (1, 2, 3, 4, 8, 10):
        p.line(col_x[i], h1_top, col_x[i], h1_bot, 0.3)
    # --- 上层表头合并横线 ---
    p.line(col_x[4], h1_bot, col_x[8], h1_bot, 0.3)
    p.line(col_x[8], h1_bot, col_x[10], h1_bot, 0.3)
    # --- 下层表头底边 ---
    p.line(x, h2_bot, x + w, h2_bot, 0.3)

    # --- 上层表头文字 ---
    _fit_text(p, (col_x[4] + col_x[8]) / 2, h1_bot + 2.3, "枕包袋尺寸",
              col_x[8] - col_x[4], 7.5, "center")
    _fit_text(p, (col_x[8] + col_x[10]) / 2, h1_bot + 2.3, "薄膜尺寸",
              col_x[10] - col_x[8], 7.5, "center")

    # --- 跨两级表头的列文字（垂直居中于两级表头区）---
    span_mid = (h1_top + h2_bot) / 2
    span_cols = {
        0: "序号", 1: "药板名称",
        3: "n数量\n/包", 10: "备注",
    }
    for i, txt in span_cols.items():
        for j, ln in enumerate(txt.split("\n")):
            _fit_text(p, (col_x[i] + col_x[i + 1]) / 2,
                      span_mid + (2.2 - j * 4.6), ln, widths[i] - 1, 6.6, "center")
    # 包装尺寸：上层文字 + 下层说明
    _fit_text(p, (col_x[2] + col_x[3]) / 2, span_mid + 2.2, "包装尺寸",
              widths[2] - 1, 6.6, "center")
    _fit_text(p, (col_x[2] + col_x[3]) / 2, span_mid - 2.4, "(L×W×H)",
              widths[2] - 1, 6.2, "center")

    # --- 下层表头文字（列 4..9）---
    lower = {4: "L1", 5: "无插角\nW1", 6: "插角W1", 7: "H1", 8: "L", 9: "W"}
    for i, txt in lower.items():
        for j, ln in enumerate(txt.split("\n")):
            _fit_text(p, (col_x[i] + col_x[i + 1]) / 2,
                      h2_bot + 5.8 - j * 4.2, ln, widths[i] - 1, 6.4, "center")

    # --- 数据行 ---
    spec = _spec_text(params)
    board = params.board_name or "—"
    dry_label = "带干燥剂" if params.has_dryer else "无干燥剂"
    rows = [
        ("1", board, spec, f"{params.sl}板/包\n无干燥剂", r0.display("L1"),
         r0.display("W1"), r0.display("W2"), r0.display("H1"),
         r0.display("L"), r0.display("W"), "当前" if not params.has_dryer else ""),
        ("2", board, spec, f"{params.sl}板/包\n带干燥剂", r1.display("L1"),
         r1.display("W1"), r1.display("W2"), r1.display("H1"),
         r1.display("L"), r1.display("W"), "当前" if params.has_dryer else ""),
    ]
    for ri in range(n_rows):
        ry = h2_bot - (ri + 1) * row_h
        if ri < n_rows - 1:
            p.line(x, ry, x + w, ry, 0.25)
        row = rows[ri] if ri < len(rows) else [""] * len(widths)
        for ci, val in enumerate(row):
            if not val:
                continue
            lines = str(val).split("\n")
            for j, ln in enumerate(lines):
                _fit_text(p, (col_x[ci] + col_x[ci + 1]) / 2,
                          ry + (len(lines) * 2 + 1.5) - j * 4.6,
                          ln, widths[ci] - 1, 6.1, "center")


def draw_notes(p: Painter, params, config, x=20, y=43, w=112):
    remark = params.remark.strip() or (config or {}).get("remark", "")
    p.text(x, y + 5, "注意：", 10)
    for i, line_txt in enumerate(remark.split("\n")[:4]):
        p.text(x + 6, y - 2 - i * 5, line_txt, 8)


def draw_title_block(p: Painter, params, res, config, x=165, y=8, w=124, h=28):
    """标题栏：左右各 5 行网格，每行用横线隔开。

    左栏：客户名称 / 项目名称 / 业务员 / 干燥剂 / 数量；
    右栏：公司名 / 枕包袋示意图 / 规格枕包尺寸图 / 设备台号 / 当天日期。
    设备台号只在右栏、数量只在左栏，均不重复。
    """
    p.rect(x, y, w, h, fill=0, stroke=1, lw=0.4)
    left_w = w * 0.5
    rx = x + left_w
    rw = w - left_w
    p.line(x + left_w, y, x + left_w, y + h, 0.3)

    rows = 5
    rh = h / rows
    # 行分隔横线贯穿左右两栏（细线，外框与中竖线更粗）
    for i in range(1, rows):
        yy = y + h - i * rh
        p.line(x, yy, x + w, yy, 0.2)

    def baseline(i, size):
        """第 i 行（0 = 最上）文字基线，按字高做视觉居中微调。"""
        return y + h - (i + 0.5) * rh - 0.106 * size

    dryer_text = f"有（{params.hd1:g}mm）" if params.has_dryer else "无"
    left_info = [
        ("客户名称", params.customer),
        ("项目名称", params.project),
        ("业务员", params.salesman),
        ("干燥剂", dryer_text),
        ("数量", f"{params.sl} 板/包"),
    ]
    for i, (label, value) in enumerate(left_info):
        _fit_text(p, x + 2, baseline(i, 7.2),
                  f"{label}：{value or '—'}", left_w - 4, 7.2, "left")

    today = datetime.now()
    right_info = [
        ("青岛非凡包装机械有限公司", 7.5),                   # 第 1 行：公司名置顶
        ("枕包袋示意图", 10),                                # 第 2 行：图名
        (f"{_spec_text(params)}枕包尺寸图", 7.5),            # 第 3 行：尺寸 + 枕包尺寸图
        (f"设备台号：{params.machine_no or '—'}", 7.2),      # 第 4 行：设备台号
        (f"日期：{today.year}年{today.month}月{today.day}日", 7.2),  # 第 5 行：当天日期
    ]
    for i, (txt, size) in enumerate(right_info):
        _fit_text(p, rx + rw / 2, baseline(i, size), txt, rw - 3, size, "center")


def draw_frame(p: Painter):
    p.rect(8, 8, PAGE_W_MM - 16, PAGE_H_MM - 16, fill=0, stroke=1, lw=0.5)
    p.line(18, 8, 18, PAGE_H_MM - 8, 0.4)
    p.line(18, PAGE_H_MM - 14, PAGE_W_MM - 8, PAGE_H_MM - 14, 0.2)


# ============== 主入口 ==============
def draw_drawing(pdf_path: str, params: InputParams, result: CalcResult, config: dict = None):
    """生成完整枕包尺寸图 PDF。"""
    c = rl_canvas.Canvas(pdf_path, pagesize=landscape(A4))
    c.setTitle(f"{params.board_name or '枕包'}尺寸图")
    c.setAuthor("枕包尺寸计算系统")
    p = Painter(c)
    p.set_color()

    draw_frame(p)
    draw_front_view(p, params, result)
    draw_side_view(p, params, result)
    draw_center_seal_view(p, params, result)
    draw_corner_view(p, params, result)
    draw_film_view(p, params, result)
    draw_table(p, params, result, config)
    draw_notes(p, params, config)
    draw_title_block(p, params, result, config)

    c.showPage()
    c.save()
    return pdf_path
