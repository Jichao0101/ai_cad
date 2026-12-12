"""统一进程入口：源码和冻结程序使用相同子命令，不编排CAD工序。"""
import argparse
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', nargs='?', default='setup', choices=['setup', 'service', 'panel', 'model', 'cli', 'configure', 'check', 'launch'])
    parser.add_argument('arguments', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.command == 'service':
        from ai_cad.server import main as run
    elif __package__:
        if args.command == 'setup':
            from .setup import main as run
        elif args.command == 'launch':
            from .installation import main as run
        elif args.command == 'panel':
            from .plugin_panel import main as run
        elif args.command == 'model':
            from .model_cli import main as run
        elif args.command == 'cli':
            from .cli import main as run
        elif args.command == 'check':
            from .check_install import main as run
        else:
            from .caa.configure import main as run
    else:
        # 直接运行入口脚本及PyInstaller入口均可解析同目录模块；不补仓库sys.path。
        if args.command == 'setup':
            from setup import main as run
        elif args.command == 'launch':
            from installation import main as run
        elif args.command == 'panel':
            from plugin_panel import main as run
        elif args.command == 'model':
            from model_cli import main as run
        elif args.command == 'cli':
            from cli import main as run
        elif args.command == 'check':
            from check_install import main as run
        else:
            from caa.configure import main as run
    previous = sys.argv
    try:
        sys.argv = [previous[0] + ' ' + args.command, *args.arguments]
        if args.command=='service':
            from ai_cad.application import BusyError
            try:
                return run()
            except BusyError as error:
                import winerror
                print(str(error),file=sys.stderr)
                return winerror.ERROR_ALREADY_EXISTS
        return run()
    finally:
        sys.argv = previous


if __name__ == '__main__':
    raise SystemExit(main())
