"""生成独立CATEnv与启动脚本；保留CATIA原有搜索路径，不写全局环境。"""
import argparse
from pathlib import Path


def environment_text(original, additions):
    lines = original.splitlines()
    found = set()
    result = []
    for line in lines:
        name, separator, value = line.partition("=")
        if separator and name in additions:
            prefix = additions[name]
            line = name + "=" + prefix + (";" + value if value else "")
            found.add(name)
        result.append(line)
    result.extend(name + "=" + value for name, value in additions.items() if name not in found)
    return "\n".join(result) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-env", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--connection", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--catia", type=Path, default=Path("D:/catia/win_b64"))
    parser.add_argument("--python", type=Path)
    parser.add_argument("--auto-confirm-technical", action="store_true")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    runtime = args.runtime.resolve(strict=True); output = args.output.resolve()
    connection = args.connection.resolve(strict=True)
    output.mkdir(parents=True, exist_ok=True)
    additions = {"PATH": str(runtime / "code/bin"), "CATDLLPath": str(runtime / "code/bin"),
                 "CATDictionaryPath": str(runtime / "code/dictionary"),
                 "CATMsgCatalogPath": str(runtime / "resources/msgcatalog"), "CATInstallPath": str(runtime),
                 "CATGraphicPath": str(runtime / "resources/graphic")}
    body = environment_text(args.base_env.read_text(encoding="utf-8-sig"), additions)
    # 用户设置单独存放，避免插件试验改写原CATIA工具栏配置。
    overrides = {"CATUserSettingPath": str(output / "settings"),
                 "AI_CAD_PYTHON": str((args.python or repo / ".venv/Scripts/pythonw.exe").resolve(strict=True)),
                 "AI_CAD_PANEL": str(repo / "clients/plugin_panel.py"), "AI_CAD_CONNECTION": str(connection),
                 "AI_CAD_CLIENT_JOURNALS": str(output / "client-journals"),
                 "AI_CAD_TRACE": str(output / "addin-trace.log"),
                 "AI_CAD_AUTO_CONFIRM": "1" if args.auto_confirm_technical else "0"}
    lines = [line for line in body.splitlines() if line.partition("=")[0] not in overrides]
    lines.extend(name + "=" + value for name, value in overrides.items())
    (output / "settings").mkdir(exist_ok=True)
    (output / "AICAD.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    command = '@echo off\r\n"' + str(args.catia.resolve() / "code/bin/CATSTART.exe") + '" -run CNEXT -env AICAD -direnv "%~dp0" -nowindow\r\n'
    (output / "launch.cmd").write_bytes(command.encode("utf-8"))
    print(str(output / "launch.cmd"))


if __name__ == "__main__":
    main()
