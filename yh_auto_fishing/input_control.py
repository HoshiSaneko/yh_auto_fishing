import ctypes
import ctypes.wintypes
import time
from typing import List, Optional, Tuple

try:
    import keyboard  # type: ignore
except ImportError:
    keyboard = None

try:
    import pydirectinput  # type: ignore
except ImportError:
    pydirectinput = None


USER32 = ctypes.windll.user32
KERNEL32 = ctypes.windll.kernel32

SW_RESTORE = 9
KEYEVENTF_SCANCODE = 0x0008
KEYEVENTF_KEYUP = 0x0002
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

SCAN_CODES = {
    "a": 0x1E,
    "d": 0x20,
    "e": 0x12,
    "esc": 0x01,
    "f": 0x21,
    "q": 0x10,
    "r": 0x13,
    "s": 0x1F,
    "space": 0x39,
    "w": 0x11,
}

VK_CODES = {
    "a": 0x41,
    "d": 0x44,
    "e": 0x45,
    "esc": 0x1B,
    "f": 0x46,
    "q": 0x51,
    "r": 0x52,
    "s": 0x53,
    "space": 0x20,
    "w": 0x57,
}

ALIASES = {
    " ": "space",
    "escape": "esc",
}


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.wintypes.WORD),
        ("wScan", ctypes.wintypes.WORD),
        ("dwFlags", ctypes.wintypes.DWORD),
        ("time", ctypes.wintypes.DWORD),
        ("dwExtraInfo", ctypes.wintypes.WPARAM),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.wintypes.LONG),
        ("dy", ctypes.wintypes.LONG),
        ("mouseData", ctypes.wintypes.DWORD),
        ("dwFlags", ctypes.wintypes.DWORD),
        ("time", ctypes.wintypes.DWORD),
        ("dwExtraInfo", ctypes.wintypes.WPARAM),
    ]


class INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT)]


class MOUSEINPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.wintypes.DWORD), ("union", INPUTUNION)]


class MOUSE_EVENT_INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.wintypes.DWORD), ("union", MOUSEINPUTUNION)]


USER32.SendInput.argtypes = (ctypes.wintypes.UINT, ctypes.c_void_p, ctypes.c_int)
USER32.SendInput.restype = ctypes.wintypes.UINT


def _normalize_key(key: str) -> str:
    normalized = key.strip().lower()
    return ALIASES.get(normalized, normalized)


def _enum_windows() -> List[Tuple[int, str]]:
    handles = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def callback(hwnd: int, lparam: int) -> bool:
        del lparam
        if not USER32.IsWindowVisible(hwnd):
            return True
        length = USER32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        USER32.GetWindowTextW(hwnd, buffer, length + 1)
        handles.append((hwnd, buffer.value))
        return True

    USER32.EnumWindows(callback, 0)
    return handles


def find_window(title_keyword: str) -> int:
    keyword = title_keyword.lower()
    for hwnd, title in _enum_windows():
        if keyword in title.lower():
            return hwnd
    raise RuntimeError("找不到标题包含 %r 的窗口" % title_keyword)


def get_window_client_rect(hwnd: int) -> Tuple[int, int, int, int]:
    rect = ctypes.wintypes.RECT()
    USER32.GetClientRect(hwnd, ctypes.byref(rect))
    point = ctypes.wintypes.POINT(rect.left, rect.top)
    USER32.ClientToScreen(hwnd, ctypes.byref(point))
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    if width <= 0 or height <= 0:
        raise RuntimeError("窗口客户区无效")
    return point.x, point.y, width, height


def activate_window(hwnd: int) -> None:
    foreground = USER32.GetForegroundWindow()
    current_thread = KERNEL32.GetCurrentThreadId()
    foreground_thread = USER32.GetWindowThreadProcessId(foreground, None)
    target_thread = USER32.GetWindowThreadProcessId(hwnd, None)

    USER32.AttachThreadInput(current_thread, foreground_thread, True)
    USER32.AttachThreadInput(current_thread, target_thread, True)
    try:
        USER32.ShowWindow(hwnd, SW_RESTORE)
        USER32.BringWindowToTop(hwnd)
        USER32.SetForegroundWindow(hwnd)
        USER32.SetFocus(hwnd)
    finally:
        USER32.AttachThreadInput(current_thread, target_thread, False)
        USER32.AttachThreadInput(current_thread, foreground_thread, False)


class GameKeyInput:
    def __init__(self, window_title: str = "\u5f02\u73af") -> None:
        self.window_title = window_title

    def press(
        self,
        key: str,
        duration: float = 0.08,
        repeats: int = 1,
        repeat_interval: float = 0.0,
        focus_window: bool = True,
    ) -> None:
        normalized_key = _normalize_key(key)
        repeats = max(1, repeats)

        if focus_window:
            hwnd = find_window(self.window_title)
            activate_window(hwnd)
            time.sleep(0.02)

        for index in range(repeats):
            self._press_once(normalized_key, duration)
            if index < repeats - 1 and repeat_interval > 0:
                time.sleep(repeat_interval)

    def left_click(
        self,
        x: Optional[int] = None,
        y: Optional[int] = None,
        focus_window: bool = True,
        relative_to_window: bool = True,
        press_duration: float = 0.03,
    ) -> None:
        hwnd = find_window(self.window_title)
        left, top, width, height = get_window_client_rect(hwnd)

        if focus_window:
            activate_window(hwnd)
            time.sleep(0.02)

        if x is None or y is None:
            screen_x = left + width // 2
            screen_y = top + height // 2
        elif relative_to_window:
            screen_x = left + x
            screen_y = top + y
        else:
            screen_x = x
            screen_y = y

        self._set_cursor_pos(screen_x, screen_y)
        time.sleep(0.01)
        self._send_left_button(False)
        time.sleep(press_duration)
        self._send_left_button(True)

    def _press_once(self, key: str, duration: float) -> None:
        sent = False
        if self._tap_send_input_scan(key, duration):
            sent = True
        if self._tap_send_input_vk(key, duration):
            sent = True
        if self._tap_keybd_event(key, duration):
            sent = True
        if self._tap_pydirectinput(key, duration):
            sent = True
        if self._tap_keyboard(key, duration):
            sent = True

        if not sent:
            raise RuntimeError("没有可用的按键发送方式，或按键 %r 尚未映射" % key)

    def _tap_send_input_scan(self, key: str, duration: float) -> bool:
        scan_code = SCAN_CODES.get(key)
        if scan_code is None:
            return False
        if not self._send_scan(scan_code, False):
            return False
        time.sleep(duration)
        return self._send_scan(scan_code, True)

    def _tap_send_input_vk(self, key: str, duration: float) -> bool:
        vk = VK_CODES.get(key)
        if vk is None:
            return False
        if not self._send_vk(vk, False):
            return False
        time.sleep(duration)
        return self._send_vk(vk, True)

    def _tap_keybd_event(self, key: str, duration: float) -> bool:
        vk = VK_CODES.get(key)
        if vk is None:
            return False
        USER32.keybd_event(vk, 0, 0, 0)
        time.sleep(duration)
        USER32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        return True

    def _tap_pydirectinput(self, key: str, duration: float) -> bool:
        if pydirectinput is None:
            return False
        try:
            pydirectinput.keyDown(key)
            time.sleep(duration)
            pydirectinput.keyUp(key)
            return True
        except Exception:
            return False

    def _tap_keyboard(self, key: str, duration: float) -> bool:
        if keyboard is None:
            return False
        try:
            keyboard.press(key)
            time.sleep(duration)
            keyboard.release(key)
            return True
        except Exception:
            return False

    @staticmethod
    def _send_scan(scan_code: int, key_up: bool) -> bool:
        flags = KEYEVENTF_SCANCODE | (KEYEVENTF_KEYUP if key_up else 0)
        input_struct = INPUT(
            type=INPUT_KEYBOARD,
            union=INPUTUNION(
                ki=KEYBDINPUT(
                    wVk=0,
                    wScan=scan_code,
                    dwFlags=flags,
                    time=0,
                    dwExtraInfo=0,
                )
            ),
        )
        sent = USER32.SendInput(1, ctypes.byref(input_struct), ctypes.sizeof(INPUT))
        return sent == 1

    @staticmethod
    def _send_vk(vk: int, key_up: bool) -> bool:
        flags = KEYEVENTF_KEYUP if key_up else 0
        input_struct = INPUT(
            type=INPUT_KEYBOARD,
            union=INPUTUNION(
                ki=KEYBDINPUT(
                    wVk=vk,
                    wScan=0,
                    dwFlags=flags,
                    time=0,
                    dwExtraInfo=0,
                )
            ),
        )
        sent = USER32.SendInput(1, ctypes.byref(input_struct), ctypes.sizeof(INPUT))
        return sent == 1

    @staticmethod
    def _set_cursor_pos(screen_x: int, screen_y: int) -> None:
        if not USER32.SetCursorPos(screen_x, screen_y):
            raise RuntimeError("移动鼠标失败")

    @staticmethod
    def _send_left_button(key_up: bool) -> None:
        flags = MOUSEEVENTF_LEFTUP if key_up else MOUSEEVENTF_LEFTDOWN
        input_struct = MOUSE_EVENT_INPUT(
            type=INPUT_MOUSE,
            union=MOUSEINPUTUNION(
                mi=MOUSEINPUT(
                    dx=0,
                    dy=0,
                    mouseData=0,
                    dwFlags=flags,
                    time=0,
                    dwExtraInfo=0,
                )
            ),
        )
        sent = USER32.SendInput(
            1,
            ctypes.byref(input_struct),
            ctypes.sizeof(MOUSE_EVENT_INPUT),
        )
        if sent != 1:
            raise RuntimeError("发送鼠标左键事件失败")


def press_game_key(
    key: str,
    window_title: str = "\u5f02\u73af",
    duration: float = 0.08,
    repeats: int = 1,
    repeat_interval: float = 0.0,
    focus_window: bool = True,
) -> None:
    sender = GameKeyInput(window_title=window_title)
    sender.press(
        key=key,
        duration=duration,
        repeats=repeats,
        repeat_interval=repeat_interval,
        focus_window=focus_window,
    )


def left_click_game_window(
    window_title: str = "\u5f02\u73af",
    x: Optional[int] = None,
    y: Optional[int] = None,
    focus_window: bool = True,
    relative_to_window: bool = True,
    press_duration: float = 0.03,
) -> None:
    sender = GameKeyInput(window_title=window_title)
    sender.left_click(
        x=x,
        y=y,
        focus_window=focus_window,
        relative_to_window=relative_to_window,
        press_duration=press_duration,
    )
