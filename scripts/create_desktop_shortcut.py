# -*- coding: utf-8 -*-
"""在桌面创建「多卡流量面板」快捷方式（Windows）。

用法（在项目根目录执行）：
    .\\venv\\Scripts\\python.exe scripts\\create_desktop_shortcut.py

说明：
- 快捷方式指向 venv 里的 pythonw.exe + server.py，并设置好工作目录与 icon.ico；
- 只创建快捷方式，不会启动任何窗口；创建后双击桌面图标即可打开面板；
- 不想用脚本也可以直接双击 scripts\\start_panel.vbs 静默启动。
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _find_pythonw() -> Path:
    candidates = [
        ROOT / "venv" / "Scripts" / "pythonw.exe",
        Path(sys.executable).with_name("pythonw.exe"),
    ]
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError("找不到 pythonw.exe，请先在项目目录创建 venv 并安装依赖。")


def _ps_quote(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def create_shortcut(desktop_dir: Path | None = None, name: str = "多卡流量面板.lnk") -> Path:
    pythonw = _find_pythonw()
    server_py = ROOT / "server.py"
    icon = ROOT / "icon.ico"
    desktop = desktop_dir or Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    target = desktop / name

    ps = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut({_ps_quote(str(target))}); "
        f"$sc.TargetPath = {_ps_quote(str(pythonw))}; "
        f"$sc.Arguments = {_ps_quote('\"' + str(server_py) + '\"')}; "
        f"$sc.WorkingDirectory = {_ps_quote(str(ROOT))}; "
        f"$sc.IconLocation = {_ps_quote(str(icon))}; "
        "$sc.Description = 'DualSIMDashboard - 多卡流量面板'; "
        "$sc.Save()"
    )
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        capture_output=True, text=True, encoding="utf-8", errors="ignore",
    )
    if proc.returncode != 0 or not target.exists():
        raise RuntimeError((proc.stderr or proc.stdout or "创建快捷方式失败").strip()[:300])
    return target


def main():
    parser = argparse.ArgumentParser(description="创建「多卡流量面板」桌面快捷方式")
    parser.add_argument("--desktop", help="输出目录（默认当前用户桌面，调试时可用）")
    parser.add_argument("--name", default="多卡流量面板.lnk", help="快捷方式文件名")
    args = parser.parse_args()
    target = create_shortcut(Path(args.desktop) if args.desktop else None, args.name)
    print(f"已创建桌面快捷方式：{target}")
    print("双击桌面图标即可打开面板（不会弹出黑色命令行窗口）。")


if __name__ == "__main__":
    main()