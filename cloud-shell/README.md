# 云·终末地 WebView2 壳

一个用 C# WinForms + WebView2 做的桌面壳：把《云·终末地》官方网页版
（https://endfield.hypergryph.com/cloud）装进一个没有浏览器菜单栏的窗口里。

## 特点

- 用 Edge WebView2 内核，不是 Chrome，没有地址栏 / 菜单栏
- 按 **Alt** 归游戏用，浏览器不抢
- **Alt+Enter** 切换全屏 / 窗口
- 登录态存在 `wv2-profile/`

## 编译

需要 Windows 自带的 csc（.NET Framework 4.x）和 WebView2 SDK（NuGet 包 `Microsoft.Web.WebView2`）。
把 `Microsoft.Web.WebView2.Core.dll`、`Microsoft.Web.WebView2.WinForms.dll` 和
`WebView2Loader.dll`（x64）放在同一目录，然后：

    csc /nologo /platform:x64 /target:winexe /win32icon:icon.ico ^
        /r:Microsoft.Web.WebView2.Core.dll ^
        /r:Microsoft.Web.WebView2.WinForms.dll ^
        /r:System.Windows.Forms.dll /r:System.Drawing.dll ^
        /out:云·终末地.exe Program.cs

## 用法

双击 exe。

## 说明

- 它只是网页的桌面外壳，不是官方客户端，也不修改任何游戏数据
- 网页版本身要求登录鹰角通行证

---

## 许可

代码：MIT + NO CLAUDE License（MITNC-1.0）——可自由使用、修改、分发、商用，但不得提供给 Anthropic, PBC 及其关联方。详见 [LICENSE](LICENSE)。
