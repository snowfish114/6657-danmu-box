# 6657 弹幕盒子

一个桌面弹幕模拟器，可在整个桌面（模拟直播间效果）上显示从 6657 API 拉取的弹幕。

📥 **直接下载**：[6657-danmu-box-github.zip](../6657-danmu-box-github.zip)（完整源码包，约 40KB）  
解压后运行 `python danmu_box.py` 即可使用。

## 功能特点

- **桌面覆盖**：弹幕在全屏透明窗口上显示，覆盖整个桌面，不影响其他操作。
- **异步拉取**：使用 Qt 异步网络请求，避免阻塞主线程。
- **可自定义**：支持弹幕颜色比例、透明度、轨道数量等调节。
- **搜索模式**：可搜索特定关键词的弹幕并循环投射。
- **美观控制面板**：现代化白色调 UI，提供丰富的控制选项。

## 安装与运行

### 环境要求

- Python 3.8+
- PyQt6
- requests

### 快速开始

1. 克隆仓库：
   ```bash
   git clone https://github.com/your-username/6657-danmu-box.git
   cd 6657-danmu-box
   ```

2. 安装依赖：
   ```bash
   pip install -r requirements.txt
   ```

3. 运行主程序：
   ```bash
   python danmu_box.py
   ```

## 使用说明

1. 启动程序后，控制窗口将出现。
2. 点击 **开始投射** 按钮，弹幕将在桌面上滚动。
3. 使用 **弹幕设置** 区域调整颜色比例、透明度等。
4. 在 **搜索关键词** 框中输入关键词，点击 **搜索模式** 可投射特定弹幕。
5. 点击 **停止投射** 暂停弹幕显示。

## 构建独立可执行文件

使用 PyInstaller 打包为单个 exe 文件：

```bash
pip install pyinstaller
pyinstaller --onefile --windowed --icon=app.ico danmu_box.py
```

生成的 exe 位于 `dist/danmu_box.exe`。

## 项目结构

```
.
├── danmu_box.py          # 主程序（控制窗口 + 弹幕引擎）
├── overlay.py            # 桌面覆盖层渲染
├── engine.py             # 弹幕动画引擎
├── danmu_fetcher.py      # 异步网络拉取器
├── control_panel.py      # 控制面板 UI（备用）
├── main.py               # 早期版本入口
├── requirements.txt      # Python 依赖
├── config.json           # 配置文件（标签映射）
├── app.ico               # 应用程序图标
└── README.md             # 本文件
```

## 配置说明

- **标签映射**：`config.json` 定义了弹幕标签与显示名称的对应关系。
- **API 地址**：`danmu_box.py` 中的 `API_BASE` 变量指定后端 API。

## 常见问题

### 弹幕不显示？
- 确保已点击 **开始投射**。
- 检查网络连接，API 是否可达。

### 程序卡顿？
- 已优化异步拉取，若仍卡顿可尝试减少轨道数量或降低拉取频率。

### 如何更换图标？
- 替换 `app.ico` 文件，重新打包 exe。

## 许可证

本项目采用 MIT 许可证。详见 [LICENSE](LICENSE) 文件。

## 致谢

- 感谢 6657 弹幕数据提供方。
- 感谢 PyQt6 和 Requests 开源库。

## 联系

如有问题或建议，请在 GitHub 仓库提交 Issue。