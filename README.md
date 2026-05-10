# yh_auto_fishing

一个基于图像识别的异环自动钓鱼脚本

## 实现原理

- 通过窗口截图获取游戏客户区画面。
- 使用模板匹配识别“上鱼提示”和“点击空白区域关闭”等关键 UI。
- 在控鱼阶段识别顶部耐力条中的青色目标区和黄色光标位置。
- 根据目标区和光标的偏差，模拟按下 `A` / `D` 进行纠偏。
- 使用状态机串联抛竿、等待上钩、控鱼、等待结算几个阶段。

<img src="assets/images/fishing_bar_detected.png" alt="耐力条识别示例" width="720">

## 使用方法

1. 打开游戏，分辨率改成1920*1080窗口

<img src="assets/images/game_setting.png" alt="游戏设置示例" width="720">

2. 控制人物来到`钓鱼点`，购买足够的`鱼饵`，点击`开始钓鱼`：

<img src="assets/images/fishing_prepare.png" alt="钓鱼准备示例 1" width="720">

<img src="assets/images/fishing_prepare2.png" alt="钓鱼准备示例 2" width="720">

3. 双击运行`yh_auto_fishing.exe`：

- `Enter`：开始自动钓鱼
- `Ctrl+F`：停止钓鱼并返回待机页

<img src="assets/images/using_preview.png" alt="运行界面示例" width="720">

## 注意事项

- 不同画质、亮度、天气和 UI 缩放下识别率会存在差异。
- 建议将游戏时间调整为雨天晚上，画面对比度更稳定，通常更容易识别耐力条和提示文本。
- 本内容仅供学习交流与技术研究使用，请勿用于破坏游戏公平性或违反平台规则的行为，使用相关工具产生的后果由使用者自行承担。
