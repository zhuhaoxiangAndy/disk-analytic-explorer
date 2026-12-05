# PrintWindow 不绘制 ListView 图标（误判陷阱）

## 现象

用 `PrintWindow` + `PW_RENDERFULLCONTENT` 截图检查界面时，
ListView 的所有条目**都没有图标**，而同一窗口里的 TreeView 图标正常显示。

据此我先后怀疑并"修复"了这些地方，全部无效：

1. `LVCOLUMNW.mask` 用了 `LVIF_TEXT` 而不是 `LVCF_*`
2. ImageList 的 `ILC_MASK` 标志与 32 位图标冲突
3. ImageList 尺寸（16 / 24 / 32）与 `SM_CXSMICON` 不匹配
4. 字体行高小于图标高度，图标"放不下"
5. `LVSIL_SMALL` 槽位挂载错误

每一轮都"看起来有道理"，每一轮改完截图依旧没有图标。

## 真实原因

**`PrintWindow` 对 ListView 的 `WM_PRINT` 实现不绘制条目图标。**
这是控件历史遗留行为，不是本程序的 bug。

证据：把窗口置顶后用**屏幕 BitBlt** 抓同样的窗口，图标全部正常显示：

```
文件夹     → 黄色文件夹图标
README.md  → 文档图标
*.cmd      → 命令脚本图标
未知扩展名 → 系统占位图标
```

## 下次怎么做

**判断界面是否真的画出来，必须用屏幕抓取，不能用 PrintWindow。**

判据选择表：

| 要验证的东西 | 可用手段 |
| --- | --- |
| 控件是否创建、文字是否正确 | `PrintWindow` 够用 |
| ListView / TreeView 的**图标** | **必须屏幕 BitBlt** |
| 主题、圆角、颜色 | 屏幕 BitBlt 更可信 |
| 控件内部数据（行数、选中态、iImage） | `LVM_GETITEMCOUNT` / `LVM_GETITEMW` 等消息 |

屏幕抓取的实现见 `scripts/probes/screen_capture.py`，要点：

1. `SetWindowPos(hwnd, HWND_TOPMOST, ...)` 置顶，避免被其他窗口遮挡
2. `SetForegroundWindow` + `BringWindowToTop` + `UpdateWindow` 刷到屏上
3. `BitBlt` 从**屏幕 DC** 抓窗口矩形
4. 抓之前等 2 秒以上，给控件完成首次绘制

## 连带发现的两个真 bug（值得单独记）

排查过程中用诊断代码而非猜测，才抓到这两个与图标无关但影响功能的缺陷：

### 1. `NMHDR.code` 不能用无符号类型

```python
# 错误：通知码是负数，无符号读回变成 4294967294
_fields_ = [("code", w.UINT)]
# 正确
_fields_ = [("code", ctypes.c_int)]
```

后果：`NM_DBLCLK`(-2)、`TVN_SELCHANGEDW`(-451) 等通知处理永远不执行，
表现为"双击文件夹没反应"。这个错误不报任何异常，纯静默失效。

### 2. SQLite 连接不能跨线程

控制器在 UI 线程建连接、在扫描/查询线程使用，抛
`ProgrammingError: SQLite objects created in a thread can only be used in
that same thread`。

如果这行调用被包在 `try/except` 里，异常被吞掉，界面上的目录大小就静默
变成"未分析"——**看起来只是显示问题，实际是数据没取到**。

修法：用线程本地存储，每线程一个连接，配合 WAL 与 `busy_timeout`。
见 `soe_explorer/db.py` 的 `Database` 类。

## 教训

1. **测量工具本身可能是错的。** 截图工具显示不出某样东西，不等于程序没画。
   当"同一个控件在 A 场景有、B 场景没有"时，先怀疑测量方式。
2. **不要连续在同一个假设上反复试参数。** 换了 5 种图标尺寸都没用，
   就说明假设本身错了，该换验证手段而不是换参数。
3. **宽 `except` 会掩盖真实缺陷。** 上面的 SQLite 异常如果没被打印出来，
   会被误判成渲染问题继续查下去。
