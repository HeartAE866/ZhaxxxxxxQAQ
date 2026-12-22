# -*- coding: utf-8 -*-
"""桌面悬浮主窗：无边框、磨砂半透明，按归档路径分组 + 循环任务区，支持
折叠/展开、拖拽排序、搜索、边缘缩放、紧凑模式。"""
from __future__ import annotations

import os
from bisect import bisect_right
from datetime import date, datetime, timedelta

from qt_compat import global_point, local_y, run_qt
from qt_compat.QtCore import QEvent, QPoint, QRect, Qt, QTimer
from qt_compat.QtGui import QCursor, QFont, QFontMetrics, QGuiApplication, QPainter
from qt_compat.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QVBoxLayout,
                               QWidget)

import core
import theme as theme_mod
from i18n import tr, current_lang
from icons import IconButton, SearchField, Symbol, draw_icon, icon
from program_icons import ProgramIcon
from widgets import (BgFrame, CloseIconButton, CompactIconButton, InputDialog, Toast, styled_menu,
                     set_click_through, set_window_z_order,
                     apply_window_corners,
                     _EdgeResizableMixin)

WEEKDAYS = ["一", "二", "三", "四", "五", "六", "日"]
WEEKDAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday",
               "Friday", "Saturday", "Sunday"]


class SearchEdit(SearchField):
    """带主题色清空按钮，空白处仍可用于拖动主窗。"""

    def __init__(self):
        super().__init__(placeholderText=tr("搜索…"))
        self.clear_button = CloseIconButton(self, objectName="ClearSearch")
        self.clear_button.setFixedSize(20, 20)
        self.clear_button.setFocusPolicy(Qt.NoFocus)
        self.clear_button.setCursor(Qt.PointingHandCursor)
        self.clear_button.setToolTip(tr("清空搜索"))
        self.clear_button.setAccessibleName(tr("清空搜索"))
        self.clear_button.hide()
        self.clear_button.clicked.connect(self._clear)
        self.textChanged.connect(self._show_clear)

    def _show_clear(self, text):
        visible = bool(text)
        if self.clear_button.isVisibleTo(self) != visible:
            self.setTextMargins(self.textMargins().left(), 0, 20 if visible else 0, 0)
            self.clear_button.setVisible(visible)

    def _clear(self):
        self.clear()
        self.setFocus()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.clear_button.move(self.width() - 24, (self.height() - 20) // 2)


# ---------------------------------------------------------------- 提醒行（独立区域）
class ReminderChip(QFrame):
    """提醒栏里的单条提醒：时间 + 内容，超长自动换行；左键编辑，右键菜单。
    左侧拖拽手柄支持自由排序（与循环任务/网址直达一致）。"""

    def __init__(self, win, item: dict):
        super().__init__()
        self.win, self.item = win, item
        self.group_key = "reminder"
        self.setObjectName("ReminderChip")
        self.setCursor(Qt.PointingHandCursor)
        t = win.t
        self.t = t
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 3, 8, 3)
        lay.setSpacing(4)
        lay.addWidget(DragHandle(self), 0, Qt.AlignVCenter)
        self.when = core.parse_dt(item.get("remind_time"))
        time_txt = self.when.strftime("%m-%d %H:%M") if self.when else ""
        self.bell = Symbol("bell")
        lay.addWidget(self.bell, 0, Qt.AlignVCenter)
        full = f"{time_txt} {item['title']}"
        self.lbl = QLabel(full)
        self.lbl.setWordWrap(True)
        self.overdue = None
        self.refresh_soft(core.now())
        self.lbl.setToolTip(full)
        lay.addWidget(self.lbl)
        self.setStyleSheet(
            f"#ReminderChip{{background-color:{theme_mod.rgba(t['accent'],60)};"
            f"border-radius:8px;}}")

    def refresh_soft(self, now):
        overdue = bool(self.when and self.when < now)
        if self.overdue != overdue:
            self.overdue = overdue
            color = self.t["high" if overdue else "text"]
            self.lbl.setStyleSheet(f"color:{color};")
            self.bell.color = color
            self.bell.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.win.app.edit_reminder(self.item)

    def contextMenuEvent(self, e):
        self.win.app.reminder_context_menu(self.item, e.globalPos())


# ---------------------------------------------------------------- 拖拽手柄
class DragHandle(Symbol):
    def __init__(self, row):
        super().__init__("grip", 14, row.t["done_text"])
        self.row = row
        self.setCursor(Qt.SizeVerCursor)
        self.setToolTip(tr("拖拽排序"))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.row.win._drag_start(self.row)

    def mouseMoveEvent(self, e):
        self.row.win._drag_move(QCursor.pos())

    def mouseReleaseEvent(self, e):
        self.row.win._drag_end()


class TargetButton(QPushButton):
    """右侧入口统一点击区域，居中绘制，不参与文字排版。"""
    def __init__(self, name, label, color, target=""):
        super().__init__(objectName="FlatButton")
        self.symbol, self.color = name, color
        self.setFixedSize(24, 24)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(label)
        self.setToolTip(label + "\n" + target if target else label)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        draw_icon(p, self.symbol, self.color, self.width() / 2, self.height() / 2, 18)
        p.end()


# ---------------------------------------------------------------- 事项行
class ItemRow(QFrame):
    def __init__(self, win, item: dict, group_key: str | None):
        super().__init__()
        self.win, self.item, self.group_key = win, item, group_key
        self.t = win.t
        self._hovering = False
        self.setObjectName("ItemRow")
        t = self.t
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 3, 4, 3)
        lay.setSpacing(4)

        shortcut = item["type"] in core.SHORTCUT_TYPES
        target = item.get("program_path" if item["type"] == "program" else "url") or ""
        if shortcut:
            pcolor = item.get("bar_color") or t["accent"]
        else:
            pcolor = t.get(item.get("priority", "mid"), t["mid"])
        strip = QFrame(fixedWidth=4, fixedHeight=22)
        strip.setStyleSheet(f"background-color:{pcolor};border-radius:2px;")
        if shortcut:
            strip.setToolTip(target)
        else:
            pname = core.priority_name(item.get("priority", "mid"))
            strip.setToolTip(f"Priority: {pname}" if current_lang() == "en"
                             else f"优先级：{pname}")
        lay.addWidget(strip, 0, Qt.AlignVCenter)

        # 待办拖拽手柄（待办/循环任务/网址直达 可手动排序）
        if item["type"] in ("todo", "recur", *core.SHORTCUT_TYPES) \
                and not item.get("done") and group_key:
            lay.addWidget(DragHandle(self), 0, Qt.AlignVCenter)

        if item["type"] == "program":
            icon = ProgramIcon(fallback_color=t["text"])
            lay.addWidget(icon, 0, Qt.AlignVCenter)
            icon.set_source(win.app.store.program_target(item), item.get("program_icon"))

        # 标题（删除线，超长自动换行）
        self.title_lbl = QLabel(item["title"])
        self.title_lbl.setWordWrap(True)
        lay.addWidget(self.title_lbl, 1)

        # 标签
        for tag in item.get("tags", [])[:3]:
            tl = QLabel(tag)
            tl.setStyleSheet(f"color:{t['accent']};border:1px solid {theme_mod.rgba(t['accent'],120)};"
                             f"border-radius:6px;padding:0 5px;font-size:8pt;")
            lay.addWidget(tl, 0, Qt.AlignVCenter)

        # 时间/状态（网址直达显示网址）
        self.time_lbl = QLabel()
        self.time_lbl.setStyleSheet(f"color:{t['done_text']};font-size:8.5pt;")
        if shortcut:
            self.time_lbl.setToolTip(target)
        lay.addWidget(self.time_lbl, 0, Qt.AlignVCenter)

        if item["type"] == "program":
            btn = TargetButton("play", tr("打开程序"), t["accent"], target)
            btn.clicked.connect(lambda: self.win.app.open_program(self.item))
        elif item["type"] == "link":
            btn = TargetButton("globe", tr("打开网址"), t["accent"])
            btn.clicked.connect(lambda: self.win.app.open_link(self.item))
        else:
            btn = TargetButton("folder", tr("打开工作目录"), t["accent"])
            btn.clicked.connect(lambda: self.win.app.open_folder_flow(self.item))
        lay.addWidget(btn, 0, Qt.AlignVCenter)

        self.refresh_soft()

    # ---------------- 状态
    def is_done(self) -> bool:
        it = self.item
        if it["type"] == "recur":
            # 循环任务永远处于未完成状态（总有下一期，不划线标记完成）
            return False
        return it.get("done", False)

    def is_overdue(self, now) -> bool:
        it = self.item
        if it["type"] == "todo" and not it.get("done") and it.get("deadline"):
            d = core.parse_dt(it["deadline"])
            return bool(d and d < now)
        if it["type"] == "recur":
            pend = core.pending_instance(it, now)
            if pend:
                p = core.parse_dt(pend)
                # 当期提醒时间已过且距下次提醒之前都算逾期未完成
                return bool(p and p < now - timedelta(minutes=1))
        return False

    def time_text(self) -> str:
        it = self.item
        if it["type"] == "todo":
            dl = core.parse_dt(it.get("deadline"))
            if dl:
                today = date.today()
                if dl.date() == today:
                    return f"{tr('截止 ')}{dl.strftime('%H:%M')}"
                return f"{tr('截止 ')}{dl.strftime('%m-%d %H:%M')}"
        if it["type"] == "link":
            u = (it.get("url") or "").strip()
            if not u:
                return ""
            return u if len(u) <= 22 else u[:22] + "…"
        if it["type"] == "program":
            return os.path.splitext(it.get("program_path") or "")[1].upper().lstrip(".")
        return ""

    def refresh_soft(self, now=None):
        """就地更新随时间变化的显示（完成状态、逾期、时间文案），不重建控件。
        字体/颜色仅在实际变化时设置（避免每 tick 重建 QFont 与样式重算）。"""
        done = self.is_done()
        overdue = self.is_overdue(now or core.now())
        t = self.t
        if done != getattr(self, "_soft_done", None):
            self._soft_done = done
            f = QFont()
            f.setStrikeOut(done)
            self.title_lbl.setFont(f)
        color = t["high"] if overdue else (t["done_text"] if done else t["text"])
        if color != getattr(self, "_soft_color", None):
            self._soft_color = color
            self.title_lbl.setStyleSheet(f"color:{color};")
        tt = self.time_text()
        if tt != getattr(self, "_soft_time", None):
            self._soft_time = tt
            self.time_lbl.setText(tt)
        if self.win.highlight_id == self.item["id"]:
            if not getattr(self, "_soft_hl", False):
                self._soft_hl = True
                self.setStyleSheet(
                    f"#ItemRow{{background-color:{theme_mod.rgba(t['accent'],70)};"
                    f"border:1px solid {theme_mod.rgba(t['accent'],180)};border-radius:8px;}}")
        else:
            if getattr(self, "_soft_hl", True):
                self._soft_hl = False
                self._apply_hover(self._hovering)

    # ---------------- 交互
    def _apply_hover(self, on: bool):
        self._hovering = on
        if self.win.highlight_id == self.item["id"]:
            return
        t = self.t
        bg = theme_mod.rgba(t["hover"], 130) if on else "transparent"
        self.setStyleSheet(f"#ItemRow{{background-color:{bg};border-radius:8px;}}")

    def enterEvent(self, e):
        self._apply_hover(True)

    def leaveEvent(self, e):
        self._apply_hover(False)

    def mouseDoubleClickEvent(self, e):
        self.win.app.show_detail(self.item)

    def contextMenuEvent(self, e):
        self.win.clear_highlight()
        self.win.app.item_context_menu(self.item, e.globalPos())

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.win.highlight_id == self.item["id"]:
            self.win.clear_highlight()


# ---------------------------------------------------------------- 分组标题
class GroupHeader(QFrame):
    def __init__(self, win, title: str, key: str, parent_key=None):
        super().__init__(objectName="GroupHeader")
        self.setAttribute(Qt.WA_Hover)
        self.win, self.key = win, key
        self.parent_key = parent_key
        self.container = QWidget()
        self.container.setProperty("group_key", key)
        self.setCursor(Qt.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(24, 3, 4, 3)
        symbol = {"recur": "repeat", "link": "link", "program": "play"}.get(key)
        if symbol:
            lay.setSpacing(5)
            lay.addWidget(Symbol(symbol, 16, win.t["text"]))
        self.default_title = title
        self.title = QLabel()
        self.title.setTextFormat(Qt.PlainText)
        self.title.setMinimumWidth(0)
        self.installEventFilter(win)
        self.title.setStyleSheet("font-weight:bold;")
        lay.addWidget(self.title, 1)
        self.update_title()

    def update_title(self):
        self.full_title = core.group_display_title(self.win.app.config, self.key, self.default_title)
        parent = self.win._group_headers.get(self.parent_key)
        self.breadcrumb = (parent.breadcrumb + "  /  " if parent else "") + self.full_title
        self.setToolTip(self.breadcrumb + "\n" + tr("上下拖动标题可调整同级分栏顺序"))
        self._fit_title()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_title()

    def _fit_title(self):
        available = max(1, self.width() - (70 if self.layout().count() > 1 else 46))
        self.title.setText(self.title.fontMetrics().elidedText(self.full_title, Qt.ElideMiddle, available))

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        name = "down" if self.win.is_group_open(self.key) else "right"
        draw_icon(painter, name, self.win.t["text"], 12, self.height() / 2, 16)
        if self.underMouse():
            draw_icon(painter, "grip", self.win.t["done_text"], self.width() - 12, self.height() / 2, 14)
        painter.end()

    def contextMenuEvent(self, event):
        self.win.show_group_menu(event.globalPos(), self.key)


def visible_geometry(rect, areas):
    """按窗口与工作区的重合面积选屏。拔掉副屏时回到主屏，保留有效的负坐标。"""
    def overlap(area):
        part = area.intersected(rect)
        return part.width() * part.height()

    area = max(areas, key=overlap)
    w, h = min(rect.width(), area.width()), min(rect.height(), area.height())
    x = max(area.left(), min(rect.x(), area.right() + 1 - w))
    y = max(area.top(), min(rect.y(), area.bottom() + 1 - h))
    return QRect(x, y, w, h)


# ---------------------------------------------------------------- 悬浮主窗
class FloatWindow(_EdgeResizableMixin, QWidget):
    def __init__(self, app):
        super().__init__()
        # 紧凑模式的圆角处理可能通过 winId() 创建原生窗口，必须先启用透明合成。
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.app = app
        self.t = app.config.get("theme")
        self._row_colors = self._row_palette()
        self.expanded: dict[str, bool] = {}
        saved_exp = app.config.get("window", "expanded", default={})
        if isinstance(saved_exp, dict):
            self.expanded.update(
                {k: v for k, v in saved_exp.items() if isinstance(v, bool)})
        self.highlight_id = None
        self._move_pos = None
        self._search_drag = None
        self._drag_row = None
        self._indicator = None
        self._group_press = None
        self._group_scroll = QTimer(self, interval=35, timeout=self._scroll_group_drag)
        self._resize_dir = None
        self._resize_start = None
        self._compact_pressed = False
        self._compact_moved = False
        self._rows: list[ItemRow] = []
        self._chips: list[ReminderChip] = []
        self._list_dirty = True
        self._group_headers: dict[str, GroupHeader] = {}  # key → 组头（展开/收起就地切换用）
        self._query = ""
        self._search_groups = {}
        self._before_search = 0
        self._pending_scroll = None
        self._moved_group = None
        self._sticky_key = None
        self._header_offsets = []
        self._header_keys = []
        self._layout_timer = QTimer(self, singleShot=True, interval=0,
                                    timeout=self._index_headers)
        self._fit_timer = QTimer(self, singleShot=True, interval=0,
                                 timeout=self._fit_height_async)
        self._user_resized = False     # 用户手动缩放过窗口高度后，展开/收起不再重算高度
        self._pre_compact_h = None     # 进入紧凑模式前的高度（退出时恢复，不覆盖用户调整）
        self.setWindowTitle(core.APP_NAME)
        self.setMinimumWidth(240)
        self._build_shell()
        self._apply_compact_style()
        self.apply_window_state()
        app_qt = QGuiApplication.instance()
        for screen in app_qt.screens():
            self._watch_screen(screen)
        app_qt.screenAdded.connect(self._watch_screen)
        app_qt.screenRemoved.connect(self._restore_visible_area)
        self.refresh()
        self.apply_diy_bg((self.app.config.get("theme") or {}).get("diy_bg"))

    # ---------------- 框架
    def _build_shell(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.panel = BgFrame(objectName="FrostedPanel")
        outer.addWidget(self.panel)
        self.main_lay = QVBoxLayout(self.panel)
        self.main_lay.setContentsMargins(8, 6, 8, 8)
        self.main_lay.setSpacing(4)

        # 头部：来活了 + 搜索（独立部件，可 DIY 背景）
        self.header = BgFrame(objectName="FrostedPanel")
        hl = QHBoxLayout(self.header)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(6)
        self.btn_huo = IconButton("bolt", tr("来活了"), objectName="AccentButton")
        self.btn_huo.setToolTip(tr("快速记录工作 / 登记以往工作"))
        self.btn_huo.clicked.connect(lambda: self.app.quick_record_menu())
        hl.addWidget(self.btn_huo)
        self.search = SearchEdit()
        self._search_timer = QTimer(self, singleShot=True, interval=150,
                                    timeout=self._apply_search)
        self.search.textChanged.connect(self._search_changed)
        hl.addWidget(self.search, 1)
        self.btn_min = CompactIconButton(objectName="CompactButton", fixedWidth=30)
        self.btn_min.setFixedHeight(28)
        self.btn_min.setToolTip(tr("最小化到紧凑模式"))
        self.btn_min.clicked.connect(lambda: self.app.toggle_compact(None))
        hl.addWidget(self.btn_min)
        self.main_lay.addWidget(self.header)

        # 横向独立提醒区（在窗口内横向铺满，提醒文字自动换行）
        self.reminder_panel = BgFrame(objectName="FrostedPanel")
        rp_lay = QVBoxLayout(self.reminder_panel)
        rp_lay.setContentsMargins(8, 4, 8, 4)
        rp_lay.setSpacing(4)
        self.reminder_lay = QVBoxLayout()
        self.reminder_lay.setSpacing(4)
        rp_lay.addLayout(self.reminder_lay, 1)
        btn_rm = IconButton("plus", tr("添加提醒"), objectName="FlatButton")
        btn_rm.setToolTip(tr("添加提醒（到点提醒你做什么事，不绑定文件夹）"))
        btn_rm.clicked.connect(lambda: self.app.add_reminder())
        rp_lay.addWidget(btn_rm)
        self.reminder_panel.setVisible(False)
        self.reminder_panel.setProperty("group_key", "reminder")
        self.reminder_panel.setContextMenuPolicy(Qt.CustomContextMenu)
        self.reminder_panel.customContextMenuRequested.connect(
            lambda pos: self.show_group_menu(self.reminder_panel.mapToGlobal(pos), "reminder"))
        self.main_lay.insertWidget(1, self.reminder_panel)

        # 滚动区域与右侧缩放边缘之间保留主面板的 8px 留白。
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        bar = self.scroll.verticalScrollBar()
        bar.setObjectName("ProjectScrollBar")
        bar.setAccessibleName(tr("滚动项目列表"))
        self.scroll.viewport().setAutoFillBackground(False)
        self.content = BgFrame()
        self.content_lay = QVBoxLayout(self.content)
        self.content_lay.setContentsMargins(0, 0, 0, 0)
        self.content_lay.setSpacing(3)
        self.scroll.setWidget(self.content)
        self.main_lay.addWidget(self.scroll, 1)
        self.sticky = QPushButton(self.scroll.viewport(), objectName="StickyGroup")
        self.sticky.setCursor(Qt.PointingHandCursor)
        self.sticky.setFocusPolicy(Qt.NoFocus)
        self.sticky.installEventFilter(self)
        self._drop_line = QFrame(self.scroll.viewport())
        self._drop_line.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._drop_line.hide()
        self.sticky.clicked.connect(lambda: self.toggle_group(self._sticky_key))
        self.sticky.setContextMenuPolicy(Qt.CustomContextMenu)
        self.sticky.customContextMenuRequested.connect(
            lambda pos: self.show_group_menu(self.sticky.mapToGlobal(pos), self._sticky_key))
        self.sticky.hide()
        bar.valueChanged.connect(self._update_sticky)
        bar.rangeChanged.connect(self._schedule_index)
        self.content.installEventFilter(self)
        self.scroll.viewport().installEventFilter(self)

        # 边缘缩放：面板/头部/时钟区/紧凑条都跟踪鼠标并安装事件过滤器
        self.panel.setMouseTracking(True)
        self.header.setMouseTracking(True)
        self.setMouseTracking(True)
        self.panel.installEventFilter(self)
        self.header.installEventFilter(self)
        self.search.installEventFilter(self)

        # 底部时钟区（独立区域，可在设置中关闭；含下班倒计时）
        self.clock_panel = BgFrame(objectName="FrostedPanel")
        cp_lay = QVBoxLayout(self.clock_panel)
        cp_lay.setContentsMargins(10, 6, 10, 8)
        cp_lay.setSpacing(0)
        self.clock_time_lbl = QLabel(alignment=Qt.AlignCenter)
        self.clock_date_lbl = QLabel(alignment=Qt.AlignCenter)
        self.clock_off_lbl = QLabel(alignment=Qt.AlignCenter)
        for label in (self.clock_time_lbl, self.clock_date_lbl, self.clock_off_lbl):
            label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            cp_lay.addWidget(label)
        self._style_clock()
        self.clock_panel.setMouseTracking(True)
        self.clock_panel.installEventFilter(self)
        outer.addWidget(self.clock_panel)

        # 紧凑模式条（长按拖拽移动、点击展开、边缘横向缩放）
        self.compact_bar = BgFrame(objectName="FrostedPanel")
        self.compact_bar.setToolTip(tr("点击展开常规模式；长按拖拽移动；边缘可横向缩放"))
        cl = QHBoxLayout(self.compact_bar)
        cl.setContentsMargins(10, 4, 10, 4)
        self.compact_lbl = QLabel(alignment=Qt.AlignCenter)
        self.compact_lbl.setWordWrap(True)
        cl.addWidget(self.compact_lbl, 1)
        self.compact_bar.hide()
        outer.addWidget(self.compact_bar)
        self.compact_bar.setMouseTracking(True)
        self.compact_bar.installEventFilter(self)
        self.compact_bar.mousePressEvent = self._compact_press
        self.compact_bar.mouseMoveEvent = self._compact_move
        self.compact_bar.mouseReleaseEvent = self._compact_release

        self._clock_timer = QTimer(self, timeout=self._clock_tick, interval=1000)
        self._geo_timer = QTimer(self, singleShot=True, interval=600,
                                 timeout=self.save_geometry)

    def _compact_press(self, e):
        if e.button() == Qt.LeftButton:
            self._move_pos = global_point(e) - self.pos()
            self._compact_pressed = True
            self._compact_moved = False

    def _compact_move(self, e):
        if self._compact_pressed and e.buttons() & Qt.LeftButton:
            g = global_point(e)
            if not self._compact_moved and \
                    (g - self.pos() - self._move_pos).manhattanLength() > 5:
                self._compact_moved = True
            if self._compact_moved:
                self.move(g - self._move_pos)

    def _compact_release(self, e):
        if e.button() == Qt.LeftButton:
            self._compact_pressed = False
            if self._compact_moved:
                self.save_geometry()
            else:
                self.app.toggle_compact(False)

    def _update_clock(self):
        n = datetime.now()
        self.clock_time_lbl.setText(n.strftime("%H:%M:%S"))
        if current_lang() == "en":
            date_txt = f"{WEEKDAYS_EN[n.weekday()]}, {n.year}-{n.month:02d}-{n.day:02d}"
        else:
            date_txt = f"{n.year}年{n.month}月{n.day}日 星期{WEEKDAYS[n.weekday()]}"
        if date_txt != getattr(self, "_last_date_txt", None):
            self._last_date_txt = date_txt
            self.clock_date_lbl.setText(date_txt)
        self._update_offwork()

    def _offwork_text(self, force: bool = False) -> str:
        """按设置计算下班倒计时文案（空=不显示）。
        force=True（紧凑模式组件）：不依赖「提醒」页的启用开关，独立生效。"""
        cfg = self.app.config.get("offwork", default={})
        n = datetime.now()
        if not cfg.get("enabled") and not force:
            return ""
        if cfg.get("weekdays_only", True) and n.weekday() >= 5:
            return tr("休息日")
        hh, mm = core.parse_hm(cfg.get("time"), default=(18, 0))
        target = n.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if n >= target:
            return tr("已下班")
        secs = int((target - n).total_seconds())
        fmt = cfg.get("format", "min")
        if current_lang() == "en":
            h, m, s = secs // 3600, (secs % 3600) // 60, secs % 60
            if fmt == "sec":
                value = f"{secs} s"
            elif fmt == "hour":
                value = f"{h} h {m} min"
            else:
                value = f"{m} min {s:02d} s"
        else:
            if fmt == "sec":
                value = f"{secs} 秒"
            elif fmt == "hour":
                value = f"{secs // 3600}小时{(secs % 3600) // 60}分"
            else:
                value = f"{secs // 60}分{secs % 60:02d}秒"
        template = str(cfg.get("template", "距下班 {n}"))
        if template == "距下班 {n}":
            template = tr("距下班 {n}")
        return template.replace("{n}", value)

    def _update_offwork(self):
        """刷新时钟面板的下班倒计时文案。"""
        self.clock_off_lbl.setText(self._offwork_text())

    def _refresh_clock_panel_visibility(self):
        if self.app.config.get("window", "compact"):
            self.clock_panel.setVisible(False)
            self._sync_clock_timer()
            return
        show_clock = bool(self.app.config.get("window", "show_clock", default=True))
        off = bool(self.app.config.get("offwork", "enabled", default=False))
        self.clock_panel.setVisible(show_clock or off)
        self.clock_time_lbl.setVisible(show_clock)
        self.clock_date_lbl.setVisible(show_clock)
        self.clock_off_lbl.setVisible(off)
        if show_clock or off:
            self._update_clock()
        self._sync_clock_timer()

    def _sync_clock_timer(self):
        """1s 定时器按需启停：时钟面板可见，或紧凑模式含动态组件（时钟/
        下班倒计时/截止倒计时）时运行；其余场景完全停止，零占用。"""
        need = self.clock_panel.isVisible()
        if self.isVisible() and self.app.config.get("window", "compact"):
            comps = self.app.config.get("compact_style", default={}) \
                .get("components") or []
            need = any(c in ("clock", "offwork", "urgent", "recent") for c in comps)
        if need and not self._clock_timer.isActive():
            self._clock_timer.start()
        elif not need and self._clock_timer.isActive():
            self._clock_timer.stop()

    def _clock_tick(self):
        """1s 回调：紧凑模式刷新紧凑文本（时钟/倒计时动态组件），否则刷新时钟面板。"""
        if self.app.config.get("window", "compact"):
            self._update_compact_text()
        else:
            self._update_clock()

    def _tick(self):
        # 仅就地刷新逾期状态/时间文案（窗口隐藏时无需刷新，零开销）
        if not self.isVisible():
            return
        self.refresh(soft=True)

    # ---------------- 窗口状态
    def _watch_screen(self, screen):
        screen.availableGeometryChanged.connect(self._restore_visible_area)

    def _restore_visible_area(self, *_):
        areas = [s.availableGeometry() for s in QGuiApplication.screens()]
        if not areas:
            return
        rect = visible_geometry(self.geometry(), areas)
        if self.geometry() != rect:
            self.setGeometry(rect)
            self.save_geometry()
        self._fit_timer.start()

    def apply_window_state(self, show=True):
        cfg = self.app.config.get("window")
        flags = Qt.FramelessWindowHint | Qt.Tool
        if cfg.get("topmost"):
            flags |= Qt.WindowStaysOnTopHint
        else:
            flags |= Qt.WindowStaysOnBottomHint   # 贴在桌面层
        self.setWindowFlags(flags)
        self._user_resized = bool(cfg.get("user_resized"))
        w = cfg.get("w") or 330
        x, y = cfg.get("x"), cfg.get("y")
        if x is not None and y is not None:
            if self._user_resized and cfg.get("h"):
                self.setGeometry(x, y, w, cfg["h"])
            else:
                self.setGeometry(x, y, w, min(self.height() or 400, 500))
        else:
            scr = self.screen().availableGeometry()
            self.setGeometry(scr.right() - w - 40, scr.top() + 60, w, 420)
        self.set_compact(cfg.get("compact", False), save=False)
        self._restore_visible_area()
        set_click_through(self, cfg.get("click_through", False))
        if show:
            self.show()
        if cfg.get("topmost"):
            set_window_z_order(self, True)   # 强制置顶 Z 序
        self.save_geometry()                 # 持久化位置，供崩溃重建后恢复

    def save_geometry(self):
        if self.app.config.get("window", "compact"):
            return
        window = self.app.config.data.setdefault("window", {})
        geometry = dict(x=self.x(), y=self.y(), w=self.width(),
                        h=self.height(), user_resized=self._user_resized)
        if all(window.get(k) == v for k, v in geometry.items()):
            return
        window.update(geometry)
        self.app.config.save()

    def _row_palette(self):
        return tuple(self.t.get(k) for k in
                     ("text", "done_text", "high", "mid", "low", "accent", "hover"))

    def _style_clock(self):
        self.clock_time_lbl.setStyleSheet(
            f"font-size:22pt;font-weight:bold;color:{self.t['text']};letter-spacing:2px;")
        self.clock_date_lbl.setStyleSheet(
            f"font-size:9pt;color:{self.t['done_text']};")
        self.clock_off_lbl.setStyleSheet(
            f"font-size:10pt;font-weight:bold;color:{self.t['text']};")

    def refresh_theme(self):
        previous = self.t
        self.t = self.app.config.get("theme")
        palette = self._row_palette()
        rebuild = previous is not self.t or self._row_colors != palette
        self._row_colors = palette
        self._style_clock()
        self._apply_corners()
        self.apply_diy_bg((self.app.config.get("theme") or {}).get("diy_bg"))
        self._apply_compact_style()
        if self.app.config.get("window", "compact"):
            self._update_compact_text()
            self._sync_clock_timer()
        # 字号、透明度和圆角不改变事项结构；保留滚动位置和现有控件。
        if rebuild:
            self.refresh(fit=False)
        self._fit_timer.start()

    def showEvent(self, e):
        super().showEvent(e)
        self._apply_corners()
        self._sync_clock_timer()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._cancel_group_drag()
        self._sync_clock_timer()
        # 隐藏时释放各面板背景位图缓存，降低常驻内存
        for w in (getattr(self, "panel", None), getattr(self, "header", None),
                  getattr(self, "reminder_panel", None),
                  getattr(self, "clock_panel", None)):
            if w is not None and hasattr(w, "clear_bg_cache"):
                w.clear_bg_cache()

    # ---------------- DIY 背景模式
    def apply_diy_bg(self, cfg: dict):
        """应用 DIY 背景：各部件背景（纯色或图片，0-100 不透明度）。主面板即整体背景。"""
        cfg = cfg or {}
        enabled = bool(cfg.get("enabled"))
        comps = (cfg.get("components") or {}) if enabled else {}
        for key, panel in (("panel", self.panel), ("header", self.header),
                           ("reminder", self.reminder_panel), ("clock", self.clock_panel)):
            c = comps.get(key) or {}
            panel.set_panel_theme(self.t)
            panel.set_bg(c.get("color"), c.get("image"), c.get("alpha", 100))

    def _apply_corners(self):
        compact = self.app.config.get("window", "compact")
        apply_window_corners(self, self.app.config.get("compact_style") if compact else self.t)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._apply_corners()
        if self.app.config.get("window", "compact"):
            self._fit_timer.start()  # 横向缩放后重新换行并校正高度
        self._geo_timer.start()          # 防抖保存尺寸

    def _on_resize_end(self, start_geo):
        """缩放结束：高度变化则锁定用户自定义高度，并保存几何。"""
        if self.height() != start_geo.height():
            self._user_resized = True
        self.save_geometry()

    def eventFilter(self, obj, ev):
        if isinstance(obj, GroupHeader) or obj is self.sticky:
            return self._group_mouse(obj, ev)
        if obj in (self.content, self.scroll.viewport()) and ev.type() in (
                QEvent.Resize, QEvent.LayoutRequest, QEvent.Show):
            self._schedule_index()
        if obj is self.search:
            # 空搜索框兼作拖拽手柄：按住移动=拖窗，轻点=聚焦输入
            typ = ev.type()
            if typ == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton:
                if not self.app.config.get("window", "locked") \
                        and self.search.text() == "":
                    self._search_drag = global_point(ev) - self.pos()
                    return True
            elif typ == QEvent.MouseMove and self._search_drag is not None \
                    and ev.buttons() & Qt.LeftButton:
                self.move(global_point(ev) - self._search_drag)
                return True
            elif typ == QEvent.MouseButtonRelease and ev.button() == Qt.LeftButton \
                    and self._search_drag is not None:
                self._search_drag = None
                self.save_geometry()
                self.search.setFocus()   # 轻点→聚焦以输入
                return True
        if obj in (self.panel, self.header, self.clock_panel,
                   getattr(self, "compact_bar", None)):
            enabled = not self.app.config.get("window", "locked")
            r = self._edge_resize_event(obj, ev, enabled)
            if r is not None:
                return r
        return super().eventFilter(obj, ev)

    # ---------------- 紧凑模式
    def set_compact(self, on: bool, save=True):
        was_compact = not self.compact_bar.isHidden()
        if save and self.app.config.get("window", "compact") != on:
            self.app.config.set("window", "compact", on)
        self.panel.setVisible(not on)
        self.compact_bar.setVisible(on)
        if on:
            if not was_compact:
                self._pre_compact_h = self.height()
            self._update_compact_text()
            self.setFixedHeight(self.compact_bar.sizeHint().height() + 4)
            self._fit_timer.start()
        else:
            self.setMinimumHeight(160)
            self.setMaximumHeight(16777215)
            # 退出紧凑模式：恢复进入前的高度（不再固定 420 覆盖用户调整）
            h = self._pre_compact_h
            self._pre_compact_h = None
            if h:
                self.resize(self.width(), max(h, 160))
            if was_compact:
                # 收起时保留原列表。仅在启动即紧凑、数据或配色变化后重建。
                self.refresh(soft=not self._list_dirty, fit=False)
                self._restore_visible_area()
                self._schedule_index()
        self._refresh_clock_panel_visibility()
        self._apply_corners()

    def _fmt_remain(self, dl) -> str:
        """截止倒计时剩余时间文案。"""
        left = dl - core.now()
        if left.total_seconds() <= 0:
            return tr("已到期")
        days, secs = left.days, left.seconds
        hours, mins = secs // 3600, (secs % 3600) // 60
        if days > 0:
            return tr("{d}天{h}小时").replace("{d}", str(days)) \
                .replace("{h}", str(hours))
        if hours > 0:
            return tr("{h}小时{m}分").replace("{h}", str(hours)) \
                .replace("{m}", str(mins))
        return tr("{m}分钟").replace("{m}", str(max(mins, 1)))

    def _compact_parts(self) -> list:
        """按 compact_style 配置生成紧凑模式文本行。"""
        cfg = self.app.config.get("compact_style", default={})
        comps = cfg.get("components")
        if comps is None:   # 旧配置无该键：默认三组件；空列表=什么都不显示
            comps = ["clock", "offwork", "urgent"]
        parts = []
        for c in comps:
            if c == "clock":
                parts.append(datetime.now().strftime("%H:%M:%S"))
            elif c == "offwork":
                # 下班倒计时独立生效（不依赖提醒页开关）
                t = self._offwork_text(force=True)
                if t:
                    parts.append(t)
            elif c in ("urgent", "recent"):
                # 最近事项倒计时（recent 为旧配置兼容，已合并至此）
                item, dl = self._most_urgent()
                if item:
                    parts.append(tr("「{t}」剩{r}")
                                 .replace("{t}", item["title"])
                                 .replace("{r}", self._fmt_remain(dl)))
        return parts

    def _apply_compact_style(self):
        """应用紧凑模式样式：与桌面/设置栏主题同构（紧凑主题字典，空值=跟随桌面主题）。"""
        cfg = self.app.config.get("compact_style", default={}) or {}
        th = self.t or {}
        ss = []
        if cfg.get("text"):
            ss.append(f"color:{cfg['text']};")
        fs = int(cfg.get("font_size") or th.get("font_size", 10))
        ss.append(f"font-size:{fs}pt;")
        fam = cfg.get("font_family") or th.get("font_family", "")
        if fam:
            ss.append(f"font-family:'{fam}';")
        style = "".join(ss)
        if self.compact_lbl.styleSheet() != style:
            self.compact_lbl.setStyleSheet(style)
        self.compact_bar.set_panel_theme({
            **th, "radius": cfg.get("radius", th.get("radius", 12)),
            "bg_alpha": cfg.get("bg_alpha", th.get("bg_alpha", 208)),
        })
        if self.isVisible() and self.app.config.get("window", "compact"):
            self._apply_corners()
        # 紧凑条背景：DIY 背景（主题内嵌 compact 组件）> 紧凑主题 bg > 桌面主题 QSS
        db = cfg.get("diy_bg") or {}
        if db.get("enabled"):
            c = (db.get("components") or {}).get("compact") or {}
            self.compact_bar.set_bg(c.get("color") or "", c.get("image") or "",
                                    int(c.get("alpha", 100)))
        elif cfg.get("bg"):
            self.compact_bar.set_bg(cfg["bg"], "",
                                    round(int(cfg.get("bg_alpha", 208)) / 255 * 100))
        else:
            self.compact_bar.set_bg("", "", 100)

    def _update_compact_text(self):
        parts = self._compact_parts()
        text = "\n".join(parts) if parts else tr("暂无信息，点击展开")
        if text != getattr(self, "_last_compact_text", None):
            self._last_compact_text = text
            self.compact_lbl.setText(text)
            self._fit_timer.start()

    def _most_urgent(self):
        now = core.now()
        best, best_key = None, None
        for it in self.app.store.items:
            if it["type"] == "recur":
                when = core.pending_instance(it, now)
            elif it["type"] in ("todo", "remind") and not it.get("done"):
                when = it.get("deadline" if it["type"] == "todo" else "remind_time")
            else:
                continue
            dt = core.parse_dt(when)
            if dt and (best_key is None or dt < best_key):
                best, best_key = it, dt
        return best, best_key

    # ---------------- 内容构建
    def clear_highlight(self):
        if self.highlight_id is not None:
            self.highlight_id = None
            self.refresh(soft=True)

    def refresh(self, soft=False, fit=True):
        if self.app.config.get("window", "compact"):
            if not soft:
                self._list_dirty = True
            self._update_compact_text()
            return

        if soft:
            now = core.now()
            for r in self._rows:
                r.refresh_soft(now)
            for chip in self._chips:
                chip.refresh_soft(now)
            return

        # 全量重建期间禁用重绘：消除“幽灵窗口”（重建中间态闪烁），
        # 重建完成后一次性绘制最终内容
        self.setUpdatesEnabled(False)
        try:
            self._do_rebuild()
            self._list_dirty = False
        finally:
            self.setUpdatesEnabled(True)
            self.update()
        if fit:
            # 布局要等事件循环一轮后才收敛（sizeHint 才准确），
            # 延迟适配高度，且 resize 在抑制重绘期间完成，一次绘制最终尺寸
            self._fit_timer.start()

    def _fit_height_async(self):
        if not self.isVisible():
            return
        self.setUpdatesEnabled(False)
        try:
            self._fit_height()
            self._apply_corners()
        finally:
            self.setUpdatesEnabled(True)
            self.update()

    def _do_rebuild(self):
        self._cancel_group_drag()
        # 数据变化时重建。搜索、滚动和收展只更新已有控件。
        self._drag_row = self._indicator = None
        self._rows = []
        self._group_headers.clear()
        self._clear_sticky()
        while self.content_lay.count():
            w = self.content_lay.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()

        tree = {}
        recurs, reminds, links, programs = [], [], [], []
        for it in self.app.store.items:
            if it["type"] == "recur":
                recurs.append(it)
            elif it["type"] == "remind":
                reminds.append(it)
            elif it["type"] == "link":
                links.append(it)
            elif it["type"] == "program":
                programs.append(it)
            else:
                node = tree
                for segment in core.group_path(it):
                    node = node.setdefault(segment, {})
                node.setdefault(None, []).append(it)

        self._rebuild_reminder_bar(reminds)
        self._hint = QLabel(alignment=Qt.AlignCenter, wordWrap=True)
        self._hint.setStyleSheet(f"color:{self.t['done_text']};padding:18px 8px;")
        self.content_lay.addWidget(self._hint)
        self._ungrouped = None
        if None in tree:
            self._ungrouped = QWidget()
            self.content_lay.addWidget(self._ungrouped)
            direct = QVBoxLayout(self._ungrouped)
            direct.setContentsMargins(0, 0, 0, 0)
            direct.setSpacing(1)
            self._add_rows(direct, "root", self._sorted_items(tree[None], False))
        sections = {"recur": (tr("循环任务"), recurs), "link": (tr("网址直达"), links),
                    "program": (tr("程序直达"), programs)}
        self._add_work_groups(self.content_lay, tree, sections=sections)
        self.content_lay.addStretch()
        self._apply_search(rebuilt=True)
        self._apply_corners()

    def _add_work_groups(self, layout, tree, path=(), parent_key=None, sections=None):
        segments = sorted((s for s in tree if s is not None), key=core.group_sort_key)
        groups = {core.group_key(path + (s,)): s for s in segments}
        if sections:
            groups.update((k, None) for k, (_, items) in sections.items() if items)
        # 只替换已排序的槽位，新分栏仍按默认位置插入，空分栏不占位。
        orders = self.app.config.get("window", "group_order", default={})
        saved = orders.get(parent_key or "root", []) if isinstance(orders, dict) else []
        known = dict.fromkeys(k for k in saved if isinstance(k, str) and k in groups) \
            if isinstance(saved, list) else {}
        ordered = iter(known)
        for slot in groups:
            key = next(ordered) if slot in known else slot
            segment = groups[key]
            if segment is None:
                self._add_section(key, *sections[key])
                continue
            parts = path + (segment,)
            title = core.group_default_title(key, segment)
            inner = self._add_group(layout, key, title, parent_key, len(parts))
            self._group_headers[key].parts = parts
            node = tree[segment]
            if None in node:
                self._add_rows(inner, key, self._sorted_items(node[None], False))
            self._add_work_groups(inner, node, parts, key)

    def _add_group(self, layout, key, title, parent_key=None, depth=1):
        self.expanded.setdefault(key, True)
        header = GroupHeader(self, title, key, parent_key)
        self._group_headers[key] = header
        layout.addWidget(header)
        layout.addWidget(header.container)
        inner = QVBoxLayout(header.container)
        inner.setContentsMargins(10 if depth == 1 else 6 if depth <= 4 else 0, 0, 0, 2)
        inner.setSpacing(1)
        return inner

    def _add_rows(self, layout, key, items):
        for it in items:
            row = ItemRow(self, it, key)
            self._rows.append(row)
            layout.addWidget(row)

    def _add_section(self, key, title, items):
        layout = self._add_group(self.content_lay, key, title)
        self._add_rows(layout, key, self._manual_sorted(self._sorted_items(items, key == "recur")))

    def _rebuild_reminder_bar(self, reminds):
        """重建提醒区：未完成的提醒显示；已手动拖拽排序的按 order 在前，
        未排序的按提醒时间升序。文字自动换行。"""
        while self.reminder_lay.count():
            w = self.reminder_lay.takeAt(0)
            if w.widget():
                w.widget().deleteLater()
        active = [r for r in reminds if not r.get("done")]
        active.sort(key=lambda r: core.parse_dt(r.get("remind_time")) or core.now())
        self._chips = [ReminderChip(self, it) for it in self._manual_sorted(active)]
        for chip in self._chips:
            self.reminder_lay.addWidget(chip)

    # ---------------- 搜索
    def _search_changed(self, text):
        if text.strip():
            self._search_timer.start()
        else:
            self._search_timer.stop()
            self._apply_search()

    def _apply_search(self, *, rebuilt=False):
        self._cancel_group_drag()
        query = self.search.text().strip().casefold()
        if query != self._query:
            if not self._query:
                self._before_search = self.scroll.verticalScrollBar().value()
            self._pending_scroll = 0 if query else self._before_search
            self._search_groups.clear()
            self._query = query
        elif not rebuilt:
            return

        def matches(item):
            return (not query or query in item["title"].casefold()
                    or any(query in tag.casefold() for tag in item.get("tags", [])))

        matched = set()
        for row in self._rows:
            visible = matches(row.item)
            row.setVisible(visible)
            if visible:
                matched.add(row.group_key)
        if self._ungrouped is not None:
            self._ungrouped.setVisible("root" in matched)
        # 子分栏在父分栏之后插入，反向遍历一次即可覆盖任意深度。
        for key in reversed(self._group_headers):
            if key not in matched:
                continue
            parent = self._group_headers[key].parent_key
            if parent:
                matched.add(parent)
        for key, header in self._group_headers.items():
            header.setVisible(key in matched)
            self._show_group(key)

        has_reminders = False
        for chip in self._chips:
            visible = matches(chip.item)
            chip.setVisible(visible)
            has_reminders |= visible
        self.reminder_panel.setVisible(has_reminders)
        self._hint.setText(tr("没有匹配的事项") if query else
                           tr("暂无事项\n\n点击上方「来活了」快速记录工作或添加循环任务"))
        self._hint.setVisible(not matched and not has_reminders)
        self.content_lay.activate()
        self._schedule_index()
        if not rebuilt:
            self._fit_timer.start()

    # ---------------- 滚动分栏
    def _clear_sticky(self):
        self._header_keys.clear()
        self._header_offsets.clear()
        self._sticky_key = None
        self.sticky.hide()

    def _schedule_index(self):
        # 等布局稳定后合并更新，滚动期间不扫描事项。
        self._layout_timer.start()

    def _index_headers(self):
        bar = self.scroll.verticalScrollBar()
        if self._pending_scroll is not None:
            bar.setValue(self._pending_scroll)
            self._pending_scroll = None
        if self._moved_group is not None:
            moved = self._group_headers.get(self._moved_group)
            self._moved_group = None
            if moved and moved.isVisibleTo(self.content):
                # 目标分栏展开后可能很长，松手后仍让被拖动的标题留在视口内。
                top = moved.mapTo(self.content, QPoint()).y()
                if top < bar.value() or top + moved.height() > bar.value() + self.scroll.viewport().height():
                    bar.setValue(max(0, top - moved.height()))
        if not bar.maximum() or not self.scroll.isVisible():
            self._clear_sticky()
            return
        self._header_keys = []
        self._header_offsets = []
        for key, header in self._group_headers.items():
            if header.isVisibleTo(self.content):
                self._header_keys.append(key)
                self._header_offsets.append(header.mapTo(self.content, QPoint()).y())
        self._sticky_key = None
        self._update_sticky()

    def _update_sticky(self):
        if self._group_press and self._group_press[0] is self.sticky:
            return
        bar = self.scroll.verticalScrollBar()
        offset = bar.value()
        index = bisect_right(self._header_offsets, offset) - 1
        if offset == 0 or index < 0:
            self.sticky.hide()
            self._sticky_key = None
            return
        key = self._header_keys[index]
        header = self._group_headers[key]
        viewport = self.scroll.viewport()
        height = header.height()
        if header.container.isHidden() or viewport.height() < height + 12:
            self.sticky.hide()
            self._sticky_key = None
            return
        if self._sticky_key != key:
            title = header.breadcrumb
            self.sticky.setToolTip(tr("收起「{group}」").format(group=title))
            # 窄窗口优先保留完整年月，避免把区分月份的末尾文字省略掉。
            font = QFont(header.title.font())
            self.sticky.setIcon(icon("down", self.t["text"]))
            width = max(1, viewport.width() - 38)
            needed = QFontMetrics(font).horizontalAdvance(title)
            if needed > width:
                font.setPointSize(max(8, int(font.pointSizeF() * (width - 6) / needed)))
            self.sticky.setFont(font)
            self.sticky.setText(QFontMetrics(font).elidedText(title, Qt.ElideMiddle, width).replace("&", "&&"))
            self._sticky_key = key
        # 下一个组头从下方将旧标题推出，不遮挡新组头。吸顶条不参与内容布局。
        y = 0
        if index + 1 < len(self._header_offsets):
            y = min(0, self._header_offsets[index + 1] - offset - height)
        self.sticky.setGeometry(0, y, viewport.width(), height)
        self.sticky.raise_()
        self.sticky.show()

    def _fit_height(self):
        if self.app.config.get("window", "compact"):
            # 紧凑模式：竖向固定，按文字换行后的实际高度调整
            fm = self.compact_lbl.fontMetrics()
            w = max(self.compact_bar.width() - 20, 50)
            rect = fm.boundingRect(QRect(0, 0, w, 100000),
                                   Qt.TextWordWrap, self.compact_lbl.text())
            self.setFixedHeight(max(rect.height() + 8, 24))
            return
        scr = self.screen().availableGeometry()
        if self._user_resized:
            # 用户手动调过高度：展开/收起不再重算，仅防止超出屏幕
            if self.height() > max(160, scr.height() - 60):
                self.resize(self.width(), max(160, scr.height() - 60))
            return
        # 内容超高时窗口最多长到屏幕高度-留边，超出部分在内容区滚动查看
        # 按未出现滚动条时可用的宽度算换行。其余区域按实际布局计入，
        # 包括搜索栏、提醒栏、时钟、分隔和边框，避免短列表也少露最后一行。
        self.layout().activate()
        self.main_lay.activate()
        body = self.content.heightForWidth(self.scroll.maximumViewportSize().width())
        if body < 0:
            body = self.content.sizeHint().height()
        need = self.height() - self.scroll.viewport().height() + body
        # 修复：内容超高时窗口最高到屏幕外——窗口底部不超出屏幕底部
        # （窗口顶部在屏幕内时，按窗口位置收紧上限）
        limit = max(160, scr.height() - 60)
        if scr.top() <= self.y() <= scr.bottom():
            limit = max(160, min(limit, scr.bottom() - self.y()))
        self.resize(self.width(), min(max(need, 160), limit))

    # ---------------- 分组与菜单
    def is_group_open(self, key):
        states = self._search_groups if self._query else self.expanded
        return states.get(key, True)

    def _show_group(self, key):
        header = self._group_headers[key]
        header.container.setVisible(not header.isHidden() and self.is_group_open(key))
        header.update()

    def toggle_group(self, key: str | None):
        if key not in self._group_headers:
            return
        # 收起吸顶分栏时，让原始标题留在视口内，方便再次展开。
        if key == self._sticky_key:
            header = self._group_headers[key]
            self.scroll.verticalScrollBar().setValue(header.mapTo(self.content, QPoint()).y())
        # 搜索时临时展开命中分组，不覆盖用户原来的收展记忆。
        states = self._search_groups if self._query else self.expanded
        states[key] = not self.is_group_open(key)
        self._show_group(key)
        if not self._query:
            self._save_groups()
        self._schedule_index()

    def _save_groups(self):
        states = {k: self.expanded[k] for k in self._group_headers}
        self.app.config.set("window", "expanded", states)

    # 标题与吸顶条共用手势。轻点在松开时收展，拖动只操作同一父级。
    def _group_mouse(self, obj, event):
        kind = event.type()
        if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            key = self._sticky_key if obj is self.sticky else obj.key
            if key in self._group_headers:
                self._group_press = (obj, key, global_point(event))
                return True
        if not self._group_press or self._group_press[0] is not obj:
            return False
        if kind in (QEvent.UngrabMouse, QEvent.Hide, QEvent.WindowDeactivate):
            self._cancel_group_drag()
            return False
        if kind not in (QEvent.MouseMove, QEvent.MouseButtonRelease):
            return False
        if kind == QEvent.MouseButtonRelease and event.button() != Qt.LeftButton:
            return False
        _, key, start = self._group_press
        point = global_point(event)
        dragging = self._group_scroll.isActive()
        if not dragging and (point - start).manhattanLength() >= QApplication.startDragDistance():
            dragging = True
            obj.setCursor(Qt.ClosedHandCursor)
            self._drop_line.setStyleSheet(f"background:{self.t['accent']};border-radius:1px;")
            self._group_scroll.start()
        order = self._group_drop(key, point) if dragging else None
        if kind == QEvent.MouseButtonRelease:
            self._cancel_group_drag()
            if order:
                self._save_group_order(key, order)
            elif not dragging and obj.rect().contains(obj.mapFromGlobal(point)):
                self.toggle_group(key)
            else:
                self._update_sticky()
        return True

    def _cancel_group_drag(self):
        if self._group_press:
            self._group_press[0].setCursor(Qt.PointingHandCursor)
            self._group_press = None
            self._group_scroll.stop()
            self._drop_line.hide()

    def _scroll_group_drag(self):
        if not self._group_press:
            return
        view = self.scroll.viewport()
        point = QCursor.pos()
        pos = view.mapFromGlobal(point)
        if not view.rect().contains(pos):
            self._drop_line.hide()
            return
        step = -12 if pos.y() < 24 else 12 if pos.y() >= view.height() - 24 else 0
        if step:
            bar = self.scroll.verticalScrollBar()
            bar.setValue(bar.value() + step)
            self._group_drop(self._group_press[1], point)

    def _group_drop(self, key, point):
        view = self.scroll.viewport()
        pos = view.mapFromGlobal(point)
        self._drop_line.hide()
        if not view.rect().contains(pos):
            return
        source = self._group_headers[key]
        siblings = [h for h in self._group_headers.values() if h.parent_key == source.parent_key]
        visible = [h for h in siblings if not h.isHidden()]
        if len(visible) < 2 or source not in visible:
            return
        first, last = visible[0], visible[-1]
        bottom = last if last.container.isHidden() else last.container
        end = bottom.mapTo(view, QPoint(0, bottom.height())).y()
        if pos.y() < first.mapTo(view, QPoint()).y() - 4 or (source.parent_key and pos.y() > end + 4):
            return
        old = visible.index(source)
        visible.remove(source)
        dst = next((i for i, h in enumerate(visible)
                    if pos.y() < h.mapTo(view, h.rect().center()).y() + int(i < old)), len(visible))
        if old == dst:
            return
        boundary = visible[dst].mapTo(view, QPoint()).y() if dst < len(visible) else end
        x = first.mapTo(view, QPoint()).x()
        self._drop_line.setGeometry(x, max(0, min(view.height() - 3, boundary - 2)),
                                    view.width() - x, 3)
        self._drop_line.show()
        self._drop_line.raise_()
        visible.insert(dst, source)
        # 搜索隐藏的分栏保留原来的槽位。
        ordered = iter(visible)
        return [h.key if h.isHidden() else next(ordered).key for h in siblings]

    def _save_group_setting(self, field, key, value):
        config = self.app.config
        window = config.get("window")
        old = window.get(field)
        updated = dict(old) if isinstance(old, dict) else {}
        if value is None:
            updated.pop(key, None)
        else:
            updated[key] = value
        window[field] = updated
        if not config.save():
            if old is None:
                window.pop(field)
            else:
                window[field] = old
            Toast.show_text(tr("保存失败，原数据未改动。请检查磁盘空间和写入权限后重试。"))
            self._update_sticky()
            return False
        return True

    def _save_group_order(self, key, order):
        parent = self._group_headers[key].parent_key or "root"
        if not self._save_group_setting("group_order", parent, order):
            return
        self._pending_scroll = self.scroll.verticalScrollBar().value()
        self._moved_group = key
        self.refresh(fit=False)

    def _rename_group(self, key, reset=False):
        header = self._group_headers.get(key)
        if not header:
            return
        name = ""
        if not reset:
            name, ok = InputDialog.get_text(
                self, self.t, tr("自定义分栏名称"),
                tr("仅修改显示名称，留空恢复默认名称。"), text=header.full_title)
            if not ok or key not in self._group_headers:
                return
            name = name.strip()
        if not name or name == header.default_title:
            name = None
        if not self._save_group_setting("group_names", key, name):
            return
        # 父级在前，逐层更新路径，不重建事项或重置滚动位置。
        changed = {key}
        for h in self._group_headers.values():
            if h.key == key or h.parent_key in changed:
                h.update_title()
                changed.add(h.key)
        self._sticky_key = None
        self._update_sticky()

    def set_all_groups(self, expanded):
        """全部操作包括搜索暂时隐藏的分组，更新一次配置，不重建事项。"""
        if not self._group_headers:
            return
        self.setUpdatesEnabled(False)
        try:
            for key in self._group_headers:
                self.expanded[key] = expanded
                if self._query:
                    self._search_groups[key] = expanded
                self._show_group(key)
            self._save_groups()
            self._before_search = 0
            self._pending_scroll = 0
            self.scroll.verticalScrollBar().setValue(0)
            self._schedule_index()
        finally:
            self.setUpdatesEnabled(True)

    def add_group_actions(self, menu):
        if not menu.isEmpty():
            menu.addSeparator()
        for expanded, text in ((False, tr("全部收起")), (True, tr("全部展开"))):
            name = "expand" if expanded else "collapse"
            action = menu.addAction(icon(name, self.t["text"]), text)
            action.setEnabled(bool(self._group_headers))
            action.triggered.connect(lambda checked=False, state=expanded: self.set_all_groups(state))

    def contextMenuEvent(self, event):
        self.show_group_menu(event.globalPos())

    def show_group_menu(self, global_pos, key=None):
        if self.app.config.get("window", "compact"):
            return
        menu = styled_menu(self)
        if key == "reminder":
            menu.addAction(icon("bell", self.t["text"]), tr("添加提醒")).triggered.connect(
                lambda: self.app.add_reminder())
        if key in self._group_headers:
            header = self._group_headers[key]
            special = {"recur": ("repeat", "添加循环任务"), "link": ("link", "添加网址直达"),
                       "program": ("play", "添加程序直达")}
            if key in special:
                symbol, text = special[key]
                menu.addAction(icon(symbol, self.t["text"]), tr(text)).triggered.connect(
                    lambda: self.app.add_item(key))
            else:
                parts = header.parts
                for kind, symbol, text in (("todo", "plus", "在这里开始新工作"),
                                           ("record", "clock", "登记以往工作（选择时间）"),
                                           ("import", "folder", "批量导入项目…")):
                    menu.addAction(icon(symbol, self.t["text"]), tr(text)).triggered.connect(
                        lambda checked=False, action=kind: self.app.create_in_group(parts, action))
            menu.addSeparator()
            label = tr("收起此分栏") if self.is_group_open(key) else tr("展开此分栏")
            name = "down" if self.is_group_open(key) else "right"
            menu.addAction(icon(name, self.t["text"]), label).triggered.connect(lambda: self.toggle_group(key))
            menu.addAction(icon("edit", self.t["text"]), tr("自定义分栏名称")).triggered.connect(
                lambda: self._rename_group(key))
            if header.full_title != header.default_title:
                menu.addAction(icon("undo", self.t["text"]), tr("恢复默认分栏名称")).triggered.connect(
                    lambda: self._rename_group(key, reset=True))
        self.add_group_actions(menu)
        run_qt(menu, global_pos)
        menu.deleteLater()

    def _manual_sorted(self, items):
        """已手动拖拽排序的按 order 在前，未排序的保持原时间序在后。"""
        ordered = [i for i in items if (i.get("order") or 0) > 0]
        rest = [i for i in items if not (i.get("order") or 0) > 0]
        ordered.sort(key=lambda i: i.get("order", 0))
        return ordered + rest

    def _sorted_items(self, items, is_recur):
        if is_recur:
            # 长期任务无下一次提醒：排到循环任务末尾
            return sorted(items, key=lambda i: core.dt_str(
                core.next_occur(i, core.now())
                or datetime(9999, 1, 1)))
        todos = sorted((i for i in items if i["type"] == "todo"),
                       key=lambda i: (i.get("done", False), i.get("order", 0)))
        records = sorted((i for i in items if i["type"] == "record"),
                         key=core.archive_time, reverse=True)
        others = sorted((i for i in items if i["type"] not in ("todo", "record")),
                        key=lambda i: i.get("created", ""), reverse=True)
        return todos + records + others

    # ---------------- 拖拽排序
    def _drag_start(self, row):
        if self.app.config.get("window", "locked"):
            return
        self._drag_row = row
        self._insert_at = None
        self._drag_style = row.styleSheet()
        name = row.objectName() or "ItemRow"
        row.setStyleSheet(
            f"#{name}{{background-color:{theme_mod.rgba(self.t['accent'],60)};"
            f"border-radius:8px;}}")

    def _drag_move(self, gpos):
        if not self._drag_row:
            return
        key = self._drag_row.group_key
        container = self._find_group_container(key)
        if not container:
            return
        lay = self.reminder_lay if key == "reminder" else container.layout()
        rows = self._chips if key == "reminder" else (
            r for r in self._rows if r.group_key == key)
        insert_at = 0
        pos = container.mapFromGlobal(gpos)
        for r in rows:
            if not r.isHidden() and pos.y() < r.y() + r.height() // 2:
                break
            insert_at += 1
        if insert_at == self._insert_at:
            return
        # 指示条
        if self._indicator is None:
            self._indicator = QFrame(fixedHeight=3)
            self._indicator.setStyleSheet(
                f"background-color:{self.t['accent']};border-radius:1px;")
        else:
            lay.removeWidget(self._indicator)
        lay.insertWidget(insert_at, self._indicator)
        self._indicator.show()
        self._insert_at = insert_at

    def _drag_end(self):
        row = self._drag_row
        self._drag_row = None
        if self._indicator:
            self._indicator.setParent(None)
            self._indicator.deleteLater()
            self._indicator = None
        if not row:
            return
        row.setStyleSheet(self._drag_style)
        dst, self._insert_at = self._insert_at, None
        if dst is None:
            return
        key = row.group_key
        container = self._find_group_container(key)
        if not container:
            return
        lay = self.reminder_lay if key == "reminder" else container.layout()
        rows = [lay.itemAt(i).widget() for i in range(lay.count())
                if isinstance(lay.itemAt(i).widget(), (ItemRow, ReminderChip))]
        # 筛选时只重排可见的同类行，隐藏行保留各自的位置。
        def sortable(r):
            return r.item["type"] == row.item["type"] and not (
                r.item["type"] == "todo" and r.item.get("done"))

        group = [r for r in rows if sortable(r)]
        visible = [r for r in group if not r.isHidden()]
        if row not in visible:
            return
        src = visible.index(row)
        target = sum(sortable(r) and not r.isHidden() for r in rows[:dst])
        if src < target:
            target -= 1
        if src == target:
            return
        visible.insert(target, visible.pop(src))
        ordered = iter(visible)
        result = [r if r.isHidden() else next(ordered) for r in group]
        old = [r.item.get("order", 0) for r in result]
        for n, r in enumerate(result, start=1):
            r.item["order"] = n * 10
        if not self.app.store.save():
            for r, previous in zip(result, old):
                r.item["order"] = previous
            Toast.show_text(tr("保存失败，原数据未改动。请检查磁盘空间和写入权限后重试。"))
            return

        # 同组可排序行连续排列。普通拖动只移动一个控件，搜索时保留隐藏行的槽位。
        tracked = self._chips if key == "reminder" else self._rows
        start = tracked.index(group[0])
        tracked[start:start + len(group)] = result
        offset = rows.index(group[0])
        if len(group) == len(visible):
            lay.removeWidget(row)
            lay.insertWidget(offset + target, row)
        else:
            moved = [(i, r) for i, r in enumerate(result) if r is not group[i]]
            for _, r in moved:
                lay.removeWidget(r)
            for i, r in moved:
                lay.insertWidget(offset + i, r)
        self._schedule_index()
        core.log.info(f"手动排序: {row.item['title']} -> 第{target + 1}位")

    def _find_group_container(self, key):
        if key == "root":
            return self._ungrouped
        if key == "reminder":
            return self.reminder_panel
        header = self._group_headers.get(key)
        return header.container if header else None

    # ---------------- 窗口拖动（标题栏区域）
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and local_y(e) < 34 \
                and not self.app.config.get("window", "locked") \
                and not self.search.hasFocus():
            self._move_pos = global_point(e) - self.pos()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._move_pos is not None and e.buttons() & Qt.LeftButton:
            self.move(global_point(e) - self._move_pos)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._move_pos is not None:
            self._move_pos = None
            self.save_geometry()
        super().mouseReleaseEvent(e)

    def closeEvent(self, e):
        # 关闭按钮不退出，仅隐藏（托盘长期驻留）
        e.ignore()
        self.hide()


