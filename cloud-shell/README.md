# 云·终末地 WebView2 壳

一个用 C# WinForms + WebView2 做的桌面壳：把《云·终末地》官方网页版
（https://endfield.hypergryph.com/cloud）装进一个没有浏览器菜单栏的窗口里。

## 特点

- 用 Edge WebView2 内核，不是 Chrome，没有地址栏 / 菜单栏
- 按 **Alt** 归游戏用，浏览器不抢
- **Alt+Enter** 切换全屏 / 窗口（只在窗口聚焦时生效，不再抢全局热键）
- 单实例：再点一次只会把已有窗口叫出来
- 记住窗口位置、大小、最大化、全屏状态（settings.ini）
- 登录态存在 exe 同目录的 wv2-profile/（不再写死绝对路径）
- 启动深色底，不闪白；加载失败有错误页，F5 / 按钮重试
- 渲染进程崩溃会自动重载；浏览器进程退出会重建 WebView2
- 窗口活跃时防息屏（可在 settings.ini 里把 StayAwake 设 False）
- 静音切换：Ctrl+Shift+M；置顶切换：Ctrl+Shift+T
- 版本号 1.1.0、错误日志 error.log（最大 1MB，轮转到 .old）

## 文件

```
Program.cs      主程序（WinForms + WebView2，单文件）
app.manifest    DPI 感知（PerMonitorV2）+ asInvoker + Windows 10 兼容
README.md       本文件
LICENSE         MITNC-1.0
```

## 编译

需要 Windows 自带的 csc（.NET Framework 4.x，建议 4.6.2 或以上）和 WebView2 SDK
（NuGet 包 `Microsoft.Web.WebView2`）。
把 `Microsoft.Web.WebView2.Core.dll`、`Microsoft.Web.WebView2.WinForms.dll` 和
`WebView2Loader.dll`（x64）放在同一目录，然后：

    csc /nologo /platform:x64 /target:winexe /win32manifest:app.manifest ^
        /r:Microsoft.Web.WebView2.Core.dll ^
        /r:Microsoft.Web.WebView2.WinForms.dll ^
        /r:System.Windows.Forms.dll /r:System.Drawing.dll ^
        /out:云·终末地-webview.exe Program.cs

> 带 `/win32manifest:app.manifest` 才会应用 PerMonitorV2 的 DPI 感知；不加会模糊。
> 想加图标再加 `/win32icon:icon.ico`（图标不放仓库）。
> 可执行文件名可以改；本文默认叫 `云·终末地-webview.exe`。

## 运行目录

```
云·终末地-webview.exe
Microsoft.Web.WebView2.Core.dll
Microsoft.Web.WebView2.WinForms.dll
WebView2Loader.dll
settings.ini      ← 首次退出后生成
error.log         ← 出问题时看这个
wv2-profile/      ← 登录态（不要外传）
```

## 快捷键（只在窗口聚焦时生效）

| 键 | 作用 |
|---|---|
| Alt+Enter | 全屏 / 窗口 |
| F5 | 刷新（错误页上 = 重试） |
| Ctrl+Shift+M | 静音 / 取消静音 |
| Ctrl+Shift+T | 窗口置顶 / 取消置顶 |

## settings.ini

和 exe 放在同一目录，退出时自动写；删掉它就是恢复默认（1600×900 居中）。

```ini
X=160
Y=90
Width=1600
Height=900
Maximized=False
Fullscreen=False
TopMost=False
Muted=False
StayAwake=True
```

- X / Y / Width / Height：普通窗口的位置和大小（多显示器可用负坐标）
- 位置跑出屏幕时会自动拉回主屏居中
- StayAwake=False 关闭防息屏

## 日志

`error.log` 只记录：启动耗时、WebView2 运行时版本、导航失败状态、进程崩溃与恢复。
**不记录** Cookie、Token、登录回调地址或网页内容。超过 1MB 会轮转为 `error.log.old`。

## 说明

- 它只是网页的桌面外壳，不是官方客户端，也不修改任何游戏数据
- 不改网页、不注入脚本、不接管登录弹窗和下载（保持 WebView2 默认行为）
- 网页版本身要求登录鹰角通行证
- 不做：全局键盘 Hook、内置截图/录制、自动更新、多账号

---

## 许可

代码：MIT + NO CLAUDE License（MITNC-1.0）——可自由使用、修改、分发、商用，但不得提供给 Anthropic, PBC 及其关联方。详见 [LICENSE](LICENSE)。
