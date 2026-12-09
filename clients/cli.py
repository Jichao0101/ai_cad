"""临时客户端：使用与未来插件相同的HTTP契约，不直接调用运行时。"""
import argparse
import json
import urllib.request
from pathlib import Path
from urllib.parse import urlparse


def call(connection, method, route, payload=None, *, timeout=10):
    address = urlparse(connection["url"])
    if address.scheme != "http" or address.hostname != "127.0.0.1" or address.path:
        raise ValueError("Connection must point to the local loopback service")
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(connection["url"] + route, data=data, method=method,
        headers={"Authorization": "Bearer " + connection["token"], "Content-Type": "application/json"})
    # 回环请求不经过系统代理，避免携带凭据或设计参数离开本机。
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connection", type=Path, required=True)
    parser.add_argument("command", choices=["capabilities", "operations", "submit", "task", "receipt", "reports", "shutdown"])
    parser.add_argument("argument", nargs="?")
    args = parser.parse_args()
    connection = json.loads(args.connection.read_text(encoding="utf-8"))
    if args.command == 'shutdown':
        result = call(connection, 'POST', '/shutdown', {})
    elif args.command == "submit":
        result = call(connection, "POST", "/commands", json.loads(Path(args.argument).read_text(encoding="utf-8-sig")))
    else:
        routes = {"capabilities": "/capabilities", "operations": "/operations", "task": "/tasks/", "receipt": "/receipts/", "reports": "/reports/"}
        route = routes[args.command]
        if args.command not in {"capabilities", "operations"}:
            if not args.argument:
                parser.error("ID required")
            route += args.argument
        result = call(connection, "GET", route)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
