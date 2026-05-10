import ctypes
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Tuple
import shutil
import time
import unicodedata

import cv2
import numpy as np

from .input_control import GameKeyInput
from .window_capture import WindowCapture


USER32 = ctypes.windll.user32
VK_RETURN = 0x0D
VK_CONTROL = 0x11
VK_F = 0x46

TEMPLATE_DIR = Path("assets") / "templates"
RUNS_DIR = Path("outputs") / "runs"


class Ansi:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    CYAN = "\033[36m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    RED = "\033[31m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    WHITE = "\033[37m"

    @staticmethod
    def enable() -> None:
        try:
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)
            mode = ctypes.c_uint()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        except Exception:
            pass


@dataclass(frozen=True)
class BotConfig:
    window_title: str
    match_threshold: float
    close_text_threshold: float
    control_deadzone: int
    poll_interval: float
    ui_refresh_interval: float
    idle_press_interval: float
    wait_bite_timeout: float
    bar_lost_timeout: float
    settlement_wait_timeout: float
    close_click_ratio_x: float
    close_click_ratio_y: float
    shangyu_region: Tuple[float, float, float, float]
    close_text_region: Tuple[float, float, float, float]
    run_dir: Path
    success_screenshot_dir: Path
    log_file_path: Path
    bar_debug_image_path: Path
    close_template_path: Path
    bite_template_path: Path


@dataclass
class BotStats:
    rounds_started: int = 0
    success_count: int = 0
    fail_count: int = 0
    rethrow_count: int = 0


def build_bot_config() -> BotConfig:
    run_id = datetime.now().strftime("run_%Y%m%d_%H%M%S")
    run_dir = RUNS_DIR / run_id
    return BotConfig(
        window_title="\u5f02\u73af",
        match_threshold=0.90,
        close_text_threshold=0.88,
        control_deadzone=8,
        poll_interval=0.01,
        ui_refresh_interval=0.10,
        idle_press_interval=1.2,
        wait_bite_timeout=15.0,
        bar_lost_timeout=1.0,
        settlement_wait_timeout=3.0,
        close_click_ratio_x=0.14,
        close_click_ratio_y=0.48,
        shangyu_region=(0.18, 0.15, 0.60, 0.18),
        close_text_region=(0.35, 0.82, 0.30, 0.14),
        run_dir=run_dir,
        success_screenshot_dir=run_dir / "catch_success",
        log_file_path=run_dir / "fishing_log.txt",
        bar_debug_image_path=run_dir / "fishing_bar_detected.png",
        close_template_path=TEMPLATE_DIR / "guanbi.png",
        bite_template_path=TEMPLATE_DIR / "shangyu.png",
    )


class BotLogger:
    def __init__(self, log_file_path: Path) -> None:
        self.log_file_path = log_file_path
        self.log_file_path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, action: str, remark: str = "") -> str:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = "【%s】【%s】【%s】" % (timestamp, action, remark)
        with self.log_file_path.open("a", encoding="utf-8") as file:
            file.write(line + "\n")
        return line


class HotkeyMonitor:
    def __init__(self) -> None:
        self._pressed = {
            "enter": False,
            "ctrl_f": False,
        }

    def consume_enter(self) -> bool:
        return self._consume("enter", self._is_enter_pressed())

    def consume_ctrl_f(self) -> bool:
        return self._consume("ctrl_f", self._is_ctrl_f_pressed())

    def _consume(self, key: str, pressed: bool) -> bool:
        was_pressed = self._pressed[key]
        self._pressed[key] = pressed
        return pressed and not was_pressed

    @staticmethod
    def _is_enter_pressed() -> bool:
        return bool(USER32.GetAsyncKeyState(VK_RETURN) & 0x8000)

    @staticmethod
    def _is_ctrl_f_pressed() -> bool:
        ctrl_pressed = bool(USER32.GetAsyncKeyState(VK_CONTROL) & 0x8000)
        f_pressed = bool(USER32.GetAsyncKeyState(VK_F) & 0x8000)
        return ctrl_pressed and f_pressed


class StatusView:
    def __init__(self) -> None:
        self._last_render_time = 0.0
        self._first_render = True

    def render(
        self,
        config: BotConfig,
        state: str,
        stats: BotStats,
        round_id: int,
        latest_event: str,
        wait_bite_elapsed: float,
        settlement_elapsed: float,
        running: bool,
        force: bool = False,
    ) -> None:
        now = time.time()
        if not force and now - self._last_render_time < config.ui_refresh_interval:
            return
        self._last_render_time = now

        width = self._terminal_width()
        lines = []
        lines.append(self._fit("%s%s自动钓鱼%s" % (Ansi.BOLD, Ansi.CYAN, Ansi.RESET), width))
        lines.append("")
        lines.append(
            self._fit(
                "%s状态%s %s%s%s" % (
                    Ansi.DIM,
                    Ansi.RESET,
                    self._state_color(state, running),
                    self._state_text(state, running),
                    Ansi.RESET,
                ),
                width,
            )
        )

        if not running:
            lines.append("")
            lines.append(self._fit("按 Enter 开始自动钓鱼", width))
            self._print_screen(lines)
            return

        success_rate = 0.0
        if stats.rounds_started > 0:
            success_rate = stats.success_count * 100.0 / float(stats.rounds_started)

        lines.append(self._fit("当前轮次 %d" % round_id, width))
        lines.append(self._fit("总次数 %d" % stats.rounds_started, width))
        lines.append(
            self._fit(
                "成功 %s%d%s    失败 %s%d%s" % (
                    Ansi.GREEN,
                    stats.success_count,
                    Ansi.RESET,
                    Ansi.RED,
                    stats.fail_count,
                    Ansi.RESET,
                ),
                width,
            )
        )
        lines.append(
            self._fit(
                "重抛 %s%d%s    成功率 %s%.1f%%%s" % (
                    Ansi.YELLOW,
                    stats.rethrow_count,
                    Ansi.RESET,
                    Ansi.BLUE,
                    success_rate,
                    Ansi.RESET,
                ),
                width,
            )
        )

        if state == BotState.WAIT_BITE:
            lines.append(
                self._fit(
                    "等待上钩 %.1fs / %.1fs" % (
                        wait_bite_elapsed,
                        config.wait_bite_timeout,
                    ),
                    width,
                )
            )
        elif state == BotState.WAIT_SETTLEMENT:
            lines.append(
                self._fit(
                    "等待结算 %.1fs / %.1fs" % (
                        settlement_elapsed,
                        config.settlement_wait_timeout,
                    ),
                    width,
                )
            )

        lines.append("")
        lines.append(self._fit("最近事件", width))
        lines.append(self._fit(self._truncate(latest_event or "暂无", width), width))
        lines.append("")
        lines.append(self._fit("%sCtrl+F%s 停止钓鱼并返回主页" % (Ansi.DIM, Ansi.RESET), width))
        lines.append(self._fit("会话目录 %s" % config.run_dir.name, width))
        self._print_screen(lines)

    def _print_screen(self, lines) -> None:
        prefix = "\033[2J\033[H" if self._first_render else "\033[H"
        self._first_render = False
        body = "\n".join("%s\033[K" % line for line in lines)
        print(prefix + body + "\033[J", end="", flush=True)

    @staticmethod
    def _terminal_width() -> int:
        try:
            return max(44, shutil.get_terminal_size(fallback=(80, 20)).columns - 1)
        except OSError:
            return 80

    @staticmethod
    def _fit(text: str, width: int) -> str:
        plain = StatusView._strip_ansi(text)
        if StatusView._display_width(plain) <= width:
            return text
        return StatusView._truncate(plain, width)

    @staticmethod
    def _truncate(text: str, max_width: int) -> str:
        if StatusView._display_width(text) <= max_width:
            return text
        result = []
        current_width = 0
        for char in text:
            char_width = 0 if unicodedata.combining(char) else (2 if unicodedata.east_asian_width(char) in ("W", "F") else 1)
            if current_width + char_width > max_width - 3:
                break
            result.append(char)
            current_width += char_width
        return "".join(result) + "..."

    @staticmethod
    def _strip_ansi(text: str) -> str:
        result = []
        in_escape = False
        for char in text:
            if char == "\033":
                in_escape = True
                continue
            if in_escape:
                if char == "m":
                    in_escape = False
                continue
            result.append(char)
        return "".join(result)

    @staticmethod
    def _display_width(text: str) -> int:
        width = 0
        for char in text:
            if unicodedata.combining(char):
                continue
            width += 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
        return width

    @staticmethod
    def _state_text(state: str, running: bool) -> str:
        if not running:
            return "主页待机"
        if state == BotState.IDLE:
            return "空闲抛竿"
        if state == BotState.WAIT_BITE:
            return "等待上钩"
        if state == BotState.BAR:
            return "控鱼中"
        if state == BotState.WAIT_SETTLEMENT:
            return "等待结算抛竿"
        return state

    @staticmethod
    def _state_color(state: str, running: bool) -> str:
        if not running:
            return Ansi.CYAN
        if state == BotState.IDLE:
            return Ansi.CYAN
        if state == BotState.WAIT_BITE:
            return Ansi.YELLOW
        if state == BotState.BAR:
            return Ansi.GREEN
        if state == BotState.WAIT_SETTLEMENT:
            return Ansi.MAGENTA
        return Ansi.WHITE


class BotState:
    IDLE = "idle"
    WAIT_BITE = "wait_bite"
    BAR = "bar"
    WAIT_SETTLEMENT = "wait_settlement"


class FishingBot:
    def __init__(self, config: BotConfig) -> None:
        self.config = config
        self.logger = BotLogger(config.log_file_path)
        self.hotkeys = HotkeyMonitor()
        self.view = StatusView()
        self.sender = GameKeyInput(window_title=config.window_title)
        self.capture = WindowCapture(config.window_title)

        self.running = False
        self.state = BotState.IDLE
        self.stats = BotStats()
        self.round_id = 0
        self.last_idle_press_time = 0.0
        self.last_bar_seen_time = 0.0
        self.wait_bite_start_time = 0.0
        self.settlement_wait_start = 0.0
        self.bar_debug_saved = False
        self.latest_event = "按 Enter 开始自动钓鱼"

        self.config.run_dir.mkdir(parents=True, exist_ok=True)
        self.config.success_screenshot_dir.mkdir(parents=True, exist_ok=True)
        self._log_event("启动", "运行目录: %s" % self.config.run_dir.resolve())

    def run(self) -> None:
        Ansi.enable()
        self._render_status(force=True)

        while True:
            self._handle_global_hotkeys()

            if self.running:
                try:
                    frame = self.capture.capture_frame()
                except RuntimeError as exc:
                    self.latest_event = "等待游戏窗口: %s" % exc
                    self._render_status()
                    time.sleep(self.config.poll_interval)
                    continue

                if self._handle_close_dialog(frame):
                    self._render_status(force=True)
                    time.sleep(self.config.poll_interval)
                    continue

                if self.state == BotState.IDLE:
                    self._handle_idle()
                elif self.state == BotState.WAIT_BITE:
                    self._handle_wait_bite(frame)
                elif self.state == BotState.BAR:
                    self._handle_bar(frame)
                elif self.state == BotState.WAIT_SETTLEMENT:
                    self._handle_wait_settlement()

            self._render_status()
            time.sleep(self.config.poll_interval)

    def _handle_global_hotkeys(self) -> None:
        if not self.running and self.hotkeys.consume_enter():
            self.running = True
            self.state = BotState.IDLE
            self.wait_bite_start_time = 0.0
            self.settlement_wait_start = 0.0
            self._log_event("开始运行", "已进入自动钓鱼")
            return

        if self.running and self.hotkeys.consume_ctrl_f():
            self.running = False
            self.state = BotState.IDLE
            self.wait_bite_start_time = 0.0
            self.settlement_wait_start = 0.0
            self.latest_event = "已停止自动钓鱼，返回主页待机"
            self._log_event("停止运行", "检测到 Ctrl+F，已返回主页")

    def _handle_close_dialog(self, frame: np.ndarray) -> bool:
        if not self._should_close_dialog(frame):
            return False

        self._click_close_blank(frame)
        time.sleep(0.8)

        if self.state in (BotState.BAR, BotState.WAIT_SETTLEMENT):
            screenshot_path = self._save_success_screenshot(frame)
            self.stats.success_count += 1
            self._log_event(
                "钓鱼成功",
                "第 %d 轮，已点击空白区域关闭，截图: %s" % (
                    self.round_id,
                    Path(screenshot_path).name,
                ),
            )
        else:
            self._log_event("关闭弹窗", "识别到结算或提示弹窗并已关闭")

        self.state = BotState.IDLE
        self.wait_bite_start_time = 0.0
        self.settlement_wait_start = 0.0
        return True

    def _handle_idle(self) -> None:
        now = time.time()
        if now - self.last_idle_press_time < self.config.idle_press_interval:
            return

        self.round_id += 1
        self.stats.rounds_started += 1
        self.last_idle_press_time = now
        self.sender.press("f")
        self._log_event("开始钓鱼", "第 %d 轮，空闲态自动按 F" % self.round_id)
        self.state = BotState.WAIT_BITE
        self.wait_bite_start_time = time.time()
        time.sleep(0.6)

    def _handle_wait_bite(self, frame: np.ndarray) -> None:
        if time.time() - self.wait_bite_start_time > self.config.wait_bite_timeout:
            self.sender.press("f")
            self.wait_bite_start_time = time.time()
            self.stats.rethrow_count += 1
            self._log_event(
                "重新抛竿",
                "第 %d 轮，等待 %.1f 秒仍未上钩，重新按 F" % (
                    self.round_id,
                    self.config.wait_bite_timeout,
                ),
            )
            time.sleep(0.6)
            return

        score, _, _ = self.capture.match_template(
            str(self.config.bite_template_path),
            frame=frame,
            search_region=self._ratio_region_to_pixels(frame, self.config.shangyu_region),
        )
        if score < self.config.match_threshold:
            return

        self.sender.press("f")
        self._log_event("鱼上钩", "第 %d 轮，识别到上鱼提示并按 F" % self.round_id)
        self.state = BotState.BAR
        self.last_bar_seen_time = time.time()
        time.sleep(0.08)

    def _handle_bar(self, frame: np.ndarray) -> None:
        if self._control_fishing_bar(frame):
            self.last_bar_seen_time = time.time()
            return

        if time.time() - self.last_bar_seen_time <= self.config.bar_lost_timeout:
            return

        self.state = BotState.WAIT_SETTLEMENT
        self.settlement_wait_start = time.time()
        self._log_event("等待结算", "第 %d 轮，耐力条消失，等待结算界面出现" % self.round_id)

    def _handle_wait_settlement(self) -> None:
        if time.time() - self.settlement_wait_start <= self.config.settlement_wait_timeout:
            return

        self.stats.fail_count += 1
        self._log_event(
            "鱼跑了",
            "第 %d 轮，等待 %.1f 秒仍未识别到结算关闭提示" % (
                self.round_id,
                self.config.settlement_wait_timeout,
            ),
        )
        self.state = BotState.IDLE
        self.wait_bite_start_time = 0.0
        self.settlement_wait_start = 0.0

    def _should_close_dialog(self, frame: np.ndarray) -> bool:
        score, _, _ = self.capture.match_template(
            str(self.config.close_template_path),
            frame=frame,
            search_region=self._ratio_region_to_pixels(frame, self.config.close_text_region),
        )
        return score >= self.config.close_text_threshold

    def _click_close_blank(self, frame: np.ndarray) -> None:
        height, width = frame.shape[:2]
        self.sender.left_click(
            x=int(width * self.config.close_click_ratio_x),
            y=int(height * self.config.close_click_ratio_y),
        )

    def _control_fishing_bar(self, frame: np.ndarray) -> bool:
        annotated_output_path = None
        if not self.bar_debug_saved:
            annotated_output_path = str(self.config.bar_debug_image_path)

        result = self.capture.detect_fishing_bar(
            frame=frame,
            annotated_output_path=annotated_output_path,
        )
        if result is None:
            return False
        if annotated_output_path is not None:
            self.bar_debug_saved = True

        zone_min_x = result["zone_min_x"]
        zone_max_x = result["zone_max_x"]
        cursor_center_x = result["cursor_x"] + result["cursor_width"] // 2
        zone_center_x = (zone_min_x + zone_max_x) // 2
        error = zone_center_x - cursor_center_x

        if error > self.config.control_deadzone:
            self._tap_direction("d", abs(error))
        elif error < -self.config.control_deadzone:
            self._tap_direction("a", abs(error))
        return True

    def _tap_direction(self, key: str, error_pixels: int) -> None:
        if error_pixels >= 120:
            duration = 0.07
            repeats = 3
            repeat_interval = 0.015
        elif error_pixels >= 60:
            duration = 0.05
            repeats = 2
            repeat_interval = 0.015
        else:
            duration = 0.03
            repeats = 1
            repeat_interval = 0.0

        self.sender.press(
            key,
            duration=duration,
            repeats=repeats,
            repeat_interval=repeat_interval,
            focus_window=False,
        )

    def _save_success_screenshot(self, frame: np.ndarray) -> str:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = self.config.success_screenshot_dir / (
            "round_%03d_%s.png" % (self.round_id, timestamp)
        )
        return self._save_frame_image(frame, output_path)

    def _log_event(self, action: str, remark: str = "") -> None:
        self.logger.write(action, remark)
        self.latest_event = self._build_event_summary(action, remark)

    def _render_status(self, force: bool = False) -> None:
        wait_bite_elapsed = 0.0
        settlement_elapsed = 0.0
        if self.running and self.state == BotState.WAIT_BITE and self.wait_bite_start_time > 0:
            wait_bite_elapsed = max(0.0, time.time() - self.wait_bite_start_time)
        if self.running and self.state == BotState.WAIT_SETTLEMENT and self.settlement_wait_start > 0:
            settlement_elapsed = max(0.0, time.time() - self.settlement_wait_start)

        self.view.render(
            config=self.config,
            state=self.state,
            stats=self.stats,
            round_id=self.round_id,
            latest_event=self.latest_event,
            wait_bite_elapsed=wait_bite_elapsed,
            settlement_elapsed=settlement_elapsed,
            running=self.running,
            force=force,
        )

    @staticmethod
    def _build_event_summary(action: str, remark: str) -> str:
        summary = action
        if remark:
            summary += " | " + remark.replace("\\", "/")
        if "截图:" in summary:
            prefix, path = summary.split("截图:", 1)
            summary = prefix.strip() + " | 截图: " + Path(path.strip()).name
        if "运行目录:" in summary:
            prefix, path = summary.split("运行目录:", 1)
            summary = prefix.strip() + " | 运行目录: " + Path(path.strip()).name
        return summary

    @staticmethod
    def _save_frame_image(frame: np.ndarray, output_path: Path) -> str:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        ok, encoded = cv2.imencode(output_path.suffix or ".png", frame)
        if not ok:
            raise RuntimeError("截图编码失败: %s" % output_path)
        encoded.tofile(str(output_path))
        return str(output_path.resolve())

    @staticmethod
    def _ratio_region_to_pixels(
        frame: np.ndarray,
        region: Tuple[float, float, float, float],
    ) -> Tuple[int, int, int, int]:
        height, width = frame.shape[:2]
        left_ratio, top_ratio, width_ratio, height_ratio = region
        return (
            int(width * left_ratio),
            int(height * top_ratio),
            int(width * width_ratio),
            int(height * height_ratio),
        )


def main() -> None:
    FishingBot(build_bot_config()).run()
