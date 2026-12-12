# -*- coding: utf-8 -*-
"""
核心计算模块 - 枕包尺寸计算

变量定义（单位 mm）:
    cd   药板长度
    kd   药板宽度
    hd   药板高度
    sl   药板数量（默认 1）
    hd1  干燥剂厚度（无干燥剂时按 0 参与计算，有干燥剂且未填写时默认 5）

公式严格按《说明.docx》实现，并可在系统设置中修改。
默认取整方式为四舍五入（说明中的“取整数”）；如需向上取整可在设置中切换。

计算公式（变量：料高 h=hd*sl+hd1，料宽 kd，料长 cd）：
    W1 = 料高 + 料宽
    W  = W1*2 + 30
    L  = max(料高*0.4, 10) + 料高 + 20 + 料长
    zjs = (L-料长-20)²/4 - (hd+hd1)²/4      （说明文档原始定义：平方差）
    L1  = cd + 21 + hd + hd1 + √zjs/2       （说明文档线性公式，带干燥剂时把 hd1 计入）
    插角W1 = 料高/2 + 料宽；带插角膜宽 = (料宽 + 料高/2)*2 + 30
L1 已按用户要求改回说明文档的线性公式；zjs 必须同步用说明文档的平方差定义，
否则 √zjs 取不到 10.53 这类值，L1 会算错（带干燥剂参考表 L1=141±2）。
"""
import math
from dataclasses import dataclass, field, asdict
from typing import Optional, Dict, Any


# ============== 输入参数 ==============
@dataclass
class InputParams:
    customer: str = ""
    project: str = ""
    machine_no: str = ""
    salesman: str = ""

    board_name: str = ""
    cd: float = 0.0
    kd: float = 0.0
    hd: float = 0.0
    sl: int = 1

    has_dryer: bool = False
    hd1: float = 5.0
    has_corner: bool = False

    horizontal_seal_style: str = "网纹"
    cutter_style: str = "锯齿"
    vertical_seal_style: str = "网纹"
    remark: str = ""

    def get_effective_hd1(self) -> float:
        return self.hd1 if self.has_dryer else 0.0

    @property
    def gd(self) -> float:
        """兼容旧字段名：药板高度"""
        return self.hd

    @gd.setter
    def gd(self, value: float):
        self.hd = value


# ============== 默认公式配置 ==============
DEFAULT_FORMULAS: Dict[str, Dict[str, Any]] = {
    "L": {
        "name": "L - 色标间距/膜长",
        "formula": "max(h * 0.4, 10) + h + 20 + cd",
        "round": True,
    },
    "W": {
        "name": "W - 膜宽",
        "formula": "W1 * 2 + 30",
        "round": True,
    },
    "zjs": {
        "name": "zjs - 折叠角修正值（平方差）",
        "formula": "(L - cd - 20) ** 2 / 4 - (hd + hd1) ** 2 / 4",
        "round": False,
    },
    "L1": {
        "name": "L1 - 袋长",
        "formula": "cd + 21 + hd + hd1 + (max(zjs, 0) ** 0.5) / 2",
        "round": True,
    },
    "W1": {
        "name": "W1 - 袋宽（料高+料宽）",
        "formula": "h + kd",
        "round": True,
    },
    "H1": {
        "name": "H1 - 袋子厚度",
        "formula": "h + 1",
        "round": True,
    },
    "W2": {
        "name": "W2 - 插角袋宽",
        "formula": "h / 2 + kd",
        "round": True,
    },
}

FORMULA_ORDER = ("L", "W1", "W", "zjs", "L1", "H1", "W2")

# 默认容差：L/W/L1/W1 为 ±2，H1 为 ±1（说明文档）
DEFAULT_TOLERANCE = {"L": 2, "W": 2, "zjs": 0, "L1": 2, "W1": 2, "H1": 1, "W2": 2}

# 可选样式（可在系统设置中自行改动或添加）
DEFAULT_STYLES = {
    "horizontal": ["直条纹", "网纹", "平纹(光面)", "竖纹(与袋长方向一致)", "压字"],
    "cutter": ["平切", "锯齿", "易撕缺口(V形)", "易撕缺口(U形)",
               "挂孔(圆孔)", "挂孔(长圆孔)", "挂孔(凸台孔)", "挂孔(大凸台孔)",
               "挂孔(山形孔)", "挂孔(梯形孔)", "挂孔(蝴蝶孔)", "挂孔(十字孔)",
               "挂孔(双圆孔)", "挂孔(六边耳孔)", "挂孔(菱形孔)", "挂孔(飞机孔)"],
    "vertical": ["横条纹", "平纹", "网纹", "竖纹"],
}

DEFAULT_TEXTS = {
    "customer": [],
    "project": [],
    "machine_no": [],
    "salesman": [],
    "board_name": [],
}

DEFAULT_REMARK = (
    "此图仅为参考示意图，尺寸为理论尺寸，与实际可能有所出入。\n"
    "图中尺寸仅为铝塑板板型较好时适用，若铝塑板板型变化较大时，\n"
    "图中尺寸可能会有差异，具体差异尺寸视铝塑板变化情况而定。"
)


# ============== 计算结果 ==============
@dataclass
class CalcResult:
    L: int = 0
    W: int = 0
    zjs: float = 0.0
    L1: int = 0
    W1: int = 0
    H1: int = 0
    W2: Optional[int] = None

    raw: Dict[str, float] = field(default_factory=dict)
    formulas_used: Dict[str, str] = field(default_factory=dict)
    tolerance: Dict[str, int] = field(default_factory=dict)
    rounding: str = "round"

    def as_dict(self):
        return asdict(self)

    def display(self, key: str) -> str:
        """带公差的显示文本，例如 140±2"""
        if key == "W2" and self.W2 is None:
            return "—(公式待定)"
        tol = self.tolerance.get(key, 0)
        value = getattr(self, key)
        if key == "zjs":
            return f"{value:.2f}"
        return f"{value}±{tol}" if tol else str(value)


# ============== 计算引擎 ==============
class Calculator:
    """公式可配置的计算引擎。

    计算顺序固定为 L -> W -> zjs -> L1 -> W1 -> H1 -> W2，
    前一步取整后的值会作为后续公式的变量（与说明文档的计算顺序一致）。
    """

    def __init__(self, formulas: Dict[str, Dict[str, Any]] = None,
                 tolerance: Dict[str, int] = None, rounding: str = "round"):
        self.formulas = {}
        for key, default in DEFAULT_FORMULAS.items():
            item = dict(default)
            if formulas and key in formulas:
                item.update({k: v for k, v in formulas[key].items() if k in ("formula", "name", "round")})
            self.formulas[key] = item
        self.tolerance = dict(DEFAULT_TOLERANCE)
        if tolerance:
            self.tolerance.update(tolerance)
        self.rounding = rounding if rounding in ("round", "ceil", "floor") else "round"

    def _round_value(self, value: float) -> int:
        if self.rounding == "ceil":
            return math.ceil(value)
        if self.rounding == "floor":
            return math.floor(value)
        return int(math.floor(value + 0.5)) if value >= 0 else -int(math.floor(-value + 0.5))

    def compute(self, params: InputParams) -> CalcResult:
        hd1 = params.get_effective_hd1()
        # 料高 h = 单板厚×板数 + 干燥剂厚度（用户确认的口径）
        material_h = float(params.hd) * int(params.sl) + float(hd1)
        variables: Dict[str, Any] = {
            "cd": float(params.cd),
            "kd": float(params.kd),
            "hd": float(params.hd),
            "sl": int(params.sl),
            "hd1": float(hd1),
            "h": material_h,   # 料高
        }
        safe_globals = {
            "__builtins__": {},
            "math": math,
            "max": max, "min": min, "abs": abs, "round": round,
            "int": int, "float": float, "pow": pow, "sqrt": math.sqrt,
        }
        raw: Dict[str, float] = {}
        result = CalcResult(
            formulas_used={k: v["formula"] for k, v in self.formulas.items()},
            tolerance=dict(self.tolerance),
            rounding=self.rounding,
        )

        for key in FORMULA_ORDER:
            info = self.formulas[key]
            try:
                value = eval(info["formula"], safe_globals, dict(variables))
                value = float(value)
            except Exception as exc:
                raise ValueError(f"计算 {key}（{info.get('name', key)}）出错：{exc}\n公式：{info['formula']}") from exc
            raw[key] = value
            variables[key] = self._round_value(value) if info.get("round", True) else value

        result.raw = raw
        result.L = int(variables["L"])
        result.W = int(variables["W"])
        result.zjs = float(variables["zjs"])
        result.L1 = int(variables["L1"])
        result.W1 = int(variables["W1"])
        result.H1 = int(variables["H1"])
        if variables["W2"] > 0:
            result.W2 = int(variables["W2"])
        return result


# ============== 兼容旧代码的接口 ==============
def get_available_horizontal_styles():
    return list(DEFAULT_STYLES["horizontal"])


def get_available_vertical_styles():
    return list(DEFAULT_STYLES["vertical"])


HORIZONTAL_STYLES = DEFAULT_STYLES["horizontal"]
VERSTICAL_STYLES = DEFAULT_STYLES["vertical"]
VERTICAL_STYLES = DEFAULT_STYLES["vertical"]
CUTTER_STYLES = DEFAULT_STYLES["cutter"]


if __name__ == "__main__":
    calc = Calculator()
    for dryer in (False, True):
        p = InputParams(board_name="98X70X11.9", cd=98, kd=70, hd=11.9,
                        sl=1, has_dryer=dryer, hd1=5)
        r = calc.compute(p)
        print(("带干燥剂" if dryer else "无干燥剂"),
              f"L={r.L} W={r.W} zjs={r.zjs:.2f} L1={r.L1} W1={r.W1} H1={r.H1}")
