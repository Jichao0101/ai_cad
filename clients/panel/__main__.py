"""Right-aligned native conversation window launched by the CAA button."""
from pathlib import Path
import argparse,os,queue,threading,traceback
import tkinter as tk
from tkinter import filedialog,messagebox,ttk

from clients.assistant import Client,HOME

TEAL="#006e68"
INK="#20313d"
MUTE="#5e707e"
PALE="#e8f5f2"
WHITE="#ffffff"


def frame(parent,color=WHITE,**kw):
    f=tk.Frame(parent,bg=color)
    f.pack(fill="x",**kw)
    return f


def label(parent,text,size=10,color=INK,bold=False,side=None,**kw):
    l=tk.Label(parent,text=text,bg=parent["bg"],fg=color,anchor="w",justify="left",
               font=("Microsoft YaHei UI",size,"bold" if bold else "normal"),bd=0,padx=0)
    if side:
        l.pack(side=side,**kw)
    else:
        l.pack(fill="x",**kw)
        l.bind("<Configure>",lambda e:l.configure(wraplength=max(100,e.width-5)))
    return l


def button(p,text,command,main=False,side="left",**kw):
    b=tk.Button(p,text=text,command=command,cursor="hand2",bg=TEAL if main else p["bg"],
                fg=WHITE if main else TEAL,activebackground=PALE,relief="flat",bd=0,
                font=("Microsoft YaHei UI",10),padx=9,pady=5)
    b.pack(side=side,**kw)
    return b


class Panel:
    def __init__(self,w,pid,*,connect_service=True):
        self.w=w
        self.pid=pid
        self.messages=[]
        self.history=[]
        self.busy=False
        self.events=queue.Queue()
        self.work=queue.Queue()
        self.last=None
        self.input=None
        w.title(f"AI CAD  ·  设计助手  |  V5  {pid}")
        w.configure(bg=WHITE)
        width=min(525,w.winfo_screenwidth()//2)
        w.geometry(f"{width}x{min(910,w.winfo_screenheight()-105)}+{w.winfo_screenwidth()-width-22}+36")
        w.minsize(410,550)
        w.protocol("WM_DELETE_WINDOW",self.close)
        top=frame(w,padx=17,pady=12)
        label(top,"◉  AI CAD",15,TEAL,True,side="left")
        button(top,"历史",self.history_view,side="right")
        button(top,"＋ 新对话",self.new,side="right")
        frame(w,"#dde6e8").configure(height=1)
        heading=frame(w,padx=20,pady=11)
        self.title=label(heading,"设计助手",12,INK,True,side="left")
        self.status=label(heading,"● 就绪",9,TEAL,True,side="right")
        self.file=label(w,"标准 CATIA V5   /   未引用设计对象",9,MUTE,padx=20,pady=(0,12))
        frame(w,"#eef2f4").configure(height=1)
        bottom=frame(w,side="bottom",padx=15,pady=10)
        box=frame(bottom)
        box.configure(highlightthickness=1,highlightbackground="#afc5ca")
        self.entry=tk.Text(box,height=3,wrap="word",font=("Microsoft YaHei UI",11),fg=INK,bd=0,padx=10,pady=10,undo=True)
        self.entry.pack(fill="x")
        self.entry.bind("<Return>",self.enter)
        buttons=frame(box,padx=3,pady=4)
        button(buttons,"＋ 文件",self.attach)
        button(buttons,"◎ 引用选中几何",self.reference)
        self.send_btn=button(buttons,"发送 ↑",self.send,True,"right")
        self.note=label(bottom,"Enter 发送    Shift + Enter 换行    ·    本机只读",9,MUTE,pady=(6,0))
        self.canvas=tk.Canvas(w,highlightthickness=0,bg=WHITE)
        scroll=tk.Scrollbar(w,command=self.canvas.yview,width=9)
        scroll.pack(side="right",fill="y")
        self.canvas.pack(fill="both",expand=True)
        self.canvas.configure(yscrollcommand=scroll.set)
        self.feed=tk.Frame(self.canvas,bg=WHITE)
        item=self.canvas.create_window(0,0,window=self.feed,anchor="nw")
        self.canvas.bind("<Configure>",lambda e:self.canvas.itemconfigure(item,width=e.width))
        self.feed.bind("<Configure>",lambda e:self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        w.bind("<MouseWheel>",lambda e:self.canvas.yview_scroll(-int(e.delta/120),"units"))
        self.binding=None
        self.task=None
        self.study_enabled=False
        self.draw()
        if not connect_service:return
        threading.Thread(target=self.worker,daemon=True).start()
        self.submit(self.connect,self.restore)
        w.after(90,self.poll)
        w.attributes("-topmost",True)
        w.after(600,lambda:w.attributes("-topmost",False))

    def connect(self):
        self.client=Client(self.pid,launch=True)
        return self.follow(self.client.call("query"))

    def follow(self,view):
        return self.client.wait(view,lambda v:self.events.put(("status",v)))

    def restore(self,view):
        self.task=view["task"]
        self.study_enabled=view["study"]
        self.messages=view["messages"]
        if view["status"]=="isolated":
            self.messages[-1]["text"]+=" 记录目录 "+view.get("artifacts","")
        self.binding=self.messages[-1] if view["status"]=="binding" else None
        self.last=self.messages[-1] if view["status"]=="review" else None
        if view.get("mode"):
            mode=view["mode"]
            self.input=(mode,None)
            self.title.config(text="曲面修复" if mode=="study" else "几何检查")
            if mode=="study":
                self.file.config(text="合成自由曲面   /   标准 V5   /   Qwen")
                self.note.config(text="开发试算 · 发送的文字和合成几何摘要将提交至公网 Qwen")
            elif mode=="design":
                self.title.config(text="方向盘设计")
                self.file.config(text="方向盘设计输入   /   隔离副本")
                self.note.config(text="阶段完成后可预览模型、查看报告或输入修改意见")
            elif view["status"]!="running":
                self.input=None
                self.file.config(text="本机只读检查已结束，请重新引用下一个输入")
        self.draw()
        if view.get("progress"):
            self.status.config(text="● "+view["progress"])

    def close(self):
        self.w.destroy()

    def worker(self):
        while True:
            fn=self.work.get()
            try:
                self.events.put(("ok",fn()))
            except Exception as exc:
                self.events.put(("error","服务已断开，请重开面板查看记录。" if isinstance(exc,OSError) else str(exc)))

    def submit(self,fn,done):
        if self.busy:return
        self.busy=True
        self.done=done
        self.send_btn.config(state="disabled")
        self.status.config(text="● 正在处理",fg=TEAL)
        self.work.put(fn)

    def poll(self):
        while not self.events.empty():
            kind,data=self.events.get()
            if kind=="status":
                if data!=getattr(self,"displayed",None):
                    self.displayed=data
                    self.restore(data)
                continue
            self.busy=False
            self.send_btn.config(state="normal")
            if kind=="ok":
                self.done(data)
            else:
                self.last=None
                self.messages.append(dict(text=data,stopped=True))
                self.draw()
                self.status.config(text="● 操作未完成",fg="#aa421f")
        self.w.after(120,self.poll)

    def new(self):
        if self.busy:return
        if self.binding:
            self.submit(lambda:self.client.call("abandon",task=self.task),self.restore)
            return
        if self.last:
            messagebox.showinfo("等待审阅","当前结果尚未处理，请确认、修改或结束本轮。")
            return
        if self.messages:self.history.append(self.messages[:])
        self.input=None
        self.messages=[]
        self.entry.delete("1.0","end")
        self.title.config(text="设计助手")
        self.file.config(text="标准 CATIA V5   /   未引用设计对象")
        self.note.config(text="Enter 发送    Shift + Enter 换行    ·    本机只读")
        self.draw()

    def history_view(self):
        popup=tk.Toplevel(self.w)
        popup.title("本次会话 · 历史记录")
        popup.geometry("470x520")
        log=tk.Text(popup,wrap="word",font=("Microsoft YaHei UI",10),padx=15,pady=15)
        log.pack(fill="both",expand=True)
        for messages in [*self.history,self.messages]:
            for row in messages:
                log.insert("end",("你    " if "user" in row else "AI CAD    ")+row.get("user",row.get("text",""))+"\n\n")
            log.insert("end","─"*24+"\n")
        log.config(state="disabled")

    def bind(self,mode,value,name,example):
        if self.busy or self.last or self.binding:return
        if self.messages or self.input:self.new()
        self.input=(mode,value)
        self.file.config(text=name)
        self.title.config(text="曲面修复" if mode=="study" else "几何检查")
        self.entry.delete("1.0","end")
        self.entry.insert("1.0",example)
        if mode=="study":
            self.note.config(text="开发试算 · 发送的文字和合成几何摘要将提交至公网 Qwen")
        self.draw()
        self.entry.focus_set()

    def attach(self):
        if self.busy or self.last or self.binding:return
        paths=filedialog.askopenfilenames(title="选择设计输入，可多选",filetypes=[("CATIA 零件","*.CATPart")])
        if not paths:return
        self.bind("design",list(paths),"、".join(Path(p).name for p in paths),
                  "查看零件结构" if len(paths)==1 else "请构建方向盘骨架")
        self.title.config(text="设计输入")
        self.note.config(text="输入文件保留原样，组件与报告保存在独立目录")

    def choose_roles(self):
        if self.busy or not self.binding:return
        item=self.binding
        dialog=tk.Toplevel(self.w)
        dialog.title("选择设计对象")
        dialog.transient(self.w)
        dialog.grab_set()
        dialog.columnconfigure(1,weight=1)
        fields={}
        for i,role in enumerate(item["roles"]):
            ttk.Label(dialog,text=role).grid(row=i,column=0,padx=12,pady=7)
            labels=item["labels"]
            order=sorted(range(len(labels)),key=lambda j:role not in labels[j].split(" / ")[-1])
            combo=ttk.Combobox(dialog,state="readonly",width=85,
                               values=[labels[j] for j in order])
            combo.grid(row=i,column=1,sticky="ew",padx=12)
            if role in item["choices"]:combo.current(order.index(item["choices"][role]))
            fields[role]=(combo,order)
        shared=tk.BooleanVar(dialog)
        ttk.Checkbutton(dialog,text="已核对所选文件使用毫米和同一设计坐标系",variable=shared).grid(
            row=len(fields),column=1,sticky="w",padx=12,pady=12)
        output=tk.StringVar(dialog)
        def select_output():
            path=filedialog.askdirectory(parent=dialog,mustexist=True,title="选择输出目录")
            if path:output.set(path)
        options=ttk.Frame(dialog)
        options.grid(row=len(fields)+1,column=1,sticky="ew",padx=12)
        ttk.Button(options,text="另选输出目录",command=select_output).pack(side="left")
        ttk.Button(options,text="恢复默认",command=lambda:output.set("")).pack(side="left",padx=8)
        caption=ttk.Label(options,wraplength=385)
        caption.pack(side="left")
        def describe(*args):
            caption.configure(text=output.get() or "默认保存在 A 面文件旁的 AI_CAD_Output")
        output.trace_add("write",describe)
        describe()
        def apply():
            choices={role:order[box.current()] for role,(box,order) in fields.items() if box.current()>=0}
            if not shared.get() or len(set(choices.values()))!=len(fields):
                messagebox.showinfo("核对输入","请为每个角色选择不同对象并核对坐标。",parent=dialog)
                return
            target=output.get() or None
            dialog.destroy()
            self.submit(lambda:self.follow(self.client.call("bind",task=self.task,
                binding=item["binding"],choices=choices,shared_mm=True,output_directory=target)),self.restore)
        ttk.Button(dialog,text="确认并继续",command=apply).grid(row=len(fields)+2,column=1,pady=10,sticky="e",padx=12)

    def reference(self):
        if self.busy or self.last or self.binding:return
        self.submit(lambda:self.client.call("selection"),lambda sel:self.bind("selection",sel,
            Path(sel["path"]).name+" · 已选 "+str(len(sel["keys"]))+" 张曲面",
            "测量曲面面积" if len(sel["keys"])==1 else "测量最小距离"))

    def study(self):
        self.bind("study",None,"合成自由曲面   /   标准 V5   /   Qwen",
                  "补齐两张起伏曲面之间的缺面，保留原边，比较两种方案，优先让接缝平顺。")

    def enter(self,e):
        if not e.state&1:
            self.send()
            return "break"

    def send(self):
        text=self.entry.get("1.0","end").strip()
        if not text or self.busy:return
        if not self.input:
            self.status.config(text="● 请先添加设计输入")
            return
        mode,value=self.input
        if self.binding:
            self.choose_roles()
            return
        if mode=="design" and value and len(value)==1 and text=="查看零件结构":
            mode,value="file",value[0]
        prior=self.last
        if prior:
            request=lambda:self.client.review("revise",self.task,prior,text=text)
        else:
            if self.messages:
                self.status.config(text="● 请新建对话")
                return
            request=lambda:self.client.call("create",mode=mode,value=value,text=text,previous=self.task)
        self.entry.delete("1.0","end")
        self.submit(lambda:self.follow(request()),self.restore)

    def decision(self,item,accept):
        if self.busy or item is not self.last:return
        question = "确认当前阶段的模型及报告？" if item.get("armature") else "采纳报告中推荐的候选？"
        if messagebox.askyesno("阶段审阅",question if accept else "结束本轮并保留已有记录？"):
            self.submit(lambda:self.follow(self.client.review("confirm" if accept else "reject",self.task,item)),self.restore)

    def preview(self,item,key):
        if self.busy or item is not self.last:return
        self.submit(lambda:self.follow(self.client.review("preview",self.task,item,key=key)),self.restore)

    def draw(self):
        for child in self.feed.winfo_children():child.destroy()
        stopped=self.messages and self.messages[-1].get("stopped")
        self.status.config(text="● 等待确认" if self.last else ("● 已停止" if stopped else "● 就绪"),fg="#995e00" if self.last or stopped else TEAL)
        if self.binding:
            self.status.config(text="● 等待选择设计对象",fg="#995e00")
        if not self.messages:
            area=frame(self.feed,padx=20,pady=18)
            label(area,"◉   AI CAD",11,TEAL,True)
            if not self.input:
                label(area,"想在当前零件上完成什么设计？",13,INK,True,pady=10)
                label(area,"多选 CATPart 核对设计输入，单选查看结构，或在 V5 选择一张曲面测面积、两张曲面测最小距离。",10,MUTE)
                for name,fn in [("＋  添加设计文件（可多选）",self.attach),("◎  引用选中几何",self.reference),
                                ("◇  合成曲面试算   ·   Qwen",self.study)]:
                    if fn==self.study and not getattr(self,"study_enabled",False):continue
                    button(frame(area,"#f2f7f7",pady=6),name,fn,pady=4,padx=5)
            else:
                label(area,"请在下方输入设计目标。仅使用合成零件，请勿输入客户资料。" if self.input[0]=="study"
                      else "发送设计要求后读取文件并核对角色。文件及几何留在本机。",pady=10)
        for msg in self.messages:
            if "user" in msg:
                label(frame(self.feed,"#edf2fa",padx=(65,17),pady=10),msg["user"],padx=12,pady=10)
                continue
            area=frame(self.feed,padx=18,pady=9)
            label(area,"◉   AI CAD",10,TEAL,True)
            label(area,msg["text"],pady=7)
            if msg is self.binding:
                button(frame(area),"选择设计对象",self.choose_roles,True)
            if msg.get("armature"):
                if msg is self.last:
                    button(frame(area),"在 V5 中预览"+msg["armature"],lambda i=msg:self.preview(i,i["rows"][0]["key"]))
            elif msg.get("rows"):
                label(area,"候选方案                         最大间隙          法向夹角",9,MUTE)
                for j,row in enumerate(msg["rows"]):
                    m=row["metrics"]
                    title={"loft":"放样","blend":"过渡面","guided":"引导放样"}.get(row["spec"]["method"],"组合面")
                    r=frame(area,PALE if row["selected"] else "#f5f7f8",pady=2)
                    key=row["key"]
                    name=chr(65+j)+"  "+title+(" · 推荐" if row["selected"] else "")
                    if row["ready"] and msg is self.last:
                        button(r,name,lambda i=msg,k=key:self.preview(i,k))
                    else:label(r,name+("" if row["ready"] else " 未通过"),side="left",padx=6)
                    if m:label(r,f"{m['gap_mm']:.5f} mm       {m['normal_deg']:.4f}°",side="right",padx=10)
                    if row["spec"].get("tensions"):
                        label(area,"两侧张力  "+" / ".join(map(str,row["spec"]["tensions"])),9,MUTE)
                label(area,"采样测量 · 工程连续性及 DS 待核",9,MUTE)
            if msg.get("report"):
                button(frame(area),"查看检查报告 ↗",lambda p=msg["report"]:os.startfile(p))
            if msg is self.last:
                row=frame(area,pady=5)
                button(row,"确认此阶段" if msg.get("armature") else "确认推荐方案",lambda i=msg:self.decision(i,True),True)
                button(row,"结束本轮",lambda i=msg:self.decision(i,False),padx=8)
        self.w.after(70,lambda:self.canvas.yview_moveto(1))


def main():
    import win32api,win32event,win32gui
    p=argparse.ArgumentParser()
    p.add_argument("--pid",required=True,type=int)
    pid=p.parse_args().pid
    mutex=win32event.CreateMutex(None,False,"Local\\AiCadPanel2-"+str(pid))
    if win32api.GetLastError()==183:
        hwnd=win32gui.FindWindow(None,f"AI CAD  ·  设计助手  |  V5  {pid}")
        if hwnd:
            win32gui.ShowWindow(hwnd,9)
            win32gui.SetForegroundWindow(hwnd)
        return
    w=tk.Tk()
    ui=Panel(w,pid)
    w.mainloop()


if __name__=="__main__":
    try:main()
    except Exception:
        with (HOME/"runs/panel-start.log").open("a",encoding="utf8") as f:traceback.print_exc(file=f)
        raise
