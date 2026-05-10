from pathlib import Path
import sys

import cv2


WINDOW_NAME = "Crop Image Tool"


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit(
            "用法: python scripts/crop_image.py <图片路径> [输出路径]\n"
            "示例: python scripts/crop_image.py debug/window_capture_test.png debug/crop.png"
        )

    image_path = Path(sys.argv[1]).expanduser()
    if not image_path.exists():
        raise SystemExit("图片不存在: %s" % image_path)

    output_path = (
        Path(sys.argv[2]).expanduser()
        if len(sys.argv) >= 3
        else image_path.with_name(image_path.stem + "_crop" + image_path.suffix)
    )

    image = cv2.imread(str(image_path))
    if image is None:
        raise SystemExit("读取图片失败: %s" % image_path)

    print("操作说明:")
    print("1. 鼠标拖拽框选区域")
    print("2. 按 Enter 或 Space 确认")
    print("3. 按 C 重新选择")
    print("4. 按 Esc 取消")

    roi = cv2.selectROI(WINDOW_NAME, image, showCrosshair=True, fromCenter=False)
    cv2.destroyAllWindows()

    x, y, width, height = roi
    if width <= 0 or height <= 0:
        raise SystemExit("未选择有效区域，已取消。")

    crop = image[y:y + height, x:x + width]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ok = cv2.imwrite(str(output_path), crop)
    if not ok:
        raise SystemExit("保存裁剪结果失败: %s" % output_path)

    print("裁剪区域: x=%s, y=%s, w=%s, h=%s" % (x, y, width, height))
    print("裁剪结果已保存到: %s" % output_path.resolve())


if __name__ == "__main__":
    main()
