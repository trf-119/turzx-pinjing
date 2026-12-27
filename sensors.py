"""Coleta de dados do PC.

Fontes:
- psutil: CPU, RAM, disco, rede, uptime.
- Windows (WMI): nome e fabricante da CPU e da GPU.
- nvidia-smi: GPU NVIDIA (uso, temperatura, memória, potência, ventoinha).
- MSI Afterburner (recomendado): temperatura/potência da CPU e todos os dados da GPU.
- PresentMon (incluído; exige executar como administrador) ou RivaTuner Statistics Server: FPS do jogo.
- LibreHardwareMonitor (opcional, reserva): via o "Remote Web Server" dele (porta 8085).
"""
import ctypes
import json
import os
import platform
import re
import subprocess
import threading
import time
import urllib.request
from collections import deque
from datetime import datetime

import afterburner
import psutil
from extras import MediaInfo, NetworkProbe
from fps import FpsReader, rtss_running
from paths import DATA_DIR

DAYS = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
MONTHS = ["1月", "2月", "3月", "4月", "5月", "6月", "7月", "8月", "9月", "10月", "11月", "12月"]
HISTORY_LEN = 120
# 与实时数值共用同一条 2 分钟时间轴。把可绘制的遥测都纳入历史，
# 现有仪表卡就能直接读取功耗、显存、帧率、延迟等真实曲线，不必另建数据源。
HISTORY_KEYS = (
    "cpu_percent", "cpu_freq", "cpu_temp", "cpu_power", "ram_percent", "ram_used",
    "gpu_percent", "gpu_temp", "gpu_power", "gpu_mem_used", "gpu_mem_percent", "gpu_fan", "gpu_clock",
    "fps", "frametime", "net_down", "net_up", "ping_ms", "ping_jitter_ms", "ping_loss",
    "disk_read_kbps", "disk_write_kbps", "disk_percent", "media_progress",
)


def format_uptime(seconds: int) -> str:
    """运行时长：只保留非零单位，例如 332 秒显示为“5分钟32秒”。"""
    seconds = max(0, int(seconds))
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    parts = [(days, "天"), (hours, "小时"), (minutes, "分钟"), (secs, "秒")]
    return "".join(f"{value}{unit}" for value, unit in parts if value) or "0秒"

# Descrição dos valores disponíveis (mostrada no editor).
CATALOG = {
    "cpu_percent": "CPU 占用率（%）", "cpu_freq": "CPU 频率（MHz）", "cpu_temp": "CPU 温度（°C）*Afterburner",
    "cpu_power": "CPU 功耗（W）*Afterburner", "cpu_name": "CPU 型号（简短）", "cpu_name_full": "CPU 型号（完整）",
    "cpu_vendor": "CPU 厂商", "cpu_cores": "核心 / 线程数",
    "ram_percent": "内存占用率（%）", "ram_used": "已用内存（GB）", "ram_total": "内存总量（GB）",
    "gpu_percent": "GPU 占用率（%）", "gpu_temp": "GPU 温度（°C）", "gpu_mem_percent": "显存占用率（%）",
    "gpu_mem_used": "已用显存（GB）", "gpu_power": "GPU 功耗（W）", "gpu_fan": "GPU 风扇转速（%）",
    "gpu_clock": "GPU 频率（MHz）", "gpu_name": "GPU 型号（简短）", "gpu_name_full": "GPU 型号（完整）",
    "gpu_vendor": "GPU 厂商", "gpu_mem_total": "显存总量（GB）",
    "fps": "游戏 FPS", "frametime": "帧生成时间（ms）", "fps_app": "当前测量的游戏",
    "game_assistant_status": "游戏助手状态", "game_session_name": "本次游戏名称",
    "game_session_elapsed": "本次游戏时长（时:分:秒）", "game_session_elapsed_text": "本次游戏时长（中文）",
    "game_session_start": "本次游戏开始时间", "game_session_fps_avg": "本次游戏平均 FPS",
    "game_session_fps_peak": "本次游戏峰值 FPS", "game_session_fps_low": "本次游戏最低 FPS",
    "game_recent_games": "最近游戏名称", "game_recent_summary": "最近游戏与时长",
    "steam_status": "Steam 本地数据状态", "steam_recent_game": "Steam 最近游玩游戏",
    "steam_recent_playtime": "Steam 最近游戏时长", "steam_recent_summary": "Steam 最近游戏列表",
    "steam_installed_count": "Steam 已安装游戏数",
    "disk_percent": "C 盘使用率（%）", "disk_read_kbps": "磁盘读取速度（MB/s）", "disk_write_kbps": "磁盘写入速度（MB/s）",
    "net_down": "下载速度（MB/s）", "net_up": "上传速度（MB/s）",
    "ping_ms": "网络延迟（ms）", "ping_jitter_ms": "网络抖动（ms）", "ping_loss": "最近丢包率（%）",
    "media_title": "歌曲名", "media_artist": "歌手", "media_album": "专辑名",
    "media_status": "播放状态", "media_app": "播放器", "media_progress": "播放进度（%）",
    "media_position": "已播放时间", "media_duration": "歌曲总时长",
    "media_lyric": "当前歌词（同步）", "media_lyric_next": "下一句歌词", "media_lyric_prev": "上一句歌词",
    "media_lyric_translation": "当前歌词翻译", "media_lyric_source": "歌词来源",
    "uptime": "已运行时间", "time": "时间（HH:MM）", "time_s": "时间（HH:MM:SS）", "date": "日期（dd/mm/yyyy）",
    "weekday": "星期", "day": "日", "month": "月份缩写", "hostname": "电脑名称",
    "weather_city": "城市", "weather_temp": "温度（°C）", "weather_feels": "体感温度（°C）",
    "weather_desc": "天气状况", "weather_hum": "湿度（%）", "weather_wind": "风速（km/h）",
    "weather_max": "今日最高温（°C）", "weather_min": "今日最低温（°C）", "weather_rain": "降水概率（%）",
    "weather_sunrise": "日出时间", "weather_sunset": "日落时间", "weather_wind_dir": "风向（°）", "weather_uv": "紫外线指数",
}


def vendor_of(name):
    n = (name or "").lower()
    if "nvidia" in n or "geforce" in n or "quadro" in n or re.search(r"\b(rtx|gtx)\b", n):
        return "NVIDIA"
    if "amd" in n or "radeon" in n or "ryzen" in n or "athlon" in n or "threadripper" in n:
        return "AMD"
    if "intel" in n or "core(tm)" in n or "arc" in n.split():
        return "Intel"
    return ""


def short_cpu(name):
    n = re.sub(r"\((R|TM)\)", "", name or "", flags=re.I)
    n = re.sub(r"\b(AMD|Intel|Processor|CPU|with Radeon Graphics)\b", "", n, flags=re.I)
    n = re.sub(r"\d+-Core|@.*$", "", n)
    return re.sub(r"\s+", " ", n).strip()


def short_gpu(name):
    n = re.sub(r"\((R|TM)\)", "", name or "", flags=re.I)
    n = re.sub(r"\b(NVIDIA|GeForce|AMD|Intel|Graphics|Laptop GPU)\b", "", n, flags=re.I)
    return re.sub(r"\s+", " ", n).strip() or name


def _volume_label(root):
    buf = ctypes.create_unicode_buffer(261)
    try:
        ok = ctypes.windll.kernel32.GetVolumeInformationW(root, buf, 261, None, None, None, None, 0)
        return buf.value if ok else ""
    except Exception:
        return ""


def read_drives():
    """Unidades fixas (HD/SSD) com uso em GB."""
    drives = []
    for p in psutil.disk_partitions(all=False):
        if "fixed" not in p.opts.lower() and p.fstype == "":
            continue
        if "cdrom" in p.opts.lower() or "removable" in p.opts.lower():
            continue
        try:
            u = psutil.disk_usage(p.mountpoint)
        except OSError:
            continue
        letter = p.device[:1].upper()
        drives.append({"letter": letter, "label": _volume_label(p.mountpoint), "percent": u.percent,
                       "used": round(u.used / 2**30), "total": round(u.total / 2**30), "free": round(u.free / 2**30)})
    return drives


def drive_values(drives):
    v = {}
    for d in drives:
        k = d["letter"].lower()
        v.update({f"disk_{k}_percent": d["percent"], f"disk_{k}_used": d["used"], f"disk_{k}_total": d["total"],
                  f"disk_{k}_free": d["free"], f"disk_{k}_label": d["label"] or f"磁盘 {d['letter']}:"})
    return v


def _hardware():
    """Nomes da CPU e da GPU principal pelo Windows (funciona com NVIDIA, AMD e Intel)."""
    ps = ("$c=Get-CimInstance Win32_Processor | Select-Object -First 1;"
          "$g=Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM;"
          "@{cpu=$c.Name;cores=$c.NumberOfCores;threads=$c.NumberOfLogicalProcessors;gpus=@($g)} | ConvertTo-Json -Compress")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                             timeout=15, creationflags=0x08000000).stdout
        d = json.loads(out)
    except Exception:
        d = {"cpu": platform.processor(), "gpus": []}
    gpus = [g for g in d.get("gpus") or [] if g and g.get("Name") and "basic" not in g["Name"].lower()
            and "virtual" not in g["Name"].lower()]
    # prefere a placa dedicada: NVIDIA/AMD antes da Intel integrada
    gpus.sort(key=lambda g: {"NVIDIA": 0, "AMD": 1, "Intel": 2}.get(vendor_of(g["Name"]), 3))
    cpu = (d.get("cpu") or "").strip()
    gpu = gpus[0]["Name"].strip() if gpus else ""
    return {"cpu_name_full": cpu, "cpu_name": short_cpu(cpu), "cpu_vendor": vendor_of(cpu),
            "cpu_cores": f"{d.get('cores', '?')}C / {d.get('threads', '?')}T",
            "gpu_name_full": gpu, "gpu_name": short_gpu(gpu), "gpu_vendor": vendor_of(gpu)}


class Sensors:
    def __init__(self, lhm_url="http://127.0.0.1:8085/data.json"):
        self.lhm_url = lhm_url
        self.values = {k: 0 for k in CATALOG}
        self.values.update(hostname=platform.node(), cpu_temp="—", cpu_power="—", cpu_name="", gpu_name="",
                           cpu_vendor="", gpu_vendor="", cpu_name_full="", gpu_name_full="", cpu_cores="")
        self.values.update(media_title="", media_artist="", media_album="", media_status="无媒体", media_app="",
                           media_position="0:00", media_duration="0:00", weather_sunrise="", weather_sunset="",
                           media_lyric="", media_lyric_next="", media_lyric_prev="", media_lyric_translation="", media_lyric_source="",
                           ping_ms="—")
        threading.Thread(target=lambda: self.values.update(_hardware()), daemon=True).start()
        self.drives = read_drives()
        self._drives_t = time.time()
        self.values.update(drive_values(self.drives))
        for d in self.drives:  # aparecem na lista de valores do editor
            k, name = d["letter"].lower(), f"{d['letter']}:"
            CATALOG.update({f"disk_{k}_percent": f"磁盘 {name} 使用率（%）", f"disk_{k}_free": f"{name} 可用空间（GB）",
                            f"disk_{k}_used": f"{name} 已用空间（GB）", f"disk_{k}_total": f"{name} 总容量（GB）",
                            f"disk_{k}_label": f"{name} 卷标"})
        self.history = {k: deque([0] * HISTORY_LEN, maxlen=HISTORY_LEN) for k in HISTORY_KEYS}
        # 首次拿到真实读数时用当前值预热整条历史，启动瞬间的曲线就是平缓基线，
        # 不会出现“前两分钟全是 0、最后一秒突然拔高”的假断层。
        self._history_ready = set()
        self._net = psutil.net_io_counters()
        self._net_t = time.time()
        self._disk_io = psutil.disk_io_counters()
        self._disk_io_t = time.time()
        self.network = NetworkProbe()
        self.media = MediaInfo(os.path.join(DATA_DIR, "lyrics"))
        self._lock = threading.Lock()
        self.fps = FpsReader()
        psutil.cpu_percent()
        threading.Thread(target=self._loop, daemon=True).start()

    def snapshot(self):
        with self._lock:
            v = dict(self.values)
        # 媒体是逐帧变化的实时数据：绕过 1 Hz 传感器缓存，每次渲染/API 都取最新快照。
        v.update(self.media.snapshot())
        now = datetime.now()
        v.update(time=now.strftime("%H:%M"), time_s=now.strftime("%H:%M:%S"), date=now.strftime("%d/%m/%Y"),
                 weekday=DAYS[now.weekday()], day=now.day, month=MONTHS[now.month - 1])
        return v

    def stop(self):
        self.media.stop()

    def _loop(self):
        while True:
            try:
                self._poll()
            except Exception as e:  # sensor com problema não pode derrubar o app
                print("sensores:", e)
            time.sleep(1)

    def _poll(self):
        v = {}
        v["cpu_percent"] = psutil.cpu_percent()
        f = psutil.cpu_freq()
        v["cpu_freq"] = round(f.current) if f else 0
        m = psutil.virtual_memory()
        v["ram_percent"] = m.percent
        v["ram_used"] = round(m.used / 2**30, 1)
        v["ram_total"] = round(m.total / 2**30, 1)
        if time.time() - self._drives_t > 30:
            self.drives = read_drives()
            self._drives_t = time.time()
        v.update(drive_values(self.drives))
        v["disk_percent"] = v.get("disk_c_percent", 0)
        n, t = psutil.net_io_counters(), time.time()
        dt = max(t - self._net_t, 0.001)
        # 变量名保留历史名称 _kbps/net_*，单位统一改为 MB/s（1 MB = 1024 KB）。
        v["net_down"] = round((n.bytes_recv - self._net.bytes_recv) / 1048576 / dt, 3)
        v["net_up"] = round((n.bytes_sent - self._net.bytes_sent) / 1048576 / dt, 3)
        self._net, self._net_t = n, t
        dio = psutil.disk_io_counters()
        ddt = max(t - self._disk_io_t, 0.001)
        if dio is not None and self._disk_io is not None:
            v["disk_read_kbps"] = round((dio.read_bytes - self._disk_io.read_bytes) / 1048576 / ddt, 3)
            v["disk_write_kbps"] = round((dio.write_bytes - self._disk_io.write_bytes) / 1048576 / ddt, 3)
        else:
            v["disk_read_kbps"] = 0
            v["disk_write_kbps"] = 0
        if dio is not None:
            self._disk_io, self._disk_io_t = dio, t
        v.update(self.network.snapshot())
        v.update(self.media.snapshot())
        up = int(time.time() - psutil.boot_time())
        v["uptime"] = format_uptime(up)
        v.update(fps="—", frametime="—", fps_app="", fps_source="")
        v.update(self._nvidia())
        lhm = self._lhm()
        v.update({k: x for k, x in lhm.items() if k not in v})
        try:
            ab = afterburner.read()  # o Afterburner é a fonte principal quando está aberto
            v.update(ab)
            v["afterburner"] = bool(ab)
            v.update(self.fps.read())  # PresentMon, senão RivaTuner (ambos mais precisos que o do Afterburner)
            v["rtss"] = rtss_running()
            v["presentmon"] = self.fps.status()
        except Exception as e:
            print("afterburner/rtss:", e)
        with self._lock:
            self.values.update(v)
            for k, h in self.history.items():
                val = self.values.get(k, 0)
                numeric = isinstance(val, (int, float)) and not isinstance(val, bool)
                if k not in self._history_ready:
                    # 有些遥测不可用时会暂存数值 0；等待首个真实非零值再预热。
                    zero_ok = k in ("cpu_percent", "net_down", "net_up", "disk_read_kbps", "disk_write_kbps", "ping_loss", "media_progress")
                    if numeric and (val != 0 or zero_ok):
                        h.extend([float(val)] * len(h))
                        self._history_ready.add(k)
                    continue
                # 传感器暂时无值时延续上一个有效基线；当前读数不可用时控件会自行隐藏。
                h.append(float(val) if numeric else h[-1])

    def _nvidia(self):
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total,"
                 "power.draw,fan.speed,clocks.gr", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5, creationflags=0x08000000).stdout
            name, util, temp, mu, mt, pw, fan, clk = [x.strip() for x in out.splitlines()[0].split(",")]
            num = lambda s: float(s) if s.replace(".", "", 1).isdigit() else 0
            return {"gpu_percent": num(util), "gpu_temp": num(temp), "gpu_mem_total": round(num(mt) / 1024, 1),
                    "gpu_mem_used": round(num(mu) / 1024, 1),
                    "gpu_mem_percent": round(num(mu) / max(num(mt), 1) * 100), "gpu_power": round(num(pw)),
                    "gpu_fan": num(fan), "gpu_clock": num(clk)}
        except Exception:
            return {}

    def _lhm(self):
        """Lê temperatura e potência da CPU do LibreHardwareMonitor, se estiver rodando."""
        try:
            data = json.load(urllib.request.urlopen(self.lhm_url, timeout=0.5))
        except Exception:
            return {}
        found = {}

        def walk(node, path):
            text = node.get("Text", "")
            if node.get("Value") and not node.get("Children"):
                p = " / ".join(path + [text]).lower()
                val = node["Value"].split()[0].replace(",", ".")
                try:
                    val = float(val)
                except ValueError:
                    return
                if "temperatures" in p and ("tctl" in p or "package" in p or "cpu" in text.lower()) \
                        and ("ryzen" in p or "intel" in p or "cpu" in p) and "cpu_temp" not in found:
                    found["cpu_temp"] = round(val)
                if "powers" in p and "package" in p and "cpu_power" not in found:
                    found["cpu_power"] = round(val)
            for c in node.get("Children", []):
                walk(c, path + [text])

        walk(data, [])
        return found
