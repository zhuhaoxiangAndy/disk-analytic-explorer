# SOE Explorer

一个面向 Windows 的文件管理器，核心是**磁盘空间分析与去重**、**历史快照**、
**基于 NTFS 变更日志的增量更新**。

## 为什么是纯 Python

这台机器启用了 **Smart App Control**（智能应用控制，强制模式），它只允许
「有微软签名或微软云端已有信誉」的程序运行。实测结论（详见
`recon/sac-blocking-analysis.md`）：

| 尝试 | 结果 |
| --- | --- |
| Rust 编译出的 `.exe` | 被拦 |
| C# 编译出的 `.dll`（`dotnet exec` 加载） | 被拦（`0x800711C7`） |
| 自签名证书签过的 exe | 被拦（SAC 只看云端信誉，不看本机签名） |
| `pip.exe`、`_tkinter.pyd` | 被拦 |
| **纯 `.py` 脚本 + `python -m 模块`** | **可运行** |
| **`.cmd` 批处理** | **可运行** |
| **ctypes 调用系统 DLL 建原生窗口** | **可运行** |

因此本项目的形态是：**`.cmd` 启动 → `python -m soe_explorer` → ctypes 建原生窗口**。
不碰系统安全设置，不开任何额外权限。

## 快速开始

```cmd
:: 打开图形界面（默认打开用户主目录）
soe-explorer.cmd

:: 打开指定目录
soe-explorer.cmd D:\Downloads

:: 打开并立即扫描该目录建立索引
soe-explorer.cmd D:\Downloads --scan

:: 只扫描不开窗口（命令行模式，适合定时任务）
soe-explorer.cmd --headless-scan D:\Downloads

:: 只查找重复文件
soe-explorer.cmd --dedupe D:\Downloads

:: 查看历史快照
soe-explorer.cmd --list-db
```

数据库默认位于 `%LOCALAPPDATA%\SOEExplorer\index.db`，可用 `--db` 指定。

## 功能与实现状态

| 功能 | 状态 | 所在模块 |
| --- | --- | --- |
| 文件浏览（地址栏、目录树、列表、状态栏） | ✅ 可用 | `ui.py` |
| 并行扫描 + 目录大小汇总 | ✅ 可用 | `scanner.py` |
| SQLite 索引与历史快照 | ✅ 可用 | `indexer.py`、`db.py` |
| 重复文件查找（大小 → 头部哈希 → 全量哈希） | ✅ 可用 | `dedupe.py` |
| NTFS 变更日志读取（USN） | ✅ 可用 | `usn.py` |
| 矩形图（treemap）可视化 | ✅ 可用 | `treemap.py`、`treemap_view.py` |
| USN 变更日志增量更新 | ✅ 可用（界面按钮 + 命令行） | `usn.py`、`incremental.py` |
| 实时刷新（目录变化自动更新） | ✅ 可用 | `watcher.py` |
| 深色模式 | ✅ 可用（`--dark`） | `theme.py` |
| 列头点击排序 | ✅ 可用 | `ui.py` |
| 行悬停高亮 | ✅ 可用 | `ui.py` |
| 搜索框（按文件名） | ✅ 可用 | `indexer.py` |
| 视图模式切换（详细信息/列表/小图标/大图标） | ✅ 可用 | `ui.py` |
| 导航窗格分组（快速访问 / 此电脑） | ✅ 可用 | `ui.py` |
| 文件夹双击接管 | ✅ 可用（可回退） | `assoc.py` |
| 复制 / 剪切 / 粘贴 | ✅ 可用 | `fileops.py` |
| 重命名 / 新建文件夹 | ✅ 可用 | `fileops.py` |
| 删除（仅移到回收站） | ✅ 可用 | `fileops.py` |
| 文件标签 / 颜色 / 备注 | ⬜ 未做 | — |
| 全文搜索（文件内容） | ⬜ 未做 | — |
| 批量重命名 | ⬜ 未做 | — |

## 实测性能

测试对象：`D:\Downloads`，149,686 个文件，39.77 GB，24 核 CPU。

| 操作 | 结果 |
| --- | --- |
| 单线程 `os.scandir` | 71,098 文件/秒 |
| 8 进程并行扫描 | **148,069 文件/秒** |
| `hashlib.sha256` | 4,154 MB/秒 |
| 8 线程哈希 | 5.31 倍加速 |
| GUI 内存占用（pythonw） | 约 79 MB |
| 实时刷新延迟 | < 1 秒（700 ms 轮询 + 250 ms 合并窗口） |
| 目录列表加载（534 项） | 6 ms（虚拟列表模式） |
| 目录列表加载（4834 项） | 11 ms |
| 目录列表加载（24232 项） | 88 ms |

注意：并行扫描通过**顶层目录分片**实现。要使用它，入口必须放在
`if __name__ == "__main__":` 之下（Windows 用 `spawn` 启动子进程）。

## 测试覆盖

| 套件 | 断言数 | 覆盖 |
| --- | --- | --- |
| `gui_regression` | 17 | 主窗口、导航、双击、回车、树选择 |
| `test_fileops_gui` | 8 | 新建/复制/粘贴/重命名/删除进回收站 |
| `test_dialog` | 7 | 重命名对话框、Enter/Esc |
| `test_tree_expand` | 6 | 树懒加载、分组展开、去重 |
| `test_live_refresh` | 7 | 文件系统变更自动刷新 |
| `test_sort_hover` | 12 | 四列排序、文件夹优先、悬停高亮 |
| `test_search` | 10 | 子串匹配、`%` 字面匹配、Esc 清除 |
| `test_view_mode` | 7 | 四种视图切换、条目不丢 |
| `test_dark_mode` | 9 | 深色下排序/视图/悬停仍可用 |
| `test_permissions` | 13 | 无权限目录、拒绝访问 |
| `test_longpath` | 7 | 超长路径拒绝而非卡死 |
| `test_multiprocess` | 4 | 多进程并发写索引 |
| `test_qt_core` | 16 | Qt 版导航/排序/搜索/面包屑 |
| `test_qt_live_refresh` | 4 | Qt 版实时刷新 |
| `test_qt_fileops` | 8 | Qt 版文件操作、回收站 |
| `test_backend_switch` | 4 | 后端切换端到端（窗口类名验证） |

合计 **139 项断言**，全部通过。

## E 盘扫描速度说明

E 盘是 USB 机械硬盘，全盘遍历很慢（数千秒量级），这是硬件限制而非缺陷。
正确性已验证：抽取三个子树对照 `os.walk`，文件数与字节数完全一致。

| 子树 | 程序结果 | os.walk 对照 |
| --- | --- | --- |
| `html&books` | 10,794 文件 / 1,757,849,291 字节 | 完全相同 |
| `spacesniffer_1_3_0_2` | 8 文件 / 184,785,031 字节 | 完全相同 |
| `PublicComputer` | 223 文件 / 35,348,364,170 字节 | 完全相同 |

## 两套界面，可随时切换

| 后端 | 说明 |
| --- | --- |
| `win32`（**默认**） | 原有界面，用 Win32 通用控件。经过完整回归（107 项断言） |
| `qt` | Qt（PySide6）界面，自绘控件，外观接近 Win11 |

**界面里直接切换**：命令栏靠右有一个「换界面」按钮，点它会弹确认框，
确认后自动重启窗口切到另一套界面。切过去之后同一个按钮还能切回来，
不需要碰命令行。

切换方式（命令行，等价于按钮）：

```cmd
:: 本次用 Qt（不写入设置）
soe-explorer.cmd --ui qt

:: 以后都用 Qt
soe-explorer.cmd --set-ui qt

:: 出问题时一键回滚到已验证的 Win32 界面
soe-explorer.cmd --reset-ui
```

设置保存在 `%LOCALAPPDATA%\SOEExplorer\settings.json`，也可以直接改这个文件。

**为什么保留两套**：Win32 通用控件的列头、滚动条、选中高亮由系统绘制，
改不动，所以界面观感受限；Qt 自绘则能做出现代外观。但 Qt 是新路径，
默认仍用验证充分的 Win32 版，出问题可立刻回退。

**自动回退**：Qt 后端启动时若抛异常，会自动改用 Win32 界面并打印原因，
不会让用户没有窗口可用。

## 文件操作怎么实现的

用 `SHFileOperationW`（Shell 的公开导出函数），而不是更现代的
`IFileOperation` COM 接口。原因很实际：`IFileOperation` 的 vtable 有约 20 个
槽位，用裸 ctypes 调用要手工推算顺序，推错一个不会报错，而是跳进错误的函数
直接崩进程。`SHFileOperationW` 是普通函数加文档化结构体，同样提供进度条、
冲突处理、回收站与撤销。

**删除只会进回收站**（`FOF_ALLOWUNDO`），代码里不存在永久删除的路径。

快捷键：`F2` 重命名、`Delete` 移到回收站、`Ctrl+C/X/V`、`F5` 刷新。
也可以右键唤出菜单。

## 实时刷新怎么实现的

浏览某个目录时，程序用 `ReadDirectoryChangesW` 递归监听它，变更通过队列交给
界面线程，在 0.7 秒的定时器里合并处理。因此保存文件后列表会自动更新，不需要
手动点"分析磁盘"。

之所以不用 USN 变更日志做实时：日志在 C: 和 D: 上需要管理员权限，而目录通知
不需要提权，延迟也更低。USN 用在"程序关闭期间发生了什么"这种补账场景。

## 目录结构

```
soe-explorer.cmd            启动垫片（批处理）
soe_explorer/
    __main__.py             命令行入口与参数解析
    app.py                  控制器：串接界面、扫描、索引、去重
    ui.py                   Win32 原生窗口（列表 / 树 / 状态栏）
    win32/__init__.py       ctypes 封装的 user32 / comctl32 / gdi32
    scanner.py              文件枚举、并行扫描、目录大小汇总
    indexer.py              写入 SQLite、快照、查询
    dedupe.py               重复文件查找
    usn.py                  NTFS 变更日志读取
    db.py                   数据库结构与连接
scripts/                    基准测试与工具脚本
recon/                      一次性取证记录
exp/                        可复用经验
```

## 已支持的命令行参数

```
path                    起始目录
--db PATH               索引数据库路径
--scan                  启动时扫描当前目录
--workers N             并行扫描进程数（默认 min(8, CPU 核数)）
--headless-scan ROOT    不开窗口，只扫描并建立索引
--dedupe ROOT           不开窗口，只查找重复文件
--list-db               打印快照列表
```

## 重要限制（都是实测结论，不是推测）

1. **无法产出独立 `.exe`**。任何新编译的可执行文件都会被 SAC 拦截。
2. **C 盘与 D 盘的变更日志需要管理员权限**才能读取；E 盘不需要。
   读不到时程序会退回到只重扫受影响目录。
3. **不跟随重解析点**（junction / 符号链接）。这是有意为之：
   `node_modules\.pnpm` 里大量符号链接若跟随会重复计数甚至死循环。
4. **首次全盘扫描较慢**，之后依赖变更日志增量更新（需管理员权限）。
5. **不同磁盘的扫描速度差异极大，这是硬件差异而非程序问题。** 本机实测：

   | 盘 | 介质 | 接口 | 扫描速度 |
   | --- | --- | --- | --- |
   | C: / D: | SSD | NVMe | 约 8.4 万文件/秒 |
   | E: | HDD | USB | 约 1,600 文件/秒 |

   E 盘是外接机械硬盘，小文件密集时寻道成为瓶颈。按实测速率估算，
   E 盘 5 TB 全盘首次扫描约需 40 分钟到 1 小时。
