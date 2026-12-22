# -*- coding: utf-8 -*-
"""核心模块：路径、配置、数据存储、日志、开机自启、文件夹规则、导入导出、循环任务计算。
所有数据均保存在程序目录内，完全本地离线。"""
from __future__ import annotations

import calendar
import base64
import csv
import hashlib
import json
import logging
import os
import re
import shutil
import stat
import sys
import tempfile
import traceback
import uuid
import webbrowser
import winreg
from copy import deepcopy
from datetime import datetime, timedelta
from folder_safety import SHORTCUT_TYPES, path_key, removable_folders

# ---------------------------------------------------------------- 路径
if getattr(sys, "frozen", False):
    # 打包后：可写目录 = exe 所在目录；资源目录 = 打包内只读目录
    ROOT = os.path.dirname(sys.executable)
    RES_DIR = os.path.join(getattr(sys, "_MEIPASS", ROOT), "resources")
else:
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    RES_DIR = os.path.join(ROOT, "resources")
DATA_DIR = os.path.join(ROOT, "data")
LOG_DIR = os.path.join(ROOT, "logs")
EXPORT_DIR = os.path.join(ROOT, "导出")
DEFAULT_BASE_FOLDER = os.path.join(ROOT, "工作文件夹")
CONFIG_PATH = os.path.join(ROOT, "config.json")
DATA_PATH = os.path.join(DATA_DIR, "data.json")
THEME_ASSET_DIR = os.path.join(DATA_DIR, "theme_assets")
ICON_PATH = os.path.join(RES_DIR, "icon.jpg")
LOGO_PATH = os.path.join(RES_DIR, "logo.png")
VBS_PATH = os.path.join(ROOT, "ZhaxxxxxxQAQ.vbs")
APP_NAME = "ZhaxxxxxxQAQ"
APP_VERSION = "1.4.1"
RUN_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

# 托盘图标：优先用户桌面上的 图标.png（按当前用户主目录推导，不硬编码个人路径），
# 不存在（如他人机器）则用打包内图标
_USER_DESKTOP = os.path.join(os.path.expanduser("~"), "Desktop")
TRAY_ICON_PATH = os.path.join(_USER_DESKTOP, "图标.png")
if not os.path.exists(TRAY_ICON_PATH):
    TRAY_ICON_PATH = os.path.join(RES_DIR, "tray.png")

# 打赏码：优先用户桌面 赞赏码.png，删除后回退到打包内资源
DONATION_IMG = os.path.join(_USER_DESKTOP, "赞赏码.png")
if not os.path.exists(DONATION_IMG):
    DONATION_IMG = os.path.join(RES_DIR, "donation.png")

for _d in (DATA_DIR, LOG_DIR, EXPORT_DIR, DEFAULT_BASE_FOLDER, RES_DIR,
           THEME_ASSET_DIR):
    os.makedirs(_d, exist_ok=True)

FMT = "%Y-%m-%d %H:%M"          # 精确到分钟


def save_theme_image(path: str) -> str:
    """将用户选择的背景图复制到应用数据目录，返回内嵌副本路径。"""
    if not path or not os.path.isfile(path):
        return ""
    try:
        ext = os.path.splitext(path)[1].lower() or ".png"
        digest = hashlib.sha256(os.path.abspath(path).encode("utf-8")).hexdigest()[:16]
        target = os.path.join(THEME_ASSET_DIR, digest + ext)
        if os.path.abspath(path) != os.path.abspath(target):
            shutil.copy2(path, target)
        return target
    except OSError:
        log.error("保存主题图片失败:\n" + traceback.format_exc())
        return ""


def save_theme_image_data(data: str, name: str = "background.png") -> str:
    """将主题导入的 base64 图片写入应用数据目录。"""
    try:
        raw = base64.b64decode(data)
        ext = os.path.splitext(name)[1].lower() or ".png"
        digest = hashlib.sha256(raw).hexdigest()[:16]
        target = os.path.join(THEME_ASSET_DIR, digest + ext)
        with open(target, "wb") as f:
            f.write(raw)
        return target
    except (ValueError, OSError):
        log.error("导入主题图片失败:\n" + traceback.format_exc())
        return ""


def _collect_image_refs(config_data) -> set:
    """收集所有主题配置中仍在引用的图片路径。"""
    refs = set()

    def walk(value):
        if isinstance(value, dict):
            for k, item in value.items():
                if k in ("image", "bg_image") and isinstance(item, str) and item:
                    refs.add(os.path.abspath(item))
                else:
                    walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    for key in ("theme", "theme_settings", "compact_style", "saved_themes"):
        walk(config_data.get(key))
    return refs


def theme_assets_size() -> int:
    """主题图片缓存目录总字节数。"""
    total = 0
    for f in os.listdir(THEME_ASSET_DIR):
        p = os.path.join(THEME_ASSET_DIR, f)
        if os.path.isfile(p):
            try:
                total += os.path.getsize(p)
            except OSError:
                pass
    return total


def clean_theme_assets(config_data) -> int:
    """删除未被任何主题配置引用的图片缓存，返回删除数量。"""
    refs = _collect_image_refs(config_data)
    removed = 0
    for f in os.listdir(THEME_ASSET_DIR):
        p = os.path.join(THEME_ASSET_DIR, f)
        if os.path.isfile(p) and os.path.abspath(p) not in refs:
            try:
                os.remove(p)
                removed += 1
            except OSError:
                pass
    return removed


def remove_theme_image_if_unused(path, config_data):
    """删除单张图片缓存（未被任何配置引用时）。"""
    if not path or not os.path.isfile(path):
        return
    if os.path.abspath(path) not in _collect_image_refs(config_data):
        try:
            os.remove(path)
        except OSError:
            pass


def now() -> datetime:
    return datetime.now().replace(second=0, microsecond=0)


def dt_str(dt: datetime) -> str:
    return dt.strftime(FMT)


from functools import lru_cache


@lru_cache(maxsize=512)
def _parse_cached(s: str):
    # 兼容 ISO 风格（T 分隔，如 2026-08-03T15:57），统一按空格格式解析
    if "T" in s:
        s = s.replace("T", " ")
    try:
        return datetime.strptime(s, FMT)
    except (ValueError, TypeError):
        return None


def parse_dt(s: str | None) -> datetime | None:
    """解析时间字符串（带缓存：常驻后台每 tick 高频解析同一批时间）。"""
    if not s:
        return None
    return _parse_cached(s)


# ---------------------------------------------------------------- 日志
def setup_logging() -> logging.Logger:
    logger = logging.getLogger("zhax")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    if logger.handlers:
        return logger
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S")
    # 用户操作 / 运行日志（按天滚动，保留 14 天）
    from logging.handlers import TimedRotatingFileHandler
    h1 = TimedRotatingFileHandler(os.path.join(LOG_DIR, "app.log"), when="midnight",
                                  backupCount=14, encoding="utf-8")
    h1.setLevel(logging.INFO)
    h1.setFormatter(fmt)
    # 错误日志
    h2 = logging.FileHandler(os.path.join(LOG_DIR, "error.log"), encoding="utf-8")
    h2.setLevel(logging.ERROR)
    h2.setFormatter(fmt)
    logger.addHandler(h1)
    logger.addHandler(h2)
    return logger


log = setup_logging()


def install_excepthook():
    def hook(exc_type, exc, tb):
        log.error("未捕获异常:\n" + "".join(traceback.format_exception(exc_type, exc, tb)))
    sys.excepthook = hook


# ---------------------------------------------------------------- 配置
from theme import DEFAULT_THEME, DEFAULT_THEMES, DEFAULT_THEME_SETTINGS  # noqa: E402
from i18n import tr, current_lang  # noqa: E402

# 示例文件夹生成规则（帮助用户理解命名种类与层级用法）
EXAMPLE_FOLDER_RULES = [
    {"name": "财务规则（示例）", "levels": [
        {"template": "财务"},
        {"template": "{Y}年"},
        {"template": "{M}月"},
        {"template": "{name}"},
    ]},
    {"name": "运营规则（示例）", "levels": [
        {"template": "运营"},
        {"template": "{Y}年"},
        {"template": "{M}.{name}"},
    ]},
    {"name": "项目规则（示例）", "levels": [
        {"template": "项目"},
        {"template": "{name}"},
        {"template": "{Y}年"},
    ]},
]

DEFAULT_CONFIG = {
    "language": "en",
    "update": {"check": True, "ignored_version": "", "last_seen_changelog": "", "last_source": ""},
    "theme": {**dict(DEFAULT_THEME),
              "diy_bg": {"enabled": False, "components": {}}},
    "theme_settings": {**dict(DEFAULT_THEME_SETTINGS),
                       "diy_bg": {"enabled": False, "components": {}}},
    "saved_themes": {
        nm: {"theme": dict(t),
             "theme_settings": {k: v for k, v in t.items()
                                if k in DEFAULT_THEME_SETTINGS},
             "compact_style": {}}
        for nm, t in DEFAULT_THEMES.items()
    },
    "window": {"x": None, "y": None, "w": 330, "h": None,
               "locked": False, "topmost": False, "desktop_resident": True, "compact": False,
               "click_through": False, "show_clock": True},
    "base_folder": DEFAULT_BASE_FOLDER,
    "custom_folders": [],
    "folder_rules": {
        "rules": [
            {"name": "默认规则", "levels": [
                {"template": "{Y}年"},
                {"template": "{M}月"},
                {"template": "{Y}.{M}.{D}{name}"},
            ]},
        ] + [dict(r) for r in EXAMPLE_FOLDER_RULES],
    },
    "reminder": {"todo_enabled": True, "todo_advance_minutes": 0, "recur_enabled": True,
                 "remind_enabled": True},
    "offwork": {"enabled": False, "time": "18:00", "format": "min",
                "weekdays_only": True, "template": "距下班 {n}"},
    "compact_style": {
        "name": "紧凑模式主题",
        "bg": "",                 # 背景色（空=跟随桌面主题）
        "bg_alpha": 208,
        "text": "",               # 文字色（空=跟随桌面主题）
        "hover": "",
        "accent": "",
        "radius": 12,
        "font_family": "",        # 空=跟随桌面主题
        "font_size": 0,           # 0=跟随桌面主题
        "components": ["clock", "offwork", "urgent"],
        "diy_bg": {"enabled": False,
                   "components": {"compact": {"color": "", "image": "", "alpha": 100}}},
    },
    "hotkeys": {
        "settings": ["ctrl", "shift", "z", "x"],
        "click_through": ["ctrl", "shift", "z", "p"],
        "custom": {}          # {"quick_record": [...], "quick_todo": [...], ...}
    },
    "autostart": False,   # 默认不开机自启（用户主动勾选才写注册表）
}


def _write_json(path, data, indent):
    """同目录写好再替换，异常时保留原文件。"""
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False,
                dir=os.path.dirname(os.path.abspath(path)), suffix=".tmp") as f:
            tmp = f.name
            json.dump(data, f, ensure_ascii=False, indent=indent)
        os.replace(tmp, path)
        return True
    except (OSError, ValueError, TypeError):
        log.exception("保存 %s 失败", path)
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass
        return False


class Config:
    def __init__(self, path=CONFIG_PATH):
        self.path = path
        self.data = json.loads(json.dumps(DEFAULT_CONFIG))
        self._load_failed = False
        loaded = {}
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8-sig") as f:
                    raw = json.load(f)
                    if not isinstance(raw, dict):
                        raise ValueError("Invalid configuration")
                    loaded = raw
                    self._merge(self.data, loaded)
            except Exception:
                self._load_failed = True
                log.error("读取 config.json 失败:\n" + traceback.format_exc())
        self._migrate(loaded)
        if self._migrate_theme_images():
            self.save()

    def _migrate(self, loaded):
        """旧版本配置升级。"""
        fr = self.data.get("folder_rules")
        if isinstance(fr, dict) and "levels" in fr:
            # v1.1.3 及以前：单条规则（无 rules 键）→ 转为规则列表
            fr["rules"] = [{"name": "默认规则", "levels": fr.pop("levels")}]
        # 预置示例规则（帮助理解文件生成规则）：当前规则中不含示例则补入
        if isinstance(fr, dict) and isinstance(fr.get("rules"), list) \
                and not any("（示例）" in (r.get("name") or "")
                            for r in fr["rules"]):
            fr["rules"].extend([dict(r) for r in EXAMPLE_FOLDER_RULES])
        # DIY 背景并入对应主题字典（v1.3.0beta 及以前：独立存储键）
        for top, dst in (("diy_bg", "theme"), ("diy_bg_settings", "theme_settings")):
            if top in self.data and self.data[top]:
                self.data.setdefault(dst, {})["diy_bg"] = self.data.pop(top)
        # 紧凑模式主题统一为主题字典结构（v1.3.0beta3 及以前：text_color/diy 独立键）
        cs = self.data.get("compact_style") or {}
        if "text_color" in cs and not cs.get("text"):
            cs["text"] = cs.pop("text_color")
        if "diy" in cs:
            old_diy = cs.pop("diy")
            if old_diy:
                db = cs.setdefault("diy_bg", {})
                db["enabled"] = bool(old_diy.get("enabled"))
                if old_diy.get("components"):
                    db.setdefault("components", {})["compact"] = \
                        (old_diy.get("components") or {}).get("compact") or {}
        # 兼容 v1.3.0beta3 中间版：紧凑背景曾存于 theme.diy_bg.components.compact，
        # 只依据原始配置判断，合并后的默认背景始终含有 compact 占位项。
        old = loaded.get("compact_style") or {}
        bg = self.data["theme"].get("diy_bg") or {}
        th_comp = (bg.get("components") or {}).get("compact")
        if th_comp and "diy_bg" not in old and "diy" not in old:
            cs["diy_bg"]["enabled"] = bool(bg.get("enabled"))
            cs["diy_bg"]["components"]["compact"] = dict(th_comp)
        # 主题栏条目统一为三合一结构（v1.3.0beta3 及以前：单主题字典）
        saved = self.data.get("saved_themes")
        if isinstance(saved, dict):
            for nm, entry in saved.items():
                if isinstance(entry, dict) and not any(
                        k in entry for k in ("theme", "theme_settings", "compact_style")):
                    saved[nm] = {"theme": entry}

    def _migrate_theme_images(self):
        """把旧配置中的外部主题图片迁移到应用数据目录。"""
        changed = False

        def walk(value):
            nonlocal changed
            if isinstance(value, dict):
                for key, item in list(value.items()):
                    if key in ("image", "bg_image") and isinstance(item, str) \
                            and item and os.path.isfile(item):
                        # 已在应用数据目录的图片不再迁移（避免重复复制换名）
                        if os.path.abspath(item).startswith(
                                os.path.abspath(THEME_ASSET_DIR)):
                            continue
                        saved = save_theme_image(item)
                        if saved and os.path.abspath(saved) != os.path.abspath(item):
                            value[key] = saved
                            changed = True
                    else:
                        walk(item)
            elif isinstance(value, list):
                for item in value:
                    walk(item)

        for key in ("theme", "theme_settings", "compact_style"):
            walk(self.data.get(key))
        return changed

    def _merge(self, base: dict, extra: dict):
        for k, v in extra.items():
            if isinstance(v, dict) and isinstance(base.get(k), dict):
                self._merge(base[k], v)
            else:
                base[k] = v

    def get(self, *keys, default=None):
        cur = self.data
        for k in keys:
            if not isinstance(cur, dict) or k not in cur:
                return default
            cur = cur[k]
        return cur

    def set(self, *keys_and_value):
        *keys, value = keys_and_value
        cur = self.data
        for k in keys[:-1]:
            cur = cur.setdefault(k, {})
        cur[keys[-1]] = value
        self.save()

    def save(self):
        if self._load_failed:
            log.error("原配置读取失败，已阻止覆盖 config.json")
            return False
        return _write_json(self.path, self.data, indent=2)


# ---------------------------------------------------------------- 数据存储
PRIORITIES = {"high": "高", "mid": "中", "low": "低"}
PERIODS = {"day": "每天", "week": "每周", "month": "每月", "quarter": "每季",
           "year": "每年", "long": "长期"}
TYPE_NAMES = {"record": "工作记录", "todo": "待办事项", "recur": "循环任务",
              "remind": "提醒", "link": "网址直达", "program": "程序直达"}


def type_name(key: str) -> str:
    return tr(TYPE_NAMES.get(key, key))


def priority_name(key: str) -> str:
    return tr(PRIORITIES.get(key, key))


def period_name(key: str) -> str:
    return tr(PERIODS.get(key, key))


def auto_priority(item: dict) -> str:
    """自动优先级：已完成→低；剩余两天以内→高；其他→中。"""
    if not item:
        return "mid"
    if item.get("done"):
        return "low"
    dl = parse_dt(item.get("deadline"))
    if dl is not None and dl - now() <= timedelta(days=2):
        return "high"
    return "mid"


def new_item(item_type: str, title: str, **kw) -> dict:
    it = {
        "id": uuid.uuid4().hex[:12],
        "type": item_type,
        "title": title,
        "created": dt_str(now()),
        "priority": kw.get("priority", "mid"),
        "tags": kw.get("tags", []),
        "folder": kw.get("folder"),
        "folder_source": kw.get("folder_source"),   # generated / imported / manual
        "folder_rule": kw.get("folder_rule"),       # 创建时选用的平行生成规则名
        "order": kw.get("order", 0),
        "deadline": kw.get("deadline"),       # todo 用，ISO 分钟
        "remind_advance": kw.get("remind_advance"),   # todo 提前提醒分钟数
        "remind_time": kw.get("remind_time"),         # remind 用：提醒时间（ISO 分钟）
        "notified_for": kw.get("notified_for"),       # 已触发提醒的时间标记
        "done": kw.get("done", item_type == "record"),
        "recur": kw.get("recur"),             # {"period","time","weekday","monthday","month"}
        "completed_instances": kw.get("completed_instances", []),  # recur 完成时间戳
        "url": kw.get("url"),                 # link 用：直达网址
        "program_path": kw.get("program_path"),
        "program_icon": kw.get("program_icon"),    # 自选图标的 PNG 缩略图，留空使用系统图标
        "bar_color": kw.get("bar_color"),
    }
    return it


def program_path(value: str) -> str:
    """只接受现有的程序文件和快捷方式，不解析命令行或展开快捷方式。"""
    if not isinstance(value, str):
        return ""
    path = os.path.normpath(value.strip().strip('"'))
    if (not os.path.isabs(path) or os.path.splitext(path)[1].lower() not in (".exe", ".lnk")
            or not os.path.isfile(path)):
        return ""
    return path


def _start_exe(path, cwd):
    if sys.version_info >= (3, 10):
        os.startfile(path, cwd=cwd)
        return
    # Python 3.8 的 startfile 不接受 cwd。直接调用同一个 Windows API，
    # 避免切换整个应用的工作目录，也不把文件路径拼成命令行。
    import ctypes
    from ctypes import wintypes
    execute = ctypes.WinDLL("shell32").ShellExecuteW
    execute.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR,
                        wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_int]
    execute.restype = ctypes.c_ssize_t
    result = execute(None, "open", path, None, cwd, 1)
    if result <= 32:
        raise OSError(result, "ShellExecuteW failed", path)


def open_program(value: str) -> bool:
    path = program_path(value)
    if not path:
        return False
    try:
        if path.lower().endswith(".lnk"):
            os.startfile(path)  # 让 Windows 使用快捷方式自己的参数和起始位置。
        else:
            _start_exe(path, cwd=os.path.dirname(path))
        return True
    except OSError:
        log.exception("程序启动失败 %s", path)
        return False


def open_url(url: str):
    """打开网址直达：无协议前缀自动补 https。"""
    u = (url or "").strip()
    if not u:
        return
    if "://" not in u:
        u = "https://" + u
    try:
        webbrowser.open(u)
    except Exception:
        log.error(f"打开网址失败 {u}:\n" + traceback.format_exc())


class DataStore:
    def __init__(self, path=DATA_PATH):
        self.path = path
        self.items: list[dict] = []
        self.load()

    def load(self):
        self._load_failed = False
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8-sig") as f:
                    items = json.load(f)["items"]
                if not isinstance(items, list):
                    raise ValueError("Invalid items")
                self.items = items
            except Exception:
                self._load_failed = True
                log.error("读取 data.json 失败:\n" + traceback.format_exc())

    def _write(self, items):
        if self._load_failed:
            log.error("原数据文件读取失败，已阻止覆盖 data.json")
            return False
        return _write_json(self.path, {"items": items}, indent=1)

    def save(self):
        return self._write(self.items)

    def reclassify(self, changes):
        """只更新归档信息。写入成功后再同步已打开窗口引用的原对象。"""
        if not changes or any(it["type"] not in ("record", "todo") for it, _ in changes):
            return False
        return self._commit_edits({id(it): dict(it, filing=filing) for it, filing in changes})

    def _commit_edits(self, edits, added=()):
        """一次写入后就地同步原对象，保留编辑窗口和提醒队列的引用。"""
        if not edits.keys() <= {id(i) for i in self.items}:
            return False
        updated = [edits.get(id(i), i) for i in self.items]
        updated.extend(added)
        if not self._write(updated):
            return False
        replaced = []
        for item in self.items:
            if id(item) in edits:
                replaced.append(item.copy())
                item.clear()
                item.update(edits[id(item)])
        self.items.extend(added)
        self._remove_unused_copies(replaced)
        return True

    def replace_items(self, items: list[dict]) -> bool:
        """批量变更先一次性写入磁盘，成功后再更新内存。"""
        if not self._write(items):
            return False
        previous = self.items
        self.items = items
        self._remove_unused_copies(previous)
        return True

    def shortcut_copy(self, item):
        """数据中只保存随机文件名，便携版移动整个 data 后仍可用。"""
        name = item.get("program_copy")
        if (item.get("type") != "program" or not isinstance(name, str)
                or not re.fullmatch(r"[0-9a-f]{32}\.lnk", name)):
            return ""
        return os.path.join(os.path.dirname(self.path), "program_shortcuts", name)

    def program_target(self, item):
        copy = self.shortcut_copy(item)
        return copy if copy and os.path.isfile(copy) else item.get("program_path") or ""

    def _remove_unused_copies(self, previous):
        paths = {self.shortcut_copy(i) for i in previous if i.get("program_copy")}
        paths.discard("")
        if not paths:
            return
        paths.difference_update(self.shortcut_copy(i) for i in self.items)
        sources = {path_key(i["program_path"]) for i in self.items if i.get("program_path")}
        for path in paths:
            try:
                folder = os.path.dirname(path)
                if (path_key(path) not in sources and os.path.isfile(path)
                        and not os.lstat(folder).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                    os.remove(path)
            except OSError:
                log.exception("无法清理快捷方式副本 %s", path)

    def save_programs(self, changes, refresh=False):
        """一次提交 [(原事项或 None, 新字段)]。失败时仅移除本次创建的文件。"""
        known = {path_key(i["program_path"]) for i in self.items
                 if i.get("type") == "program" and i.get("program_path")}
        edits, added, created = {}, [], []
        try:
            for old, fields in changes:
                draft = {**(old or {}), **fields}
                source = draft["program_path"]
                key = path_key(source)
                if old is None:
                    if key in known:
                        raise ValueError("Duplicate program")
                    known.add(key)
                    added.append(draft)
                else:
                    edits[id(old)] = draft
                copy = self.shortcut_copy(old or {})
                if (not refresh and copy and os.path.isfile(copy)
                        and source == old.get("program_path")):
                    continue
                if not program_path(source):
                    raise ValueError("Unavailable program")
                draft.pop("program_copy", None)
                if source.lower().endswith(".lnk"):
                    draft["program_copy"] = uuid.uuid4().hex + ".lnk"
                    target = self.shortcut_copy(draft)
                    folder = os.path.dirname(target)
                    os.makedirs(folder, exist_ok=True)
                    if os.lstat(folder).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        raise OSError("Invalid shortcut directory")
                    with open(source, "rb") as src, open(target, "xb") as dst:
                        created.append(draft)
                        shutil.copyfileobj(src, dst)
            if not self._commit_edits(edits, added):
                raise OSError("Cannot save programs")
        except (OSError, ValueError):
            log.exception("保存程序直达失败")
            self._remove_unused_copies(created)
            return False
        return True

    def add(self, item: dict):
        if not self.replace_items(self.items + [item]):
            return False
        log.info(f"添加{TYPE_NAMES.get(item['type'], item['type'])}: {item['title']}")
        return True

    def update(self, item: dict):
        self.save()
        log.info(f"修改事项: {item['title']}")

    def delete(self, ids: list[str]) -> bool:
        removed = set(ids)
        if not self.replace_items([i for i in self.items if i["id"] not in removed]):
            return False
        log.info(f"删除 {len(ids)} 条事项")
        return True

    def find(self, item_id: str) -> dict | None:
        for i in self.items:
            if i["id"] == item_id:
                return i
        return None

    def all_tags(self) -> list[str]:
        tags = set()
        for i in self.items:
            tags.update(i.get("tags", []))
        return sorted(tags)

    def next_order(self) -> int:
        orders = [i.get("order", 0) for i in self.items if i["type"] == "todo"]
        return (max(orders) + 1) if orders else 0


# ---------------------------------------------------------------- 循环任务时间计算
def parse_hm(s: str | None, default=(9, 0)) -> tuple[int, int]:
    """解析 "HH:MM" → (时, 分)，失败返回 default。"""
    try:
        hh, mm = map(int, str(s or "").split(":"))
        if 0 <= hh < 24 and 0 <= mm < 60:
            return hh, mm
    except ValueError:
        pass
    return default


def _at(d, hh, mm) -> datetime:
    return datetime(d.year, d.month, d.day, hh, mm)


def next_occur(item: dict, after: datetime) -> datetime | None:
    """下一次提醒时间（严格晚于 after）；长期任务无循环，返回 None。"""
    r = item.get("recur") or {}
    period = r.get("period", "day")
    if period == "long":
        return None
    hh, mm = parse_hm(r.get("time"))
    created = parse_dt(item.get("created")) or now()
    if period == "day":
        cand = _at(after, hh, mm)
        if cand <= after:
            cand += timedelta(days=1)
        return cand
    if period == "week":
        wd = r.get("weekday", created.weekday())
        delta = (wd - after.weekday()) % 7
        cand = _at(after + timedelta(days=delta), hh, mm)
        if cand <= after:
            cand += timedelta(days=7)
        return cand
    if period in ("month", "quarter"):
        md = int(r.get("monthday", created.day))
        base_m = int(r.get("month", created.month))
        y, m = after.year, after.month
        for _ in range(300):
            if period == "month" or (m - base_m) % 3 == 0:
                day = min(md, calendar.monthrange(y, m)[1])
                cand = datetime(y, m, day, hh, mm)
                if cand > after:
                    return cand
            m += 1
            if m > 12:
                m, y = 1, y + 1
        return after + timedelta(days=365)
    # year
    md = int(r.get("monthday", created.day))
    base_m = int(r.get("month", created.month))
    y = after.year
    for _ in range(120):
        day = min(md, calendar.monthrange(y, base_m)[1])
        cand = datetime(y, base_m, day, hh, mm)
        if cand > after:
            return cand
        y += 1
    return after + timedelta(days=365)


def prev_occur(item: dict, before: datetime) -> datetime | None:
    """最近一次的应提醒时间（<= before 且 >= 创建时间），无则 None。
    从 before 逆向定位，无需从创建日起逐次前推。"""
    created = parse_dt(item.get("created")) or before
    if before < created:
        return None
    r = item.get("recur") or {}
    period = r.get("period", "day")
    if period == "long":
        return None
    hh, mm = parse_hm(r.get("time"))
    if period == "day":
        cand = _at(before, hh, mm)
        if cand > before:
            cand -= timedelta(days=1)
        return cand if cand >= created else None
    if period == "week":
        wd = r.get("weekday", created.weekday())
        cand = _at(before - timedelta(days=(before.weekday() - wd) % 7), hh, mm)
        if cand > before:
            cand -= timedelta(days=7)
        return cand if cand >= created else None
    # month / quarter / year：逐月向前找（最多 40 年）
    md = int(r.get("monthday", created.day))
    base_m = int(r.get("month", created.month))
    y, m = before.year, before.month
    for _ in range(480):
        if (y, m) < (created.year, created.month):
            return None
        if period == "month" or \
                (period == "quarter" and (m - base_m) % 3 == 0) or \
                (period == "year" and m == base_m):
            day = min(md, calendar.monthrange(y, m)[1])
            cand = datetime(y, m, day, hh, mm)
            if cand <= before:
                return cand if cand >= created else None
        m -= 1
        if m < 1:
            m, y = 12, y - 1
    return None


def pending_instance(item: dict, t: datetime | None = None) -> str | None:
    """当前待完成的循环实例（应提醒时间 ISO），无则 None。"""
    t = t or now()
    last = prev_occur(item, t)
    if last is None:
        return None
    iso = dt_str(last)
    if iso in item.get("completed_instances", []):
        return None
    return iso


def recur_desc(item: dict) -> str:
    r = item.get("recur") or {}
    period = r.get("period", "day")
    if period == "long":
        return tr("长期")
    t = r.get("time", "09:00")
    en = current_lang() == "en"
    if period == "week":
        wd = r.get("weekday", 0)
        name = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[wd] if en \
            else ("一", "二", "三", "四", "五", "六", "日")[wd]
        return tr("每周{wd} {t}").replace("{wd}", name).replace("{t}", t)
    if period in ("month", "quarter"):
        d = r.get("monthday", 1)
        key = "每季 {d}日 {t}" if period == "quarter" else "每月 {d}日 {t}"
        return tr(key).replace("{d}", str(d)).replace("{t}", t)
    if period == "year":
        m, d = r.get("month", 1), r.get("monthday", 1)
        return tr("每年 {m}月{d}日 {t}").replace("{m}", str(m)) \
            .replace("{d}", str(d)).replace("{t}", t)
    return tr("每天 {t}").replace("{t}", t)


# ---------------------------------------------------------------- 文件夹规则
_INVALID = re.compile(r'[\\/:*?"<>|]')


def sanitize_name(name: str) -> str:
    s = _INVALID.sub("_", name).strip().strip(".")
    return s[:60] if s else "未命名"


def unique_path(path: str) -> str:
    """若文件夹已存在则追加序号 (2)(3)..."""
    if not os.path.exists(path):
        return path
    n = 2
    while os.path.exists(f"{path}({n})"):
        n += 1
    return f"{path}({n})"


def item_date(item: dict):
    """新工作保留归档日期，旧记录仍按原创建时间归档。"""
    if item.get("filing"):
        return datetime.strptime(item["filing"]["date"], "%Y-%m-%d").date()
    return (parse_dt(item.get("created")) or now()).date()


def archive_time(item):
    """归档顺序独立于原始创建时间。旧记录沿用创建时刻。"""
    filing = item.get("filing") or {}
    created = item.get("created") or ""
    if not filing:
        return created
    clock = filing.get("time") or created[11:16] or "00:00"
    return filing["date"] + " " + clock


def delete_folders(folders):
    for folder in folders:
        try:
            shutil.rmtree(folder)
            log.info(f"删除文件夹: {folder}")
        except OSError:
            log.exception("删除文件夹失败 %s", folder)


def custom_folder_path(base_folder: str, name: str) -> str:
    """自定义子文件夹的完整路径（命名完全由用户定义）。"""
    return os.path.join(base_folder, sanitize_name(name))


def ensure_custom_folder(base_folder: str, name: str) -> str:
    path = custom_folder_path(base_folder, name)
    os.makedirs(path, exist_ok=True)
    return path


# 默认文件夹生成规则：父目录 → 年份 → 月份 → 项目（Y.M.D项目名）
DEFAULT_FOLDER_RULES = [
    {"template": "{Y}年"},
    {"template": "{M}月"},
    {"template": "{Y}.{M}.{D}{name}"},
]


def folder_rules_list(rules) -> list:
    """规范化文件夹规则配置 → 规则列表（含旧版单规则兼容）。"""
    rules = rules or {}
    lst = rules.get("rules")
    if isinstance(lst, list) and lst:
        return lst
    levels = rules.get("levels") or [dict(t) for t in DEFAULT_FOLDER_RULES]
    return [{"name": "默认规则", "levels": levels}]


def folder_rule_index(rules, name) -> int:
    """按规则名查找规则下标，未找到返回 0。"""
    if name:
        for i, r in enumerate(folder_rules_list(rules)):
            if r.get("name") == name:
                return i
    return 0


def render_folder_template(tpl: str, d, name: str) -> str:
    """把规则模板渲染为实际文件夹名。
    {Y}=年份 {M}=月份 {D}=日 {name}=事项名称。"""
    s = str(tpl or "")
    return (s.replace("{Y}", str(d.year)).replace("{M}", str(d.month))
             .replace("{D}", str(d.day)).replace("{name}", name))


def rule_templates(rule):
    return [level.get("template") or "" for level in rule.get("levels") or DEFAULT_FOLDER_RULES]


def rule_depths(rule):
    """返回当前深度、自动深度和最大深度。项目末级始终显示为行。"""
    templates = rule_templates(rule)
    limit = len(templates) - int("{name}" in templates[-1])
    auto = min(3, next((i for i, tpl in enumerate(templates) if "{name}" in tpl), limit))
    value = rule.get("group_depth")
    return (min(value, limit) if type(value) is int and value >= 0 else auto), auto, limit


def folder_segments(templates, day, title):
    name = sanitize_name(title)
    return [sanitize_name(render_folder_template(t, day, name)) for t in templates]


def make_filing(rule, day, title):
    """分栏用保存时的渲染结果。尚未生成的工作目录也不再依赖可变的规则名。"""
    templates = rule_templates(rule)
    depth = rule_depths(rule)[0]
    return {"date": day.isoformat(), "templates": templates,
            "groups": folder_segments(templates[:depth], day, title)}


def directory_plan(item, rules=None):
    """重新归类只调整显示，即使尚未生成目录，也保留原来的生成规则和日期。"""
    filing = item.get("filing") or {}
    if filing.get("directory"):
        return filing["directory"]
    templates = filing.get("templates")
    if not templates:
        idx = folder_rule_index(rules, item.get("folder_rule"))
        templates = rule_templates(folder_rules_list(rules)[idx])
    return {"templates": templates, "date": item_date(item).isoformat()}


def group_path(item):
    if item.get("filing"):
        return item["filing"]["groups"]
    day = item_date(item)
    return [f"{day.year}年", f"{day.month}月"]


def group_key(parts):
    """保留年月分栏原有的展开状态。文件夹名中的路径分隔符已经被替换。"""
    if len(parts) <= 2 and re.fullmatch(r"[0-9]{4}年", parts[0]):
        year = parts[0][:-1]
        if len(parts) == 1:
            return "y" + year
        if re.fullmatch(r"([1-9]|1[0-2])月", parts[1]):
            return f"m{year}_{int(parts[1][:-1]):02d}"
    return "g:" + "/".join(parts)


def group_default_title(key, title):
    if key.startswith("y"):
        return tr("{y}年").format(y=title[:-1])
    if key.startswith("m"):
        return tr("{m}月").format(m=title[:-1])
    return title


def group_display_title(config, key, default):
    """用原始分栏路径作键。显示名不参与目录生成、分组或排序。"""
    name = config.get("window", "group_names", key) if config else None
    return name if isinstance(name, str) and name.strip() else default


def group_display_path(config, parts):
    names = []
    for i, part in enumerate(parts):
        key = group_key(parts[:i + 1])
        names.append(group_display_title(config, key, group_default_title(key, part)))
    return names


class GroupTarget:
    """从分栏下的项目快照恢复规则和日期，不解析自定义显示名。"""

    def __init__(self, config, items, parts):
        self.parts = list(parts)
        self.config = config
        self.rules = deepcopy(folder_rules_list(config.get("folder_rules")))
        self.index = None
        depth = len(parts)
        # 优先选择生成过此分栏的现行规则，再回退到项目保存的原规则。
        candidates = []
        for item in items:
            if item["type"] not in ("todo", "record"):
                continue
            groups = group_path(item)
            if groups[:depth] != self.parts:
                continue
            saved = item.get("filing")
            templates = saved["templates"] if saved else rule_templates({})
            candidates.append((item, templates, len(groups)))
        if not candidates:
            raise ValueError("Group no longer exists")
        item, templates, count = candidates[0]
        for sample, levels, size in candidates:
            matches = [i for i, rule in enumerate(self.rules)
                       if rule_templates(rule) == levels and rule_depths(rule)[0] >= depth]
            if matches:
                selected = (sample.get("filing") or {}).get("rule") or sample.get("folder_rule")
                self.index = next((i for i in matches if self.rules[i].get("name") == selected), matches[0])
                item, templates, count = sample, levels, size
                break
        if self.index is None:
            self.index = len(self.rules)
            self.rules.append({"name": tr("原分栏规则（快照）"), "group_depth": count,
                               "levels": [{"template": t} for t in templates]})

        # 只继承点击位置已经确定的年月日。上级分栏中缺少的部分按今天预填。
        original = item_date(item)
        today = now()
        prefix = templates[:depth]
        year = original.year if any("{Y}" in s for s in prefix) else today.year
        month = original.month if any("{M}" in s for s in prefix) else today.month
        day = original.day if any("{D}" in s for s in prefix) else today.day
        self.when = today.replace(year=year, month=month, day=min(day, calendar.monthrange(year, month)[1]))
        # 项目名出现在中间层时，固定已经选定的父目录，末级仍使用新项目名。
        for i, tpl in enumerate(prefix):
            if "{name}" in tpl:
                self.rules[self.index]["levels"][i]["template"] = self.parts[i]

    def contains(self, groups):
        return groups[:len(self.parts)] == self.parts

    def display(self, parts):
        return "  ›  ".join(group_display_path(self.config, parts))


def group_sort_key(label):
    # 日期和含数字的层级按数值倒序，避免 10 月落在 2 月之后。
    return tuple(-int(s) if i % 2 else s.casefold()
                 for i, s in enumerate(re.split(r"([0-9]+)", label)))


def create_bound_folder(item: dict, base_folder: str, rules=None,
                        rule_index: int = 0) -> str:
    """按用户配置的规则逐层生成并创建绑定文件夹路径（平行规则：rule_index 选择第几条）。"""
    name = sanitize_name(item["title"])
    if item["type"] == "recur":
        path = unique_path(os.path.join(base_folder, "循环任务", name))
        os.makedirs(path, exist_ok=True)
        log.info(f"创建工作文件夹: {path}")
        return path
    rules_list = folder_rules_list(rules)
    rule = rules_list[min(max(rule_index, 0), len(rules_list) - 1)]
    plan = directory_plan(item, rules) if item.get("filing") else None
    templates = plan["templates"] if plan else rule_templates(rule)
    day = datetime.strptime(plan["date"], "%Y-%m-%d").date() if plan else item_date(item)
    segs = folder_segments(templates, day, item["title"])
    path = unique_path(os.path.join(base_folder, *segs) if segs else base_folder)
    os.makedirs(path, exist_ok=True)
    log.info(f"创建工作文件夹: {path}")
    return path


def open_folder(path: str):
    try:
        os.startfile(path)
        log.info(f"打开文件夹: {path}")
    except Exception:
        log.error(f"打开文件夹失败 {path}:\n" + traceback.format_exc())


# ---------------------------------------------------------------- 开机自启
def autostart_command() -> str:
    """开机自启命令：打包后直接指向 exe，开发模式用 pythonw 运行 main.py。
    注册表应用名用软件名，图标/名称在任务管理器中正确显示。"""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{pyw}" -X utf8 "{os.path.join(ROOT, "app", "main.py")}"'


def autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_KEY) as k:
            val, _ = winreg.QueryValueEx(k, APP_NAME)
            return APP_NAME in val or "pythonw" in val.lower() \
                or "wscript" in val.lower()
    except OSError:
        return False


def set_autostart(enable: bool):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_KEY, 0,
                            winreg.KEY_SET_VALUE) as k:
            if enable:
                winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ,
                                  autostart_command())
                log.info("已开启开机自启")
            else:
                try:
                    winreg.DeleteValue(k, APP_NAME)
                    log.info("已关闭开机自启")
                except FileNotFoundError:
                    pass
    except OSError:
        log.error("设置开机自启失败:\n" + traceback.format_exc())


# ---------------------------------------------------------------- 导入 / 导出
CSV_FIELDS = ["id", "type", "title", "created", "deadline", "priority", "done",
              "tags", "folder", "folder_rule", "order", "remind_advance",
              "remind_time", "notified_for",
              "recur_period", "recur_time", "recur_weekday", "recur_monthday",
              "recur_month", "completed_instances", "url", "bar_color",
              "program_path", "folder_source", "program_icon", "filing"]


def _item_to_row(it: dict) -> dict:
    r = it.get("recur") or {}
    return {
        "id": it["id"], "type": it["type"], "title": it["title"],
        "created": it.get("created", ""), "deadline": it.get("deadline") or "",
        "priority": it.get("priority", "mid"), "done": int(bool(it.get("done"))),
        "tags": ";".join(it.get("tags", [])), "folder": it.get("folder") or "",
        "folder_rule": it.get("folder_rule") or "",
        "order": it.get("order", 0), "remind_advance": it.get("remind_advance"),
        "remind_time": it.get("remind_time") or "", "notified_for": it.get("notified_for") or "",
        "recur_period": r.get("period", ""), "recur_time": r.get("time", ""),
        "recur_weekday": r.get("weekday", ""), "recur_monthday": r.get("monthday", ""),
        "recur_month": r.get("month", ""),
        "completed_instances": ";".join(it.get("completed_instances", [])),
        "url": it.get("url") or "", "bar_color": it.get("bar_color") or "",
        "program_path": it.get("program_path") or "",
        "program_icon": it.get("program_icon") or "",
        "folder_source": it.get("folder_source") or "",
        "filing": json.dumps(it["filing"], ensure_ascii=False) if it.get("filing") else "",
    }


def _row_to_item(row: dict) -> dict:
    recur = None
    if row.get("recur_period"):
        recur = {"period": row["recur_period"], "time": row.get("recur_time") or "09:00"}
        for k in ("weekday", "monthday", "month"):
            v = row.get(f"recur_{k}")
            if v not in ("", None):
                recur[k] = int(v)
    adv = (row.get("remind_advance") or "").strip()
    return {
        "id": row.get("id") or uuid.uuid4().hex[:12],
        "type": row.get("type") or "record",
        "title": row.get("title") or "未命名",
        "created": row.get("created") or dt_str(now()),
        "deadline": row.get("deadline") or None,
        "priority": row.get("priority") or "mid",
        "done": str(row.get("done", "0")) in ("1", "true", "True"),
        "tags": [t for t in (row.get("tags") or "").split(";") if t],
        "folder": row.get("folder") or None,
        "folder_rule": row.get("folder_rule") or None,
        "order": int(row.get("order") or 0),
        "remind_advance": int(adv) if adv else None,
        "remind_time": row.get("remind_time") or None,
        "notified_for": row.get("notified_for") or None,
        "recur": recur,
        "completed_instances": [t for t in (row.get("completed_instances") or "").split(";") if t],
        "url": row.get("url") or None, "bar_color": row.get("bar_color") or None,
        "program_path": row.get("program_path") or None,
        "program_icon": row.get("program_icon") or None,
        "folder_source": row.get("folder_source") or None,
        **({"filing": json.loads(row["filing"])} if row.get("filing") else {}),
    }


def export_items(items: list[dict], fmt: str = "json") -> str:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    if fmt == "csv":
        path = os.path.join(EXPORT_DIR, f"export_{ts}.csv")
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            w.writeheader()
            for it in items:
                w.writerow(_item_to_row(it))
    else:
        path = os.path.join(EXPORT_DIR, f"export_{ts}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"items": items}, f, ensure_ascii=False, indent=1)
    log.info(f"导出 {len(items)} 条事项到 {path}")
    return path


def _validate_import(it):
    """在写入前检查列表、排序、编辑和定时提醒直接使用的字段。"""
    if (not isinstance(it, dict) or not isinstance(it.get("title"), str)
            or not isinstance(it.get("type"), str) or it["type"] not in TYPE_NAMES):
        raise ValueError("Invalid item")
    for key in ("id", "created", "priority", "folder", "folder_rule", "program_path",
                "program_icon", "url", "bar_color", "deadline", "remind_time", "notified_for"):
        if it.get(key) is not None and not isinstance(it[key], str):
            raise ValueError(f"Invalid {key}")
    for key in ("tags", "completed_instances"):
        values = it.get(key, [])
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise ValueError(f"Invalid {key}")
    filing = it.get("filing")
    if filing is not None:
        if not isinstance(filing, dict) or not isinstance(filing.get("date"), str):
            raise ValueError("Invalid filing")
        datetime.strptime(filing["date"], "%Y-%m-%d")
        if "time" in filing and (not isinstance(filing["time"], str)
                                 or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", filing["time"])):
            raise ValueError("Invalid filing time")
        if "rule" in filing and not isinstance(filing["rule"], str):
            raise ValueError("Invalid filing rule")
        if "directory" in filing:
            plan = filing["directory"]
            if (not isinstance(plan, dict) or not isinstance(plan.get("date"), str)
                    or not isinstance(plan.get("templates"), list) or not plan["templates"]
                    or not all(isinstance(s, str) for s in plan["templates"])):
                raise ValueError("Invalid directory plan")
            datetime.strptime(plan["date"], "%Y-%m-%d")
        for key in ("templates", "groups"):
            parts = filing.get(key)
            if not isinstance(parts, list) or not all(isinstance(p, str) for p in parts):
                raise ValueError(f"Invalid filing {key}")
        if (not filing["templates"] or len(filing["groups"]) > len(filing["templates"])
                or any(not p or len(p) > 60 or _INVALID.search(p) for p in filing["groups"])):
            raise ValueError("Invalid group path")
    for key in ("deadline", "remind_time"):
        if it.get(key) and not parse_dt(it[key]):
            raise ValueError(f"Invalid {key}")
    if type(it.get("order", 0)) is not int:
        raise ValueError("Invalid order")
    advance = it.get("remind_advance")
    if advance is not None and (type(advance) is not int or not -1 <= advance <= 2**31 - 1):
        raise ValueError("Invalid reminder")
    r = it.get("recur")
    if r is not None:
        if (not isinstance(r, dict) or not isinstance(r.get("period", "day"), str)
                or r.get("period", "day") not in PERIODS
                or ("time" in r and parse_hm(r["time"], None) is None)):
            raise ValueError("Invalid recurrence")
        for key, lo, hi in (("weekday", 0, 6), ("month", 1, 12), ("monthday", 1, 31)):
            if key in r and (type(r[key]) is not int or not lo <= r[key] <= hi):
                raise ValueError(f"Invalid {key}")


def import_file(path: str) -> list[dict]:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".csv":
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if "title" not in (reader.fieldnames or ()):
                raise ValueError("Missing title column")
            items = [_row_to_item(r) for r in reader]
    else:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        items = data if isinstance(data, list) else data["items"]
    if not isinstance(items, list):
        raise ValueError("Invalid items")
    for it in items:
        _validate_import(it)
        # 导入文件不能指定本机管理的快捷方式副本。
        it.pop("program_copy", None)
        # 外部文件不能授予本机删除目录的权限。
        if it.get("folder_source") == "generated" or (it.get("folder") and it.get("folder_source") != "imported"):
            it["folder_source"] = "manual"
        if it["type"] in SHORTCUT_TYPES:
            it["folder"] = None
        if not it.get("id"):
            it["id"] = uuid.uuid4().hex[:12]
        if not it.get("created"):
            it["created"] = dt_str(now())
        it.setdefault("completed_instances", [])
        it.setdefault("tags", [])
    return items


def dup_key(it: dict):
    if it.get("type") == "program" and it.get("program_path"):
        return ("program", path_key(it["program_path"]), it.get("title"))
    if it.get("folder_source") == "imported" and it.get("folder"):
        return ("imported", path_key(it["folder"]))
    return (it.get("type"), it.get("title"), it.get("created"))
