import ctypes
import ctypes.wintypes
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

try:
    from mss import MSS
except ImportError:
    MSS = None


USER32 = ctypes.windll.user32
GDI32 = ctypes.windll.gdi32

SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.wintypes.DWORD),
        ("biWidth", ctypes.wintypes.LONG),
        ("biHeight", ctypes.wintypes.LONG),
        ("biPlanes", ctypes.wintypes.WORD),
        ("biBitCount", ctypes.wintypes.WORD),
        ("biCompression", ctypes.wintypes.DWORD),
        ("biSizeImage", ctypes.wintypes.DWORD),
        ("biXPelsPerMeter", ctypes.wintypes.LONG),
        ("biYPelsPerMeter", ctypes.wintypes.LONG),
        ("biClrUsed", ctypes.wintypes.DWORD),
        ("biClrImportant", ctypes.wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", ctypes.wintypes.DWORD * 3),
    ]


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


def find_window_client(title_keyword: str) -> Tuple[int, int, int, int, int]:
    keyword = title_keyword.lower()
    for hwnd, title in _enum_windows():
        if keyword not in title.lower():
            continue
        rect = ctypes.wintypes.RECT()
        USER32.GetClientRect(hwnd, ctypes.byref(rect))
        point = ctypes.wintypes.POINT(rect.left, rect.top)
        USER32.ClientToScreen(hwnd, ctypes.byref(point))
        width = rect.right - rect.left
        height = rect.bottom - rect.top
        if width > 0 and height > 0:
            return hwnd, point.x, point.y, width, height
    raise RuntimeError("找不到标题包含 %r 的窗口，或窗口客户区无效" % title_keyword)


class WindowCapture:
    def __init__(self, window_title: str) -> None:
        self.window_title = window_title
        self._sct = MSS() if MSS is not None else None
        self.hwnd = None
        self.rect = None
        self._template_cache = {}

    def refresh_window(self) -> Tuple[int, int, int, int]:
        hwnd, left, top, width, height = find_window_client(self.window_title)
        self.hwnd = hwnd
        self.rect = (left, top, width, height)
        return self.rect

    def capture_frame(self) -> np.ndarray:
        if self.rect is None:
            self.refresh_window()
        assert self.rect is not None
        left, top, width, height = self.rect
        if self._sct is not None:
            shot = self._sct.grab({"left": left, "top": top, "width": width, "height": height})
            frame = np.array(shot, dtype=np.uint8)
            return cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
        return self._capture_with_gdi(left, top, width, height)

    def save_frame(self, output_path: str) -> str:
        frame = self.capture_frame()
        return self._save_image(frame, Path(output_path))

    def match_template(
        self,
        template_path: str,
        annotated_output_path: Optional[str] = None,
        frame: Optional[np.ndarray] = None,
        search_region: Optional[Tuple[int, int, int, int]] = None,
    ) -> Tuple[float, Tuple[int, int], Tuple[int, int]]:
        target_frame = self.capture_frame() if frame is None else frame
        template = self._load_template(template_path)

        offset_x = 0
        offset_y = 0
        search_frame = target_frame
        if search_region is not None:
            left, top, width, height = search_region
            search_frame = target_frame[top:top + height, left:left + width]
            offset_x = left
            offset_y = top

        frame_height, frame_width = search_frame.shape[:2]
        template_height, template_width = template.shape[:2]
        if template_width > frame_width or template_height > frame_height:
            raise RuntimeError("模板图片尺寸大于搜索区域，无法匹配")

        result = cv2.matchTemplate(search_frame, template, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(result)

        top_left = (int(max_loc[0] + offset_x), int(max_loc[1] + offset_y))
        bottom_right = (
            int(max_loc[0] + template_width + offset_x),
            int(max_loc[1] + template_height + offset_y),
        )

        if annotated_output_path:
            annotated = target_frame.copy()
            cv2.rectangle(annotated, top_left, bottom_right, (0, 0, 255), 2)
            cv2.putText(
                annotated,
                "score=%.4f" % max_val,
                (top_left[0], top_left[1] - 10 if top_left[1] > 20 else top_left[1] + 25),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 0, 255),
                2,
                cv2.LINE_AA,
            )
            self._save_image(annotated, Path(annotated_output_path))

        return float(max_val), top_left, bottom_right

    def detect_fishing_bar(
        self,
        annotated_output_path: Optional[str] = None,
        frame: Optional[np.ndarray] = None,
    ) -> Optional[Dict[str, int]]:
        if frame is not None:
            return self._detect_fishing_bar_in_frame(frame, annotated_output_path)

        target_frame = self.capture_frame()
        result = self._detect_fishing_bar_in_frame(target_frame, annotated_output_path)
        if result is not None:
            return result

        self.refresh_window()
        target_frame = self.capture_frame()
        return self._detect_fishing_bar_in_frame(target_frame, annotated_output_path)

    def _detect_fishing_bar_in_frame(
        self,
        target_frame: np.ndarray,
        annotated_output_path: Optional[str] = None,
    ) -> Optional[Dict[str, int]]:
        frame_height, frame_width = target_frame.shape[:2]
        roi_candidates = [
            (0.24, 0.00, 0.52, 0.16),
            (0.26, 0.01, 0.50, 0.14),
            (0.28, 0.02, 0.46, 0.12),
        ]

        for left_ratio, top_ratio, width_ratio, height_ratio in roi_candidates:
            roi_left = int(frame_width * left_ratio)
            roi_top = int(frame_height * top_ratio)
            roi_width = int(frame_width * width_ratio)
            roi_height = int(frame_height * height_ratio)
            roi = target_frame[roi_top:roi_top + roi_height, roi_left:roi_left + roi_width]

            result = self._detect_in_track_roi(
                target_frame,
                roi,
                roi_left,
                roi_top,
                annotated_output_path,
            )
            if result is not None:
                return result

            result = self._detect_in_plain_roi(
                target_frame,
                roi,
                roi_left,
                roi_top,
                annotated_output_path,
            )
            if result is not None:
                return result

        return None

    def _detect_in_track_roi(
        self,
        target_frame: np.ndarray,
        roi: np.ndarray,
        roi_left: int,
        roi_top: int,
        annotated_output_path: Optional[str],
    ) -> Optional[Dict[str, int]]:
        track_bounds = self._find_bar_track(roi)
        if track_bounds is None:
            return None

        track_x, track_y, track_width, track_height = track_bounds
        track_roi = roi[track_y:track_y + track_height, track_x:track_x + track_width]
        detected = self._detect_zone_and_cursor(track_roi)
        if detected is None:
            return None

        zone_bounds, cursor_bounds = detected
        zone_min_x, zone_max_x, zone_y, zone_height = zone_bounds
        cursor_x, cursor_y, cursor_width, cursor_height = cursor_bounds
        result = {
            "roi_left": roi_left,
            "roi_top": roi_top,
            "track_x": roi_left + track_x,
            "track_y": roi_top + track_y,
            "track_width": track_width,
            "track_height": track_height,
            "zone_min_x": roi_left + track_x + zone_min_x,
            "zone_max_x": roi_left + track_x + zone_max_x,
            "zone_center_x": roi_left + track_x + (zone_min_x + zone_max_x) // 2,
            "zone_y": roi_top + track_y + zone_y,
            "zone_height": zone_height,
            "cursor_x": roi_left + track_x + cursor_x,
            "cursor_y": roi_top + track_y + cursor_y,
            "cursor_width": cursor_width,
            "cursor_height": cursor_height,
        }
        if annotated_output_path:
            self._save_bar_annotation(
                target_frame,
                annotated_output_path,
                roi_left,
                roi_top,
                roi.shape[1],
                roi.shape[0],
                result,
            )
        return result

    def _detect_in_plain_roi(
        self,
        target_frame: np.ndarray,
        roi: np.ndarray,
        roi_left: int,
        roi_top: int,
        annotated_output_path: Optional[str],
    ) -> Optional[Dict[str, int]]:
        detected = self._detect_zone_and_cursor(roi)
        if detected is None:
            return None

        zone_bounds, cursor_bounds = detected
        zone_min_x, zone_max_x, zone_y, zone_height = zone_bounds
        cursor_x, cursor_y, cursor_width, cursor_height = cursor_bounds
        result = {
            "roi_left": roi_left,
            "roi_top": roi_top,
            "track_x": roi_left,
            "track_y": roi_top,
            "track_width": roi.shape[1],
            "track_height": roi.shape[0],
            "zone_min_x": roi_left + zone_min_x,
            "zone_max_x": roi_left + zone_max_x,
            "zone_center_x": roi_left + (zone_min_x + zone_max_x) // 2,
            "zone_y": roi_top + zone_y,
            "zone_height": zone_height,
            "cursor_x": roi_left + cursor_x,
            "cursor_y": roi_top + cursor_y,
            "cursor_width": cursor_width,
            "cursor_height": cursor_height,
        }
        if annotated_output_path:
            self._save_bar_annotation(
                target_frame,
                annotated_output_path,
                roi_left,
                roi_top,
                roi.shape[1],
                roi.shape[0],
                result,
            )
        return result

    def _detect_zone_and_cursor(
        self,
        roi: np.ndarray,
    ) -> Optional[Tuple[Tuple[int, int, int, int], Tuple[int, int, int, int]]]:
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        cyan_mask = cv2.inRange(
            hsv,
            np.array([75, 80, 140], dtype=np.uint8),
            np.array([105, 255, 255], dtype=np.uint8),
        )
        yellow_mask = cv2.inRange(
            hsv,
            np.array([18, 90, 150], dtype=np.uint8),
            np.array([40, 255, 255], dtype=np.uint8),
        )

        kernel = np.ones((3, 3), dtype=np.uint8)
        cyan_mask = cv2.morphologyEx(cyan_mask, cv2.MORPH_OPEN, kernel)
        yellow_mask = cv2.morphologyEx(yellow_mask, cv2.MORPH_OPEN, kernel)

        zone_bounds = self._find_cyan_zone(cyan_mask)
        cursor_bounds = self._find_yellow_cursor(yellow_mask)
        if zone_bounds is None or cursor_bounds is None:
            return None
        return zone_bounds, cursor_bounds

    def _save_bar_annotation(
        self,
        target_frame: np.ndarray,
        annotated_output_path: str,
        roi_left: int,
        roi_top: int,
        roi_width: int,
        roi_height: int,
        result: Dict[str, int],
    ) -> None:
        annotated = target_frame.copy()
        cv2.rectangle(
            annotated,
            (roi_left, roi_top),
            (roi_left + roi_width, roi_top + roi_height),
            (255, 255, 255),
            1,
        )
        cv2.rectangle(
            annotated,
            (result["track_x"], result["track_y"]),
            (result["track_x"] + result["track_width"], result["track_y"] + result["track_height"]),
            (255, 0, 255),
            2,
        )
        cv2.rectangle(
            annotated,
            (result["zone_min_x"], result["zone_y"]),
            (result["zone_max_x"], result["zone_y"] + result["zone_height"]),
            (0, 255, 255),
            2,
        )
        cv2.rectangle(
            annotated,
            (result["cursor_x"], result["cursor_y"]),
            (result["cursor_x"] + result["cursor_width"], result["cursor_y"] + result["cursor_height"]),
            (0, 0, 255),
            2,
        )
        self._save_image(annotated, Path(annotated_output_path))

    @staticmethod
    def _find_bar_track(roi: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        dark_mask = cv2.inRange(
            hsv,
            np.array([0, 0, 0], dtype=np.uint8),
            np.array([180, 90, 95], dtype=np.uint8),
        )
        dark_mask = cv2.morphologyEx(
            dark_mask,
            cv2.MORPH_CLOSE,
            np.ones((5, 5), dtype=np.uint8),
        )
        contours, _ = cv2.findContours(dark_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        roi_height, roi_width = roi.shape[:2]
        best = None
        best_score = 0.0

        for contour in contours:
            x, y, width, height = cv2.boundingRect(contour)
            area = cv2.contourArea(contour)
            if area < 1000:
                continue
            if width < roi_width * 0.45:
                continue
            if height < 8 or height > roi_height * 0.45:
                continue
            if y > roi_height * 0.55:
                continue

            score = area + width * 10 - abs((y + height / 2.0) - roi_height * 0.35) * 50
            if score > best_score:
                best_score = score
                best = (x, y, width, height)

        return best

    def _load_template(self, template_path: str) -> np.ndarray:
        template_file = Path(template_path).expanduser().resolve()
        if not template_file.exists():
            raise RuntimeError("模板图片不存在: %s" % template_file)

        cache_key = str(template_file)
        template = self._template_cache.get(cache_key)
        if template is None:
            data = np.fromfile(str(template_file), dtype=np.uint8)
            template = cv2.imdecode(data, cv2.IMREAD_COLOR)
            if template is None:
                raise RuntimeError("读取模板图片失败: %s" % template_file)
            self._template_cache[cache_key] = template
        return template

    @staticmethod
    def _find_cyan_zone(mask: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        candidates = []
        roi_height, roi_width = mask.shape[:2]

        for contour in contours:
            x, y, width, height = cv2.boundingRect(contour)
            area = cv2.contourArea(contour)
            if area < 80:
                continue
            if height < 6 or height > roi_height * 0.35:
                continue
            if width < 16 or width > roi_width * 0.60:
                continue
            candidates.append((x, y, width, height))

        if not candidates:
            return None

        candidates.sort(key=lambda item: item[0])
        merged = []
        for x, y, width, height in candidates:
            if not merged:
                merged.append([x, y, x + width, y + height])
                continue
            prev = merged[-1]
            gap = x - prev[2]
            same_row = abs(y - prev[1]) <= 8
            if gap <= 18 and same_row:
                prev[2] = max(prev[2], x + width)
                prev[3] = max(prev[3], y + height)
                prev[1] = min(prev[1], y)
            else:
                merged.append([x, y, x + width, y + height])

        best = max(merged, key=lambda item: item[2] - item[0])
        return best[0], best[2], best[1], best[3] - best[1]

    @staticmethod
    def _find_yellow_cursor(mask: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        best = None
        best_area = 0.0
        roi_height, _ = mask.shape[:2]

        for contour in contours:
            x, y, width, height = cv2.boundingRect(contour)
            area = cv2.contourArea(contour)
            if area < 20:
                continue
            if width > 14 or height < 10 or height > roi_height:
                continue
            if area > best_area:
                best_area = area
                best = (x, y, width, height)
        return best

    @staticmethod
    def _capture_with_gdi(left: int, top: int, width: int, height: int) -> np.ndarray:
        screen_dc = USER32.GetDC(0)
        mem_dc = GDI32.CreateCompatibleDC(screen_dc)
        bitmap = GDI32.CreateCompatibleBitmap(screen_dc, width, height)
        if not bitmap:
            GDI32.DeleteDC(mem_dc)
            USER32.ReleaseDC(0, screen_dc)
            raise RuntimeError("CreateCompatibleBitmap 失败")

        old_obj = GDI32.SelectObject(mem_dc, bitmap)
        try:
            copied = GDI32.BitBlt(mem_dc, 0, 0, width, height, screen_dc, left, top, SRCCOPY)
            if not copied:
                raise RuntimeError("BitBlt 截图失败")

            bmi = BITMAPINFO()
            bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = width
            bmi.bmiHeader.biHeight = -height
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = 0

            buffer_len = width * height * 4
            buffer = ctypes.create_string_buffer(buffer_len)
            rows = GDI32.GetDIBits(
                mem_dc,
                bitmap,
                0,
                height,
                buffer,
                ctypes.byref(bmi),
                DIB_RGB_COLORS,
            )
            if rows != height:
                raise RuntimeError("GetDIBits 失败")

            frame = np.frombuffer(buffer, dtype=np.uint8).reshape((height, width, 4))
            return cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
        finally:
            GDI32.SelectObject(mem_dc, old_obj)
            GDI32.DeleteObject(bitmap)
            GDI32.DeleteDC(mem_dc)
            USER32.ReleaseDC(0, screen_dc)

    @staticmethod
    def _save_image(image: np.ndarray, output_path: Path) -> str:
        output_path = output_path.expanduser()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        ok, encoded = cv2.imencode(output_path.suffix or ".png", image)
        if not ok:
            raise RuntimeError("保存图片失败: %s" % output_path)
        encoded.tofile(str(output_path))
        return str(output_path.resolve())


def capture_window_frame(window_title: str) -> np.ndarray:
    return WindowCapture(window_title).capture_frame()


def save_window_frame(window_title: str, output_path: str) -> str:
    return WindowCapture(window_title).save_frame(output_path)


def match_window_template(
    window_title: str,
    template_path: str,
    annotated_output_path: Optional[str] = None,
) -> Tuple[float, Tuple[int, int], Tuple[int, int]]:
    return WindowCapture(window_title).match_template(
        template_path=template_path,
        annotated_output_path=annotated_output_path,
    )
