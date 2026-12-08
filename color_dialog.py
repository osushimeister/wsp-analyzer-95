# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Classic in-window palette editor with an unapplied, live gradient preview."""
from dataclasses import replace
import re
import tkinter as tk
from tkinter import ttk
import matplotlib
from matplotlib.colors import to_hex
from classic_dialogs import Modal,messagebox
from heatmap_colors import DEFAULT_COLORS,color_settings,heatmap_colormap

BG = "#c0c0c0"
FONT = ("MS UI Gothic",10)


class CoverageRangeDialog(Modal):
    def __init__(self,parent,config):
        super().__init__(parent,"被覆率の表示範囲",width=490)
        self.config = config
        self.variables = {key:tk.StringVar(self.owner,value=str(getattr(config,key)))
                          for key in ('coverage_vmin','coverage_vmax')}
        tk.Label(self.body,text="ヒートマップと方向別グラフに共通の下限・上限を指定します。",bg=BG,font=FONT,wraplength=430,justify="left").pack(anchor="w")
        form = tk.Frame(self.body,bg=BG)
        form.pack(fill="x",pady=10)
        self.entries = []
        for row,(key,title) in enumerate((('coverage_vmin','下限 (%)'),('coverage_vmax','上限 (%)'))):
            tk.Label(form,text=title,bg=BG,font=FONT).grid(row=row,column=0,sticky="w",padx=(0,12),pady=4)
            field = tk.Entry(form,textvariable=self.variables[key],font=FONT,width=18,bg="white",relief="sunken",bd=2)
            field.grid(row=row,column=1,sticky="w")
            field.bind('<Return>',lambda e:(self.apply(),'break')[1])
            self.entries.append(field)
        tk.Label(self.body,text="範囲外はヒートマップでは端の色で示し、グラフでは表示しません。数値データは変わりません。",bg=BG,font=FONT,wraplength=430,justify="left").pack(anchor="w")
        self.validation = tk.StringVar(self.owner)
        tk.Label(self.body,textvariable=self.validation,bg=BG,fg="#800000",font=FONT,wraplength=430,justify="left").pack(fill="x",pady=8)
        actions = tk.Frame(self.body,bg=BG)
        actions.pack(fill="x")
        self.reset_button = tk.Button(actions,text="0～100%に戻す",command=self.reset,bg=BG,font=FONT,bd=2,padx=8,pady=3)
        self.reset_button.pack(side="left")
        tk.Button(actions,text="キャンセル",command=self.cancel,bg=BG,font=FONT,bd=2,padx=10,pady=3).pack(side="right")
        self.apply_button = tk.Button(actions,text="適用",command=self.apply,bg=BG,font=FONT,bd=2,padx=16,pady=3,default="active")
        self.apply_button.pack(side="right",padx=6)
        for variable in self.variables.values():
            variable.trace_add('write',lambda *_:self.refresh())
        self.refresh()

    def draft(self):
        try:
            settings = {key:float(variable.get().strip()) for key,variable in self.variables.items()}
        except ValueError as exc:
            raise ValueError("被覆率の表示下限・上限を数値で入力してください。") from exc
        candidate = replace(self.config,**settings)
        candidate.validate()
        return settings

    def refresh(self):
        try:
            self.draft()
        except ValueError as exc:
            self.validation.set(str(exc));self.apply_button.configure(state='disabled')
            return
        self.validation.set('');self.apply_button.configure(state='normal')

    def reset(self):
        self.variables['coverage_vmin'].set('0')
        self.variables['coverage_vmax'].set('100')

    def apply(self):
        try:
            settings = self.draft()
        except ValueError as exc:
            self.validation.set(str(exc))
            return
        self.finish(settings)


class HeatmapColorDialog(Modal):
    def __init__(self,parent,config):
        super().__init__(parent,"ヒートマップの配色",width=610)
        self.config = config
        self.variables = {key:tk.StringVar(self.owner,value=value) for key,value in color_settings(config).items()}
        body = self.body
        tk.Label(body,text="カラーマップ、または下限・上限の色で配色を指定します。",bg=BG,font=FONT).pack(anchor="w",pady=(0,10))
        form = tk.Frame(body,bg=BG)
        form.pack(fill="x")
        self.map_radio = tk.Radiobutton(form,text="カラーマップ",variable=self.variables["heatmap_color_mode"],
            value="colormap",bg=BG,activebackground=BG,font=FONT)
        self.map_radio.grid(row=0,column=0,sticky="w",pady=4)
        style = ttk.Style(self.owner)
        if "classic" in style.theme_names():
            style.theme_use("classic")
        style.configure("WSP.TCombobox",fieldbackground="white",background=BG,foreground="black",arrowsize=14)
        self.map_choice = ttk.Combobox(form,textvariable=self.variables["heatmap_colormap"],
            values=sorted(matplotlib.colormaps),height=10,width=25,font=FONT,style="WSP.TCombobox",state="readonly")
        self.map_choice.grid(row=0,column=1,columnspan=2,sticky="w",padx=8)
        self.endpoint_radio = tk.Radiobutton(form,text="カラーコード",variable=self.variables["heatmap_color_mode"],
            value="endpoints",bg=BG,activebackground=BG,font=FONT)
        self.endpoint_radio.grid(row=1,column=0,sticky="w",pady=4)
        self.color_entries = []
        for row,key,title in ((1,"heatmap_color_min","下限の色"),(2,"heatmap_color_max","上限の色")):
            tk.Label(form,text=title,bg=BG,font=FONT).grid(row=row,column=1,sticky="e",padx=8)
            field = tk.Entry(form,textvariable=self.variables[key],font=("Courier New",11),width=12,bg="white",relief="sunken",bd=2)
            field.grid(row=row,column=2,sticky="w",pady=4)
            self.color_entries.append(field)
            field.bind("<Return>",lambda _event:(self.apply(),"break")[1])
        tk.Label(body,text="カラーコードは #RRGGBB（例: #0000FF）で指定します。",bg=BG,font=FONT).pack(anchor="w",pady=(8,6))
        self.preview = tk.Canvas(body,width=530,height=28,highlightthickness=1,highlightbackground="#808080",bd=0)
        self.preview.pack(fill="x")
        ends = tk.Frame(body,bg=BG)
        ends.pack(fill="x")
        tk.Label(ends,text="下限",bg=BG,font=FONT).pack(side="left")
        tk.Label(ends,text="上限",bg=BG,font=FONT).pack(side="right")
        self.validation = tk.StringVar(self.owner,value="")
        tk.Label(body,textvariable=self.validation,bg=BG,fg="#800000",font=FONT,anchor="w").pack(fill="x",pady=(3,8))
        actions = tk.Frame(body,bg=BG)
        actions.pack(fill="x")
        self.reset_button = tk.Button(actions,text="デフォルトに戻す",command=self.reset,bg=BG,font=FONT,bd=2,relief="raised",padx=10,pady=3)
        self.reset_button.pack(side="left")
        tk.Button(actions,text="キャンセル",command=self.cancel,bg=BG,font=FONT,bd=2,relief="raised",padx=12,pady=3).pack(side="right")
        self.apply_button = tk.Button(actions,text="適用",command=self.apply,bg=BG,font=FONT,bd=2,relief="raised",padx=18,pady=3,default="active")
        self.apply_button.pack(side="right",padx=8)
        for value in self.variables.values():
            value.trace_add("write",lambda *_:self.refresh())
        self.preview.bind("<Configure>",lambda _event:self.refresh())
        self.frame.bind("<Control-Return>",lambda _event:self.apply())
        self.refresh()

    def draft(self):
        settings = {key:value.get().strip() for key,value in self.variables.items()}
        if settings["heatmap_color_mode"]=="colormap":
            for key in ("heatmap_color_min","heatmap_color_max"):
                if not re.fullmatch(r"#[0-9a-fA-F]{6}",settings[key]):
                    settings[key] = getattr(self.config,key)
        candidate = replace(self.config,**settings)
        candidate.validate()
        return candidate

    def refresh(self):
        is_map = self.variables["heatmap_color_mode"].get()=="colormap"
        self.map_choice.configure(state="readonly" if is_map else "disabled")
        for field in self.color_entries:
            field.configure(state="disabled" if is_map else "normal")
        try:
            cmap = heatmap_colormap(self.draft())
        except ValueError as exc:
            self.validation.set(str(exc))
            self.apply_button.configure(state="disabled")
            self.preview.delete("all")
            return
        self.validation.set("")
        self.apply_button.configure(state="normal")
        self.preview.delete("all")
        width = max(2,self.preview.winfo_width())
        for x in range(width):
            self.preview.create_line(x,0,x,28,fill=to_hex(cmap(x/(width-1))))

    def reset(self):
        for key,value in DEFAULT_COLORS.items():
            self.variables[key].set(value)

    def apply(self):
        try:
            candidate = self.draft()
        except ValueError as exc:
            messagebox.showerror("配色を確認してください",str(exc),parent=self.owner)
            return
        self.finish(color_settings(candidate))
