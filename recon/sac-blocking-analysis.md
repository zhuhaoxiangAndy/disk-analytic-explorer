# Smart App Control 拦截规律：完整取证结论（2026-12-06）

> 本文更正 `env-probe-2026-12-06.md` 中「所有自编译方案都不可行」的错误判断。
> 那份文档写于实验不充分时，部分结论已被推翻。

## 一、一句话结论

**策略拦截的是「可执行文件与程序集文件」（`.exe` / `.dll`），不拦截脚本与批处理。**
因此在**不关闭 Smart App Control** 的前提下，可行路线是：

> **纯 Python 代码（`.py`）+ `.cmd` 批处理垫片 + ctypes 调用系统接口**

界面用 ctypes 直接创建 Win32 原生窗口，不需要 tkinter（已被拦），不需要编译任何 `.exe` / `.dll`。

## 二、决定性证据

### 1. 用户历史上的成功做法（本案最强证据）

`C:\Users\Andy\handoff\dsh\D__Downloads__SOE888__xjtlu-lmc-downloader...\handoff.md:181`

> **决策 5：用 `.cmd` 垫片代替 pip 的 `.exe` 启动器**
> **原因**：本机启用了 WDAC（Windows Defender Application Control），
> `Scripts\build-dir-tree.exe` 被策略直接拦截（`was blocked by your organization's Device Guard policy`）。
> **策略只管可执行文件，不管批处理。** 执行 `python -m build_dir_tree.shims` 装两个 `.cmd` 即可。

这是「以前能绕过」的原始记录。用户记忆正确。

### 2. 实测矩阵

| 对象 | 类型 | 结果 | 报错原文 |
| --- | --- | --- | --- |
| Rust 编译的 `hello.exe` | `.exe` | ❌ 阻止 | `was blocked by your organization's Device Guard policy` |
| `hello.exe` 复制到工作区 / Temp / D 盘根 | `.exe` | ❌ 阻止 | 同上（跟文件内容走，不跟路径走） |
| 自签名 `B_signed_untrusted.exe` | `.exe` + 签名 | ❌ 阻止 | 同上（根证书不受信任，SAC 只认云端信誉） |
| `A_unsigned.exe` / `C_unsigned2.exe` / `D_cargo_inplace.exe` | `.exe` | ❌ 阻止 | 同上 |
| `signtool` 签名后的 `hello2-signed.exe` | `.exe` + 签名 | ❌ 阻止 | 同上 |
| **`csc.exe` 编译出的 `bench.dll`** | `.dll` | ❌ 阻止 | `应用程序控制策略已阻止此文件 (0x800711C7)` |
| `dotnet exec bench.dll` | 已签名宿主加载 DLL | ❌ 阻止 | `FileLoadException ... 0x800711C7` |
| `pip.exe` | `.exe` | ❌ 阻止 | `was blocked by your organization's Device Guard policy` |
| `_tkinter.pyd` | `.pyd` | ❌ 阻止 | `应用程序控制策略已阻止此文件` |
| `python.exe -m pip` | 脚本调用 | ✅ 通过 | — |
| `python -m pkgtest` | 脚本 | ✅ 通过 | 输出 `PYTHON-MODULE-RAN-OK` |
| `.cmd` 垫片调用 `python -m pkgtest` | 批处理 | ✅ 通过 | 同上 |
| `git.exe` 复制到工作区 | `.exe` + 微软签名 | ✅ 通过 | 有微软签名 + 云端信誉 |
| `pwsh.exe`（`WindowsApps`，签名 Valid） | `.exe` | ✅ 通过 | — |
| `pwsh` 内 `Add-Type` 内存编译 C# 并执行 | 内存 | ✅ 通过 | `csharp-inmemory-ok` |
| `pwsh` 内创建 WPF `Window` 对象 | 内存 | ✅ 通过 | `System.Windows.Window` |
| `pwsh` 内 P/Invoke `user32` | 内存 | ✅ 通过 | `screenWidth=2560 drives=0x1C` |
| **纯 Python + ctypes 创建 Win32 原生窗口** | 脚本 | ✅ **通过** | `RegisterClassW atom=50237`、`CreateWindowExW hwnd=0x3430A8`、消息循环正常 |
| `numpy` / `pywin32` / `sqlite3` / `ctypes` 等 | `.pyd`（已有信誉） | ✅ 通过 | 可正常 import |
| `robocopy` / `esentutl` / `certutil` / `where` | 系统自带 | ✅ 存在 | `C:\Windows\system32\` |

### 3. 策略状态

```
SmartAppControlState            : On
VerifiedAndReputablePolicyState : 1     # 1 = 启用（强制）
SAC_EnforcementReason           : 1
CodeIntegrityPolicyEnforcementStatus : 2  # 2 = 强制
Policy ID                       : {0283ac0f-fff1-49ae-ada1-8a933130cad6}
Windows                         : Windows 10 Home China, build 26200.9711 (25H2)
```

## 三、为什么自签名不管用（已实测）

Smart App Control 判定依据是「**微软云端的文件信誉**」，不是「是否带签名」。

- 自签名证书 → `Get-AuthenticodeSignature` 返回 `UnknownError`（证书链不受信任）
- 即使把证书装进「受信任的根证书颁发机构」，**SAC 依然不看本机根证书列表**
- 购买正规代码签名证书也**不保证** SAC 认可（新证书无云端信誉）

**结论：签名路线不可行，不要在这上面花时间。**

## 四、性能实测（Python 能达到的上限）

测试对象 `D:\Downloads`（149,686 个文件，39.77 GB，24 核 CPU）：

| 方法 | 耗时 | 吞吐 |
| --- | --- | --- |
| `os.scandir` 单线程 | 2.105 s | 71,098 文件/秒 |
| `FindFirstFileW` 单线程 | 2.053 s | 72,918 文件/秒 |
| 线程池 ×8 | 1.436 s | 104,249 文件/秒 |
| **进程池 ×8** | **1.011 s** | **148,069 文件/秒** |
| `hashlib.sha256` | — | **4,154 MB/秒** |
| `hashlib.blake2b` | — | 1,106 MB/秒 |
| 多线程哈希 ×8 | — | **5.31 倍加速** |

**换算**：D 盘 15 万文件 1 秒扫完；去重哈希 1 TB 约 4 分钟（磁盘跟得上的前提下）。

重活由 C 实现的原生模块承担（`os.scandir`、`hashlib`、`_sqlite3`），Python 只做调度。

## 五、被否决的方案与原因

| 方案 | 否决原因 |
| --- | --- |
| Rust + Tauri | 产物 `.exe` 被拦 |
| 基于 Files（C# WinUI 3）二开 | 无 .NET SDK，且产物被拦 |
| C# + WPF 编译成 `.dll` + `dotnet exec` | **`.dll` 也被拦**（`0x800711C7`），实测确认 |
| Electron | 下载的原生 `electron.exe` 同样会被拦；且用户明确不要（慢、占内存、卡） |
| Python + tkinter | `_tkinter.pyd` 被拦 |
| Python + PySide6 / pywebview | 均为新增 `.pyd`，按规律会被拦（未逐个实测，**属推断**） |
| 自签名 / 购买证书 | 实测无效 |
| 关闭 Smart App Control | 用户暂不选择；且微软说明关闭后需重装系统才能恢复 |

## 六、最终可行方案

```
桌面快捷方式 → run.cmd (批处理，不被拦)
                 ↓
         python -m soe_explorer (脚本，不被拦)
                 ↓
    纯 Python 程序，ctypes 创建 Win32 原生窗口
                 ↓
    外观与普通 Windows 程序一致，非浏览器、非 Electron
```

**满足全部约束**：
- 不关闭 SAC、不改任何系统设置
- 真正的原生 Windows 窗口
- 无 Electron 的内存与卡顿问题
- 性能满足（148K 文件/秒，4 GB/秒哈希）

**已知代价**：
1. 无法产出独立 `.exe`，入口是 `.cmd`
2. 任务栏显示为 Python 进程图标（可后续用 `SetCurrentProcessExplicitAppUserModelID` + 自定义图标改善）
3. 窗口外壳需自绘才能完全脱离系统默认标题栏（可后续用 `WM_NCCALCSIZE` 实现）

## 七、检索范围声明

- 扫描 DSH 会话日志：**97 个 `session.jsonl.zstd` 全部成功解压，0 个失败**，共 99.2 MB
- 命中 SAC/WDAC/策略相关关键词的文件：**2 个**（均属 DSH 沙箱策略讨论，与 SAC 无关）
- 检索 handoff 目录：**31 个文档全部检索**，命中 **1 个**（`xjtlu-lmc-downloader/handoff.md:181`，即上述决定性证据）
- 检索 `~/.dsh/exp/`：17 篇全部检索，**0 命中**
- 检索 `~/exp/`：**0 命中**
- 检索 `~/.dsh/AGENTS.md`：**0 命中**（仅有「签名」一词，指交接人签名，无关）
- 未检索：`~/.dsh/.credentials.yaml`、`~/.dsh/keys/`（按规则禁读）

**结论**：SAC 本身就是**此前从未被处理过的新问题**；此前遇到的是 WDAC 拦 `.exe`，当时的解法（`.cmd` 垫片）依然有效，且正是本次方案的基础。
