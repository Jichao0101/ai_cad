"""One authenticated loopback endpoint per standard V5 lifetime."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import secrets
import sys
import traceback

from ai_cad.application.assistant import Tasks
from ai_cad.backends.catia.panel import cad_thread
from ai_cad.bootstrap.assistant import Session, EXE
from ai_cad.contracts.endpoint import directory, identity


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        server = self.server
        if (self.path != "/task" or self.headers.get("Origin") or
                self.headers.get("Host") != f"127.0.0.1:{server.server_port}" or
                not secrets.compare_digest(self.headers.get("Authorization",""),server.authorization)):
            self.send_error(403)
            return
        try:
            n = int(self.headers["Content-Length"])
            if not 0 < n <= 65536 or not server.alive():
                raise ValueError("请求过大或宿主已退出。")
            data = json.loads(self.rfile.read(n))
            if data.pop("host") != server.key:
                raise ValueError("宿主已切换。")
            view = server.tasks.request(**data)
            response = {"result":view,"service":os.getpid(),"host":server.key}
        except (TypeError,KeyError,OSError,ValueError) as exc:
            response = {"error":str(exc)}
        except Exception:
            response = {"error":"服务处理异常，请重新查询当前任务。"}
        body = json.dumps(response,ensure_ascii=False,default=str).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(pid,key,folder):
    import win32api,win32event
    mutex = win32event.CreateMutex(None,False,"Local\\AiCad2Service-"+key)
    if win32api.GetLastError()==183:
        return

    def alive():
        try:
            return identity(pid)==key
        except Exception:
            return False

    with cad_thread():
        from ai_cad.backends.catia.session import connect
        connect(pid,EXE)
    study = not getattr(sys,"frozen",False) and os.environ.get("AICAD2_STUDY")=="1"
    factory = Session
    if study:
        from tools.evaluation.assistant import StudySession
        factory = StudySession
    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
        server.timeout = .6
        server.key = key
        server.alive = alive
        server.authorization = "Bearer "+secrets.token_urlsafe(32)
        server.tasks = Tasks(lambda notify:factory(pid,notify),cad_thread,folder,study,alive)
        endpoint = folder/"endpoint.json"
        tmp = endpoint.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(port=server.server_port,authorization=server.authorization,
                                       service=os.getpid(),host=key)),encoding="utf8")
        tmp.replace(endpoint)
        try:
            while alive():
                server.handle_request()
        finally:
            endpoint.unlink(missing_ok=True)


def main():
    pid = int(sys.argv[1])
    key = identity(pid)
    folder = directory(key)
    folder.mkdir(parents=True,exist_ok=True)
    try:
        if key!=sys.argv[2]:
            raise ValueError("Host changed before startup")
        serve(pid,key,folder)
    except Exception:
        with (folder/"startup.log").open("a",encoding="utf8") as log:
            traceback.print_exc(file=log)
        raise

if __name__=="__main__":
    main()
