"""系统正在播放的声音 -> 音乐律动电平与频段。

通过 Windows WASAPI loopback 捕获所有可用的扬声器回环，计算 64 段对数频谱。
采集或 FFT 失败时返回静音数据，绝不影响屏幕监控主程序。
"""
import math
import threading
import time

BANDS = 64
SAMPLE_RATE = 48000
BLOCK = 4096
MIN_FREQ = 35.0
MAX_FREQ = 16000.0
FLOOR_DB = -58.0
RANGE_DB = 52.0


class MusicAnalyzer:
    def __init__(self):
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._states = {}
        self._thread = None
        self._error = ""

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._bootstrap, name="music-loopback", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _bootstrap(self):
        try:
            import numpy as np
            import soundcard as sc
        except Exception as e:
            self._error = f"{type(e).__name__}: {e}"
            print("音乐律动：无法加载音频采集模块：", e)
            return
        while not self._stop.is_set():
            try:
                devices = [m for m in sc.all_microphones(include_loopback=True) if getattr(m, "isloopback", False)]
            except Exception as e:
                self._error = str(e)
                print("音乐律动：无法枚举扬声器：", e)
                devices = []
            for mic in devices:
                if self._stop.is_set():
                    break
                if not any(t.name == f"music-{mic.id}" for t in threading.enumerate()):
                    threading.Thread(target=self._capture, args=(mic, sc, np), name=f"music-{mic.id}", daemon=True).start()
            self._stop.wait(5.0)

    def _capture(self, mic, sc, np):
        window = np.hanning(BLOCK).astype(np.float32)
        freqs = np.fft.rfftfreq(BLOCK, 1.0 / SAMPLE_RATE)
        edges = np.geomspace(MIN_FREQ, MAX_FREQ, BANDS + 1)
        masks = []
        for i in range(BANDS):
            m = (freqs >= edges[i]) & (freqs < edges[i + 1])
            if not m.any():
                m[np.argmin(np.abs(freqs - (edges[i] + edges[i + 1]) / 2))] = True
            masks.append(m)
        window_sum = float(window.sum())
        smooth = np.zeros(BANDS, dtype=np.float32)
        peaks = np.zeros(BANDS, dtype=np.float32)
        while not self._stop.is_set():
            try:
                channels = max(1, min(2, int(mic.channels)))
                with mic.recorder(samplerate=SAMPLE_RATE, channels=channels, blocksize=BLOCK) as recorder:
                    while not self._stop.is_set():
                        data = recorder.record(numframes=BLOCK)
                        mono = np.asarray(data, dtype=np.float32).mean(axis=1)
                        # Keep the capture alive even if a driver returns extra samples.
                        if len(mono) < BLOCK:
                            continue
                        mono = mono[:BLOCK]
                        rms = float(np.sqrt(np.mean(mono * mono)))
                        spectrum = np.abs(np.fft.rfft(mono * window)) * (2.0 / max(window_sum, 1.0))
                        energy = np.array([math.sqrt(float(np.sum(spectrum[m] ** 2))) for m in masks], dtype=np.float32)
                        db = 20.0 * np.log10(energy + 1e-7)
                        values = np.clip((db - FLOOR_DB) / RANGE_DB, 0.0, 1.0)
                        # Fast response for beats, slower release for readable falling bars.
                        smooth = np.where(values > smooth, smooth * 0.22 + values * 0.78, smooth * 0.86 + values * 0.14)

                        def band_db(lo, hi, energy=energy):
                            sel = (edges[:-1] >= lo) & (edges[:-1] < hi)
                            if not sel.any():
                                return 0.0
                            level = float(np.sqrt(np.sum(energy[sel] ** 2)))
                            return float(np.clip((20 * np.log10(level + 1e-7) - FLOOR_DB) / RANGE_DB * 100, 0, 100))

                        level = float(np.clip((20 * math.log10(rms + 1e-7) - FLOOR_DB) / RANGE_DB * 100, 0, 100))
                        peaks = np.maximum(smooth, peaks - 0.022)
                        with self._lock:
                            self._states[mic.id] = {
                                "time": time.monotonic(), "bands": smooth.copy(), "peaks": peaks.copy(),
                                "level": level, "bass": band_db(0, 250), "mid": band_db(250, 4000), "treble": band_db(4000, 20000),
                            }
                        self._error = ""
            except Exception as e:
                self._error = str(e)
                self._stop.wait(2.0)

    def snapshot(self):
        zero = (0.0,) * BANDS
        now = time.monotonic()
        with self._lock:
            live = [s for s in self._states.values() if now - s["time"] < 0.5]
            if not live:
                return {"music_bands": zero, "music_peaks": zero, "music_level": 0.0, "music_bass": 0.0,
                        "music_mid": 0.0, "music_treble": 0.0, "music_active": False}
            bands = [max(float(s["bands"][i]) for s in live) for i in range(BANDS)]
            peaks = [max(float(s["peaks"][i]) for s in live) for i in range(BANDS)]
            return {"music_bands": tuple(bands), "music_peaks": tuple(peaks),
                    "music_level": round(max(s["level"] for s in live), 1),
                    "music_bass": round(max(s["bass"] for s in live), 1),
                    "music_mid": round(max(s["mid"] for s in live), 1),
                    "music_treble": round(max(s["treble"] for s in live), 1), "music_active": True}
