"""可选的实时数据：Windows 媒体会话与网络质量探测。

采集线程彼此独立，任何外部命令失败都只会返回空值或占位符，不影响副屏主循环。
"""
import base64
import ctypes
import json
import os
import re
import subprocess
import threading
import time
from collections import deque
from ctypes import wintypes

from lyrics import LyricsService
from netease_position import NetEaseProgressProbe

NO_WINDOW = 0x08000000
LYRIC_DISPLAY_DELAY = 0.25  # 秒：吸收进度条整像素量化与客户端换行动画的轻微滞后
LYRIC_ESTIMATED_DELAY = 0.03  # 秒：后台单调时钟只需抵消渲染端平均一个节拍的提前量


class _ThreadEntry32(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("threadID", wintypes.DWORD),
                ("ownerPID", wintypes.DWORD), ("basePri", wintypes.LONG), ("deltaPri", wintypes.LONG),
                ("flags", wintypes.DWORD)]


_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_kernel32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
_kernel32.Thread32First.argtypes = (wintypes.HANDLE, ctypes.POINTER(_ThreadEntry32))
_kernel32.Thread32Next.argtypes = (wintypes.HANDLE, ctypes.POINTER(_ThreadEntry32))
_kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


def count_system_threads():
    """用 Toolhelp 快照统计全部线程；比逐个调用 psutil.num_threads 快两个数量级。"""
    snap = _kernel32.CreateToolhelp32Snapshot(0x4, 0)  # TH32CS_SNAPTHREAD
    if snap in (None, wintypes.HANDLE(-1).value):
        return 0
    try:
        entry = _ThreadEntry32()
        entry.dwSize = ctypes.sizeof(_ThreadEntry32)
        count = 0
        ok = _kernel32.Thread32First(snap, ctypes.byref(entry))
        while ok:
            count += 1
            ok = _kernel32.Thread32Next(snap, ctypes.byref(entry))
        return count
    finally:
        _kernel32.CloseHandle(snap)


_ntdll = ctypes.WinDLL("ntdll")
_ntdll.NtQuerySystemInformation.restype = wintypes.LONG
_ntdll.NtQuerySystemInformation.argtypes = (wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG))


def process_thread_counts():
    """一次 NtQuerySystemInformation 调用统计进程与线程，耗时远低于逐个查询进程。"""
    size = 1 << 20
    for _ in range(4):
        buf = ctypes.create_string_buffer(size)
        needed = wintypes.ULONG(0)
        status = _ntdll.NtQuerySystemInformation(5, buf, size, ctypes.byref(needed))  # SystemProcessInformation
        if status == 0:
            break
        if status & 0xFFFFFFFF != 0xC0000004:  # STATUS_INFO_LENGTH_MISMATCH
            return len(psutil_pids()), count_system_threads()
        size = max(size * 2, needed.value + 65536)
    else:
        return 0, 0
    ptr = ctypes.addressof(buf)
    processes = threads = 0
    while True:
        next_offset = ctypes.c_ulong.from_address(ptr).value
        threads += ctypes.c_ulong.from_address(ptr + 4).value
        processes += 1
        if not next_offset:
            break
        ptr += next_offset
    return processes, threads


def psutil_pids():
    import psutil
    return psutil.pids()


def _run_powershell(script, timeout=6):
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    return subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-EncodedCommand", encoded],
        capture_output=True, timeout=timeout, creationflags=NO_WINDOW,
    )


# Windows 10/11 的 GlobalSystemMediaTransportControlsSessionManager。PowerShell 5
# 自带 WinRT 投影，不需要额外安装包。
_SMTC_SCRIPT = r"""
$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding $false
try {
  Add-Type -AssemblyName System.Runtime.WindowsRuntime
  $null=[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
  $asTask=([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
  $op=[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()
  $task=$asTask.MakeGenericMethod([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]).Invoke($null,@($op)); $task.Wait(); $mgr=$task.Result
  $rows=@()
  foreach($s in $mgr.GetSessions()) {
    try {
      $p=$s.TryGetMediaPropertiesAsync(); $t=$asTask.MakeGenericMethod([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties]).Invoke($null,@($p)); $t.Wait(); $props=$t.Result
      $info=$s.GetPlaybackInfo(); $tl=$s.GetTimelineProperties()
      $rows += @{app=$s.SourceAppUserModelId; title=$props.Title; artist=$props.Artist; album=$props.AlbumTitle; status=$info.PlaybackStatus.ToString(); position=$tl.Position.TotalSeconds; duration=$tl.EndTime.TotalSeconds}
    } catch {}
  }
  ConvertTo-Json -InputObject @($rows) -Compress -Depth 4
} catch { '[]' }
"""

_SMTC_STREAM_SCRIPT = r"""
$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding $false
try {
  Add-Type -AssemblyName System.Runtime.WindowsRuntime
  $null=[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
  $asTask=([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
  $mgr=$null
  $tick=0
  while($true) {
    try {
      # 每秒重新请求一次会话管理器；网易云退出再启动后客户端 PID 与会话都会变化，旧对象无法发现新进程。
      if($null -eq $mgr -or (($tick % 5) -eq 0)) {$mgr=$null; $op=[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync(); $task=$asTask.MakeGenericMethod([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]).Invoke($null,@($op)); $task.Wait(); $mgr=$task.Result}
      $rows=@()
      foreach($s in $mgr.GetSessions()) {
        try {
          $p=$s.TryGetMediaPropertiesAsync(); $t=$asTask.MakeGenericMethod([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties]).Invoke($null,@($p)); $t.Wait(); $props=$t.Result
          $info=$s.GetPlaybackInfo(); $tl=$s.GetTimelineProperties()
          $rows += @{app=$s.SourceAppUserModelId; title=$props.Title; artist=$props.Artist; album=$props.AlbumTitle; status=$info.PlaybackStatus.ToString(); position=$tl.Position.TotalSeconds; duration=$tl.EndTime.TotalSeconds}
        } catch {}
      }
      ConvertTo-Json -InputObject @($rows) -Compress -Depth 4
    } catch {$mgr=$null; '[]'}
    $tick++
    [Console]::Out.Flush()
    Start-Sleep -Milliseconds 200
  }
} catch {'[]'}
"""


def _friendly_app(app_id):
    low = (app_id or "").lower()
    known = (("cloudmusic", "网易云音乐"), ("qqmusic", "QQ 音乐"), ("kugou", "酷狗音乐"),
             ("kuwo", "酷我音乐"), ("spotify", "Spotify"), ("potplayer", "PotPlayer"),
             ("zunemusic", "媒体播放器"), ("music.ui", "Groove 音乐"), ("itunes", "iTunes"),
             ("applemusic", "Apple Music"), ("musicbee", "MusicBee"),
             ("msedge", "Microsoft Edge"), ("chrome", "Google Chrome"), ("firefox", "Firefox"),
             ("vlc", "VLC"), ("foobar", "foobar2000"))
    for part, name in known:
        if part in low:
            return name
    stem = (app_id or "").replace("\\", "/").rsplit("/", 1)[-1]
    return stem[:-4] if stem.lower().endswith(".exe") else stem


def _clock(seconds):
    try:
        seconds = max(0, int(float(seconds)))
    except (TypeError, ValueError):
        return ""
    return f"{seconds // 60}:{seconds % 60:02d}"


class MediaInfo:
    def __init__(self, lyrics_cache=""):
        self._lock = threading.Lock()
        self._values = self._empty()
        self._process = None
        self.lyrics = LyricsService(lyrics_cache)
        # 新版网易云有时只通过 SMTC 提供歌名/状态而把时间轴固定为 0；本地时钟在播放时
        # 平滑推进，SMTC 一旦给出真实秒数或 seek 后跳变，就以官方时间轴重新校准。
        self._timeline_key = None
        self._timeline_position = 0.0
        self._timeline_reported = 0.0
        self._timeline_wall = time.monotonic()
        self._timeline_playing = False
        self._smtc_pause_since = 0.0
        self._progress_probe = NetEaseProgressProbe()
        self._visual_key = None
        self._visual_fraction = None
        self._visual_duration = 0.0
        self._visual_position = 0.0
        self._visual_wall = 0.0
        self._visual_playing = False
        self._playback_token = None
        self._playback_since = 0.0
        self._visual_anchored = False
        self._checkpoint_path = os.path.join(os.path.dirname(lyrics_cache), "media-checkpoint.json") if lyrics_cache else ""
        self._checkpoint = self._load_checkpoint()
        self._checkpoint_saved_at = 0.0
        self._sync_offset = 0.0
        threading.Thread(target=self._loop, name="media-info", daemon=True).start()

    def set_sync_offset(self, milliseconds):
        """正数让歌词提前（校正偏慢），负数让歌词延后（校正偏早）。"""
        try:
            value = max(-2000.0, min(2000.0, float(milliseconds or 0))) / 1000.0
        except (TypeError, ValueError):
            value = 0.0
        self._sync_offset = value

    @staticmethod
    def _empty():
        return {"media_title": "", "media_artist": "", "media_album": "", "media_status": "无媒体",
                "media_app": "", "media_position_seconds": 0.0, "media_duration_seconds": 0.0,
                "media_position": "0:00", "media_duration": "0:00", "media_progress": 0.0,
                "media_lyric": "", "media_lyric_next": "", "media_lyric_prev": "",
                "media_lyric_translation": "", "media_lyric_source": "", "_lyric_context": (), "_lyric_progress": 0.0,
                "_lyric_char_progress": (), "_lyric_char_times": (), "_lyric_line_window": (0.0, 0.0),
                "_media_sampled_at": 0.0, "_album_artwork": ""}

    def _load_checkpoint(self):
        try:
            with open(self._checkpoint_path, encoding="utf8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) and data.get("title") else {}
        except (OSError, ValueError, TypeError):
            return {}

    def _save_checkpoint(self, title, artist, album, duration, position, playing, force=False):
        if not self._checkpoint_path or not title or duration <= 0:
            return
        now = time.monotonic()
        if not force and now - self._checkpoint_saved_at < 1.0:
            return
        data = {"title": title, "artist": artist, "album": album, "duration": round(float(duration), 3),
                "position": round(max(0.0, min(float(duration), float(position))), 3),
                "playing": bool(playing), "wall": time.time()}
        try:
            os.makedirs(os.path.dirname(self._checkpoint_path), exist_ok=True)
            tmp = self._checkpoint_path + ".tmp"
            with open(tmp, "w", encoding="utf8") as f:
                json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, self._checkpoint_path)
            self._checkpoint = data
            self._checkpoint_saved_at = now
        except OSError:
            pass

    def _checkpoint_position(self, title, artist, duration, playing, now_mono):
        """重启且窗口不可读时，用同一首歌的上次真实进度和经过的墙钟时间恢复位置。"""
        cp = self._checkpoint
        if (not cp or cp.get("title") != title or cp.get("artist") != artist
                or abs(float(cp.get("duration") or 0) - duration) > 3.0):
            return None
        try:
            elapsed = max(0.0, min(6 * 3600.0, time.time() - float(cp.get("wall") or 0)))
            predicted = float(cp.get("position") or 0.0) + (elapsed if cp.get("playing") and playing else 0.0)
        except (TypeError, ValueError):
            return None
        if predicted > duration + 3.0:
            return None
        predicted = max(0.0, min(duration - .1, predicted))
        self._visual_key = (title, artist)
        self._visual_fraction = predicted / duration
        self._visual_duration = duration
        self._visual_position = predicted
        self._visual_wall = now_mono
        self._visual_playing = playing
        return predicted

    def _loop(self):
        while True:
            proc = None
            try:
                encoded = base64.b64encode(_SMTC_STREAM_SCRIPT.encode("utf-16le")).decode("ascii")
                proc = subprocess.Popen(
                    ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-EncodedCommand", encoded],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
                self._process = proc
                for raw in proc.stdout:
                    line = raw.decode("utf-8", errors="replace").strip().lstrip("\ufeff")
                    if line.startswith(("[", "{")):
                        self._apply(line)
                proc.wait(timeout=3)
            except Exception:
                with self._lock:
                    self._values = self._empty()
            finally:
                if proc is not None and proc.poll() is None:
                    proc.terminate()
            time.sleep(2.0)

    def _apply(self, text):
        rows = json.loads(text)
        if isinstance(rows, dict):
            rows = [rows]
        visual = None
        if not rows:
            # 网易云重新启动后可能不再向 Windows 注册 SMTC。此时由窗口标题恢复
            # 歌曲/歌手，再由客户端进度线与歌词服务补齐时长、歌词、专辑封面。
            window = self._progress_probe.window_title()
            if " - " in window:
                title_fallback, artist_fallback = (x.strip() for x in window.rsplit(" - ", 1))
                if title_fallback and artist_fallback:
                    token = (title_fallback, artist_fallback)
                    if token != self._playback_token:
                        self._progress_probe.begin_track()
                        self._playback_token = token
                        self._playback_since = time.monotonic()
                        self._visual_anchored = False
                    visual = self._progress_probe.fraction()
                    rows = [{"app": "cloudmusic.exe", "title": title_fallback, "artist": artist_fallback,
                             "album": "", "status": "Playing" if self._progress_probe.window_playing() else "Paused",
                             "position": None, "duration": 0, "estimated": True}]
        translated = {"Playing": "播放中", "Paused": "已暂停", "Stopped": "已停止", "Closed": "未播放",
                      "Opening": "正在打开", "Buffering": "缓冲中", "Changing": "正在切换"}
        values = self._empty()
        if rows:
            row = next((x for x in rows if str(x.get("status")) == "Playing" and (x.get("title") or x.get("artist"))), None)
            row = row or next((x for x in rows if x.get("title") or x.get("artist")), rows[0])
            title = str(row.get("title") or "").strip()
            artist = str(row.get("artist") or "").strip()
            album = str(row.get("album") or "").strip()
            status_raw = str(row.get("status") or "")
            duration = max(0.0, float(row.get("duration") or 0.0))
            estimated_timeline = row.get("estimated") is True or row.get("position") is None
            reported = None if estimated_timeline else max(0.0, float(row.get("position") or 0.0))
            # 专辑名在最小化时会短暂从 SMTC 消失；时间轴身份只绑定歌曲与歌手，
            # 否则专辑字段抖动会把已推进到中段的位置误重置为 SMTC 的固定 0。
            position = self._effective_position((title, artist), reported, duration, status_raw == "Playing")
            app_name = _friendly_app(row.get("app", ""))
            signature = None
            if app_name.startswith("网易云音乐"):
                token = (title, artist)
                if token != self._playback_token:
                    self._progress_probe.begin_track()
                    self._playback_token = token
                    self._playback_since = time.monotonic()
                    self._visual_anchored = False
                if visual is None:
                    visual = self._progress_probe.fraction()
                # 切歌瞬间 Windows 标题和 SMTC 会先变，客户端唱片画面稍后才换新封面。
                # 前一秒不把旧封面特征当作新歌证据，先让稳定的搜索相关度选出主版本；
                # 新封面出现后再在后台做旋转不敏感的视觉复核。
                if time.monotonic() - self._playback_since >= 1.0:
                    signature = self._progress_probe.artwork_signature()
            self.lyrics.request(title, artist, app_name, duration, signature)
            if duration <= 0:
                duration = self.lyrics.resolved_duration()
            if not album:
                album = self.lyrics.resolved_album()
            if duration > 0:
                position = min(position, duration)
                self._timeline_position = position
            # 网易云 3.x 的 SMTC 不报告时间轴；直接读取它自己绘制的底部进度线，
            # 得到真实播放比例，再乘以歌曲时长。歌词和进度从此使用同一个真实位置。
            if app_name.startswith("网易云音乐"):
                # 进度线持续移动是实际正在播放的直接证据。部分版本 SMTC 的
                # PlaybackStatus 会短暂报成 Paused；有新鲜像素证据时以它为准。
                now = time.monotonic()
                # 普通暂停直接尊重 SMTC：暂停前刚动过一次的进度像素不能把“暂停”覆盖成“播放”。
                # 仅当 SMTC 持续报 Paused，但进度线在观察到暂停之后又真实前进，才恢复为 Playing，
                # 以兼容少数客户端短暂误报 Paused 的版本。
                if status_raw == "Playing":
                    self._smtc_pause_since = 0.0
                elif status_raw == "Paused":
                    if self._smtc_pause_since <= 0:
                        self._smtc_pause_since = now
                    if self._progress_probe.progressed_since(self._smtc_pause_since):
                        status_raw = "Playing"
                else:
                    self._smtc_pause_since = 0.0
                playing_now = status_raw == "Playing"
                # 窗口最小化时 PrintWindow 读不到进度线。刚重启且尚未完成首次像素
                # 校准时，不能从 0:00 重算整首歌，否则副屏会一直显示前奏歌词。
                elapsed_track = now - self._playback_since
                if (not self._visual_anchored and duration > 0
                        and not (visual is not None and elapsed_track >= 1.0)):
                    restored = self._checkpoint_position(title, artist, duration, playing_now, now)
                    if restored is not None:
                        position = restored
                        self._timeline_key = self._visual_key
                        self._timeline_position = restored
                        self._timeline_reported = 0.0
                        self._timeline_wall = now
                        self._timeline_playing = playing_now
                # 切歌/启动后的第一秒是客户端重绘唱片、进度线归零和歌词加载的交叠区。
                # 等这一段完成后再用真实进度锚定，避免把过渡图形误当成半首歌的位置。
                if visual is not None and duration > 0 and now - self._playback_since >= 1.0:
                    self._visual_anchored = True
                    key = (title, artist)
                    playing = status_raw == "Playing"
                    # 进度条以整像素绘制，末端天然向下量化半个像素；再补偿到下一次 200ms
                    # 轮询的平均等待，避免歌词换行系统性落后官方客户端。
                    actual = visual * duration
                    if playing:
                        actual += duration / 2200.0 + .09
                    actual = max(0.0, min(duration, actual))
                    if self._visual_key != key or abs(self._visual_duration - duration) > .2:
                        position = actual
                        self._visual_fraction, self._visual_position, self._visual_wall = visual, actual, now
                    elif playing != self._visual_playing:
                        # 暂停时冻结；从暂停恢复时从冻结位置继续。
                        position = self._visual_position + ((now - self._visual_wall) if self._visual_playing else 0.0)
                        position = min(duration, position)
                        self._visual_position, self._visual_wall = position, now
                    elif abs(visual - self._visual_fraction) > 1e-9:
                        # 网易云界面进度条约每秒跳一格；新真实值到达时重新锚定。
                        predicted = self._visual_position + ((now - self._visual_wall) if self._visual_playing else 0.0)
                        predicted = min(duration, predicted)
                        # 进度线由整像素绘制，交界处偶尔会左右抖一格。正常播放时小幅
                        # 回退不能把已推进的歌词带回上一句；只有明显且持续的拖动/回退
                        # （差值超过 2.5 秒）才真正倒回。
                        if playing and actual < predicted - 2.5:
                            position = actual
                        elif playing:
                            position = max(predicted, actual)
                        else:
                            position = actual
                        position = max(0.0, min(duration, position))
                        self._visual_fraction, self._visual_position, self._visual_wall = visual, position, now
                    else:
                        # 两格之间按真实锚点平滑推进，每 200 ms 更新一次，避免整秒卡顿。
                        position = min(duration, self._visual_position + ((now - self._visual_wall) if self._visual_playing else 0.0))
                    self._visual_key, self._visual_duration, self._visual_playing = key, duration, playing
                    self._timeline_key = key
                    self._timeline_position = position
                    self._timeline_reported = 0.0 if reported is None else reported
                    self._timeline_wall = now
                    self._timeline_playing = playing
                if duration > 0 and (self._visual_anchored or estimated_timeline):
                    self._save_checkpoint(title, artist, album, duration, position, playing_now)
            progress = round(min(100.0, position / duration * 100.0), 1) if duration > 0 else 0.0
            values.update(media_title=title, media_artist=artist, media_album=album,
                          media_status=translated.get(status_raw, status_raw or "无媒体"),
                          media_app=app_name,
                          media_position_seconds=round(position, 1), media_duration_seconds=round(duration, 1),
                          media_position=_clock(position), media_duration=_clock(duration), media_progress=progress)
            # 像素进度线包含整像素量化与客户端重绘延迟，保留 0.25 s 补偿；后台
            # 隐藏模式使用连续单调时钟，不再叠加这 0.25 s，否则换句会稳定偏慢。
            lyric_delay = LYRIC_DISPLAY_DELAY if self._visual_anchored else LYRIC_ESTIMATED_DELAY
            lyric_delay -= self._sync_offset
            values.update(self.lyrics.snapshot(max(0.0, position - lyric_delay)))
            values["_album_artwork"] = self.lyrics.resolved_artwork()
        else:
            self._timeline_key = None
            self._visual_key = None
            self._playback_token = None
            self._playback_since = 0.0
            self._smtc_pause_since = 0.0
            self._visual_anchored = False
            self.lyrics.request("", "", "", 0.0)
        values["_media_sampled_at"] = time.monotonic()
        with self._lock:
            self._values = values

    def _effective_position(self, key, reported, duration, playing):
        now = time.monotonic()
        if reported is None:
            # 网易云隐藏到后台/迷你歌词后 SMTC 与 PrintWindow 都不可用。沿用
            # 最小化前最后观测到的真实时间轴，并按单调时钟继续推进。
            if key != self._timeline_key:
                self._timeline_key = key
                self._timeline_position = 0.0
                self._timeline_reported = 0.0
                self._timeline_wall = now
            else:
                dt = max(0.0, min(5.0, now - self._timeline_wall))
                if self._timeline_playing:
                    self._timeline_position += dt
                self._timeline_wall = now
            self._timeline_playing = playing
            position = self._timeline_position
            return min(position, duration) if duration > 0 else position
        if key != self._timeline_key:
            self._timeline_key = key
            self._timeline_position = reported
            self._timeline_reported = reported
            self._timeline_wall = now
            self._timeline_playing = playing
            return min(reported, duration) if duration > 0 else reported
        dt = max(0.0, min(5.0, now - self._timeline_wall))
        predicted = self._timeline_position + (dt if self._timeline_playing else 0.0)
        changed = abs(reported - self._timeline_reported) > .05
        # 报告值从 0 变成 0 且本地时间在前进：这是客户端时间轴未更新，继续走本地时钟。
        stale_zero = reported == 0 and self._timeline_reported == 0 and predicted > 1.5
        if changed and not stale_zero:
            position = reported
        elif playing:
            position = predicted
        else:
            position = self._timeline_position
        if duration > 0:
            position = min(position, duration)
        self._timeline_position = position
        self._timeline_reported = reported
        self._timeline_wall = now
        self._timeline_playing = playing
        return position

    def stop(self):
        data = self.snapshot()
        try:
            self._save_checkpoint(data.get("media_title", ""), data.get("media_artist", ""),
                                  data.get("media_album", ""), float(data.get("media_duration_seconds") or 0),
                                  float(data.get("media_position_seconds") or 0),
                                  data.get("media_status") in ("播放中", "正在播放", "Playing"), force=True)
        except (TypeError, ValueError):
            pass
        self.lyrics.stop()
        proc = self._process
        if proc is not None and proc.poll() is None:
            proc.terminate()

    def snapshot(self):
        with self._lock:
            return dict(self._values)


class NetworkProbe:
    """每秒一次 ICMP 往返时延，计算延迟、抖动与最近 20 次丢包率。"""

    def __init__(self, host="223.5.5.5"):
        self.host = host
        self._lock = threading.Lock()
        self._values = {"ping_ms": "—", "ping_jitter_ms": 0.0, "ping_loss": 0.0}
        self._history = deque(maxlen=20)
        self._diffs = deque(maxlen=20)
        self._last = None
        threading.Thread(target=self._loop, name="network-probe", daemon=True).start()

    def _loop(self):
        while True:
            started = time.monotonic()
            try:
                self._poll()
            except Exception:
                pass
            time.sleep(max(0.05, 1.0 - (time.monotonic() - started)))

    def _poll(self):
        r = subprocess.run(["ping", "-n", "1", "-w", "1000", self.host], capture_output=True, timeout=2.0,
                           creationflags=NO_WINDOW)
        text = r.stdout.decode("mbcs", errors="replace")
        m = re.search(r"(?:time|时间)\s*([=<])\s*(\d+)\s*ms", text, re.IGNORECASE)
        ok = r.returncode == 0 and m is not None
        self._history.append(ok)
        if ok:
            ms = float(m.group(2))
            if self._last is not None:
                self._diffs.append(abs(ms - self._last))
            self._last = ms
            latency = int(round(ms))
        else:
            latency = "—"
        jitter = round(sum(self._diffs) / len(self._diffs), 1) if self._diffs else 0.0
        loss = round((self._history.count(False) / len(self._history)) * 100.0, 1) if self._history else 0.0
        with self._lock:
            self._values = {"ping_ms": latency, "ping_jitter_ms": jitter, "ping_loss": loss}

    def snapshot(self):
        with self._lock:
            return dict(self._values)
