# -*- coding: utf-8 -*-
"""
枕包尺寸计算 - 安卓版主程序
技术栈: Kivy (UI) + reportlab (PDF) + calculator (计算)

运行 (Windows 开发调试):
    python main.py
打包 (需 WSL + Buildozer):
    buildozer android debug
"""
import os
import sys
import subprocess
import traceback
from datetime import datetime

# 必须与 buildozer.spec 的 version 一致。
# 标题栏会显示它 —— 装上 APK 后一眼就能确认手机里跑的是不是这一版代码。
APP_VERSION = "2.0.2"

# ========== 路径设置 ==========
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ========== Kivy 环境 (必须在 import kivy 之前) ==========
os.environ["KIVY_HOME"] = os.path.join(BASE_DIR, ".kivy_home")
os.makedirs(os.environ["KIVY_HOME"], exist_ok=True)
# 允许自定义参数 (--selftest) 传给程序, 不被 Kivy 的参数解析器拦截
os.environ.setdefault("KIVY_NO_ARGS", "1")

from kivy.config import Config
Config.set("kivy", "log_enable", "0")
Config.set("kivy", "keyboard_mode", "system")   # 系统输入法(中文候选字)
Config.set("graphics", "width", "420")
Config.set("graphics", "height", "760")
Config.set("graphics", "resizable", "1")

# ========== 注册中文字体 ==========
# 用 LabelBase.register 注册字体名, 比直接把路径赋给 font_name 更可靠,
# 尤其是 Popup/Spinner 内部动态创建的控件 —— 它们都能通过统一字体名取到中文字形。
from kivy.core.text import LabelBase
_FONT_CANDIDATES = [
    os.path.join(BASE_DIR, "fonts", "simhei.ttf"),
    os.path.join(BASE_DIR, "fonts", "NotoSansCJK-Regular.ttc"),
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\msyh.ttc",
    "/system/fonts/NotoSansCJK-Regular.ttc",
    "/system/fonts/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
]
_FONT_PATH = next((f for f in _FONT_CANDIDATES if os.path.isfile(f)), None)
CHINESE_FONT = "Roboto"
if _FONT_PATH:
    try:
        LabelBase.register(name="ChineseFont", fn_regular=_FONT_PATH)
        CHINESE_FONT = "ChineseFont"
    except Exception as e:
        print("[字体] 注册失败, 回退 Roboto:", e)

# 兜底: 给所有原生控件默认字体打补丁, 保证内部控件(弹窗标题/Spinner选项)也用中文字体
from kivy.uix.label import Label as _OrigLabel
from kivy.uix.button import Button as _OrigButton
from kivy.uix.textinput import TextInput as _OrigTextInput
from kivy.uix.spinner import Spinner as _OrigSpinner

def _patch_font(cls, font_name):
    orig_init = cls.__init__
    def new_init(self, **kwargs):
        kwargs.setdefault("font_name", font_name)
        orig_init(self, **kwargs)
    cls.__init__ = new_init

for _c in (_OrigLabel, _OrigButton, _OrigTextInput, _OrigSpinner):
    _patch_font(_c, CHINESE_FONT)

from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.uix.spinner import Spinner  # 原生 Spinner 已弃用, 保留仅作兼容
from kivy.uix.button import Button
from kivy.uix.checkbox import CheckBox
from kivy.uix.scrollview import ScrollView
from kivy.uix.popup import Popup
from kivy.uix.widget import Widget
from kivy.properties import ListProperty
from kivy.graphics import Color, Rectangle
from kivy.metrics import dp
from kivy.clock import Clock
from kivy.core.window import Window

from calculator import Calculator, InputParams, DEFAULT_FORMULAS, DEFAULT_TOLERANCE, DEFAULT_STYLES
from calculator import DEFAULT_REMARK, FORMULA_ORDER
from config import load_config, save_config, default_config
from drawing import draw_drawing

OUTPUT_DIR = os.path.join(BASE_DIR, "output")
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
os.makedirs(OUTPUT_DIR, exist_ok=True)

# ========== 配色 ==========
C_BG       = (0.94, 0.96, 0.98, 1)   # 页面背景
C_CARD     = (1, 1, 1, 1)            # 卡片背景
C_BORDER   = (0.86, 0.89, 0.93, 1)   # 卡片描边
C_ACCENT   = (0.13, 0.35, 0.62, 1)   # 主题蓝
C_TITLE    = (0.12, 0.35, 0.62, 1)   # 分区标题
C_TEXT     = (0.16, 0.20, 0.26, 1)   # 正文深灰(关键: 中文必须深色才看得见)
C_SUBTEXT  = (0.42, 0.47, 0.53, 1)   # 次要文字
C_VALUE    = (0.05, 0.45, 0.40, 1)   # 结果数字
C_WHITE    = (1, 1, 1, 1)
C_INPUT_BG = (0.98, 0.99, 1, 1)
C_BTN_CALC = (0.13, 0.42, 0.70, 1)   # 计算按钮
C_BTN_PDF  = (0.85, 0.36, 0.28, 1)   # 导出按钮
C_OK       = (0.16, 0.62, 0.36, 1)
C_CANCEL   = (0.52, 0.56, 0.61, 1)
C_RESET    = (0.85, 0.62, 0.16, 1)
C_SPIN_BG  = (0.90, 0.95, 1.00, 1)   # 封合样式下拉框浅色底
C_SPIN_OPT = (0.97, 0.99, 1.00, 1)   # 下拉选项浅色底
C_TOAST_BG = (1, 1, 1, 1)            # 提示框白底


# ========== 统一控件(保证中文字体 + 正确颜色) ==========
class CLabel(Label):
    def __init__(self, **kwargs):
        kwargs.setdefault("font_name", CHINESE_FONT)
        kwargs.setdefault("color", C_TEXT)
        super().__init__(**kwargs)


class CButton(Button):
    def __init__(self, **kwargs):
        kwargs.setdefault("font_name", CHINESE_FONT)
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_color", C_ACCENT)
        kwargs.setdefault("color", C_WHITE)
        super().__init__(**kwargs)


class CSpinnerOption(Button):
    """下拉选项：浅色底 + 深色字，避免默认深灰底看不清。"""
    def __init__(self, **kwargs):
        kwargs.setdefault("font_name", CHINESE_FONT)
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_down", "")
        kwargs.setdefault("background_color", C_SPIN_OPT)
        kwargs.setdefault("color", C_TEXT)
        kwargs.setdefault("font_size", "14sp")
        super().__init__(**kwargs)


class CSpinner(Button):
    """自定义下拉框：点击弹出浅色选项列表。

    不再使用 Kivy 原生 Spinner —— 它的 DropDown 在自定义背景/字体补丁后,
    部分安卓机上会出现点不开、或弹出后看不清的情况。
    改用 Popup 实现: 颜色/字体/点击行为完全可控, 电脑与安卓表现一致。
    对外仍保留 .values / .text 接口, 原有业务代码无需改动。
    """
    values = ListProperty([])

    def __init__(self, **kwargs):
        kwargs.setdefault("font_name", CHINESE_FONT)
        kwargs.setdefault("color", C_TEXT)
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_down", "")
        kwargs.setdefault("background_color", C_SPIN_BG)
        kwargs.setdefault("font_size", "14sp")
        kwargs.setdefault("halign", "center")
        kwargs.setdefault("valign", "middle")
        super().__init__(**kwargs)
        self._options_popup = None
        self.bind(on_release=self._show_options)

    def on_touch_down(self, touch):
        """兜底：部分安卓机上 Button.on_release 不上抛，导致下拉「点不开」。
        这里在按下且命中控件时直接展开，不依赖 on_release 事件链。
        """
        if self.collide_point(*touch.pos):
            self._show_options()
            return True
        return super().on_touch_down(touch)

    def _show_options(self, *args):
        if not self.values:
            return
        if self._options_popup is not None:
            self._options_popup.dismiss()
            return
        box = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(6))
        with box.canvas.before:
            Color(*C_TOAST_BG)
            bg = Rectangle(pos=box.pos, size=box.size)
        box.bind(pos=lambda o, v: setattr(bg, "pos", v),
                 size=lambda o, v: setattr(bg, "size", v))
        box.add_widget(CLabel(text="请选择", font_size="16sp", bold=True,
                              color=C_ACCENT, size_hint_y=None, height=dp(32)))
        inner = BoxLayout(orientation="vertical", spacing=dp(4), size_hint_y=None)
        inner.bind(minimum_height=inner.setter("height"))
        for value in self.values:
            opt = CSpinnerOption(text=value, size_hint_y=None, height=dp(42))
            opt.bind(on_release=lambda btn, v=value: self._select(v))
            inner.add_widget(opt)
        sv = ScrollView(do_scroll_x=False, do_scroll_y=True, size_hint=(1, 1))
        sv.add_widget(inner)
        box.add_widget(sv)
        btn_close = CButton(text="关闭", font_size="14sp",
                            background_color=C_CANCEL,
                            size_hint_y=None, height=dp(40))
        box.add_widget(btn_close)
        h = min(dp(32 + 46 * len(self.values) + 66), dp(430))
        popup = Popup(title="", content=box, size_hint=(0.86, None),
                      height=h, auto_dismiss=True, separator_height=0)
        try:
            popup.background = ""
            popup.background_color = C_TOAST_BG
        except Exception:
            pass
        btn_close.bind(on_release=popup.dismiss)
        popup.bind(on_dismiss=lambda *a: self._on_popup_closed())
        self._options_popup = popup
        popup.open()

    def _on_popup_closed(self):
        self._options_popup = None

    def _select(self, value):
        self.text = value
        if self._options_popup is not None:
            p = self._options_popup
            self._options_popup = None
            p.dismiss()


class CTextInput(TextInput):
    def __init__(self, **kwargs):
        kwargs.setdefault("font_name", CHINESE_FONT)
        kwargs.setdefault("foreground_color", C_TEXT)
        kwargs.setdefault("background_color", C_INPUT_BG)
        kwargs.setdefault("font_size", "15sp")
        kwargs.setdefault("padding", dp(8))
        super().__init__(**kwargs)


class Card(BoxLayout):
    """带描边的白色卡片容器。"""
    def __init__(self, **kwargs):
        kwargs.setdefault("orientation", "vertical")
        kwargs.setdefault("padding", dp(10))
        kwargs.setdefault("spacing", dp(8))
        kwargs.setdefault("size_hint_y", None)
        super().__init__(**kwargs)
        with self.canvas.before:
            Color(*C_BORDER)
            self._border = Rectangle(pos=self.pos, size=self.size)
            Color(*C_CARD)
            self._fill = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._update_rect, size=self._update_rect)

    def _update_rect(self, *args):
        self._border.pos = self.pos
        self._border.size = self.size
        self._fill.pos = (self.x + 1, self.y + 1)
        self._fill.size = (self.width - 2, self.height - 2)


class SectionTitle(CLabel):
    def __init__(self, text="", **kwargs):
        kwargs.setdefault("color", C_TITLE)
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("height", dp(24))
        kwargs.setdefault("font_size", "16sp")
        kwargs.setdefault("bold", True)
        super().__init__(text=text, **kwargs)


class FormLabel(CLabel):
    def __init__(self, **kwargs):
        kwargs.setdefault("size_hint_x", None)
        kwargs.setdefault("width", dp(86))
        kwargs.setdefault("font_size", "14sp")
        kwargs.setdefault("color", C_TEXT)
        super().__init__(**kwargs)


# ========== 主界面 ==========
class MainScreen(BoxLayout):
    def __init__(self, app, **kwargs):
        super().__init__(orientation="vertical", padding=dp(10), spacing=dp(8), **kwargs)
        self.app = app
        self.cfg = load_config()
        self.calculator = self._make_calc()
        self.current_params = None
        self.current_result = None
        self.current_pdf = None
        self._focus_widgets = []       # 主界面输入框焦点链
        self._extra_focus = []         # 弹窗输入框(打开设置时临时加入)
        self._built = False

        with self.canvas.before:
            Color(*C_BG)
            self._bg = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._update_rect, size=self._update_rect)

        # 全局 Tab 键 -> 焦点切换
        Window.bind(on_key_down=self._on_key_down)
        # 布局完成后构建一次界面(只构建一次, 避免重复堆叠)
        Clock.schedule_once(lambda dt: self._build_ui(), 0)

    def _update_rect(self, *args):
        self._bg.pos = self.pos
        self._bg.size = self.size

    def _build_ui(self):
        if self._built:
            return
        self._built = True

        # 1. 顶部标题栏
        header = BoxLayout(orientation="horizontal", size_hint_y=None,
                           height=dp(54), padding=dp(6), spacing=dp(8))
        with header.canvas.before:
            Color(*C_ACCENT)
            self._hdr_rect = Rectangle(pos=header.pos, size=header.size)
        header.bind(pos=lambda o, v: setattr(self._hdr_rect, "pos", v),
                    size=lambda o, v: setattr(self._hdr_rect, "size", v))
        header.add_widget(CLabel(text="枕包尺寸计算  v" + APP_VERSION,
                                 font_size="17sp", bold=True,
                                 color=C_WHITE, size_hint_x=1,
                                 halign="left"))
        btn_settings = CButton(text="设置", size_hint_x=None, width=dp(70),
                               font_size="15sp", background_color=(1, 1, 1, 0.18))
        btn_settings.bind(on_release=self._open_settings)
        header.add_widget(btn_settings)
        btn_quit = CButton(text="退出", size_hint_x=None, width=dp(70),
                           font_size="15sp", background_color=(1, 1, 1, 0.18))
        btn_quit.bind(on_release=self._quit)
        header.add_widget(btn_quit)
        self.add_widget(header)

        # 2. 中部滚动区
        scroll = ScrollView(do_scroll_x=False, do_scroll_y=True, bar_width=dp(4))
        scroll_box = BoxLayout(orientation="vertical", spacing=dp(10), size_hint_y=None)
        scroll_box.padding = dp(2)
        scroll_box.bind(minimum_height=scroll_box.setter("height"))
        scroll_box.add_widget(self._build_info_section())
        scroll_box.add_widget(self._build_board_section())
        scroll_box.add_widget(self._build_option_section())
        scroll_box.add_widget(self._build_seal_section())
        scroll_box.add_widget(self._build_remark_section())
        scroll_box.add_widget(self._build_result_section())
        # 底部留白, 方便滚动到底
        scroll_box.add_widget(Widget(size_hint_y=None, height=dp(8)))
        scroll.add_widget(scroll_box)
        self.add_widget(scroll)

        # 3. 底部按钮栏（第一行功能，第二行清理/还原）
        btn_bar = BoxLayout(orientation="horizontal", size_hint_y=None,
                            height=dp(52), spacing=dp(8))
        btn_calc = CButton(text="计算", font_size="17sp", bold=True,
                           background_color=C_BTN_CALC)
        btn_calc.bind(on_release=self._calculate)
        btn_pdf = CButton(text="导出PDF", font_size="14sp",
                          background_color=C_BTN_PDF, disabled=True)
        btn_pdf.bind(on_release=self._export_pdf)
        self.btn_pdf = btn_pdf
        btn_open = CButton(text="打开", font_size="14sp",
                           background_color=C_ACCENT, disabled=True)
        btn_open.bind(on_release=lambda b: self._open_pdf("view"))
        self.btn_open = btn_open
        btn_share = CButton(text="分享", font_size="14sp",
                            background_color=C_OK, disabled=True)
        btn_share.bind(on_release=lambda b: self._open_pdf("share"))
        self.btn_share = btn_share
        for b in (btn_calc, btn_pdf, btn_open, btn_share):
            btn_bar.add_widget(b)
        self.add_widget(btn_bar)

        btn_bar2 = BoxLayout(orientation="horizontal", size_hint_y=None,
                             height=dp(44), spacing=dp(8))
        btn_clear = CButton(text="一键清空", font_size="15sp",
                            background_color=C_CANCEL)
        btn_clear.bind(on_release=self._clear_all)
        btn_default = CButton(text="恢复默认", font_size="15sp",
                              background_color=C_RESET)
        btn_default.bind(on_release=self._restore_defaults)
        btn_bar2.add_widget(btn_clear)
        btn_bar2.add_widget(btn_default)
        self.add_widget(btn_bar2)

        # 4. 状态栏
        self.status = CLabel(text="请填写药板参数后点击「计算」。",
                             size_hint_y=None, height=dp(28),
                             font_size="13sp", color=C_SUBTEXT)
        self.add_widget(self.status)

    # ===== 焦点 / 键盘 =====
    def _make_input(self, **kwargs):
        """创建输入框并登记到焦点链, 回车跳下一格。"""
        inp = CTextInput(**kwargs)
        self._focus_widgets.append(inp)
        inp.bind(on_text_validate=lambda w: self._focus_next(w))
        return inp

    def _focus_next(self, current, backward=False):
        chain = self._focus_widgets + self._extra_focus
        if not chain:
            return
        if current in chain:
            i = chain.index(current)
            i = (i - 1) if backward else (i + 1)
            i %= len(chain)
        else:
            i = 0
        target = chain[i]
        target.focus = True
        try:
            target.select_all()
        except Exception:
            pass

    def _on_key_down(self, window, key, scancode, codepoint, modifier):
        """Tab / Shift+Tab 在输入框之间切换焦点。"""
        if key == 9:  # Tab
            chain = self._focus_widgets + self._extra_focus
            if not chain:
                return True
            focused = next((w for w in chain if w.focus), None)
            self._focus_next(focused or chain[0], backward="shift" in modifier)
            return True
        return False

    # ===== 分区构建 =====
    def _build_info_section(self):
        card = Card(height=dp(212))
        card.add_widget(SectionTitle("客户信息"))
        grid = GridLayout(cols=2, size_hint_y=None, height=dp(176), spacing=dp(6))
        self.info_inputs = {}
        for label_text, key in [
            ("客户名称：", "customer"), ("项目名称：", "project"),
            ("设备台号：", "machine_no"), ("业务员：", "salesman"),
        ]:
            grid.add_widget(FormLabel(text=label_text))
            inp = self._make_input(multiline=False)
            grid.add_widget(inp)
            self.info_inputs[key] = inp
        card.add_widget(grid)
        return card

    def _build_board_section(self):
        card = Card(height=dp(230))
        card.add_widget(SectionTitle("药板参数 (mm)"))
        row_name = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(6))
        row_name.add_widget(FormLabel(text="药板名称："))
        self.cb_board = self._make_input(multiline=False)
        row_name.add_widget(self.cb_board)
        card.add_widget(row_name)

        grid = GridLayout(cols=2, size_hint_y=None, height=dp(160), spacing=dp(6))
        self.board_inputs = {}
        for label_text, key, default in [
            ("长度 cd：", "cd", "0"), ("宽度 kd：", "kd", "0"),
            ("高度 hd：", "hd", "0"), ("数量 sl：", "sl", "1"),
        ]:
            grid.add_widget(FormLabel(text=label_text))
            inp = self._make_input(multiline=False, text=default, input_filter="float")
            inp._field_key = key
            grid.add_widget(inp)
            self.board_inputs[key] = inp
        card.add_widget(grid)
        return card

    def _build_option_section(self):
        card = Card(height=dp(150))
        card.add_widget(SectionTitle("选项"))

        dryer_row = BoxLayout(orientation="horizontal", size_hint_y=None,
                              height=dp(44), spacing=dp(8))
        self.chk_dryer = CheckBox(size_hint_x=None, width=dp(40))
        self.chk_dryer.bind(active=self._toggle_dryer)
        dryer_row.add_widget(self.chk_dryer)
        dryer_row.add_widget(CLabel(text="有干燥剂", font_size="15sp",
                                    size_hint_x=None, width=dp(92)))
        dryer_row.add_widget(CLabel(text="厚度:", font_size="13sp",
                                    size_hint_x=None, width=dp(40), color=C_SUBTEXT))
        self.spin_hd1 = CTextInput(text="5", input_filter="float",
                                   size_hint_x=None, width=dp(64),
                                   multiline=False, disabled=True)
        self._focus_widgets.append(self.spin_hd1)
        dryer_row.add_widget(self.spin_hd1)
        dryer_row.add_widget(Widget())
        card.add_widget(dryer_row)

        corner_row = BoxLayout(orientation="horizontal", size_hint_y=None,
                               height=dp(44), spacing=dp(8))
        self.chk_corner = CheckBox(size_hint_x=None, width=dp(40))
        corner_row.add_widget(self.chk_corner)
        corner_row.add_widget(CLabel(text="有插角", font_size="15sp",
                                     size_hint_x=None, width=dp(92)))
        corner_row.add_widget(Widget())
        card.add_widget(corner_row)
        return card

    def _toggle_dryer(self, checkbox, active):
        self.spin_hd1.disabled = not active

    def _build_seal_section(self):
        card = Card(height=dp(168))
        card.add_widget(SectionTitle("封合样式"))
        grid = GridLayout(cols=2, size_hint_y=None, height=dp(128), spacing=dp(8))
        self.seal_spinners = {}
        for label_text, key in [
            ("横封样式", "horizontal"), ("切刀样式", "cutter"), ("纵封(中封)", "vertical"),
        ]:
            grid.add_widget(FormLabel(text=label_text + "："))
            sp = CSpinner(text="—", values=["—"], font_size="14sp",
                          size_hint=(1, None), height=dp(40))
            self.seal_spinners[key] = sp
            grid.add_widget(sp)
        card.add_widget(grid)
        self._refresh_style_spinners(first_run=True)
        return card

    def _refresh_style_spinners(self, first_run=False):
        preferred = {"horizontal": "网纹", "cutter": "锯齿", "vertical": "网纹"}
        for key in ("horizontal", "cutter", "vertical"):
            vals = self.cfg["styles"].get(key, [])
            if key in self.seal_spinners:
                self.seal_spinners[key].values = vals
                target = preferred.get(key, "") if first_run else self.seal_spinners[key].text
                if target in vals:
                    self.seal_spinners[key].text = target
                elif vals:
                    self.seal_spinners[key].text = vals[0]

    def _build_remark_section(self):
        card = Card(height=dp(140))
        card.add_widget(SectionTitle("注意事项"))
        default_remark = self.cfg.get("remark") or "请确认药板规格无误后再生产"
        self.edit_remark = CTextInput(
            multiline=True, font_size="13sp", text=default_remark,
            size_hint_y=None, height=dp(96))
        card.add_widget(self.edit_remark)
        return card

    def _build_result_section(self):
        card = Card(height=dp(258))
        card.add_widget(SectionTitle("计算结果"))
        self.result_labels = {}
        grid = GridLayout(cols=2, size_hint_y=None, height=dp(216), spacing=dp(4))
        for key, label_text in [
            ("L", "L 色标间距"), ("W", "W 膜宽"),
            ("L1", "L1 袋长"), ("W1", "W1 袋宽"),
            ("H1", "H1 袋厚"), ("W2", "W2 插角袋宽"),
        ]:
            grid.add_widget(CLabel(text=label_text, font_size="14sp",
                                   color=C_SUBTEXT, size_hint_x=None, width=dp(120)))
            lbl = CLabel(text="—", font_size="17sp", bold=True,
                         color=C_VALUE, halign="left")
            grid.add_widget(lbl)
            self.result_labels[key] = lbl
        card.add_widget(grid)
        return card

    # ===== 收集参数 & 计算 =====
    def _make_calc(self):
        return Calculator(
            formulas=self.cfg.get("formulas"),
            tolerance=self.cfg.get("tolerance"),
            rounding=self.cfg.get("rounding", "round"),
        )

    def _collect_params(self):
        def val(name):
            try:
                return float(self.board_inputs[name].text)
            except ValueError:
                return 0.0

        return InputParams(
            customer=self.info_inputs["customer"].text.strip(),
            project=self.info_inputs["project"].text.strip(),
            machine_no=self.info_inputs["machine_no"].text.strip(),
            salesman=self.info_inputs["salesman"].text.strip(),
            board_name=self.cb_board.text.strip(),
            cd=val("cd"), kd=val("kd"), hd=val("hd"),
            sl=int(float(self.board_inputs["sl"].text or 1)),
            has_dryer=self.chk_dryer.active,
            hd1=float(self.spin_hd1.text or 5),
            has_corner=self.chk_corner.active,
            horizontal_seal_style=self.seal_spinners["horizontal"].text,
            cutter_style=self.seal_spinners["cutter"].text,
            vertical_seal_style=self.seal_spinners["vertical"].text,
            remark=self.edit_remark.text.strip(),
        )

    # ===== 清空 / 还原 / 退出 =====
    def _reset_inputs(self):
        """清空全部输入、复选框与结果，数值参数回到初始值。"""
        for inp in self.info_inputs.values():
            inp.text = ""
        self.cb_board.text = ""
        for key, default in (("cd", "0"), ("kd", "0"), ("hd", "0"), ("sl", "1")):
            self.board_inputs[key].text = default
        self.chk_dryer.active = False
        self.spin_hd1.text = "5"
        self.chk_corner.active = False
        for lbl in self.result_labels.values():
            lbl.text = "—"
        self.current_params = None
        self.current_result = None
        self.current_pdf = None
        self.btn_pdf.disabled = True
        self.btn_open.disabled = True
        self.btn_share.disabled = True

    def _clear_all(self, btn=None):
        """一键清空：换一个药板时不用逐格删除。"""
        self._reset_inputs()
        self.status.text = "已清空，可重新输入"
        self._toast("已清空所有输入")

    def _restore_defaults(self, btn=None):
        """恢复默认：含注意事项文字与封合样式。"""
        self._reset_inputs()
        self.edit_remark.text = self.cfg.get("remark") or "请确认药板规格无误后再生产"
        self._refresh_style_spinners(first_run=True)
        self.status.text = "已恢复默认值"
        self._toast("已恢复默认：注意事项、封合样式和参数")

    def _quit(self, btn=None):
        try:
            from kivy.app import App
            App.get_running_app().stop()
        except Exception:
            os._exit(0)

    def _calculate(self, btn):
        p = self._collect_params()
        if p.cd <= 0 or p.kd <= 0 or p.hd <= 0:
            self._toast("药板的长度、宽度、高度必须大于 0")
            return
        try:
            r = self.calculator.compute(p)
            self.current_params = p
            self.current_result = r
            for key, lbl in self.result_labels.items():
                lbl.text = r.display(key)
            self.btn_pdf.disabled = False
            self.status.text = "计算完成，可导出 PDF"
        except Exception as e:
            traceback.print_exc()
            self._toast("计算错误: " + str(e))

    def _export_pdf(self, btn):
        if not self.current_result:
            return
        try:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            safe_customer = "".join(c for c in self.current_params.customer
                                    if c.isalnum() or c in "_-") or "output"
            safe_board = "".join(c for c in self.current_params.board_name
                                 if c.isalnum() or c in "_-×X") or "board"
            name = f"{safe_customer}_{safe_board}_{ts}.pdf"
            path = os.path.join(OUTPUT_DIR, name)
            draw_drawing(path, self.current_params, self.current_result, self.cfg)
            self.current_pdf = path
            self.btn_open.disabled = False
            self.btn_share.disabled = False
            self._toast("PDF 已生成，可点「打开」查看或「分享」转发")
        except Exception as e:
            traceback.print_exc()
            self._toast("导出失败: " + str(e))

    def _is_android(self):
        """是否有 pyjnius / Android 运行时；电脑调试时为 False。"""
        try:
            import jnius  # noqa: F401
            return True
        except Exception:
            return False

    def _open_pdf(self, mode):
        """打开 / 分享 PDF（依据 2026-12-13 真机报错重写）。

        真机两个报错及根因:
          1) android.os.FileUriExposedException "exposed beyond app through
             Intent.getData()" —— 旧降级路径用 Uri.fromFile 生成 file:// URI。
             Android 7 (API 24) 起禁止把 file:// 通过 Intent 暴露给其它应用。
          2) "Invalid instance of 'android/net/Uri' passed for a
             'java/lang/String'" —— pyjnius 把 putExtra(EXTRA_STREAM, uri)
             解析到了 (String, String) 重载。
          两者共同前提: MediaStore 写入一直失败才掉进降级路径；旧代码把列名
          写成 "_mime_type"，标准列名是 "mime_type"（MediaColumns.MIME_TYPE）。

        本版: 只使用 content:// URI，彻底删除 file:// 分支；列名修正；
              EXTRA_STREAM 用 cast(Parcelable) / Bundle / ClipData 三重保障；
              每一步失败都记录，最终提示可据此定位，不再笼统报错。
        电脑: 用系统默认程序打开 / 定位到文件夹。
        """
        if not self.current_pdf or not os.path.isfile(self.current_pdf):
            self._toast("请先导出 PDF")
            return
        if not self._is_android():
            self._desktop_open_pdf(mode)
            return

        label_cn = "打开" if mode == "view" else "分享"
        fname = os.path.basename(self.current_pdf)
        problems = []

        try:
            from jnius import autoclass
            try:
                from jnius import cast as _jnius_cast
            except Exception:
                _jnius_cast = None
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            Intent = autoclass("android.content.Intent")
            Uri = autoclass("android.net.Uri")
            context = PythonActivity.mActivity
        except Exception as e:
            traceback.print_exc()
            self._toast("无法连接安卓运行时: " + str(e))
            return

        try:
            with open(self.current_pdf, "rb") as f:
                data = f.read()
        except Exception as e:
            self._toast("读取 PDF 失败: " + str(e))
            return

        def write_all(out, buf):
            """向 Java OutputStream 写二进制，兼容 pyjnius 各版本对 byte[] 的转换。"""
            errs = []
            for n in range(3):
                try:
                    if n == 0:
                        out.write(bytearray(buf))
                    elif n == 1:
                        out.write(buf)
                    else:
                        out.write(bytearray(buf), 0, len(buf))
                    return
                except Exception as exc:
                    errs.append(str(exc))
            raise RuntimeError("写入流失败: " + "；".join(errs))

        # ===== 1. 准备 content:// URI =====
        # 基址候选：优先 MediaStore.Downloads 常量；类不可用时直接 parse 标准地址。
        bases = []
        try:
            Downloads = autoclass("android.provider.MediaStore$Downloads")
            bases.append(("MediaStore.Downloads", Downloads.EXTERNAL_CONTENT_URI))
        except Exception as e:
            problems.append("MediaStore$Downloads: %s" % e)
        try:
            bases.append(("content://media/external/downloads",
                          Uri.parse("content://media/external/downloads")))
        except Exception as e:
            problems.append("Uri.parse: %s" % e)

        uri, saved_to = None, ""
        for base_label, base_uri in bases:
            # 有些 ROM 的 MediaProvider 不接受 relative_path，故再试一次不带它的写法
            for use_rel in (True, False):
                try:
                    ContentValues = autoclass("android.content.ContentValues")
                    values = ContentValues()
                    values.put("_display_name", fname)
                    values.put("mime_type", "application/pdf")  # 标准列名
                    if use_rel:
                        values.put("relative_path", "Download/")
                    resolver = context.getContentResolver()
                    candidate = resolver.insert(base_uri, values)
                    if candidate is None:
                        raise RuntimeError("insert 返回空 URI")
                    out = resolver.openOutputStream(candidate)
                    if out is None:
                        raise RuntimeError("openOutputStream 返回空")
                    try:
                        write_all(out, data)
                    finally:
                        out.close()
                    uri, saved_to = candidate, "系统「下载」目录"
                    break
                except Exception as e:
                    problems.append("%s%s: %s" %
                                    (base_label, "" if use_rel else "(无子目录)", e))
            if uri is not None:
                break

        # ===== 2. 拿不到 content:// 也绝不用 file:// =====
        # Android 7+ 上 Uri.fromFile 必然触发 FileUriExposedException。
        # 改为只保存副本 + 明确提示用文件管理器打开，保证不弹错误。
        if uri is None:
            path = ""
            try:
                File = autoclass("java.io.File")
                ext = context.getExternalFilesDir(None)
                if ext is not None:
                    dest = File(ext, fname)
                    with open(dest.getAbsolutePath(), "wb") as f:
                        f.write(data)
                    path = dest.getAbsolutePath()
            except Exception as e:
                problems.append("保存副本: %s" % e)
            hint = "；".join(problems[-3:])[:160]
            self._toast("无法写入系统下载目录。PDF 已存到：%s\n"
                        "请用文件管理器打开/转发。\n原因：%s" %
                        (path or "（副本保存失败）", hint))
            return

        # ===== 3. 调起 Intent =====
        try:
            flag_read = Intent.FLAG_GRANT_READ_URI_PERMISSION
            flag_task = Intent.FLAG_ACTIVITY_NEW_TASK
            if mode == "view":
                intent = Intent(Intent.ACTION_VIEW)
                intent.setDataAndType(uri, "application/pdf")
            else:
                intent = Intent(Intent.ACTION_SEND)
                intent.setType("application/pdf")
                self._attach_stream(intent, uri, Intent, autoclass,
                                    _jnius_cast, context, problems)
            intent.addFlags(flag_read)
            intent.addFlags(flag_task)
            if mode == "share":
                intent = self._build_chooser(
                    Intent, intent, autoclass, _jnius_cast, problems)
            context.startActivity(intent)
            self._toast("%s成功，PDF 已保存到 %s" % (label_cn, saved_to))
        except Exception as e:
            traceback.print_exc()
            hint = "；".join(problems[-2:])[:120]
            self._toast("调起%s失败: %s%s" %
                        (label_cn, e, ("（" + hint + "）") if hint else ""))

    def _attach_stream(self, intent, uri, Intent, autoclass, cast_fn,
                       context, problems):
        """把 content:// Uri 放进 ACTION_SEND 的 EXTRA_STREAM。

        pyjnius 的 putExtra 有多重载，真机上会把 Uri 误配到 (String, String)。
        依次尝试 cast(Parcelable) → Bundle.putParcelable → 原始 putExtra；
        并始终附加 ClipData（部分国产 App 从这里取附件）。
        """
        try:
            ClipData = autoclass("android.content.ClipData")
            clip = ClipData.newUri(context.getContentResolver(), "PDF", uri)
            intent.setClipData(clip)
        except Exception as e:
            problems.append("ClipData: %s" % e)

        if cast_fn is not None:
            try:
                intent.putExtra(Intent.EXTRA_STREAM,
                                cast_fn("android.os.Parcelable", uri))
                return
            except Exception as e:
                problems.append("putExtra(cast): %s" % e)
        try:
            Bundle = autoclass("android.os.Bundle")
            bundle = Bundle()
            bundle.putParcelable("android.intent.extra.STREAM", uri)
            intent.putExtras(bundle)
            return
        except Exception as e:
            problems.append("Bundle: %s" % e)
        try:
            intent.putExtra(Intent.EXTRA_STREAM, uri)
        except Exception as e:
            problems.append("putExtra: %s" % e)

    def _build_chooser(self, Intent, intent, autoclass, cast_fn, problems):
        """构造 ACTION_SEND 选择器，绕开 createChooser 的 CharSequence 类型坑。

        真机报错（v2.0.1）:
          called createChooser in android/content/Intent matching your arguments
          requested: (<Intent>, '分享 PDF'),
          available: ['(Landroid/content/Intent;Ljava/lang/CharSequence;)...']
        createChooser 第二个参数声明为 CharSequence，pyjnius 不把 Python str
        当作该类型，静态方法重载匹配直接失败。

        依次尝试 Java String 对象 → cast(CharSequence) → Python str → null 标题；
        全失败就退回原始 ACTION_SEND intent —— 系统 ResolverActivity 仍会弹出
        分享面板，功能不受影响。
        """
        titles = []
        try:
            String = autoclass("java.lang.String")
            titles.append(("Java String", String("分享 PDF")))
            if cast_fn is not None:
                titles.append(("cast CharSequence",
                               cast_fn("java.lang.CharSequence",
                                       String("分享 PDF"))))
        except Exception as e:
            problems.append("构造标题: %s" % e)
        titles.append(("Python str", "分享 PDF"))
        titles.append(("null", None))

        for label, title in titles:
            try:
                chooser = Intent.createChooser(intent, title)
                chooser.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                return chooser
            except Exception as e:
                problems.append("createChooser(%s): %s" % (label, e))
        return intent

    def _desktop_open_pdf(self, mode):
        """电脑调试时的等效行为（无 jnius）。"""
        path = os.path.abspath(self.current_pdf)
        if os.environ.get("PILLOW_DESKTOP_DRY_RUN") == "1":
            self._toast("桌面模拟：%s 正常 (%s)" %
                        ("打开" if mode == "view" else "分享",
                         os.path.basename(path)))
            return
        try:
            if sys.platform.startswith("win"):
                if mode == "view":
                    os.startfile(path)
                    self._toast("已用系统默认程序打开 PDF")
                else:
                    os.startfile(os.path.dirname(path))
                    self._toast("已打开 PDF 所在文件夹，可复制/转发该文件")
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path if mode == "view"
                                  else os.path.dirname(path)])
                self._toast("已在访达中打开 PDF")
            else:
                subprocess.Popen(["xdg-open", path if mode == "view"
                                  else os.path.dirname(path)])
                self._toast("已打开 PDF / 所在文件夹")
        except Exception as e:
            self._toast("桌面打开失败: " + str(e))

    # ===== 设置对话框 =====
    def _open_settings(self, btn):
        cfg = self.cfg.copy()
        # 用普通 BoxLayout(size_hint 默认 1,1), 不能用 Card(它强制 size_hint_y=None,
        # 会导致弹窗内容不撑满、ScrollView 分配不到高度)。背景自行绘制。
        content = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        with content.canvas.before:
            Color(*C_BG)
            self._set_bg = Rectangle(pos=content.pos, size=content.size)
        content.bind(pos=lambda o, v: setattr(self._set_bg, "pos", v),
                     size=lambda o, v: setattr(self._set_bg, "size", v))
        content.add_widget(CLabel(text="系统设置", font_size="20sp", bold=True,
                                  color=C_ACCENT, size_hint_y=None, height=dp(34)))
        var_lbl = CLabel(
            text="计算顺序: L → W → zjs → L1 → W1 → H1 → W2\n"
                 "变量: cd(长) kd(宽) hd(高) sl(数量) hd1(干燥剂) h=hd*sl+hd1",
            font_size="12sp", color=C_SUBTEXT, size_hint_y=None, height=dp(70))
        var_lbl.bind(width=lambda o, v: setattr(var_lbl, "text_size", (v, None)))
        content.add_widget(var_lbl)

        self.formula_edits = {}
        self.tol_edits = {}
        scroll_inner = BoxLayout(orientation="vertical", spacing=dp(6), size_hint_y=None)
        scroll_inner.bind(minimum_height=scroll_inner.setter("height"))

        for key in FORMULA_ORDER:
            info = cfg["formulas"][key]
            # 上下两行：第一行名称+公差，第二行公式独占整行宽度并可自动换行，
            # 避免三列布局把公式输入框挤窄导致长公式看不全。
            item = BoxLayout(orientation="vertical", spacing=dp(2),
                             size_hint_y=None, height=dp(86))
            head = BoxLayout(orientation="horizontal", size_hint_y=None,
                             height=dp(28), spacing=dp(6))
            name_lbl = CLabel(text=info["name"], font_size="13sp",
                              color=C_TITLE, halign="left")
            name_lbl.bind(width=lambda o, v, l=name_lbl: setattr(l, "text_size", (v, None)))
            head.add_widget(name_lbl)
            head.add_widget(CLabel(text="公差", font_size="12sp",
                                   size_hint_x=None, width=dp(36), color=C_SUBTEXT))
            te = CTextInput(text=str(cfg["tolerance"].get(key, 0)), multiline=False,
                            font_size="12sp", input_filter="int",
                            size_hint_x=None, width=dp(54))
            head.add_widget(te)
            fe = CTextInput(text=info["formula"], multiline=True, font_size="12sp",
                            size_hint=(1, None), height=dp(56))
            item.add_widget(head)
            item.add_widget(fe)
            scroll_inner.add_widget(item)
            self.formula_edits[key] = fe
            self.tol_edits[key] = te

        scroll = ScrollView(do_scroll_y=True, do_scroll_x=False, size_hint=(1, 1))
        scroll.add_widget(scroll_inner)
        content.add_widget(scroll)

        round_box = BoxLayout(orientation="horizontal", size_hint_y=None,
                              height=dp(44), spacing=dp(8))
        round_box.add_widget(CLabel(text="取整方式:", font_size="13sp",
                                    size_hint_x=None, width=dp(80)))
        self.round_spinner = CSpinner(
            text=cfg.get("rounding", "round"), values=["round", "ceil", "floor"],
            size_hint=(None, None), size=(dp(120), dp(40)))
        round_box.add_widget(self.round_spinner)
        round_box.add_widget(Widget())
        content.add_widget(round_box)
        round_tip = CLabel(text="round=四舍五入  ceil=向上取整  floor=向下取整",
                           font_size="11sp", color=C_SUBTEXT,
                           size_hint_y=None, height=dp(24))
        round_tip.bind(width=lambda o, v: setattr(round_tip, "text_size", (v, None)))
        content.add_widget(round_tip)

        btn_row = BoxLayout(orientation="horizontal", size_hint_y=None,
                            height=dp(48), spacing=dp(8))
        btn_reset = CButton(text="恢复默认", font_size="14sp", background_color=C_RESET)
        btn_cancel = CButton(text="取消", font_size="14sp", background_color=C_CANCEL)
        btn_ok = CButton(text="保存", font_size="14sp", background_color=C_OK)
        for b in (btn_reset, btn_cancel, btn_ok):
            btn_row.add_widget(b)
        content.add_widget(btn_row)

        popup = Popup(title="", content=content, size_hint=(0.95, 0.95),
                      auto_dismiss=False, separator_height=0)

        def on_ok(*a):
            for key in FORMULA_ORDER:
                # 多行显示可能带换行，保存时压成单行空白，保证公式可解析
                cfg["formulas"][key]["formula"] = " ".join(
                    self.formula_edits[key].text.split())
                try:
                    cfg["tolerance"][key] = int(self.tol_edits[key].text)
                except ValueError:
                    cfg["tolerance"][key] = 0
            cfg["rounding"] = self.round_spinner.text
            save_config(cfg)
            self.cfg = cfg
            self.calculator = self._make_calc()
            self._refresh_style_spinners()
            popup.dismiss()
            self.status.text = "设置已保存"

        def on_reset(*a):
            d = default_config()
            for key in FORMULA_ORDER:
                self.formula_edits[key].text = d["formulas"][key]["formula"]
                self.tol_edits[key].text = str(d["tolerance"][key])
            self.round_spinner.text = d["rounding"]

        def on_dismiss(*a):
            self._extra_focus = []

        btn_ok.bind(on_release=on_ok)
        btn_cancel.bind(on_release=popup.dismiss)
        btn_reset.bind(on_release=on_reset)
        popup.bind(on_dismiss=on_dismiss)
        # 弹窗内输入框也加入焦点链
        self._extra_focus = list(self.formula_edits.values()) + list(self.tol_edits.values())
        popup.open()

    def _toast(self, msg):
        """白底深字的提示框，避免 Popup 默认深灰底导致文字看不清。"""
        box = BoxLayout(padding=dp(14))
        with box.canvas.before:
            Color(*C_TOAST_BG)
            bg = Rectangle(pos=box.pos, size=box.size)
        box.bind(pos=lambda o, v: setattr(bg, "pos", v),
                 size=lambda o, v: setattr(bg, "size", v))
        lbl = CLabel(text=msg, font_size="16sp", color=C_TEXT,
                     halign="center", valign="middle")
        lbl.bind(width=lambda o, v: setattr(lbl, "text_size", (v, None)))
        box.add_widget(lbl)
        p = Popup(title="", content=box, size_hint=(None, None),
                  size=(dp(340), dp(140)), auto_dismiss=True, separator_height=0)
        try:
            p.background = ""
            p.background_color = C_TOAST_BG
        except Exception:
            pass
        p.open()
        Clock.schedule_once(lambda *a: p.dismiss(), 2.5)


# ========== App 入口 ==========
class PillowPackApp(App):
    title = "枕包尺寸计算 v" + APP_VERSION

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # 电脑模拟运行: python main.py --selftest  (或设环境变量 PILLOW_SELFTEST=1)
        self.selftest = ("--selftest" in sys.argv or
                         os.environ.get("PILLOW_SELFTEST") == "1")
        # 真实界面截图: python main.py --shot
        self.shot_mode = "--shot" in sys.argv

    def build(self):
        return MainScreen(self)

    def on_start(self):
        print("=" * 50)
        print("枕包尺寸计算 - 安卓版 (电脑模拟)" if self.selftest
              else "枕包尺寸计算 - 安卓版")
        print(f"字体: {CHINESE_FONT}")
        print(f"配置: {CONFIG_PATH}")
        print(f"输出: {OUTPUT_DIR}")
        print("=" * 50, flush=True)
        if self.selftest:
            Clock.schedule_once(self._run_selftest, 0.8)
        elif self.shot_mode:
            Clock.schedule_once(self._run_shots, 1.2)

    def _save_shot(self, tag):
        """截取真实窗口画面（含弹窗），保存到 output。"""
        path = Window.screenshot(name="桌面模拟_%s.png" % tag)
        dst = os.path.join(OUTPUT_DIR, "桌面模拟_%s.png" % tag)
        try:
            if os.path.exists(dst):
                os.remove(dst)
            os.replace(path, dst)
        except Exception:
            dst = path
        print("[SHOT] %s -> %s" % (tag, dst), flush=True)
        return dst

    def _run_shots(self, dt):
        """生成「下拉展开」真实窗口截图（颜色/文字/可点开的最直观证据）。"""
        root = self.root
        sp = root.seal_spinners["cutter"]
        sp.dispatch("on_release")

        def finish(*a):
            self._save_shot("下拉打开")
            if sp._options_popup is not None:
                sp._options_popup.dismiss()
            Clock.schedule_once(lambda *a: self.stop(), 0.3)

        Clock.schedule_once(finish, 0.6)

    def _run_selftest(self, dt):
        """在真实 Kivy 窗口里跑一遍完整操作流程, 结果写入 output/桌面模拟结果.txt。"""
        root = self.root
        rows = []

        def check(name, cond, extra=""):
            ok = bool(cond)
            rows.append((name, ok, str(extra)))
            print(("[PASS] " if ok else "[FAIL] ") + name +
                  (" | " + str(extra) if extra else ""), flush=True)

        orig_toast = root._toast
        toasts = []
        root._toast = lambda msg: toasts.append(str(msg))
        os.environ["PILLOW_DESKTOP_DRY_RUN"] = "1"
        try:
            # 1. 界面 / 字体
            check("界面已构建", root._built and len(root.children) >= 3,
                  "根控件子级=%d" % len(root.children))
            check("中文字体已注册", CHINESE_FONT == "ChineseFont", CHINESE_FONT)
            check("标题栏显示版本号",
                  any(APP_VERSION in getattr(w, "text", "")
                      for w in root.walk()),
                  "APP_VERSION=" + APP_VERSION)

            # 2. 封合样式下拉: 能点开、选项可见、能选中
            sp = root.seal_spinners["horizontal"]
            check("封合样式选项已加载", len(sp.values) >= 5,
                  "横封选项数=%d" % len(sp.values))
            sp.dispatch("on_release")
            p = sp._options_popup
            check("点击后下拉弹出", p is not None and p.parent is not None)
            # 2a. 真机兜底路径：直接按下控件，不依赖 Button.on_release
            if p is not None:
                p.dismiss()

            class _Touch:
                pos = (sp.center_x, sp.center_y)

            sp.on_touch_down(_Touch())
            p = sp._options_popup
            check("按下事件可直接展开下拉", p is not None)
            if p is not None:
                opts = []

                def walk(w):
                    if isinstance(w, CSpinnerOption):
                        opts.append(w)
                    for c in w.children:
                        walk(c)

                walk(p.content)
                check("下拉选项全部可见", len(opts) == len(sp.values),
                      "选项按钮数=%d" % len(opts))
                if opts:
                    want = opts[-1].text
                    opts[-1].dispatch("on_release")
                    check("选中后文字更新", sp.text == want,
                          "选=%s 现=%s" % (want, sp.text))
                if sp._options_popup is not None:
                    sp._options_popup.dismiss()
            root._refresh_style_spinners(first_run=True)

            # 3. 设置页: 长公式完整显示 + 取整方式下拉
            root._open_settings(None)
            fe = root.formula_edits.get("L1")
            check("设置页公式完整显示", fe is not None and fe.multiline and
                  "cd + 21" in fe.text,
                  "L1=%s" % (fe.text.replace("\n", " ") if fe else ""))
            rp = root.round_spinner
            rp.dispatch("on_release")
            check("取整方式下拉可打开", rp._options_popup is not None)
            if rp._options_popup is not None:
                rp._options_popup.dismiss()
            for w in list(Window.children):
                if isinstance(w, Popup):
                    w.dismiss()

            # 4. 计算
            root.board_inputs["cd"].text = "100"
            root.board_inputs["kd"].text = "60"
            root.board_inputs["hd"].text = "5"
            root.board_inputs["sl"].text = "2"
            toasts.clear()
            root._calculate(None)
            check("计算成功", root.current_result is not None,
                  "L=%s W=%s L1=%s" % (root.result_labels["L"].text,
                                       root.result_labels["W"].text,
                                       root.result_labels["L1"].text))
            check("计算无报错", not any("错误" in t or "失败" in t for t in toasts),
                  str(toasts))

            # 5. 导出 PDF
            root._export_pdf(None)
            pdf = root.current_pdf
            ok_pdf = bool(pdf) and os.path.isfile(pdf) and os.path.getsize(pdf) > 1000
            check("PDF 导出成功", ok_pdf,
                  "%s (%s bytes)" % (os.path.basename(pdf or ""),
                                     os.path.getsize(pdf) if ok_pdf else 0))
            check("打开/分享按钮已启用",
                  not root.btn_open.disabled and not root.btn_share.disabled)
            check("导出无报错", not any("导出失败" in t for t in toasts), str(toasts))

            # 6. 打开 / 分享 (电脑降级路径)
            toasts.clear()
            root._open_pdf("view")
            root._open_pdf("share")
            check("打开/分享无报错", not any("失败" in t for t in toasts),
                  str(toasts))
            check("打开/分享均有反馈", len(toasts) >= 2, str(toasts))

            # 6b. 用模拟的 Java 运行时跑一遍安卓分支, 确认不再依赖系统版本类
            import types
            fake = types.ModuleType("jnius")

            class _FakeJava:
                def __init__(self, **kw):
                    self.__dict__.update(kw)

                def __getattr__(self, k):
                    return _FakeJava()

                def __call__(self, *a, **k):
                    return _FakeJava()

                def __int__(self):
                    return 33

            fake.autoclass = lambda name: _FakeJava()
            sys.modules["jnius"] = fake
            try:
                toasts.clear()
                root._open_pdf("view")
                root._open_pdf("share")
                check("安卓分支打开/分享无报错",
                      not any("失败" in t for t in toasts), str(toasts))
                import ast
                with open(os.path.join(BASE_DIR, "main.py"), encoding="utf-8") as f:
                    src_text = f.read()
                tree = ast.parse(src_text)
                bad_version = [
                    n for n in ast.walk(tree)
                    if isinstance(n, ast.Attribute) and n.attr == "VERSION"
                    and isinstance(n.value, ast.Name) and n.value.id == "Build"
                ]
                pdf_fn = next((n for n in ast.walk(tree)
                               if isinstance(n, ast.FunctionDef)
                               and n.name == "_open_pdf"), None)
                pdf_strings = [
                    n.value for n in ast.walk(pdf_fn)
                    if isinstance(n, ast.Constant) and isinstance(n.value, str)
                ] if pdf_fn else []
                check("打开/分享已彻底不依赖系统版本类",
                      pdf_fn is not None and not bad_version and
                      not any("android.os.Build" in s for s in pdf_strings))
                # 本轮真机报错的回归保护（只看代码，不看 docstring）
                a = src_text.index("    def _open_pdf(self, mode):")
                b = src_text.index("    def _desktop_open_pdf", a)
                pdf_src = src_text[a:b]
                attach_fn = next((n for n in ast.walk(tree)
                                  if isinstance(n, ast.FunctionDef)
                                  and n.name == "_attach_stream"), None)
                attach_src = ast.get_source_segment(src_text, attach_fn) or ""
                check("已删除 file:// URI 降级路径",
                      "uri = Uri.fromFile(" not in pdf_src and
                      'Uri.parse("file:' not in pdf_src)
                check("MediaStore 使用标准列名 mime_type",
                      'values.put("mime_type", "application/pdf")' in pdf_src and
                      'values.put("_mime_type"' not in pdf_src)
                check("EXTRA_STREAM 有 cast/Bundle/ClipData 三重保障",
                      attach_fn is not None and
                      "_attach_stream" in pdf_src and
                      all(k in attach_src for k in
                          ("cast_fn", "Bundle", "ClipData", "putParcelable")))
                check("已授权读取 URI 并写入下载目录",
                      "FLAG_GRANT_READ_URI_PERMISSION" in pdf_src and
                      "resolver.insert" in pdf_src)
                # 本轮真机报错：createChooser 的 CharSequence 参数类型
                chooser_fn = next((n for n in ast.walk(tree)
                                   if isinstance(n, ast.FunctionDef)
                                   and n.name == "_build_chooser"), None)
                chooser_src = ast.get_source_segment(src_text, chooser_fn) or ""
                check("createChooser 有多级候选与不用 chooser 的兜底",
                      chooser_fn is not None and
                      "_build_chooser" in pdf_src and
                      'Intent.createChooser(intent, "分享 PDF")' not in pdf_src and
                      all(k in chooser_src for k in
                          ("java.lang.String", "java.lang.CharSequence",
                           "null", "return intent")))
                # 6c. 模拟真机 createChooser 全面失败，验证仍能分享
                class _BadIntent(_FakeJava):
                    def __getattr__(self, k):
                        if k == "createChooser":
                            def boom(*a, **kw):
                                raise RuntimeError("模拟 CharSequence 类型不匹配")
                            return boom
                        return _FakeJava()

                fake2 = types.ModuleType("jnius")
                fake2.autoclass = lambda name: (
                    _BadIntent() if name == "android.content.Intent"
                    else _FakeJava())
                sys.modules["jnius"] = fake2
                try:
                    toasts.clear()
                    root._open_pdf("share")
                    check("createChooser 全部失败时分享仍可完成",
                          any("分享成功" in t for t in toasts) and
                          not any("调起分享失败" in t for t in toasts),
                          str(toasts))
                finally:
                    sys.modules["jnius"] = fake
            finally:
                sys.modules.pop("jnius", None)

            # 7. 一键清空 / 恢复默认
            root._clear_all()
            check("一键清空生效",
                  root.board_inputs["cd"].text == "0" and
                  root.result_labels["L"].text == "—" and
                  root.btn_pdf.disabled)
            root._restore_defaults()
            check("恢复默认生效",
                  root.seal_spinners["horizontal"].text == "网纹" and
                  "此图仅为参考示意图" in root.edit_remark.text)

            # 8. Tab 焦点链
            root._focus_next(root.board_inputs["cd"])
            check("Tab 焦点链可用", root.board_inputs["kd"].focus is True)

            # 9. 界面截图
            root._toast = orig_toast
            os.environ.pop("PILLOW_DESKTOP_DRY_RUN", None)
            check("窗口渲染可用",
                  Window.size[0] > 0 and Window.size[1] > 0 and
                  root.canvas is not None,
                  "窗口=%s" % (Window.size,))
        except Exception:
            traceback.print_exc()
            check("自检过程无异常", False, "见控制台 traceback")
        finally:
            root._toast = orig_toast
            os.environ.pop("PILLOW_DESKTOP_DRY_RUN", None)
            passed = sum(1 for _, ok, _ in rows if ok)
            total = len(rows)
            log = os.path.join(OUTPUT_DIR, "桌面模拟结果.txt")
            try:
                with open(log, "w", encoding="utf-8") as f:
                    f.write("枕包尺寸计算 安卓版 - 电脑模拟运行\n")
                    f.write("时间: %s\n" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                    f.write("结果: %d/%d 通过\n\n" % (passed, total))
                    for name, ok, extra in rows:
                        f.write("%s %s %s\n" %
                                ("[PASS]" if ok else "[FAIL]", name, extra))
            except Exception:
                pass
            print("SELFTEST RESULT: %d/%d" % (passed, total), flush=True)
            Clock.schedule_once(lambda *a: self.stop(), 1.0)


if __name__ == "__main__":
    PillowPackApp().run()
