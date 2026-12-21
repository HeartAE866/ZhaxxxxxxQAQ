"""到期事件队列。用事项、类型和本次到期时间区分提醒，所有事件共用一个窗口。"""
from __future__ import annotations

from datetime import datetime, timedelta

from qt_compat.QtGui import QCursor, QGuiApplication
from qt_compat.QtWidgets import QSystemTrayIcon

import core
from i18n import tr


def due_event(item, now, prefs):
    """返回当前应提醒的时间和文案，或 None。关闭与稍后只针对该次到期。"""
    kind = item["type"]
    if not prefs.get(f"{kind}_enabled", True):
        return None
    if kind == "recur":
        when = core.pending_instance(item, now)
        if not when or item.get("notified_for") == when:
            return None
        return when, tr("循环任务到时间了（{desc}）").replace("{desc}", core.recur_desc(item))
    if kind not in ("todo", "remind") or item.get("done"):
        return None
    when = item.get("deadline" if kind == "todo" else "remind_time")
    if not when or item.get("notified_for") == when:
        return None
    advance = item.get("remind_advance")
    if advance == -1:
        return None
    if advance is None and kind == "todo":
        advance = prefs.get("todo_advance_minutes", 0)
    target = core.parse_dt(when)
    if not target or target - now > timedelta(minutes=advance or 0):
        return None
    if kind == "remind":
        message = tr("提醒时间到（{time}）").replace("{time}", when)
    elif now >= target:
        message = tr("待办截止时间已到（{deadline}）").replace("{deadline}", when)
    else:
        mins = int((target - now).total_seconds() // 60)
        message = tr("待办将于 {mins} 分钟后截止（{deadline}）").format(
            mins=mins, deadline=when)
    return when, message


class ReminderQueue:
    def __init__(self, app):
        self.app = app
        self.dialog = None
        self.pending = {}
        self.snoozed: dict[tuple, datetime] = {}

    def _events(self, now):
        prefs = self.app.config.get("reminder", default={})
        for item in self.app.store.items:
            if item["type"] not in ("todo", "remind", "recur"):
                continue
            event = due_event(item, now, prefs)
            if event:
                when, message = event
                yield (item["id"], item["type"], when), (item, message)

    def reconcile(self):
        """编辑、完成、删除或修改提醒偏好时，立即清除过期的窗口和稍后状态。"""
        if self.pending or self.snoozed:
            self.check()

    def check(self):
        now = core.now()
        due = dict(self._events(now))
        self.snoozed = {k: until for k, until in self.snoozed.items()
                        if until > now and k in due}
        for key in self.snoozed:
            due.pop(key)
        # 已在展示的事项保持原有顺序，新增项目排在后面。
        waiting = {k: due.pop(k) for k in self.pending if k in due}
        waiting.update(due)
        self.pending = waiting
        self._present()
        if due:
            for item, message in due.values():
                core.log.info(f"提醒: {item['title']} - {message}")
            item, message = next(iter(due.values()))
            summary = (f"{message}\n{item['title']}" if len(due) == 1 else
                       tr("有 {n} 条新提醒").format(n=len(due)))
            self.app.tray.showMessage(f"{core.APP_NAME} {tr('提醒')}", summary,
                                      QSystemTrayIcon.Information, 8000)

    def _present(self):
        if not self.pending:
            if self.dialog is not None:
                dialog, self.dialog = self.dialog, None
                dialog.accept()
                self.app.win.highlight_id = None
                self.app.win.refresh(soft=True)
            return
        key = next(iter(self.pending))
        item, message = self.pending[key]
        first = self.dialog is None
        if first:
            from editor import ReminderDialog
            self.dialog = ReminderDialog(self.app.win, self.app.t)
            self.dialog.action.connect(self._handle)
        d = self.dialog
        if d.set_reminder(key, item["title"], message, len(self.pending)):
            if self.app.win.highlight_id != item["id"]:
                self.app.win.highlight_id = item["id"]
                self.app.win.refresh(soft=True)
            if first:
                d.show()
                screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
                g = screen.availableGeometry()
                d.move(g.right() - d.width() - 20, g.bottom() - d.height() - 20)

    def _handle(self, action, minutes):
        if not self.pending:
            return
        # 弹出后可能已改期、删除或跨入下一周期。只处理用户看到的那一次。
        now = core.now()
        current = dict(self._events(now))
        keys = list(self.pending) if action == "close_all" else [next(iter(self.pending))]
        changed = False
        for key in keys:
            if key not in current:
                continue
            item, _ = current[key]
            if action == "snooze":
                self.snoozed[key] = now + timedelta(minutes=minutes)
                core.log.info(f"稍后提醒({minutes}分钟): {item['title']}")
                continue
            when = key[2]
            if action == "done":
                core.log.info(f"提醒中完成: {item['title']} @ {when}")
                if item["type"] == "recur":
                    item.setdefault("completed_instances", []).append(when)
                else:
                    item["done"] = True
                    if item["type"] == "todo":
                        item["priority"] = core.auto_priority(item)
            item["notified_for"] = when
            changed = True
        if changed:
            self.app.store.save()
        self.check()
        if changed and action == "done":
            self.app.win.refresh()
