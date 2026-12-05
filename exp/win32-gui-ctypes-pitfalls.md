# Win32 GUI 用 ctypes 手工搭建：踩过的坑

> 场景：Smart App Control 拦截所有新编译的 `.exe` / `.dll` / `.pyd`，
> 但 `python.exe` 与纯 `.py` 脚本可以运行。因此界面必须用 `ctypes`
> 直接调用 user32 / comctl32 / gdi32，不能使用 tkinter（`_tkinter.pyd` 被拦）。

## 坑 1：`TVI_ROOT` / `TVI_LAST` 在 x64 上必须符号扩展

**现象**：`TVM_INSERTITEMW` 永远返回 0，`TVM_GETCOUNT` 永远是 0，控件一片空白，
而 `GetLastError` 返回 0（没有错误）。

**原因**：TreeView 的特殊句柄是负数转型而来：

```
TVI_ROOT = (HTREEITEM)-0x10000
TVI_LAST = (HTREEITEM)-0xFFFE
```

在 64 位下必须是 `0xFFFFFFFFFFFF0000`。若写成 `0xFFFF0000`（只有 32 位），
Windows 会把它当成一个普通但无效的句柄，**静默失败，不报错**。

**正确写法**：
```python
TVI_ROOT = 0xFFFFFFFFFFFF0000
TVI_LAST = 0xFFFFFFFFFFFF0002
```

一定要用 `ctypes.c_void_p(TVI_ROOT)` 传给 `hParent`。

## 坑 2：`LVCOLUMNW.mask` 必须用 `LVCF_*` 而不是 `LVIF_*`

**现象**：ListView 列头完全没有文字，列宽接近 0，所有内容挤在左边一条缝里。

**原因**：`LVIF_TEXT`（0x0001，用于 `LVITEMW`）与 `LVCF_FMT`（0x0001，用于
`LVCOLUMNW`）**数值相同但语义不同**。写错虽然不报错，但 `LVCF_WIDTH` 与
`LVCF_TEXT` 位没置上，于是宽度和标题都被忽略。

**正确写法**：
```python
col.mask = LVCF_FMT | LVCF_WIDTH | LVCF_TEXT | LVCF_SUBITEM
col.fmt  = LVCFMT_LEFT
col.cx   = 420
col.iSubItem = i
```

## 坑 3：`SendMessageW` 的指针参数

`SendMessageW` 的 `wParam` / `lParam` 在 C 里是 `WPARAM` / `LPARAM`（指针宽的整数），
但实际很多消息传的是**结构体指针或字符串指针**。

若把 `argtypes` 声明为 `WPARAM/LPARAM`，传入 `byref(obj)` 会抛：
```
TypeError: '_ctypes.CArgObject' object cannot be interpreted as an integer
```

**正确做法**：把两个参数都声明为 `c_void_p`，再包一层辅助函数统一处理
int / byref / cast：
```python
user32.SendMessageW.argtypes = [w.HWND, w.UINT, ctypes.c_void_p, ctypes.c_void_p]

def send_message(hwnd, msg, wparam=0, lparam=0):
    wp = ctypes.c_void_p(wparam) if isinstance(wparam, int) else ctypes.cast(wparam, ctypes.c_void_p)
    lp = ctypes.c_void_p(lparam) if isinstance(lparam, int) else ctypes.cast(lparam, ctypes.c_void_p)
    return user32.SendMessageW(hwnd, msg, wp, lp)
```

## 坑 4：`WM_CREATE` 不可靠，子控件要显式创建

**现象**：窗口创建成功，但所有子控件句柄都是 `None`。

**原因**：从 ctypes 创建窗口时，`WM_CREATE` 消息里带的 `CREATESTRUCT` 指针
路径容易失效，消息往往送不到 Python 的 `WNDPROC`。

**做法**：`CreateWindowExW` 成功后**直接调用** `self._create_children()`，
不要依赖 `WM_CREATE`。

## 坑 5：Python 字符串指针会被 GC 回收

**现象**：控件能创建，但文字显示为乱码或空白，或者过一会儿才消失。

**原因**：`ctypes.c_wchar_p("文本")` 是临时对象，`SendMessageW` 返回后
Python 立刻回收，而 Windows 可能还持有那个指针（尤其 ListView / TreeView
的插入操作只是保存指针）。

**做法**：把每个字符串对象存进实例列表保持存活：
```python
ref = ctypes.c_wchar_p(text)
self._list_text_refs.append(ref)
item.pszText = ctypes.cast(ref, w.LPWSTR)
```

## 坑 6：截图要用 `PrintWindow`，不能用 `BitBlt`

**现象**：`BitBlt` 从屏幕抓窗口区域时，抓到的内容与实际窗口不一致
（只看到左上角一部分，或者内容被裁切）。

**原因**：存在 DPI 缩放时，屏幕坐标与窗口客户区坐标不是同一套。

**做法**：
```python
user32.PrintWindow(hwnd, hdc_mem, 2)   # 2 = PW_RENDERFULLCONTENT
```
它让窗口自己把内容画到内存 DC，不经过屏幕坐标，因此不受 DPI 影响。

## 坑 7：`multiprocessing` 在 Windows 上必须有 `__main__` 保护

**现象**：`BrokenProcessPool: A process in the process pool was terminated abruptly`

**原因**：Windows 用 `spawn` 启动子进程，会重新 import 主模块。
若入口代码在模块顶层，子进程会再次创建进程池，无限递归。

**做法**：所有并行代码入口包在
```python
if __name__ == "__main__":
    main()
```

## 坑 8：`GetDIBits` 需要显式 `argtypes`

**现象**：`ctypes.ArgumentError: argument 1: OverflowError: int too long to convert`

**原因**：`HDC` / `HBITMAP` 是 64 位句柄，未声明 `argtypes` 时 ctypes 按
C `int`（32 位）处理，句柄被截断。

**做法**：
```python
gdi32.GetDIBits.argtypes = [w.HDC, w.HBITMAP, w.UINT, w.UINT,
                            ctypes.c_void_p, ctypes.c_void_p, w.UINT]
gdi32.GetDIBits.restype = ctypes.c_int
```

## 排查顺序建议

遇到「控件创建成功但显示空白」时，按这个顺序查：

1. `IsWindow(hwnd)` 是否为 1
2. `GetClassNameW` 拿到的类名对不对（`SysTreeView32` / `SysListView32`）
3. 用 `TVM_GETCOUNT` / `LVM_GETITEMCOUNT` 查**控件内部**到底有几项
   —— 这一条最能区分「数据没进去」与「数据进去了但没画出来」
4. 结构体 `sizeof` 与字段 offset 是否与 Windows 头文件一致
5. 特殊句柄常量是否符号扩展正确
