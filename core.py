import os
import sys
import datetime
import json
import tempfile
from email.utils import parsedate_to_datetime
import requests
from dataclasses import dataclass
from typing import Optional, List
from PySide6.QtCore import QSettings

APP_NAME = "TimeManagementGuru"
ORG_NAME = "TimeManagementGuru"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_DIR = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
SCHEDULE_FILE = os.path.join(APP_DIR, "schedule.json")

DEFAULT_SCHEDULE = [
    {"start": "08:00", "end": "08:45", "state": "上课", "course_name": "第一节课", "next_hint": "距离下课还有:"},
    {"start": "08:45", "end": "08:55", "state": "下课", "course_name": "", "next_hint": "距离上课还有:"},
    {"start": "08:55", "end": "09:40", "state": "上课", "course_name": "第二节课", "next_hint": "距离下课还有:"},
    {"start": "09:40", "end": "09:50", "state": "下课", "course_name": "", "next_hint": "距离上课还有:"},
    {"start": "09:50", "end": "10:35", "state": "上课", "course_name": "第三节课", "next_hint": "距离下课还有:"},
    {"start": "10:35", "end": "10:45", "state": "下课", "course_name": "", "next_hint": "距离上课还有:"},
    {"start": "10:45", "end": "11:30", "state": "上课", "course_name": "第四节课", "next_hint": "距离下课还有:"},
    {"start": "11:30", "end": "13:00", "state": "放学", "course_name": "", "next_hint": "距离上课还有:"},
    {"start": "13:00", "end": "13:45", "state": "上课", "course_name": "第五节课", "next_hint": "距离下课还有:"},
    {"start": "13:45", "end": "13:55", "state": "下课", "course_name": "", "next_hint": "距离上课还有:"},
    {"start": "13:55", "end": "14:40", "state": "上课", "course_name": "第六节课", "next_hint": "距离下课还有:"},
    {"start": "14:40", "end": "14:50", "state": "下课", "course_name": "", "next_hint": "距离上课还有:"},
    {"start": "14:50", "end": "15:35", "state": "上课", "course_name": "第七节课", "next_hint": "距离下课还有:"},
    {"start": "15:35", "end": "15:45", "state": "下课", "course_name": "", "next_hint": "距离上课还有:"},
    {"start": "15:45", "end": "16:30", "state": "上课", "course_name": "第八节课", "next_hint": "距离下课还有:"},
    {"start": "16:30", "end": "18:00", "state": "放学", "course_name": "", "next_hint": "距离上课还有:"},
    {"start": "18:00", "end": "18:45", "state": "上课", "course_name": "第九节课", "next_hint": "距离下课还有:"},
    {"start": "18:45", "end": "18:55", "state": "下课", "course_name": "", "next_hint": "距离上课还有:"},
    {"start": "18:55", "end": "19:40", "state": "上课", "course_name": "第十节课", "next_hint": "距离下课还有:"},
    {"start": "19:40", "end": "19:50", "state": "下课", "course_name": "", "next_hint": "距离上课还有:"},
    {"start": "19:50", "end": "20:30", "state": "上课", "course_name": "第十一节课", "next_hint": "距离下课还有:"},
    {"start": "20:30", "end": "08:00", "state": "放学", "course_name": "", "next_hint": "距离上课还有:"},
]

@dataclass(frozen=True)
class Segment:
    start: datetime.time
    end: datetime.time
    state: str
    course_name: str = ""
    next_hint: str = ""

def _parse_segments(data: List[dict]) -> List[Segment]:
    segments = []
    for item in data:
        start = datetime.datetime.strptime(item['start'].strip(), "%H:%M").time()
        end = datetime.datetime.strptime(item['end'].strip(), "%H:%M").time()
        if start == end:
            continue
        segments.append(Segment(
            start=start,
            end=end,
            state=item.get('state', '').strip(),
            course_name=item.get('course_name', '').strip(),
            next_hint=item.get('next_hint', '').strip()
        ))
    return segments

def load_schedule_raw() -> List[dict]:
    try:
        if os.path.exists(SCHEDULE_FILE):
            with open(SCHEDULE_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
            raise ValueError("Schedule root must be a list")
        save_schedule(DEFAULT_SCHEDULE)
    except Exception as e:
        print(f"Load schedule error: {e}")
    return DEFAULT_SCHEDULE

def load_schedule() -> List[Segment]:
    try:
        return _parse_segments(load_schedule_raw())
    except Exception as e:
        print(f"Parse schedule error: {e}")
        return _parse_segments(DEFAULT_SCHEDULE)

def save_schedule(data: List[dict]) -> bool:
    tmp_path = None
    try:
        dir_name = os.path.dirname(SCHEDULE_FILE) or "."
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=dir_name, suffix='.tmp', delete=False) as f:
            tmp_path = f.name
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, SCHEDULE_FILE)
        return True
    except Exception as e:
        print(f"Save schedule error: {e}")
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        return False

def _combine_dt(date: datetime.date, time_val: datetime.time, tzinfo) -> datetime.datetime:
    naive = datetime.datetime.combine(date, time_val)
    if tzinfo is None:
        return naive
    if hasattr(tzinfo, "localize"):
        return tzinfo.localize(naive)
    return naive.replace(tzinfo=tzinfo)

class ScheduleManager:
    def __init__(self, segments: List[Segment]):
        self.reload(segments)

    def reload(self, segments: List[Segment]):
        self.segments = [seg for seg in segments if seg.start != seg.end]
        self._start_points = sorted({seg.start for seg in self.segments})

    def _time_in_range(self, now: datetime.time, start: datetime.time, end: datetime.time) -> bool:
        if start < end:
            return start <= now < end
        return now >= start or now < end

    def _find_segment(self, now: datetime.time) -> Optional[Segment]:
        for seg in self.segments:
            if self._time_in_range(now, seg.start, seg.end):
                return seg
        return None

    def current_segment(self, now: datetime.time) -> Segment:
        seg = self._find_segment(now)
        if seg is not None:
            return seg
        return Segment(start=datetime.time(0, 0), end=datetime.time(23, 59, 59), state="未知", next_hint="")

    def next_change_datetime(self, now_dt: datetime.datetime) -> datetime.datetime:
        now_time = now_dt.time()
        today = now_dt.date()
        tz = now_dt.tzinfo

        seg = self._find_segment(now_time)
        if seg is not None:
            target_date = today if seg.end > now_time else today + datetime.timedelta(days=1)
            return _combine_dt(target_date, seg.end, tz)

        if not self._start_points:
            return now_dt

        for sp in self._start_points:
            if sp > now_time:
                return _combine_dt(today, sp, tz)

        return _combine_dt(today + datetime.timedelta(days=1), self._start_points[0], tz)

    def remaining_to_next_change(self, now_dt: datetime.datetime) -> datetime.timedelta:
        return self.next_change_datetime(now_dt) - now_dt


class AppSettings:
    def __init__(self):
        self.settings = QSettings(ORG_NAME, APP_NAME)
            
    @property
    def time_format_24h(self) -> bool:
        return self.settings.value("time_format_24h", True, type=bool)
        
    @time_format_24h.setter
    def time_format_24h(self, value: bool):
        self.settings.setValue("time_format_24h", value)
        
    @property
    def timezone(self) -> str:
        return self.settings.value("timezone", "Asia/Shanghai", type=str)
        
    @timezone.setter
    def timezone(self, tz: str):
        self.settings.setValue("timezone", tz)
        
    @property
    def sync_world_time(self) -> bool:
        return self.settings.value("sync_world_time", False, type=bool)
        
    @sync_world_time.setter
    def sync_world_time(self, val: bool):
        self.settings.setValue("sync_world_time", val)


def get_network_time() -> Optional[datetime.datetime]:
    try:
        t0 = datetime.datetime.now(datetime.timezone.utc)
        resp = requests.head("https://www.baidu.com", timeout=3.0, allow_redirects=True)
        t1 = datetime.datetime.now(datetime.timezone.utc)
        date_hdr = resp.headers.get("Date")
        if not date_hdr:
            return None
        dt = parsedate_to_datetime(date_hdr)
        dt = dt.replace(tzinfo=datetime.timezone.utc) if dt.tzinfo is None else dt.astimezone(datetime.timezone.utc)
        return dt + (t1 - t0) / 2
    except Exception as e:
        print(f"Network time error: {e}")
        return None
