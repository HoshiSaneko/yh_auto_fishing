from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from yh_auto_fishing.window_capture import WindowCapture


def main() -> None:
    capture = WindowCapture("\u5f02\u73af")
    result = capture.detect_fishing_bar(
        annotated_output_path="outputs/manual/fishing_bar_detected.png",
    )
    print(result)


if __name__ == "__main__":
    main()
