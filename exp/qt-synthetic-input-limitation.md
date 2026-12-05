# Qt 6 收不到合成输入（本机实测）

## 结论

在 Windows 11 + PySide6 6.12 上，**合成的输入事件到达不了 Qt 控件**：

| 方式 | 结果 |
| --- | --- |
| `user32.mouse_event()`（真实光标已移动到位） | Qt 事件过滤器收不到任何事件 |
| `user32.keybd_event()` | 同上 |
| `PostMessageW(hwnd, WM_KEYDOWN, ...)` | 同上 |
| `app.sendEvent(widget, QMouseEvent(...))` | **正常触发**，业务逻辑完全执行 |

## 排查过程

1. 先怀疑前台锁：`SetForegroundWindow` 返回 0。
   用 `AttachThreadInput` 绕过（对 Win32 版有效），确认
   `GetForegroundWindow() == 目标窗口` 为真。
2. 前台确认后，合成鼠标仍无效。
3. 装 `QApplication.installEventFilter` 统计事件：
   合成输入期间事件列表为空；同一时刻用 `sendEvent` 投递则立刻收到。
4. 检查坐标：`table.visualRect(idx).center()` 换算到全局坐标
   (664, 398)，落在窗口内且表格可见 —— 坐标没问题。

## 原因

Qt 6 的 Windows 平台插件通过 **Raw Input** 读取指针状态，并用自身的
窗口消息路径处理键盘；注入事件（`LLMHF_INJECTED` 标记）会被跳过。
这与 Win32 通用控件（comctl32）不同，后者的 `PostMessage` 路径可用。

## 对测试的影响

- **Win32 版**：可以用 `mouse_event` / `PostMessage` 做真实输入测试
  （`scripts/probes/real_mouse_test.py` 就是这么做的）。
- **Qt 版**：必须用 `QApplication.sendEvent(widget, QMouseEvent(...))`
  驱动，等价于真实点击所走的处理链，但**不验证** OS 层面的坐标命中。
  为了弥补，几何仍用真实屏幕坐标校验（控件尺寸、`visualRect`、
  `mapToGlobal`），能抓住"控件没布局/尺寸为 0/位置在窗外"这类问题。

见 `scripts/probes/test_qt_input.py`。
