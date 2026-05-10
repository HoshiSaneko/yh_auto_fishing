from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from yh_auto_fishing.window_capture import WindowCapture


def main() -> None:
    capture = WindowCapture("\u5f02\u73af")
    score, top_left, bottom_right = capture.match_template(
        "assets/templates/yugou.png",
        annotated_output_path="outputs/manual/template_match_result.png",
    )
    print("score=%.4f" % score)
    print("top_left=%s" % (top_left,))
    print("bottom_right=%s" % (bottom_right,))
    print("标注图已保存到 outputs/manual/template_match_result.png")


if __name__ == "__main__":
    main()
