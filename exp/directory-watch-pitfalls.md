# 目录实时监听的三个陷阱（ReadDirectoryChangesW）

## 背景

文件管理器要做到"文件变了界面自动更新"，用的是 `ReadDirectoryChangesW`。
实现过程中踩到三个坑，共同点是**都会让功能静默失效或导致程序挂死**，
且都不抛异常。

## 坑 1：`stop()` 永久阻塞，关闭程序时挂死

`ReadDirectoryChangesW` 是**同步阻塞**调用：没有文件变化时它永远不返回。
如果监听跑在线程里，`stop()` 里只做 `join(timeout)` 是不够的——
线程卡在系统调用里，join 超时后线程仍然活着，随后关闭句柄或退出进程就会挂住。

**症状**：调用 `watcher.stop()` 后进程不退出，脚本卡死到超时。

**正确做法**：先取消挂起的 I/O，再 join。

```python
kernel32.CancelIoEx.argtypes = [w.HANDLE, ctypes.c_void_p]
kernel32.CancelIoEx.restype = w.BOOL

def stop(self):
    self._stop.set()
    if self._handle is not None:
        kernel32.CancelIoEx(self._handle, None)   # 关键：唤醒阻塞的调用
    if self._thread and self._thread.is_alive():
        self._thread.join(timeout=3.0)
    kernel32.CloseHandle(self._handle)
```

实测：加 `CancelIoEx` 前 `stop()` 卡死；加上后耗时 **0.00 秒**。

## 坑 2：合并窗口的时间比较写反，刷新永远不触发

想"等变更停下 250ms 再刷新"，写成了：

```python
self._last_change_ts = time.monotonic()
if time.monotonic() - self._last_change_ts >= 0.25:   # 恒为 0
    self._refresh()
```

先赋值再立即比较，差值恒为 0，**刷新一次都不会执行**。

**正确结构**：把"收到事件"和"静默够久"分成两个时机。

```python
def on_timer(self):
    changes = self.watcher.drain()
    now = time.monotonic()
    if changes:
        self._pending = True
        self._last_change_ts = now
        return                      # 本轮不刷新
    if self._pending and (now - self._last_change_ts) >= 0.25:
        self._pending = False
        self.refresh()
```

## 坑 3：跨线程操作控件

监听线程绝不能直接刷新 ListView。Win32 控件属于创建它的线程，
跨线程调用会崩溃或静默失效。

**正确做法**：监听线程只往队列放结果；UI 线程用 `SetTimer` 定期取。

```
监听线程  --drain/append-->  普通 list + Lock
                                  |
UI 线程  --SetTimer(700ms)-->  取队列 -> 刷新控件
```

## 验证方法

不要只看"监听器收到了事件"，要验到界面真的变了：

```python
# 造变更
(work / "three.txt").write_text("y")
# 轮询界面控件自身的条目数，而不是程序内部变量
for _ in range(30):
    time.sleep(0.2)
    if listview_item_count() == 3:
        break
```

`LVM_GETITEMCOUNT` 读的是控件真实状态，能证明刷新真的发生了。

## 相关

- 实现：`soe_explorer/watcher.py`
- 验证：`scripts/probes/test_live_refresh.py`（6 项断言）
- 另一个截图陷阱见 `exp/printwindow-hides-listview-icons.md`
