"""Submit a JSON request. Query is the default and never acknowledges a stage."""
import argparse
import json
import sys
from clients.assistant import Client


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pid",type=int,required=True)
    parser.add_argument("action",nargs="?",default="query",
                        choices=["query","selection","create","bind","abandon","preview","revise","confirm","reject"])
    parser.add_argument("--stdin",action="store_true",help="Read request fields as a JSON object")
    parser.add_argument("--wait",action="store_true")
    args = parser.parse_args()
    client = Client(args.pid)
    payload = json.load(sys.stdin) if args.stdin else {}
    view = client.call(args.action,**payload)
    if args.wait and args.action!="selection":
        view = client.wait(view,lambda _:None)
    print(json.dumps(view,ensure_ascii=False,default=str))


if __name__ == "__main__":
    main()
