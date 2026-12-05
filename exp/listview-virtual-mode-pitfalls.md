# ListView 虚拟模式（LVS_OWNERDATA）的三个陷阱

## 为什么用虚拟模式

文件管理器打开大目录会卡顿。**先测量，再优化**，实测瓶颈出乎意料：

| 环节 | 534 项 | 4834 项（System32） |
| --- | --- | --- |
| scandir + stat | 0.8 ms | ~8 ms |
| 排序 | 0.1 ms | ~2 ms |
| 索引查询 | 0.4 ms | ~4 ms |
| **填充 ListView** | **270 ms** | **860 ms** |

数据准备只占 1.3 ms，**99% 的时间花在逐项填控件**。原因是每项要发 4 次
`SendMessageW`（1 次 `LVM_INSERTITEMW` + 3 次 `LVM_SETITEMTEXTW`），
跨进程调用每次约 55~60 微秒。

两个层次的处理：

1. **低成本先做**：用 `WM_SETREDRAW(0)` 包住整个填充过程，最后再重绘一次。
   534 项 270 ms → 122 ms（2.2 倍）。
2. **根治**：改用虚拟模式（`LVS_OWNERDATA`）。控件不存条目，只告诉它总数，
   它按需通过 `LVN_GETDISPINFOW` 索取可见行的文本。加载变成 O(1)：
   534 项 → 6 ms，4834 项 → 11 ms，24232 项 → 88 ms。

## 陷阱 1：`pszText` 不能用 `LPWSTR` 字段直接写

```python
# 错误：读出来是 Python 字符串，不是地址
item = info.item
if item.pszText:                       # str，不是指针
    ctypes.memmove(item.pszText, ...)  # 静默写到无效位置

# 症状：图标正常显示，但所有文字都是空白
```

`LVITEMW.pszText` 的类型是 `LPWSTR`，ctypes 在读取时会自动转成 Python 字符串。
必须按**字段偏移**从内存里取原始指针：

```python
item_addr = lparam + NMLVDISPINFOW.item.offset
psz_addr = item_addr + LVITEMW.pszText.offset
dst = ctypes.c_void_p.from_address(psz_addr).value
if dst:
    nbytes = (len(text) + 1) * ctypes.sizeof(ctypes.c_wchar)
    src = ctypes.create_unicode_buffer(text, len(text) + 1)
    ctypes.memmove(dst, src, nbytes)
```

## 陷阱 2：缓冲区差一个字符，名称后出现乱码

```python
# 错误：create_unicode_buffer(text, len(text)) 分配 len(text) 个字符
# 但 memmove 拷的是 len(text)+1 个（含结尾 NUL），越界一个字符
buf = ctypes.create_unicode_buffer(text, len(text))
ctypes.memmove(dst, ctypes.byref(buf), (len(text)+1) * 2)
```

**症状**：名称后面跟随机汉字，例如 `soe_explorer嘏朝`、`.gitattributesÇ`。
因为越界那一个字符覆盖了相邻内存。

正确：容量按 `len(text) + 1` 分配。

## 陷阱 3：设置新选中不会自动取消旧选中

在虚拟模式下调用 `LVM_SETITEMSTATE` 给第 N 行设置 `LVIS_SELECTED` 时，
**原来选中的行不会被自动取消**。控件于是"认为"两行都选中，
`LVM_GETNEXTITEM(-1, LVNI_SELECTED)` 返回先遇到的那个——表现为
"刷新后选中的文件变成了另一个"。

正确做法：先显式清掉旧选中，再设新选中。

```python
current = send_message(list, LVM_GETNEXTITEM, -1, LVIS_SELECTED)
if current is not None and current >= 0 and current != index:
    clear = _S(); clear.stateMask = LVIS_SELECTED | LVIS_FOCUSED; clear.state = 0
    send_message(list, LVM_SETITEMSTATE, current, byref(clear))
# 再设置新的
```

## 附带教训：刷新后恢复选中要按路径，不要按行号

列表刷新会重排（大小变化、新文件出现），刷新前记下的行号可能指向别的文件。
按 `path` 匹配才可靠。

## 验证方法

```python
# 读控件自身的真实条目数，不要只看程序内部变量
n = user32.SendMessageW(hwnd_list, LVM_GETITEMCOUNT, None, None)

# 确认选中项是同一个文件
sel = win.selected_entry()
assert sel["name"] == keep
```

## 相关

- 实现：`soe_explorer/ui.py` 的 `_fill_list` / `_on_getdispinfo` / `_select_row`
- 性能探针：`scripts/probes/perf_large_dir.py`
- 另一处控件陷阱：`exp/printwindow-hides-listview-icons.md`
