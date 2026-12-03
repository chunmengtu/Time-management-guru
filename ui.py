import os
import sys
import datetime
import webbrowser
import threading
if sys.platform == "win32":
    import winreg
else:
    winreg = None

import pytz

from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                               QHBoxLayout, QGridLayout, QLabel, QPushButton, QMenu, QSystemTrayIcon,
                               QDialog, QFormLayout, QComboBox, QTableWidget, QTableWidgetItem,
                               QHeaderView, QMessageBox, QCheckBox, QGroupBox)
from PySide6.QtCore import Qt, QTimer, Signal, QPoint, QRect
from PySide6.QtGui import QFont, QAction, QColor, QPainter, QBrush, QPen, QCursor, QPixmap, QLinearGradient
from PySide6.QtSvg import QSvgRenderer

from core import (APP_NAME, RUN_KEY, DEFAULT_SCHEDULE,
                  load_schedule, load_schedule_raw, save_schedule, ScheduleManager, AppSettings, get_network_time)

CITY_TZS = [
    ("America/Los_Angeles", 34.05, -118.24),
    ("America/Denver", 39.73, -104.99),
    ("America/Chicago", 41.87, -87.62),
    ("America/New_York", 40.71, -74.00),
    ("America/Caracas", 10.48, -66.90),
    ("America/Sao_Paulo", -23.55, -46.63),
    ("America/Buenos_Aires", -34.60, -58.38),
    ("Europe/London", 51.50, -0.12),
    ("Europe/Paris", 48.85, 2.35),
    ("Europe/Berlin", 52.52, 13.40),
    ("Europe/Moscow", 55.75, 37.61),
    ("Africa/Cairo", 30.04, 31.23),
    ("Africa/Johannesburg", -26.20, 28.04),
    ("Asia/Riyadh", 24.71, 46.67),
    ("Asia/Dubai", 25.20, 55.27),
    ("Asia/Tehran", 35.68, 51.38),
    ("Asia/Kolkata", 28.61, 77.20),
    ("Asia/Bangkok", 13.75, 100.50),
    ("Asia/Shanghai", 31.23, 121.47),
    ("Asia/Tokyo", 35.67, 139.65),
    ("Asia/Singapore", 1.35, 103.81),
    ("Australia/Perth", -31.95, 115.86),
    ("Australia/Sydney", -33.86, 151.20),
    ("Pacific/Auckland", -36.84, 174.76),
    ("Pacific/Honolulu", 21.30, -157.85),
    ("America/Anchorage", 61.21, -149.90)
]
CITY_TZ_SET = {tz for tz, _, _ in CITY_TZS}

COMBOBOX_STYLE = """
    QComboBox {
        background-color: #ffffff;
        border: 1px solid #dcdde1;
        border-radius: 6px;
        padding: 5px 8px;
        min-height: 28px;
        color: #2d3436;
    }
    QComboBox:hover {
        border: 1px solid #b2bec3;
    }
    QComboBox:focus {
        border: 1px solid #74b9ff;
        background-color: #f8fcff;
    }
    QComboBox QAbstractItemView {
        border: 1px solid #dcdde1;
        outline: none;
        selection-background-color: #dfe6e9;
        selection-color: #2d3436;
    }
"""

class MapWidget(QWidget):
    timezone_selected = Signal(str)
    _map_cache = {}

    def __init__(self, current_tz):
        super().__init__()
        self.setFixedSize(760, 380)
        self.current_tz = current_tz
        self.display_tz = self._resolve_display_tz(self.current_tz)

    @classmethod
    def _get_map_pixmap(cls, w: int, h: int, dpr: float):
        key = (w, h, round(dpr, 2))
        if key in cls._map_cache:
            return cls._map_cache[key]
        svg_path = os.path.join(os.path.dirname(__file__), "maps", "World_location_map.svg")
        renderer = QSvgRenderer(svg_path)
        if not renderer.isValid():
            cls._map_cache[key] = None
            return None
        pm = QPixmap(int(round(w * dpr)), int(round(h * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(p, QRect(0, 0, w, h))
        p.fillRect(0, 0, w, h, QColor(0, 0, 0, 40))
        p.end()
        cls._map_cache[key] = pm
        return pm
        
    def set_timezone(self, tz):
        self.current_tz = tz
        self.display_tz = self._resolve_display_tz(tz)
        self.update()

    def _utc_offset_minutes(self, tz_name, now_utc):
        try:
            local_dt = now_utc.astimezone(pytz.timezone(tz_name))
            offset = local_dt.utcoffset()
            if offset is None:
                return 0
            return int(offset.total_seconds() // 60)
        except Exception:
            return None

    def _resolve_display_tz(self, tz_name):
        if tz_name in CITY_TZ_SET:
            return tz_name

        now_utc = datetime.datetime.now(datetime.timezone.utc)
        target_offset = self._utc_offset_minutes(tz_name, now_utc)

        region = tz_name.split('/')[0] if '/' in tz_name else ""
        candidates = [item for item in CITY_TZS if item[0].startswith(f"{region}/")] or CITY_TZS
        if target_offset is None:
            return candidates[0][0]

        best_tz = candidates[0][0]
        best_diff = float('inf')
        for candidate_tz, _, _ in candidates:
            candidate_offset = self._utc_offset_minutes(candidate_tz, now_utc)
            if candidate_offset is None:
                continue
            diff = abs(candidate_offset - target_offset)
            if diff < best_diff:
                best_diff = diff
                best_tz = candidate_tz
        return best_tz

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        map_pm = self._get_map_pixmap(w, h, self.devicePixelRatioF())
        if map_pm is not None:
            painter.drawPixmap(0, 0, map_pm)
        else:
            grad = QLinearGradient(0, 0, 0, h)
            grad.setColorAt(0, QColor("#1e272e"))
            grad.setColorAt(1, QColor("#2f3542"))
            painter.fillRect(self.rect(), grad)
            
            painter.setPen(QPen(QColor(255, 255, 255, 15), 1, Qt.PenStyle.DashLine))
            for i in range(1, 6):
                y = h * i / 6
                painter.drawLine(0, int(y), w, int(y))
            for i in range(1, 12):
                x = w * i / 12
                painter.drawLine(int(x), 0, int(x), h)
        
        for tz, lat, lon in CITY_TZS:
            x = (lon + 180) / 360 * w
            y = (90 - lat) / 180 * h
            
            is_selected = (tz == self.display_tz)
            if is_selected:
                painter.setBrush(QBrush(QColor("#00d2d3")))
                painter.setPen(QPen(QColor("#ffffff"), 2))
                painter.drawEllipse(QPoint(round(x), round(y)), 6, 6)
                
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(0, 210, 211, 120), 3))
                painter.drawEllipse(QPoint(round(x), round(y)), 12, 12)
                
                font = painter.font()
                font.setBold(True)
                painter.setFont(font)
                city = self.current_tz.split('/')[-1].replace('_', ' ')

                fm = painter.fontMetrics()
                text_w = fm.horizontalAdvance(city)
                text_h = fm.height()
                text_x = round(x) + 14
                text_y = round(y) + fm.ascent() // 2

                if text_x + text_w + 8 > w - 6:
                    text_x = round(x) - 14 - text_w
                text_x = max(10, text_x)
                text_y = max(fm.ascent() + 6, min(h - fm.descent() - 6, text_y))

                bg_rect = QRect(text_x - 5, text_y - fm.ascent() - 2, text_w + 10, text_h + 4)
                painter.setBrush(QBrush(QColor(0, 0, 0, 175)))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(bg_rect, 4, 4)

                painter.setPen(QPen(QColor("#ffffff")))
                painter.drawText(text_x, text_y, city)
            else:
                painter.setBrush(QBrush(QColor("#0984e3")))
                painter.setPen(QPen(QColor("#ffffff"), 1))
                painter.drawEllipse(QPoint(round(x), round(y)), 3, 3)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        w, h = self.width(), self.height()
        pos = event.position()
        ex, ey = pos.x(), pos.y()
        
        min_dist = float('inf')
        closest_tz = self.current_tz
        
        for tz, lat, lon in CITY_TZS:
            x = (lon + 180) / 360 * w
            y = (90 - lat) / 180 * h
            dist = (x - ex)**2 + (y - ey)**2
            if dist < min_dist:
                min_dist = dist
                closest_tz = tz
                
        if min_dist < 600 and closest_tz != self.current_tz:
            self.set_timezone(closest_tz)
            self.timezone_selected.emit(closest_tz)

class TimezoneMapDialog(QDialog):
    def __init__(self, current_tz, parent=None):
        super().__init__(parent)
        self.setWindowTitle("选择时区")
        self.setFixedSize(800, 520)
        self.setup_ui(current_tz)

    def setup_ui(self, current_tz):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        
        title_lbl = QLabel("点击地图上的点选择时区，或在下方下拉框中选择")
        title_lbl.setStyleSheet("color: #636e72; font-weight: bold; font-size: 14px;")
        layout.addWidget(title_lbl)
        
        self.map_widget = MapWidget(current_tz)
        layout.addWidget(self.map_widget)
        layout.addSpacing(10)

        bottom_layout = QHBoxLayout()
        self.tz_combo = QComboBox()
        self.tz_combo.addItems(pytz.all_timezones)
        self.tz_combo.setStyleSheet(COMBOBOX_STYLE)
        if current_tz in pytz.all_timezones_set:
            self.tz_combo.setCurrentText(current_tz)
        else:
            self.map_widget.set_timezone(self.tz_combo.currentText())
        self.tz_combo.currentTextChanged.connect(self.map_widget.set_timezone)
        self.map_widget.timezone_selected.connect(self.tz_combo.setCurrentText)

        bottom_layout.addWidget(QLabel("选择时区:"))
        bottom_layout.addWidget(self.tz_combo, 1)
        
        btn_layout = QHBoxLayout()
        ok_btn = QPushButton("确定")
        ok_btn.clicked.connect(self.accept)
        cancel_btn = QPushButton("取消")
        cancel_btn.setObjectName("CancelBtn")
        cancel_btn.clicked.connect(self.reject)
        
        btn_layout.addStretch()
        btn_layout.addWidget(ok_btn)
        btn_layout.addWidget(cancel_btn)
        
        bottom_layout.addLayout(btn_layout)
        layout.addLayout(bottom_layout)

    def get_timezone(self):
        return self.tz_combo.currentText()

class ScheduleEditorDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("课表编辑")
        self.setMinimumSize(600, 400)
        self.setup_ui()
        self.load_data()
        
    def setup_ui(self):
        layout = QVBoxLayout(self)
        
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["开始时间", "结束时间", "状态", "课程名", "下阶段提示"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)
        
        btn_layout = QHBoxLayout()
        add_btn = QPushButton("添加行")
        add_btn.clicked.connect(lambda: self.add_row())
        del_btn = QPushButton("删除选中行")
        del_btn.clicked.connect(self.delete_row)
        reset_btn = QPushButton("恢复默认")
        reset_btn.clicked.connect(self.reset_default)
        
        save_btn = QPushButton("保存")
        save_btn.clicked.connect(self.save_data)
        cancel_btn = QPushButton("取消")
        cancel_btn.setObjectName("CancelBtn")
        cancel_btn.clicked.connect(self.reject)
        
        btn_layout.addWidget(add_btn)
        btn_layout.addWidget(del_btn)
        btn_layout.addWidget(reset_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(save_btn)
        btn_layout.addWidget(cancel_btn)
        
        layout.addLayout(btn_layout)

    def load_data(self):
        self.table.setRowCount(0)
        for item in load_schedule_raw():
            if isinstance(item, dict):
                self.add_row(item)

    def add_row(self, item=None):
        row = self.table.rowCount()
        self.table.insertRow(row)
        if not isinstance(item, dict):
            item = {"start": "08:00", "end": "08:45", "state": "上课", "course_name": "", "next_hint": ""}
            
        self.table.setItem(row, 0, QTableWidgetItem(str(item.get('start', ''))))
        self.table.setItem(row, 1, QTableWidgetItem(str(item.get('end', ''))))
        self.table.setItem(row, 2, QTableWidgetItem(str(item.get('state', ''))))
        self.table.setItem(row, 3, QTableWidgetItem(str(item.get('course_name', ''))))
        self.table.setItem(row, 4, QTableWidgetItem(str(item.get('next_hint', ''))))

    def delete_row(self):
        rows = sorted({idx.row() for idx in self.table.selectionModel().selectedIndexes()}, reverse=True)
        for row in rows:
            self.table.removeRow(row)

    def reset_default(self):
        reply = QMessageBox.question(
            self, "确认", "确定要恢复默认课表吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.table.setRowCount(0)
            for item in DEFAULT_SCHEDULE:
                self.add_row(item)

    def save_data(self):
        data = []
        for row in range(self.table.rowCount()):
            start_raw = self.table.item(row, 0).text().strip() if self.table.item(row, 0) else ""
            end_raw = self.table.item(row, 1).text().strip() if self.table.item(row, 1) else ""
            try:
                start_t = datetime.datetime.strptime(start_raw, "%H:%M").time()
                end_t = datetime.datetime.strptime(end_raw, "%H:%M").time()
            except ValueError:
                QMessageBox.warning(self, "格式错误", f"第 {row+1} 行的时间格式错误，应为 HH:MM")
                return
            if start_t == end_t:
                QMessageBox.warning(self, "时间无效", f"第 {row+1} 行的开始时间与结束时间不能相同")
                return
            data.append({
                "start": start_t.strftime("%H:%M"),
                "end": end_t.strftime("%H:%M"),
                "state": self.table.item(row, 2).text().strip() if self.table.item(row, 2) else "",
                "course_name": self.table.item(row, 3).text().strip() if self.table.item(row, 3) else "",
                "next_hint": self.table.item(row, 4).text().strip() if self.table.item(row, 4) else ""
            })
            
        if not save_schedule(data):
            QMessageBox.warning(self, "保存失败", "无法写入课表文件，请检查目录权限。")
            return
        self.accept()

class SettingsDialog(QDialog):
    settings_changed = Signal()
    schedule_changed = Signal()

    def __init__(self, app_settings: AppSettings, parent=None):
        super().__init__(parent)
        self.app_settings = app_settings
        self.setWindowTitle("设置 - 时间管理大师")
        self.setMinimumWidth(500)
        self.setMinimumHeight(400)
        self.setup_ui()
        self.load_current_settings()
        
    def setup_ui(self):
        self.setStyleSheet("""
            QDialog { background-color: #f5f6fa; }
            QGroupBox {
                background-color: white;
                border: 1px solid #dcdde1;
                border-radius: 8px;
                margin-top: 10px;
                font-weight: bold;
                color: #2f3640;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
            }
            QLabel { color: #2f3640; font-size: 13px; }
            QCheckBox { color: #2f3640; font-size: 13px; }
            QPushButton {
                background-color: #0984e3;
                color: white;
                border-radius: 4px;
                padding: 6px 16px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #74b9ff; }
            QPushButton#CancelBtn { background-color: #b2bec3; }
            QPushButton#CancelBtn:hover { background-color: #dfe6e9; color: #2d3436; }
            QPushButton#ActionBtn {
                background-color: white;
                color: #0984e3;
                border: 1px solid #0984e3;
            }
            QPushButton#ActionBtn:hover {
                background-color: #0984e3;
                color: white;
            }
        """)
        
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(15)
        
        general_group = QGroupBox("常规设置")
        general_layout = QFormLayout(general_group)
        general_layout.setSpacing(15)
        general_layout.setContentsMargins(15, 25, 15, 15)
        
        self.time_format_combo = QComboBox()
        self.time_format_combo.setStyleSheet(COMBOBOX_STYLE)
        self.time_format_combo.addItems(["24小时制", "12小时制"])
        general_layout.addRow("时间格式:", self.time_format_combo)
        
        self.tz_btn = QPushButton("选择时区")
        self.tz_btn.setObjectName("ActionBtn")
        self.tz_btn.clicked.connect(self.open_timezone_map)
        general_layout.addRow("本地时区:", self.tz_btn)
        
        self.sync_time_cb = QCheckBox("启用世界时间校准")
        general_layout.addRow("", self.sync_time_cb)
        
        self.startup_cb = QCheckBox("开机自启动")
        general_layout.addRow("", self.startup_cb)
        
        main_layout.addWidget(general_group)
        
        schedule_group = QGroupBox("课表设置")
        schedule_layout = QVBoxLayout(schedule_group)
        schedule_layout.setContentsMargins(15, 25, 15, 15)
        
        self.edit_schedule_btn = QPushButton("编辑自定义课表")
        self.edit_schedule_btn.setObjectName("ActionBtn")
        self.edit_schedule_btn.clicked.connect(self.open_schedule_editor)
        schedule_layout.addWidget(self.edit_schedule_btn)
        
        main_layout.addWidget(schedule_group)
        
        btn_layout = QHBoxLayout()
        save_btn = QPushButton("保存")
        save_btn.clicked.connect(self.save_settings)
        cancel_btn = QPushButton("取消")
        cancel_btn.setObjectName("CancelBtn")
        cancel_btn.clicked.connect(self.reject)
        
        btn_layout.addStretch()
        btn_layout.addWidget(save_btn)
        btn_layout.addWidget(cancel_btn)
        
        main_layout.addStretch()
        main_layout.addLayout(btn_layout)

    def open_timezone_map(self):
        dlg = TimezoneMapDialog(self.current_tz, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.current_tz = dlg.get_timezone()
            self.tz_btn.setText(f"当前: {self.current_tz}")
        dlg.deleteLater()

    def load_current_settings(self):
        self.time_format_combo.setCurrentIndex(0 if self.app_settings.time_format_24h else 1)
        self.current_tz = self.app_settings.timezone
        self.tz_btn.setText(f"当前: {self.current_tz}")
        self.sync_time_cb.setChecked(self.app_settings.sync_world_time)
        self._initial_startup = self.check_startup()
        self.startup_cb.setChecked(self._initial_startup)
        if winreg is None:
            self.startup_cb.setEnabled(False)

    def _startup_command(self) -> str:
        if getattr(sys, "frozen", False):
            return f'"{sys.executable}"'
        py_exe = sys.executable
        pyw_exe = os.path.join(os.path.dirname(py_exe), "pythonw.exe")
        interpreter = pyw_exe if os.path.exists(pyw_exe) else py_exe
        return f'"{interpreter}" "{os.path.abspath(sys.argv[0])}"'

    def _read_startup_value(self):
        if winreg is None:
            return None
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
                val, _ = winreg.QueryValueEx(key, APP_NAME)
                return val
        except OSError:
            return None

    def check_startup(self) -> bool:
        return self._read_startup_value() is not None
            
    def set_startup(self, enable: bool) -> bool:
        if winreg is None:
            return True
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                if enable:
                    winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, self._startup_command())
                else:
                    try:
                        winreg.DeleteValue(key, APP_NAME)
                    except FileNotFoundError:
                        pass
            return True
        except OSError as e:
            QMessageBox.warning(self, "错误", f"设置开机自启失败: {e}")
            return False

    def save_settings(self):
        if self.current_tz not in pytz.all_timezones_set:
            QMessageBox.warning(self, "无效时区", f"{self.current_tz} 不是有效的时区格式。")
            return

        desired_startup = self.startup_cb.isChecked()
        need_startup_update = (
            desired_startup != self._initial_startup
            or (desired_startup and self._read_startup_value() != self._startup_command())
        )
        if need_startup_update and not self.set_startup(desired_startup):
            return

        self.app_settings.time_format_24h = (self.time_format_combo.currentIndex() == 0)
        self.app_settings.timezone = self.current_tz
        self.app_settings.sync_world_time = self.sync_time_cb.isChecked()
        
        self.settings_changed.emit()
        self.accept()

    def open_schedule_editor(self):
        editor = ScheduleEditorDialog(self)
        if editor.exec() == QDialog.DialogCode.Accepted:
            self.schedule_changed.emit()
        editor.deleteLater()


class ModernWindow(QMainWindow):
    _time_synced = Signal(object)

    def __init__(self):
        super().__init__()
        self.app_settings = AppSettings()
        self.schedule_manager = ScheduleManager(load_schedule())
        self.time_offset = datetime.timedelta(0)
        self._syncing = False
        self._last_font_size = None
        self._last_tick_key = None
        self._settings_dialog = None
        self._reload_cached_settings()
        
        self.setWindowTitle("时间管理大师")
        self.setMinimumSize(400, 250)
        self.setup_ui()
        self.apply_theme()
        self.setup_tray()
        
        self._time_synced.connect(self._on_time_synced)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(250)
        
        self.tick(force=True)
        if self._sync_world_time:
            self.sync_time()

    def _reload_cached_settings(self):
        self._sync_world_time = self.app_settings.sync_world_time
        self._time_format_24h = self.app_settings.time_format_24h
        try:
            self._tz = pytz.timezone(self.app_settings.timezone)
        except pytz.UnknownTimeZoneError:
            self._tz = pytz.timezone("Asia/Shanghai")

    def setup_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(15)
        
        panel = QWidget()
        panel.setObjectName("MainPanel")
        panel.setStyleSheet("QWidget#MainPanel { background-color: white; border-radius: 12px; }")
        panel_layout = QGridLayout(panel)
        panel_layout.setContentsMargins(20, 20, 20, 20)
        panel_layout.setHorizontalSpacing(12)
        panel_layout.setVerticalSpacing(12)
        panel_layout.setColumnStretch(0, 1)
        panel_layout.setColumnStretch(1, 3)
        
        self.time_label_val = QLabel("--:--:--")
        self.state_label_val = QLabel("--")
        self.course_label_val = QLabel("--")
        self.hint_label_title = QLabel("提示:")
        self.hint_label_val = QLabel("--:--:--")

        self.time_label_val.setStyleSheet("color: #00b894; font-weight: bold;")
        self.state_label_val.setStyleSheet("color: #e17055; font-weight: bold;")
        self.course_label_val.setStyleSheet("color: #d63031; font-weight: bold;")
        self.hint_label_val.setStyleSheet("color: #0984e3; font-weight: bold;")
        
        self._title_labels = [
            QLabel("当前时间:"),
            QLabel("当前状态:"),
            QLabel("当前课程:"),
            self.hint_label_title,
        ]
        self._val_labels = [
            self.time_label_val,
            self.state_label_val,
            self.course_label_val,
            self.hint_label_val,
        ]
        for idx, (title, val) in enumerate(zip(self._title_labels, self._val_labels)):
            title.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            val.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            panel_layout.addWidget(title, idx, 0)
            panel_layout.addWidget(val, idx, 1)
        
        main_layout.addWidget(panel)
        
        btn_layout = QHBoxLayout()
        settings_btn = QPushButton("设置")
        settings_btn.setMinimumWidth(120)
        settings_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        settings_btn.clicked.connect(self.open_settings)
        btn_layout.addStretch()
        btn_layout.addWidget(settings_btn)
        main_layout.addLayout(btn_layout)

    def apply_theme(self):
        self.setStyleSheet('''
            QMainWindow { background-color: #f5f6fa; }
            QLabel { font-family: 'Segoe UI', 'Microsoft YaHei', sans-serif; color: #2d3436; }
            QPushButton {
                background-color: #0984e3; color: white; border: none;
                border-radius: 6px; padding: 8px 16px; font-weight: bold; font-size: 14px;
            }
            QPushButton:hover { background-color: #74b9ff; }
            QPushButton:pressed { background-color: #0984e3; }
        ''')
        self.update_fonts()
        
    def update_fonts(self):
        base_size = max(10, min(self.width() // 35, self.height() // 15, 36))
        if base_size == self._last_font_size:
            return
        self._last_font_size = base_size
        font = QFont("Microsoft YaHei", base_size)
        title_font = QFont("Microsoft YaHei", base_size, QFont.Weight.Bold)
        
        for lb in self._title_labels:
            lb.setFont(title_font)
        for lb in self._val_labels:
            lb.setFont(font)
        
    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_fonts()

    def showEvent(self, event):
        super().showEvent(event)
        self.tick(force=True)

    def show_main_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_app(self):
        self.tray_icon.hide()
        QApplication.instance().quit()

    def setup_tray(self):
        self.tray_icon = QSystemTrayIcon(self)
        icon = self.style().standardIcon(self.style().StandardPixmap.SP_ComputerIcon)
        if icon.isNull():
            icon = self.style().standardIcon(self.style().StandardPixmap.SP_DriveHDIcon)
        self.setWindowIcon(icon)
        self.tray_icon.setIcon(icon)
        self.tray_icon.setToolTip("时间管理大师")
        
        self.tray_menu = QMenu(self)
        show_action = QAction("显示主界面", self)
        show_action.triggered.connect(self.show_main_window)
        settings_action = QAction("设置", self)
        settings_action.triggered.connect(self.open_settings)
        quit_action = QAction("退出", self)
        quit_action.triggered.connect(self.quit_app)
        
        self.tray_menu.addAction(show_action)
        self.tray_menu.addAction(settings_action)
        
        def on_update():
            url = "https://www.123pan.com/s/yof3jv-7xii.html"
            reply = QMessageBox.question(
                self, "更新",
                f"自动更新暂未实现，是否打开手动下载页面？\n{url}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                webbrowser.open(url)
        
        update_action = QAction("检查更新", self)
        update_action.triggered.connect(on_update)
        self.tray_menu.addAction(update_action)
        
        def on_about():
            QMessageBox.information(self, "关于", "时间管理大师 \n版本：0.4\n开发者：Rabbit、Wu Chongwen")
            
        about_action = QAction("关于", self)
        about_action.triggered.connect(on_about)
        self.tray_menu.addAction(about_action)
        
        self.tray_menu.addSeparator()
        self.tray_menu.addAction(quit_action)
        
        self.tray_icon.setContextMenu(self.tray_menu)
        self.tray_icon.show()
        self.tray_icon.activated.connect(self.tray_activated)

    def tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.show_main_window()

    def closeEvent(self, event):
        if self.tray_icon.isVisible():
            self.hide()
            try:
                self.tray_icon.showMessage("时间管理大师", "程序已最小化到托盘运行", QSystemTrayIcon.MessageIcon.Information, 2000)
            except Exception:
                pass
            event.ignore()
        else:
            event.accept()

    def sync_time(self):
        if self._syncing:
            return
        self._syncing = True

        def worker():
            net_time = get_network_time()
            self._time_synced.emit(net_time)

        threading.Thread(target=worker, daemon=True).start()

    def _on_time_synced(self, net_time):
        self._syncing = False
        if not self._sync_world_time:
            self.time_offset = datetime.timedelta(0)
            return
        if net_time is not None:
            local_now = datetime.datetime.now(datetime.timezone.utc)
            self.time_offset = net_time - local_now
            print(f"Time synced, offset: {self.time_offset.total_seconds():.2f} seconds")
            self.tick(force=True)
        else:
            self.time_offset = datetime.timedelta(0)

    def tick(self, force=False):
        if not force and not self.isVisible():
            return

        now_utc = datetime.datetime.now(datetime.timezone.utc)
        if self._sync_world_time:
            now_utc = now_utc + self.time_offset
        
        now_local = now_utc.astimezone(self._tz).replace(microsecond=0)
        tick_key = (now_local, self._time_format_24h)
        if not force and tick_key == self._last_tick_key:
            return
        self._last_tick_key = tick_key
        
        if self._time_format_24h:
            time_str = now_local.strftime("%H:%M:%S")
        else:
            am_pm = "上午" if now_local.hour < 12 else "下午"
            time_str = f"{am_pm} {now_local.strftime('%I:%M:%S')}"
        self.time_label_val.setText(time_str)
        
        try:
            seg = self.schedule_manager.current_segment(now_local.time())
            remaining = self.schedule_manager.remaining_to_next_change(now_local)
            
            self.state_label_val.setText(seg.state or "无状态")
            self.course_label_val.setText(seg.course_name or "无")
            self.hint_label_title.setText(seg.next_hint or "提示:")
            
            total_seconds = max(0, int(remaining.total_seconds()))
            hours, rem = divmod(total_seconds, 3600)
            minutes, seconds = divmod(rem, 60)
            
            if hours > 0:
                self.hint_label_val.setText(f"{hours:02d}:{minutes:02d}:{seconds:02d}")
            else:
                self.hint_label_val.setText(f"{minutes:02d}:{seconds:02d}")
        except Exception as e:
            print(f"Schedule error: {e}")

    def open_settings(self):
        if self._settings_dialog is not None and self._settings_dialog.isVisible():
            self._settings_dialog.raise_()
            self._settings_dialog.activateWindow()
            return
            
        dlg = SettingsDialog(self.app_settings, self)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.settings_changed.connect(self.on_settings_changed)
        dlg.schedule_changed.connect(self.on_schedule_changed)
        dlg.destroyed.connect(lambda _=None, d=dlg: setattr(self, '_settings_dialog', None) if self._settings_dialog is d else None)
        self._settings_dialog = dlg
        dlg.show()
        
    def on_settings_changed(self):
        self._reload_cached_settings()
        if self._sync_world_time:
            self.sync_time()
        else:
            self.time_offset = datetime.timedelta(0)
        self.tick(force=True)
        
    def on_schedule_changed(self):
        self.schedule_manager.reload(load_schedule())
        self.tick(force=True)
