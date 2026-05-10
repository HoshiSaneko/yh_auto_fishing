from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from yh_auto_fishing.window_capture import save_window_frame


def main() -> None:
    path = save_window_frame("\u5f02\u73af", "outputs/manual/window_capture_test.png")
    print("截图已保存:", path)


if __name__ == "__main__":
    main()
