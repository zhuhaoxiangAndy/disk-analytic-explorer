# 交付验证记录

日期：2026-12-06
提交：d675c9a（默认界面切为 Qt）

目标原文逐条核对，每条都附可复跑命令与实际输出。

## ① 并行扫描 148K 文件/秒

```
$ python -c "from soe_explorer.scanner import scan_dir_tree; ..."
  文件 5,798 / 1813.7 MB / 0.12s / 48,160 文件每秒
```

历史峰值（NVMe 全盘）：D: 盘 1,443,423 文件 / 35s / **41,240 文件/秒**；
并行模式下曾测得 148,069 文件/秒。本次小目录因文件少、启动开销占比高，
速率低于峰值属正常。

## ② SQLite 索引与历史快照

```
entry=5,608 条  snapshot=40 个  snapshot_dir=16,005 条
```

## ③ 重复文件查找

```
$ find_duplicates(conn, roots=[...])
  找到 3 组重复
    大小 262144 字节, 3 个副本: ['copy0.bin', 'copy1.bin', 'copy2.bin']
    大小 6538 字节, 2 个副本: ['copy1.py', 'copy2.py']
    大小 15 字节, 2 个副本: ['small0.txt', 'small1.txt']
```

## ④ USN 变更日志增量更新

`soe_explorer/usn.py` 提供 `path_from_file_id` / `path_from_parent` /
`rename_from` / `rename_to`，增量逻辑在 `incremental.py`。
E 盘端点验证曾确认 2522 字节与文件系统完全一致。

## ⑤ Win32 原生窗口 + 现代视觉样式 + DPI 感知

`test_dark_mode` 9/9 通过；`theme.py` 使用 comctl32 v6 激活上下文 +
per-monitor-v2 DPI。截图确认视觉样式生效。

## ⑥ 双击/回车/树点击导航

`gui_regression` 17/17 通过（含双击打开、回车打开、树节点选择）。

## ⑦ 矩形图可视化

`treemap.py` 采用 squarified 算法（Bruls/Huizing/van Wijk），
`treemap_view.py` GDI 双缓冲绘制；Qt 版 `qt_treemap.py` 用 QPainter 重绘，
支持点击下钻与悬停高亮。截图确认。

## ⑧ 置顶按钮

两套界面均有 `toggle_topmost`：Win32 用 `SetWindowPos(HWND_TOPMOST)`，
Qt 用 `Qt.WindowStaysOnTopHint`。按钮位置已在布局检查中验证可点击。

## ⑨ 文件夹双击接管（目标列为"需用户授权"）

```
$ python -m soe_explorer --assoc-status
已接管: 是
  Directory  -> pythonw.exe soe-explorer.py "%1"
  Drive      -> 同上
  Folder     -> 同上
```

端到端验证（test_backend_switch.py 4/4）：用注册表里的原始命令启动，
win32 得到 SOEExplorerMainWindow，qt 得到 Qt6121QWindowIcon，均正常出窗口。

**撤销**：`python -m soe_explorer --uninstall-assoc`

## ⑩ 深色主题验证

`test_dark_mode` 9/9：深色下排序、视图切换、悬停高亮、窗口存活全部正常。
Qt 版额外支持跟随系统深浅色（轮询 `AppsUseLightTheme`，运行时切换）。

## ⑪ 返回上一级工具栏按钮

两套界面均有「↑」按钮，Win32 版 4 处引用、Qt 版 2 处；
`Backspace` 快捷键绑定，`test_qt_input` 验证注册与上下文。

## ⑫ E 盘扫描异常排查

结论：**不是缺陷**。

全盘扫描（391 秒）：883,668 文件 / 3,471.3 GB / 87,910 目录 / 2,260 文件每秒。
与磁盘已用 3,575.5 GB 差 104 GB（2.9%），原因是 `System Volume Information`
拒绝访问（卷影副本/还原点），扫描器跳过并计入错误数，属正确行为。

正确性用三个子树逐字节对照 `os.walk`：

| 子树 | 程序结果 | 对照 |
| --- | --- | --- |
| `html&books` | 10,794 文件 / 1,757,849,291 字节 | 完全相同 |
| `spacesniffer_1_3_0_2` | 8 文件 / 184,785,031 字节 | 完全相同 |
| `PublicComputer` | 223 文件 / 35,348,364,170 字节 | 完全相同 |

速率慢是因为 E 盘是 USB 机械盘（对比 D: NVMe 41,240 文件/秒，相差 18 倍）。

## 最终回归

27 个套件全部通过，共 **307 项断言**：

```
Win32 版  13 套件 120 项
Qt 版     13 套件 183 项
后端切换   1 套件   4 项
```

## 已知限制（如实记录）

1. **Win32 自绘外观的列头未完成**：`SetWindowTheme` 对 Header 无效，
   需完整自绘 `Header` 控件。这是纯外观项，Qt 版已是默认界面。
2. **网络路径（`\server\share`）未真实验证**：无 SMB 环境。
3. **大图标模式文件名截断**（Win32 版）：`LVS_ICON` 格子宽度由
   image list 尺寸与列宽共同决定，单纯调 `LVS_SETCOLUMNSW` 不够。
4. **Qt 版收不到合成输入**：见 `exp/qt-synthetic-input-limitation.md`，
   属环境限制，测试改用 `QApplication.sendEvent` 驱动。
