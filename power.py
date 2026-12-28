"""Avisos do Windows de desligamento, logoff e suspensão.

Muitas placas-mãe mantêm a USB alimentada com o PC desligado: sem este aviso, a tela ficaria acesa
mostrando o último quadro. Uma janela oculta (não exibida) recebe as mensagens do sistema.
"""
import ctypes
import threading
import uuid
from ctypes import wintypes

WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016
WM_POWERBROADCAST = 0x0218
PBT_APMSUSPEND = 0x0004
PBT_APMRESUMESUSPEND = 0x0007
PBT_APMRESUMEAUTOMATIC = 0x0012
PBT_POWERSETTINGCHANGE = 0x8013
DEVICE_NOTIFY_WINDOW_HANDLE = 0

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

_u32 = ctypes.WinDLL("user32", use_last_error=True)
_u32.DefWindowProcW.restype = LRESULT
_u32.DefWindowProcW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
_u32.CreateWindowExW.restype = wintypes.HWND
_u32.CreateWindowExW.argtypes = (wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                                 wintypes.HINSTANCE, wintypes.LPVOID)
_u32.GetMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
_u32.RegisterPowerSettingNotification.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD)
_u32.RegisterPowerSettingNotification.restype = wintypes.HANDLE
_u32.UnregisterPowerSettingNotification.argtypes = (wintypes.HANDLE,)
_u32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

_WINDOW_HANDLE = 0


class _WNDCLASS(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH), ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR)]


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


class _POWERBROADCAST_SETTING(ctypes.Structure):
    _fields_ = [("PowerSetting", _GUID), ("DataLength", wintypes.DWORD), ("Data", ctypes.c_ubyte * 4)]


def _guid(value):
    return _GUID.from_buffer_copy(uuid.UUID(value).bytes_le)


# Windows 电源设置 GUID：0=显示器关闭，1=开启，2=临时调暗（仍亮）。
GUID_CONSOLE_DISPLAY_STATE = _guid("6fe69556-704a-47a0-8f24-c28d936fda47")
DISPLAY_OFF, DISPLAY_ON, DISPLAY_DIMMED = 0, 1, 2


def display_state_from_lparam(lparam):
    """从 PBT_POWERSETTINGCHANGE 的 lParam 解析显示器状态，非目标 GUID 返回 None。"""
    if not lparam:
        return None
    setting = ctypes.cast(lparam, ctypes.POINTER(_POWERBROADCAST_SETTING)).contents
    if bytes(setting.PowerSetting) != bytes(GUID_CONSOLE_DISPLAY_STATE) or setting.DataLength < 4:
        return None
    return int.from_bytes(bytes(setting.Data[:4]), "little")


def watch(on_off, on_resume, on_monitor_off=None, on_monitor_on=None):
    """监听关机/睡眠与显示器单独息屏。

    on_off/on_resume 用于关机、注销、睡眠与恢复；on_monitor_off/on_monitor_on 用于电脑
    显示器因空闲、合盖或 Win+L 后自动息屏/重新点亮。未单独传入时复用 on_off/on_resume。
    """
    global _WINDOW_HANDLE
    on_monitor_off = on_monitor_off or on_off
    on_monitor_on = on_monitor_on or on_resume
    display_state = [None]

    def proc(hwnd, msg, wparam, lparam):
        if msg == WM_ENDSESSION and wparam:  # desligamento/logoff confirmado: ~5 s para terminar
            on_off()
            return 0
        if msg == WM_QUERYENDSESSION:
            return 1  # não impede o desligamento
        if msg == WM_POWERBROADCAST:
            if wparam == PBT_APMSUSPEND:
                on_off()
            elif wparam in (PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC):
                on_resume()
            elif wparam == PBT_POWERSETTINGCHANGE:
                state = display_state_from_lparam(lparam)
                if state is not None and state != display_state[0]:
                    display_state[0] = state
                    if state == DISPLAY_OFF:
                        on_monitor_off()
                    elif state in (DISPLAY_ON, DISPLAY_DIMMED):
                        on_monitor_on()
            return 1
        return _u32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def loop():
        global _WINDOW_HANDLE
        callback = WNDPROC(proc)  # referência mantida enquanto a thread vive
        hinst = ctypes.windll.kernel32.GetModuleHandleW(None)
        wc = _WNDCLASS(lpfnWndProc=callback, hInstance=hinst, lpszClassName="TURZXStudioPower")
        _u32.RegisterClassW(ctypes.byref(wc))
        # janela de nível superior (não exibida): janelas "message-only" não recebem esses avisos
        _WINDOW_HANDLE = _u32.CreateWindowExW(0, "TURZXStudioPower", "TURZX 屏境", 0, 0, 0, 0, 0, None, None, hinst, None) or 0
        notification = _u32.RegisterPowerSettingNotification(_WINDOW_HANDLE, ctypes.byref(GUID_CONSOLE_DISPLAY_STATE),
                                                             DEVICE_NOTIFY_WINDOW_HANDLE) if _WINDOW_HANDLE else None
        msg = wintypes.MSG()
        try:
            while _u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                _u32.TranslateMessage(ctypes.byref(msg))
                _u32.DispatchMessageW(ctypes.byref(msg))
        finally:
            if notification:
                _u32.UnregisterPowerSettingNotification(notification)

    threading.Thread(target=loop, daemon=True, name="avisos-do-windows").start()
