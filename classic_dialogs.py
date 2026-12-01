# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Windows-95-style dialogs drawn inside their owner, including file pickers.

No dependency on the current Windows theme or native common-dialog version.
"""
from pathlib import Path
import os
import tkinter as tk

BG = "#c0c0c0"
NAVY = "#000080"
FONT = ("MS UI Gothic",11)
SMALL = ("MS UI Gothic",10)


def _button(parent,text,command,**kw):
    options = dict(font=FONT,bg=BG,fg="black",activebackground=BG,
                   relief="raised",bd=2,padx=12,pady=4,highlightthickness=0)
    options.update(kw)
    return tk.Button(parent,text=text,command=command,**options)


class Modal:
    def __init__(self,parent,title,width=600):
        self.owner = (parent or tk._default_root).winfo_toplevel()
        self.old_grab = self.owner.grab_current()
        self.old_focus = self.owner.focus_get()
        self.done = tk.BooleanVar(self.owner,value=False)
        self.result = None
        self.frame = tk.Frame(self.owner,bg=BG,relief="raised",bd=3)
        self.frame.place(relx=.5,rely=.5,anchor="center",width=min(width,self.owner.winfo_width()-24))
        self.bar = tk.Frame(self.frame,bg=NAVY,height=27)
        self.bar.pack(fill="x",padx=1,pady=(1,0))
        self.bar.pack_propagate(False)
        self.title_label = tk.Label(self.bar,text="  "+title,bg=NAVY,fg="white",font=("MS UI Gothic",11,"bold"),anchor="w")
        self.title_label.pack(side="left",fill="both",expand=True)
        _button(self.bar,"×",self.cancel,width=2,padx=0,pady=0).pack(side="right",padx=3,pady=3)
        self.body = tk.Frame(self.frame,bg=BG)
        self.body.pack(fill="both",expand=True,padx=14,pady=12)
        self.frame.lift()
        self.frame.bind("<Escape>",lambda e:self.cancel())
        self.owner.update_idletasks()

    def finish(self,result):
        self.result = result
        self.done.set(True)

    def cancel(self):
        self.finish(None)

    def show(self,focus=None):
        def descendants(widget):
            yield widget
            for child in widget.winfo_children():
                yield from descendants(child)
        for widget in descendants(self.frame):
            widget.bind("<Escape>",lambda e:(self.cancel(),"break")[1])
            if hasattr(self,"default_button"):
                widget.bind("<Return>",lambda e:(self.finish(True),"break")[1])
        self.frame.lift()
        self.frame.grab_set()
        (focus or self.frame).focus_set()
        try:
            self.owner.wait_variable(self.done)
            return self.result
        finally:
            self.frame.grab_release()
            self.frame.destroy()
            if self.old_grab is not None and self.old_grab.winfo_exists():
                self.old_grab.grab_set()
            if self.old_focus is not None and self.old_focus.winfo_exists():
                self.old_focus.focus_set()


class ClassicMessage(Modal):
    def __init__(self,parent,title,message,kind="info",buttons="ok"):
        super().__init__(parent,title,650)
        row = tk.Frame(self.body,bg=BG)
        row.pack(fill="both",expand=True)
        symbol,color = {"info":("i",NAVY),"error":("×","#b00000"),"warning":("!","#808000"),"question":("?",NAVY)}[kind]
        tk.Label(row,text=symbol,font=("Arial",27,"bold"),bg=BG,fg=color,width=2).pack(side="left",anchor="n",padx=(0,12))
        maxheight = max(180,min(440,self.owner.winfo_height()-210))
        if len(str(message))>550 or str(message).count("\n")>13:
            box = tk.Frame(row,bg=BG,height=maxheight)
            box.pack(side="left",fill="both",expand=True)
            box.pack_propagate(False)
            text = tk.Text(box,wrap="word",font=FONT,bg=BG,fg="black",bd=0,highlightthickness=0,
                           padx=2,pady=3,cursor="arrow")
            scroll = tk.Scrollbar(box,command=text.yview)
            scroll.pack(side="right",fill="y")
            text.configure(yscrollcommand=scroll.set)
            text.pack(fill="both",expand=True)
            text.insert("end",message)
            text.configure(state="disabled")
        else:
            tk.Label(row,text=message,font=FONT,bg=BG,fg="black",justify="left",anchor="w",wraplength=500).pack(side="left",fill="both",expand=True,pady=5)
        bottom = tk.Frame(self.body,bg=BG)
        bottom.pack(fill="x",pady=(16,0))
        values = [("OK",True)] if buttons=="ok" else [("はい(Y)",True),("いいえ(N)",False)]
        if buttons=="yesnocancel":
            values.append(("キャンセル",None))
        cluster = tk.Frame(bottom,bg=BG)
        cluster.pack()
        self.default_button = None
        for text,result in values:
            btn = _button(cluster,text,lambda v=result:self.finish(v),width=12)
            btn.pack(side="left",padx=4)
            if self.default_button is None:
                self.default_button = btn
        self.frame.bind("<Return>",lambda e:self.finish(True))
        self.frame.bind("<y>",lambda e:self.finish(True))
        if buttons!="ok":
            self.frame.bind("<n>",lambda e:self.finish(False))


class messagebox:
    @staticmethod
    def _show(title,message,kind,buttons,parent):
        dialog = ClassicMessage(parent,title,message,kind,buttons)
        return dialog.show(dialog.default_button)

    @staticmethod
    def showinfo(title,message,parent=None,**kw):
        return messagebox._show(title,message,"info","ok",parent)

    @staticmethod
    def showerror(title,message,parent=None,**kw):
        return messagebox._show(title,message,"error","ok",parent)

    @staticmethod
    def showwarning(title,message,parent=None,**kw):
        return messagebox._show(title,message,"warning","ok",parent)

    @staticmethod
    def askyesno(title,message,parent=None,**kw):
        return bool(messagebox._show(title,message,"question","yesno",parent))

    @staticmethod
    def askyesnocancel(title,message,parent=None,**kw):
        return messagebox._show(title,message,"question","yesnocancel",parent)


class ClassicFileDialog(Modal):
    def __init__(self,parent,title,mode="open",initialdir=None,initialfile="",defaultextension="",filetypes=None):
        super().__init__(parent,title,760)
        self.mode,self.extension = mode,defaultextension
        self.allowed = None
        if mode=="open" and filetypes:
            patterns = filetypes[0][1].split()
            if "*.*" not in patterns and "*" not in patterns:
                self.allowed = {p.lower().replace("*","") for p in patterns}
        self.directory = Path(initialdir or Path(__file__).resolve().parent)
        self.location = tk.StringVar(self.owner,value=str(self.directory))
        self.filename = tk.StringVar(self.owner,value=initialfile)
        self.info = tk.StringVar(self.owner)
        top = tk.Frame(self.body,bg=BG)
        top.pack(fill="x",pady=(0,9))
        tk.Label(top,text="場所(L):",font=FONT,bg=BG).pack(side="left")
        self.location_entry = tk.Entry(top,textvariable=self.location,font=FONT,bg="white",relief="sunken",bd=2)
        self.location_entry.pack(side="left",fill="x",expand=True,padx=7)
        self.location_entry.bind("<Return>",lambda e:self.visit_location())
        _button(top,"開く",self.visit_location,padx=8).pack(side="left")
        _button(top,"上の階層",self.up,padx=8).pack(side="left",padx=(6,0))
        body = tk.Frame(self.body,bg=BG)
        body.pack(fill="both",expand=True)
        left = tk.Frame(body,bg=BG,width=110)
        left.pack(side="left",fill="y",padx=(0,10))
        _button(left,"アプリの場所",lambda:self.browse(Path(__file__).resolve().parent),padx=6).pack(fill="x",pady=(0,7))
        _button(left,"画像サンプル",lambda:self.browse(Path(__file__).resolve().parent/"demo"),padx=6).pack(fill="x",pady=(0,14))
        tk.Label(left,text="ドライブ",font=SMALL,bg=BG,anchor="w").pack(fill="x")
        self.drives = tk.Listbox(left,height=6,width=11,font=FONT,bg="white",bd=2,relief="sunken",exportselection=False)
        self.drives.pack(fill="both",expand=True)
        if os.name=="nt":
            import ctypes
            bits = ctypes.windll.kernel32.GetLogicalDrives()
            for i in range(26):
                if bits & (1<<i):
                    self.drives.insert("end",f"{chr(65+i)}:\\")
        else:
            self.drives.insert("end","/")
        self.drives.bind("<Double-Button-1>",lambda e:self.choose_drive())
        tk.Label(left,text="ドライブは\nダブルクリック",font=SMALL,bg=BG,justify="left").pack(anchor="w",pady=5)
        pane = tk.Frame(body,bg=BG)
        pane.pack(side="left",fill="both",expand=True)
        tk.Label(pane,text="フォルダ" if mode=="folder" else "フォルダとファイル",font=SMALL,bg=BG,anchor="w").pack(fill="x")
        listing = tk.Frame(pane,bg=BG,bd=2,relief="sunken")
        listing.pack(fill="both",expand=True)
        self.files = tk.Listbox(listing,font=FONT,bg="white",fg="black",bd=0,
                               height=max(6,min(16,(self.owner.winfo_height()-310)//24)),
                               selectbackground=NAVY,selectforeground="white",exportselection=False)
        sy = tk.Scrollbar(listing,command=self.files.yview)
        sy.pack(side="right",fill="y")
        sx = tk.Scrollbar(listing,orient="horizontal",command=self.files.xview)
        sx.pack(side="bottom",fill="x")
        self.files.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
        self.files.pack(fill="both",expand=True)
        self.files.bind("<<ListboxSelect>>",self.selected)
        self.files.bind("<Double-Button-1>",lambda e:self.activate())
        self.files.bind("<Return>",lambda e:self.activate())
        bottom = tk.Frame(self.body,bg=BG)
        bottom.pack(fill="x",pady=(12,0))
        tk.Label(bottom,text="フォルダ名:" if mode=="folder" else "ファイル名(N):",font=FONT,bg=BG).grid(row=0,column=0,sticky="w",padx=(0,8))
        self.name_entry = tk.Entry(bottom,textvariable=self.filename,font=FONT,bg="white",relief="sunken",bd=2)
        self.name_entry.grid(row=0,column=1,sticky="ew")
        self.name_entry.bind("<Return>",lambda e:self.accept())
        action = {"open":"開く(O)","save":"保存(S)","folder":"このフォルダを選択"}[mode]
        _button(bottom,action,self.accept,width=17,default="active").grid(row=0,column=2,padx=(12,0),pady=(0,6))
        tk.Label(bottom,textvariable=self.info,font=SMALL,bg=BG,fg="#404040",anchor="w",wraplength=500).grid(row=1,column=0,columnspan=2,sticky="w")
        _button(bottom,"キャンセル",self.cancel,width=17).grid(row=1,column=2,padx=(12,0),pady=(0,2))
        bottom.columnconfigure(1,weight=1)
        self.items = []
        self.browse(self.directory)

    def browse(self,path):
        try:
            path = Path(path).expanduser().resolve()
            if not path.is_dir():
                raise ValueError("指定したフォルダが見つかりません。")
            dirs,files = [],[]
            with os.scandir(path) as entries:
                for item in entries:
                    try:
                        if item.is_dir():
                            dirs.append(Path(item.path))
                        elif self.mode!="folder" and (self.allowed is None or any(item.name.lower().endswith(suffix) for suffix in self.allowed)):
                            files.append(Path(item.path))
                    except OSError:
                        continue
            self.directory = path
            self.location.set(str(path))
            self.items = [(p,True) for p in sorted(dirs,key=lambda p:p.name.casefold())]+[(p,False) for p in sorted(files,key=lambda p:p.name.casefold())]
            self.files.delete(0,"end")
            for item,is_dir in self.items:
                self.files.insert("end",f"[ {item.name} ]" if is_dir else "   "+item.name)
            if self.mode=="folder":
                self.filename.set("")
            self.info.set(f"{len(dirs)} フォルダ"+(f" / {len(files)} ファイル" if self.mode!="folder" else "  |  空欄で現在のフォルダを選択"))
        except (OSError,ValueError) as exc:
            self.info.set("開けません: "+str(exc))

    def visit_location(self):
        self.browse(self.location.get())

    def up(self):
        self.browse(self.directory.parent)

    def choose_drive(self):
        if self.drives.curselection():
            self.browse(self.drives.get(self.drives.curselection()[0]))

    def selected(self,event=None):
        if self.files.curselection():
            path,is_dir = self.items[self.files.curselection()[0]]
            if not is_dir or self.mode=="folder":
                self.filename.set(path.name)

    def activate(self):
        if self.files.curselection():
            path,is_dir = self.items[self.files.curselection()[0]]
            if is_dir:
                self.browse(path)
            else:
                self.filename.set(path.name)
                self.accept()

    def accept(self):
        raw = self.filename.get().strip().strip('"')
        if not raw and self.mode!="folder":
            self.info.set("ファイル名を入力するか、一覧から選択してください。")
            return
        path = Path(raw) if raw else self.directory
        if not path.is_absolute():
            path = self.directory/path
        try:
            path = path.resolve()
            if self.mode=="folder":
                if not path.is_dir():
                    raise ValueError("保存先のフォルダが見つかりません。")
            elif self.mode=="open":
                if path.is_dir():
                    self.browse(path)
                    return
                if not path.is_file():
                    raise ValueError("ファイルが見つかりません。")
            else:
                if path.is_dir():
                    self.browse(path)
                    return
                if not path.suffix and self.extension:
                    path = path.with_name(path.name+self.extension)
                if not path.parent.is_dir():
                    raise ValueError("保存先のフォルダが見つかりません。")
                if path.exists() and not messagebox.askyesno("上書きの確認",f"{path.name}\n\n既存のファイルを上書きしますか？",parent=self.owner):
                    return
            self.finish(str(path))
        except (OSError,ValueError) as exc:
            self.info.set(str(exc))

    def show(self,focus=None):
        return super().show(focus or self.name_entry) or ""


class filedialog:
    @staticmethod
    def askopenfilename(parent=None,title="ファイルを開く",filetypes=None,**kw):
        return ClassicFileDialog(parent,title,"open",filetypes=filetypes,**kw).show()

    @staticmethod
    def asksaveasfilename(parent=None,title="名前を付けて保存",**kw):
        return ClassicFileDialog(parent,title,"save",**kw).show()

    @staticmethod
    def askdirectory(parent=None,title="フォルダを選択",mustexist=True,**kw):
        return ClassicFileDialog(parent,title,"folder",**kw).show()
