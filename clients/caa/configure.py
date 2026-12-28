"""生成独立CATEnv与启动脚本；保留CATIA原有搜索路径，不写全局环境。"""
import argparse
import hashlib
import json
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


def seed_settings(source, target):
    """从正常宿主复制启动设置；不覆盖旧会话设置，也不改写许可选择内容。"""
    source = Path(source).resolve(strict=True)
    target = Path(target).resolve()
    if not source.is_dir():
        raise ValueError("Settings source must be a directory from the working CATIA environment")
    files = sorted(p for p in source.iterdir() if p.is_file()
                   and p.suffix.lower() in {".catsettings", ".catpreferences"})
    if not any(p.suffix.lower() == ".catsettings" for p in files):
        raise ValueError("Settings source has no CATSettings; do not start with an empty profile")
    target.mkdir()  # 已有目录可能属于活会话，必须拒绝覆盖。
    records = []
    for path in files:
        data = path.read_bytes()
        (target / path.name).write_bytes(data)
        records.append({"name": path.name, "sha256": hashlib.sha256(data).hexdigest()})
    return {"source": str(source), "target": str(target), "files": records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-env", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--settings-source", type=Path, required=True,
                        help="Resolved CATUserSettingPath of the working CATIA V5 session; copied to a new isolated profile")
    parser.add_argument("--catia", type=Path, required=True)
    parser.add_argument("--client", type=Path, required=True, help="Virtual environment pythonw executable")
    parser.add_argument("--installation",type=Path)
    parser.add_argument("--study",action="store_true",help="Enable development-only synthetic Qwen trials")
    args = parser.parse_args()
    client = args.client.resolve(strict=True)
    catstart = (args.catia / "code/bin/CATSTART.exe").resolve(strict=True)
    if not client.is_file() or not catstart.is_file():
        raise ValueError("Client and CATSTART must be executable files")
    runtime = args.runtime.resolve(strict=True); output = args.output.resolve()
    home = client.parent if args.installation else Path(__file__).resolve().parents[2]
    output.mkdir(parents=True, exist_ok=True)
    additions = {"PATH": str(runtime / "code/bin"), "CATDLLPath": str(runtime / "code/bin"),
                 "CATDictionaryPath": str(runtime / "code/dictionary"),
                 "CATMsgCatalogPath": str(runtime / "resources/msgcatalog"), "CATInstallPath": str(runtime),
                 "CATGraphicPath": ";".join(str(runtime / name) for name in ("resources/graphic", "resources/graphic/icons"))}
    body = environment_text(args.base_env.read_text(encoding="utf-8-sig"), additions)
    # 独立设置必须继承正常会话配置；空目录会丢失许可选择等启动条件。
    seed = seed_settings(args.settings_source, output / "settings")
    (output / "settings-seed.json").write_text(json.dumps(seed, ensure_ascii=False, indent=2), encoding="utf-8")
    overrides = {"AICAD2_STUDY": "1" if args.study else "0", "CATUserSettingPath": str(output / "settings"),
                 "AICAD2_PYTHON": "" if args.installation else str(client),
                 "AICAD2_CLIENT": str(client) if args.installation else "",
                 "AICAD2_INSTALLATION": str(args.installation.resolve()) if args.installation else "",
                 "AICAD2_CNEXT": str(catstart.with_name("CNEXT.exe")), "AICAD2_HOME": str(home),
                 "AI_CAD_TRACE": str(output / "addin-trace.log")}
    lines = [line for line in body.splitlines() if line.partition("=")[0] not in set(overrides) | {"AI_CAD_PYTHON", "AI_CAD_PANEL", "AI_CAD_CONNECTION", "AI_CAD_CLIENT_JOURNALS", "AI_CAD_AUTO_CONFIRM"}]
    lines.extend(name + "=" + value for name, value in overrides.items())
    (output / "AICAD2.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    # %~dp0以反斜杠结尾；追加点避免原生命令将其与闭引号一起误解析。
    command = '@echo off\r\n"' + str(catstart) + '" -run CNEXT -env AICAD2 -direnv "%~dp0." -nowindow\r\n'
    (output / "launch.cmd").write_bytes(command.encode("utf-8"))
    print(str(output / "launch.cmd"))


if __name__ == "__main__":
    main()
