# 兼容性与测试边界

## 测试状态

- v0.2.6 公开预览版：加强身份校验、回滚校验，离线测试和指定 Android TV 的针对性实机复验已通过；其他平台及布局仍待验证。
- v0.2.5 既往候选版：核心及可选文本 OSD1 已在一套实际 Android TV 环境完成短时验收；OSD2 与其他设备仍待独立实测。
- 既往 0.1.3 核心在实际 Android TV Kodi 环境验证过原声、原生字幕以及高码率直放并存；不能据此推断新版本和所有平台均已兼容。
- 离线测试：GitHub Actions 在 Python 3.8、3.10、3.12 和 3.13 上均通过（每个版本 119 项通过、1 项预期跳过），构建及 SHA256 校验均成功；不等同于各平台的 Kodi 实机验证。
- 其他 Kodi 版本、Windows、macOS、Linux、不同皮肤均待实机测试，暂不宣称全面支持。

## 弹幕格式

插件处理兼容 API 的 JSON `p = time,mode,color` 与 `m = text`。数据源可能在转换时丢弃字号、特效或字体名，暂不直接加载 Bilibili XML/Protobuf。

| 类型 | 当前版本 |
|---|---|
| 正向滚动 mode 1 | 已解析并计划渲染 |
| mode 2/3、逆向 mode 6 | 待完善 |
| 顶部固定 mode 5 | 已解析并计划渲染 |
| 底部固定 mode 4 | 已解析，默认不渲染以避免覆盖原字幕 |
| 彩色 | 可解析，统一白色渲染；保留颜色渲染待实现 |
| 特殊字体及逐条字号 | 当前统一使用用户选择的皮肤字体和字号 |
| mode 7 高级定位、渐变、运动 | 已离线检查样本结构，尚未实现渲染 |
| mode 8/9 代码或 BAS | 不执行任意脚本 |
| Unicode、组合字符 | 解析检查通过；组合 emoji 的 ZWJ 会被过滤，实际显示取决于字体 |

六份 29,040 条实际样本取自 [CommentCoreLibrary](https://github.com/jabbany/CommentCoreLibrary/tree/master/test)，只做离线分析，原始弹幕不随本项目发布。类型构成刻意偏重特效，不代表普通节目样本比例。

## 性能验证方式

主机本地模拟测试不代表实际播放 FPS、设备解码或 GPU 表现。可复现脚本：
```sh
python3 -m unittest discover -s tests -v
python3 tests/benchmark.py
python3 tests/benchmark_profiles.py
```
40,000 条模拟输入的调度和模拟 GUI 控件池无溢出。规划器主动限制密度、避免碰撞并丢弃过长或超容量弹幕，这是设计中的压力保护。实机应使用同一段授权视频，保持播放参数一致，比较关闭/开启/关闭弹幕，记录 Kodi 跳帧、掉帧、缓冲、视频/字幕解码、HDR 及 CPU 负载。

完整实机及离线环境见 [测试环境与性能验证](BENCHMARKS.zh-CN.md)，欢迎通过 [反馈模板](../CONTRIBUTING.zh-CN.md) 提交其他设备的可复现结果。
