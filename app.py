# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""WSP Analyzer 95 — local Windows desktop application."""
from __future__ import annotations
import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import queue
import sys
import threading
import tempfile
import traceback
import tkinter as tk
from tkinter import filedialog
from classic_dialogs import messagebox
from app_paths import demo_project,log_path,resource_dir
from color_dialog import HeatmapColorDialog,CoverageRangeDialog
from text_dialog import FigureTextDialog
from heatmap_colors import DEFAULT_COLORS,color_settings,heatmap_colormap,palette_name
from window_style import apply_classic_frame
from matplotlib.colors import to_hex

import numpy as np
from PIL import Image, ImageTk

from analysis import (VERSION, Config, Card, analyze_card, checked_image,
                      coverage_grid, detect_paper, file_hash, load_image,
                      parse_project, project_payload, volume_grid, inner_area)
from outputs import (DATA_TYPES, FIGURE_TYPES, export_file, figure_image, figure_title,
                     heatmap, profiles, resolve_save_path, safe_basename)

BG = "#c0c0c0"
NAVY = "#000080"
TEAL = "#008080"
FONT = ("MS UI Gothic", 11)
SMALL = ("MS UI Gothic", 10)
BOLD = ("MS UI Gothic", 11, "bold")
IMAGE_TYPES = [("感水紙の画像", "*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp"), ("すべてのファイル", "*.*")]


def label(parent, text="", **kw):
    options = dict(bg=BG, fg="black", font=FONT)
    options.update(kw)
    return tk.Label(parent, text=text, **options)


def button(parent, text, command, **kw):
    options = dict(font=FONT, bg=BG, fg="black", activebackground=BG, activeforeground="black",
                   relief="raised", bd=2, highlightthickness=0, padx=12, pady=4, cursor="arrow")
    options.update(kw)
    return tk.Button(parent, text=text, command=command, **options)


def group(parent, title, **kw):
    return tk.LabelFrame(parent, text=" "+title+" ", bg=BG, fg="black", font=FONT,
                         relief="groove", bd=2, padx=14, pady=10, **kw)


def entry(parent, variable, width=12):
    return tk.Entry(parent, textvariable=variable, font=FONT, bg="white", fg="black",
                    relief="sunken", bd=2, width=width, insertbackground="black")


class CardEditor(tk.Toplevel):
    def __init__(self, app, position, path, previous=None):
        image = load_image(path)
        digest = file_hash(path)
        if previous and previous.source_sha256 and digest != previous.source_sha256:
            raise ValueError("登録後に画像が変更されています。「画像を変更」で再登録してください。")
        super().__init__(app.root)
        self.withdraw()
        self.configure(bg=BG)
        self.app, self.position = app, position
        self.image = image
        self.digest = digest
        self.path = str(Path(path).resolve())
        if previous:
            self.corners = [p[:] for p in previous.corners]
            self.detection = previous.detection
        else:
            self.corners, self.detection = detect_paper(self.image)
        self.title(f"感水紙の確認 — R{position[0]+1} C{position[1]+1}")
        self.transient(app.root)
        sw,sh = self.winfo_screenwidth(),self.winfo_screenheight()
        width,height = min(1040,sw-40),min(790,sh-100)
        self.geometry(f"{width}x{height}+{max(0,(sw-width)//2)}+{max(0,(sh-height-50)//2)}")
        self.minsize(850,min(600,max(400,sh-100)))
        self.resizable(True,True)
        self.protocol("WM_DELETE_WINDOW",self.destroy)
        apply_classic_frame(self)
        self.threshold = tk.DoubleVar(self,value=previous.threshold if previous else .02)
        self.yellow_threshold = tk.DoubleVar(self,value=previous.yellow_threshold if previous else .15)
        self.local_threshold = tk.DoubleVar(self,value=previous.local_threshold if previous else .65)
        self.classification_mode = tk.StringVar(self,value=previous.classification_mode if previous else "local_yellow")
        self.last_classification_mode = self.classification_mode.get()
        self.exclude_glare = tk.BooleanVar(self,value=previous.exclude_glare if previous else True)
        self.exclusion_regions = [r[:] for r in previous.exclusion_regions] if previous else []
        self.exclusion_mode = False
        self.exclusion_anchor = self.exclusion_drag = None
        self.margin = tk.DoubleVar(self,value=previous.margin if previous else 2)
        self.confirmed = tk.BooleanVar(self,value=False)
        self.pending = None
        self.drag_index = None
        self.photos = []
        # Reserve confirmation controls first; image/settings content can scroll.
        self.footer = tk.Frame(self,bg=BG)
        self.footer.pack(side="bottom",fill="x",padx=10,pady=(3,8))
        self.result_text = tk.StringVar(self,value="計算中…")
        self.result_label = label(self.footer,textvariable=self.result_text,font=BOLD,anchor="w",justify="left",wraplength=980)
        self.result_label.pack(fill="x",padx=6,pady=6)
        self.confirm_check = tk.Checkbutton(self.footer,text="四隅と液滴の判定範囲を確認しました",variable=self.confirmed,
                       bg=BG,font=FONT,activebackground=BG,anchor="w")
        self.confirm_check.pack(fill="x",padx=2)
        bottom = tk.Frame(self.footer,bg=BG,bd=1,relief="sunken")
        bottom.pack(fill="x",pady=(4,0))
        self.cancel_button = button(bottom,"キャンセル",self.destroy,width=12)
        self.cancel_button.pack(side="right",padx=5,pady=6)
        self.commit_button = button(bottom,"この区画に登録",self.commit,width=16,default="active")
        self.commit_button.pack(side="right",pady=6)
        if previous:
            button(bottom,"no data に戻す",self.remove).pack(side="left",padx=5)
        viewport_frame = tk.Frame(self,bg=BG)
        viewport_frame.pack(fill="both",expand=True)
        self.viewport = tk.Canvas(viewport_frame,bg=BG,highlightthickness=0)
        scrollbar = tk.Scrollbar(viewport_frame,orient="vertical",command=self.viewport.yview)
        scrollbar.pack(side="right",fill="y")
        self.viewport.configure(yscrollcommand=scrollbar.set)
        self.viewport.pack(side="left",fill="both",expand=True)
        self.editor_body = tk.Frame(self.viewport,bg=BG)
        self.body_window = self.viewport.create_window(0,0,window=self.editor_body,anchor="nw")
        self.viewport.bind("<Configure>",self.resize_editor)
        self.editor_body.bind("<Configure>",self.resize_editor)
        self.bind("<MouseWheel>",self.scroll_editor)
        body = self.editor_body
        top = tk.Frame(body,bg=BG)
        top.pack(fill="x",padx=12,pady=(8,4))
        label(top,"1. 四隅を紙の端に合わせます。  2. ピンクの判定範囲を確認します。",font=BOLD).pack(anchor="w")
        color = "#800000" if self.detection == "not_found" else NAVY
        msg = "自動検出できませんでした。四隅をドラッグして紙の外周に合わせてください。" if self.detection == "not_found" else "自動検出は候補です。背景を含まず、感水紙だけが囲まれていることを確認してください。"
        tk.Label(top,text=msg,bg=BG,fg=color,font=SMALL,anchor="w").pack(fill="x",pady=4)
        self.source_canvas = tk.Canvas(body,bg="#808080",height=260,bd=2,relief="sunken",highlightthickness=0,cursor="crosshair")
        self.source_canvas.pack(fill="both",expand=True,padx=12)
        self.source_canvas.bind("<Configure>",lambda e:self.draw_source())
        self.source_canvas.bind("<Button-1>",self.begin_drag)
        self.source_canvas.bind("<B1-Motion>",self.drag_corner)
        self.source_canvas.bind("<ButtonRelease-1>",self.finish_drag)
        controls = tk.Frame(body,bg=BG)
        controls.pack(fill="x",padx=12,pady=6)
        button(controls,"自動検出をやり直す",self.redetect).pack(side="left")
        button(controls,"四隅を順にクリック",self.start_points).pack(side="left",padx=8)
        button(controls,"画像全体を使う",self.use_whole_image).pack(side="left")
        label(controls,Path(path).name,font=SMALL,anchor="e").pack(side="right",fill="x",expand=True)
        method = tk.Frame(body,bg=BG)
        method.pack(fill="x",padx=12)
        label(method,"判定方式").pack(side="left",padx=(0,8))
        for text,value in [("濃淡補正","local_yellow"),("黄色基準","yellow"),("青色基準","blue")]:
            tk.Radiobutton(method,text=text,variable=self.classification_mode,value=value,
                           bg=BG,font=FONT,activebackground=BG).pack(side="left",padx=4)
        self.classification_hint = label(body,"",font=SMALL,anchor="w",justify="left",wraplength=980)
        self.classification_hint.pack(fill="x",padx=16)
        settings = tk.Frame(body,bg=BG)
        settings.pack(fill="x",padx=12)
        self.threshold_label = label(settings,"黄色の判定しきい値")
        self.threshold_label.pack(side="left")
        self.threshold_scale = tk.Scale(settings,variable=self.yellow_threshold,from_=0,to=1,resolution=.005,
                 orient="horizontal",length=240,bg=BG,highlightthickness=0,
                 font=SMALL,command=lambda v:self.schedule_preview())
        self.threshold_scale.pack(side="left",padx=8)
        label(settings,"縁の除外 (%)").pack(side="left",padx=(15,4))
        tk.Spinbox(settings,textvariable=self.margin,from_=0,to=15,increment=.5,width=5,
                   font=FONT,bg="white",command=self.schedule_preview).pack(side="left")
        button(settings,"判定を更新",self.preview).pack(side="right")
        exclusions = tk.Frame(body,bg=BG)
        exclusions.pack(fill="x",padx=12,pady=(3,0))
        tk.Checkbutton(exclusions,text="強い光沢を自動で除外",variable=self.exclude_glare,
                       bg=BG,font=FONT,activebackground=BG).pack(side="left")
        button(exclusions,"除外範囲を指定",self.start_exclusion).pack(side="left",padx=8)
        button(exclusions,"手動除外を解除",self.clear_exclusions).pack(side="left")
        pair = tk.Frame(body,bg=BG)
        pair.pack(fill="x",padx=12,pady=(4,0))
        self.previews = []
        for text in ["台形補正後 / 76 × 26 mm","判定 / ピンク = 被覆、水色 = 除外、暗部 = 縁"]:
            frame = tk.Frame(pair,bg=BG)
            frame.pack(side="left",fill="x",expand=True,padx=3)
            label(frame,text,font=SMALL,anchor="w").pack(fill="x")
            panel = tk.Label(frame,bg="white",relief="sunken",bd=2,height=1)
            panel.pack(fill="x")
            self.previews.append(panel)
        self.point_mode = None
        self.threshold.trace_add("write",lambda *args:self.schedule_preview())
        self.yellow_threshold.trace_add("write",lambda *args:self.schedule_preview())
        self.local_threshold.trace_add("write",lambda *args:self.schedule_preview())
        self.exclude_glare.trace_add("write",lambda *args:self.schedule_preview())
        self.classification_mode.trace_add("write",lambda *args:self.update_classification_controls())
        self.margin.trace_add("write",lambda *args:self.schedule_preview())
        self.update_classification_controls()
        self.bind("<Escape>",lambda e:self.destroy())
        self.update_idletasks()
        self.deiconify()
        self.wait_visibility()
        self.focus_set()
        self.grab_set()

    def resize_editor(self,event=None):
        width = max(1,self.viewport.winfo_width())
        height = max(self.editor_body.winfo_reqheight(),self.viewport.winfo_height())
        self.viewport.itemconfigure(self.body_window,width=width,height=height)
        self.viewport.configure(scrollregion=self.viewport.bbox("all"))
        self.result_label.configure(wraplength=max(200,width-32))
        if hasattr(self,"classification_hint"):
            self.classification_hint.configure(wraplength=max(200,width-32))
        if hasattr(self,"preview_sources"):
            self.render_previews()

    def scroll_editor(self,event):
        if isinstance(event.widget,(tk.Scale,tk.Spinbox,tk.Entry)):
            return
        self.viewport.yview_scroll(-int(event.delta/120),"units")

    def render_previews(self,force=False):
        available = self.viewport.winfo_width()
        if available<=1:
            available = self.winfo_width()
        width = max(200,min(470,(available-55)//2))
        if not force and getattr(self,"preview_width",None)==width:
            return
        self.preview_width = width
        self.photos = []
        for panel,original in zip(self.previews,self.preview_sources):
            img = original.copy()
            img.thumbnail((width,round(width*26/76)))
            photo = ImageTk.PhotoImage(img,master=self)
            self.photos.append(photo)
            panel.configure(image=photo,height=img.height)

    def draw_source(self):
        cw,ch = self.source_canvas.winfo_width(),self.source_canvas.winfo_height()
        if cw<10 or ch<10:
            return
        self.ratio = min((cw-24)/self.image.width,(ch-24)/self.image.height)
        w,h = max(1,round(self.image.width*self.ratio)),max(1,round(self.image.height*self.ratio))
        self.offset = (cw-w)/2,(ch-h)/2
        self.source_photo = ImageTk.PhotoImage(self.image.resize((w,h),Image.Resampling.LANCZOS),master=self)
        self.source_canvas.delete("all")
        self.source_canvas.create_image(cw/2,ch/2,image=self.source_photo)
        regions = [[r[0]*(self.image.width-1),r[1]*(self.image.height-1),
                    r[2]*(self.image.width-1),r[3]*(self.image.height-1)] for r in self.exclusion_regions]
        if self.exclusion_anchor is not None and self.exclusion_drag is not None:
            regions.append(self.exclusion_anchor+self.exclusion_drag)
        for x0,y0,x1,y1 in regions:
            self.source_canvas.create_rectangle(x0*self.ratio+self.offset[0],y0*self.ratio+self.offset[1],
                x1*self.ratio+self.offset[0],y1*self.ratio+self.offset[1],outline="#00d2ff",fill="#00d2ff",stipple="gray25",width=2)
        pts = [(x*self.ratio+self.offset[0],y*self.ratio+self.offset[1]) for x,y in self.corners]
        if len(pts)>1:
            self.source_canvas.create_line(*[v for p in pts+[pts[0]] for v in p],fill="#00ff00",width=2)
        for i,(x,y) in enumerate(pts):
            self.source_canvas.create_rectangle(x-5,y-5,x+5,y+5,fill="#ffff00",outline="black")
            self.source_canvas.create_text(x+12,y-12,text=str(i+1),fill="#ffff00",font=BOLD)

    def image_point(self,e):
        return [float(np.clip((e.x-self.offset[0])/self.ratio,0,self.image.width-1)),
                float(np.clip((e.y-self.offset[1])/self.ratio,0,self.image.height-1))]

    def begin_drag(self,e):
        if self.exclusion_mode:
            self.exclusion_anchor = self.image_point(e)
            self.exclusion_drag = self.exclusion_anchor[:]
            return
        if self.point_mode is not None:
            self.corners.append(self.image_point(e))
            if len(self.corners)==4:
                self.point_mode = None
                self.detection = "manual_four_points"
                self.schedule_preview()
            self.draw_source()
            return
        point = np.array(self.image_point(e))
        distances = np.linalg.norm(np.array(self.corners)-point,axis=1)*self.ratio
        self.drag_index = int(np.argmin(distances)) if min(distances)<28 else None

    def drag_corner(self,e):
        if self.exclusion_mode and self.exclusion_anchor is not None:
            self.exclusion_drag = self.image_point(e)
            self.draw_source()
            return
        if self.drag_index is not None:
            self.corners[self.drag_index] = self.image_point(e)
            self.detection = "manual_adjusted"
            self.confirmed.set(False)
            self.draw_source()

    def start_points(self):
        self.exclusion_mode = False
        self.exclusion_anchor = self.exclusion_drag = None
        self.corners = []
        self.point_mode = True
        self.confirmed.set(False)
        self.result_text.set("紙の長辺の端から、外周に沿って4点クリックしてください（1→2が長辺）。")
        self.draw_source()

    def start_exclusion(self):
        if len(self.corners)!=4:
            self.result_text.set("先に紙の四隅を指定してください。")
            return
        self.exclusion_mode = True
        self.drag_index = None
        self.result_text.set("上の元画像をドラッグし、光沢などの除外範囲を長方形で囲んでください。")

    def finish_drag(self,e):
        if self.exclusion_mode and self.exclusion_anchor is not None:
            end = self.image_point(e)
            x0,x1 = sorted([self.exclusion_anchor[0],end[0]])
            y0,y1 = sorted([self.exclusion_anchor[1],end[1]])
            if x1-x0>=2 and y1-y0>=2:
                self.exclusion_regions.append([x0/(self.image.width-1),y0/(self.image.height-1),
                                               x1/(self.image.width-1),y1/(self.image.height-1)])
            self.exclusion_mode = False
            self.exclusion_anchor = self.exclusion_drag = None
            self.draw_source()
        self.drag_index = None
        self.schedule_preview()

    def clear_exclusions(self):
        self.exclusion_regions = []
        self.exclusion_mode = False
        self.exclusion_anchor = self.exclusion_drag = None
        self.draw_source()
        self.schedule_preview()

    def redetect(self):
        self.corners,self.detection = detect_paper(self.image)
        self.point_mode = None
        self.confirmed.set(False)
        self.draw_source()
        self.preview()

    def use_whole_image(self):
        w,h = self.image.size
        self.corners = [[0,0],[w-1,0],[w-1,h-1],[0,h-1]]
        self.detection = "whole_image"
        self.point_mode = None
        self.confirmed.set(False)
        self.draw_source()
        self.preview()

    def update_classification_controls(self):
        mode = self.classification_mode.get()
        if mode == "local_yellow":
            if self.last_classification_mode != mode:
                self.exclude_glare.set(True)
            self.threshold_scale.configure(variable=self.local_threshold,from_=0,to=1)
            self.threshold_label.configure(text="濃淡補正のしきい値")
            self.classification_hint.configure(text="周囲の黄色い紙との濃淡差で暗い染みを拾います。値を上げるほど被覆部分が増えます。")
        elif mode == "yellow":
            self.threshold_scale.configure(variable=self.yellow_threshold,from_=0,to=1)
            self.threshold_label.configure(text="黄色の判定しきい値")
            self.classification_hint.configure(text="黄色でない部分を感水と判定します。値を上げるほど被覆部分が増えます。反射・汚れも確認してください。")
        else:
            self.threshold_scale.configure(variable=self.threshold,from_=-.3,to=.4)
            self.threshold_label.configure(text="青色の判定しきい値")
            self.classification_hint.configure(text="青色の部分を感水と判定します。値を下げるほど被覆部分が増えます。黒に近い染みは対象外です。")
        self.last_classification_mode = mode
        self.schedule_preview()

    def schedule_preview(self):
        self.confirmed.set(False)
        if self.pending:
            self.after_cancel(self.pending)
        self.pending = self.after(180,self.preview)

    def make_card(self):
        return Card(self.path,[p[:] for p in self.corners],float(self.threshold.get()),float(self.margin.get()),
                    source_size=list(self.image.size),detection=self.detection,source_sha256=self.digest,
                    classification_mode=self.classification_mode.get(),yellow_threshold=float(self.yellow_threshold.get()),
                    local_threshold=float(self.local_threshold.get()),exclude_glare=self.exclude_glare.get(),
                    exclusion_regions=[r[:] for r in self.exclusion_regions])

    def preview(self):
        if self.pending:
            self.after_cancel(self.pending)
        self.pending = None
        if len(self.corners)!=4:
            return False
        try:
            self.card = self.make_card()
            pct,crop,overlay,_,valid = analyze_card(self.image,self.card)
            self.card.coverage = pct
            inner_count = int(inner_area(crop.size,self.card.margin).sum())
            self.excluded_percent = 100*(inner_count-int(valid.sum()))/inner_count
            self.preview_sources = (crop,overlay)
            self.render_previews(force=True)
            suffix = "  ※ 高被覆率：染みの重なり・飽和に注意" if pct>=80 else ""
            self.result_text.set(f"被覆率: {pct:.3f} %  |  縁 {self.card.margin:g}%  |  光沢・手動除外 {self.excluded_percent:.2f}%（内側の面積比）"+suffix)
            return True
        except (ValueError,tk.TclError) as exc:
            self.result_text.set(str(exc))
            return False

    def destroy(self):
        if getattr(self,"pending",None):
            self.after_cancel(self.pending)
        super().destroy()

    def commit(self):
        if not self.confirmed.get():
            messagebox.showinfo("画像の確認","四隅とピンクの液滴判定を確認し、確認欄にチェックを入れてください。",parent=self)
            return
        if not self.preview():
            return
        if file_hash(self.path) != self.digest:
            messagebox.showerror("元画像が変更されています","画像を選び直して登録してください。",parent=self)
            return
        self.app.cards[self.position] = self.card
        self.app.changed = True
        self.app.invalidate()
        self.app.show_grid()
        self.destroy()

    def remove(self):
        self.app.cards.pop(self.position,None)
        self.app.changed = True
        self.app.invalidate()
        self.app.show_grid()
        self.destroy()


class Application:
    def __init__(self,root):
        self.root = root
        self.root.title("WSP Analyzer 95 — 感水紙・散布分布解析")
        self.root.configure(bg=BG)
        self.root.resizable(True,True)
        apply_classic_frame(root)
        self.window_icon = tk.PhotoImage(master=root,width=16,height=16)
        self.window_icon.put("#ffffc0",to=(2,1,14,15))
        self.window_icon.put(NAVY,to=(2,1,14,3))
        for x,y in [(4,5),(9,6),(6,10),(11,12)]:
            self.window_icon.put(NAVY,to=(x,y,x+2,y+2))
        self.root.iconphoto(True,self.window_icon)
        self.root.option_add("*Font",FONT)
        self.root.option_add("*Background",BG)
        self.root.option_add("*Foreground","black")
        self.root.option_add("*Menu.tearOff",False)
        self.root.option_add("*selectBackground",NAVY)
        self.root.option_add("*selectForeground","white")
        sw,sh = root.winfo_screenwidth(),root.winfo_screenheight()
        width,height = min(1240,sw-32),min(860,sh-60)
        root.geometry(f"{width}x{height}+{max(0,(sw-width)//2)}+{max(0,(sh-height)//2)}")
        root.minsize(980,700)
        self.config = Config()
        self.cards = {}
        self.coverage = self.volumes = None
        self.busy = self.changed = False
        self.page = 0
        self.messages = queue.Queue()
        self.figure = None
        self.project_path = None
        self.last_output = None
        self.make_menus()
        toolbar = tk.Frame(root,bg=BG,relief="raised",bd=1,height=42)
        toolbar.pack(fill="x",pady=(2,0))
        for text,cmd in [("新規(N)",self.new),("開く(O)",self.open_project),("実験を保存(S)",self.save_project)]:
            button(toolbar,text,cmd,pady=2,padx=10).pack(side="left",padx=3,pady=4)
        tk.Frame(toolbar,bg="#808080",width=2,height=24).pack(side="left",padx=8)
        button(toolbar,"使い方(H)",self.help,pady=2).pack(side="left",pady=4)
        label(toolbar,"AS ONE 2676  /  26 × 76 mm",font=SMALL,anchor="e").pack(side="right",padx=12)
        statusbar = tk.Frame(root,bg=BG)
        statusbar.pack(side="bottom",fill="x",padx=3,pady=3)
        self.status = tk.StringVar(root,value="準備完了")
        label(statusbar,textvariable=self.status,relief="sunken",bd=1,anchor="w",padx=6).pack(side="left",fill="x",expand=True)
        label(statusbar,"LOCAL / OFFLINE",font=SMALL,relief="sunken",bd=1,width=18).pack(side="left",padx=3)
        self.shell = tk.Frame(root,bg=BG)
        self.shell.pack(fill="both",expand=True,padx=6,pady=6)
        self.sidebar = tk.Frame(self.shell,bg=BG,width=214,relief="sunken",bd=2)
        self.sidebar.pack(side="left",fill="y")
        self.sidebar.pack_propagate(False)
        self.content = tk.Frame(self.shell,bg=BG)
        self.content.pack(side="left",fill="both",expand=True,padx=(10,0))
        root.bind("<Control-n>",lambda e:self.new())
        root.bind("<Control-o>",lambda e:self.open_project())
        root.bind("<Control-s>",lambda e:(self.save_project(),"break")[1])
        root.bind("<Control-Shift-S>",lambda e:(self.save_project_as(),"break")[1])
        root.bind("<F1>",lambda e:self.help())
        root.protocol("WM_DELETE_WINDOW",self.close)
        root.report_callback_exception = self.callback_error
        self.closed = False
        self.poll_job = None
        self.idle_jobs = set()
        root.bind("<Destroy>",self.window_destroyed,add=True)
        self.show_setup()
        self.poll_job = self.root.after(80,self.poll)

    def window_destroyed(self,event):
        if event.widget is not self.root:
            return
        self.closed = True
        for job in (self.poll_job,getattr(self,"resize_job",None),*self.idle_jobs):
            if job:
                try:
                    self.root.after_cancel(job)
                except tk.TclError:
                    pass
        self.idle_jobs.clear()

    def defer_idle(self,callback):
        def run():
            self.idle_jobs.discard(job)
            if not self.closed:
                callback()
        job = self.root.after_idle(run)
        self.idle_jobs.add(job)

    def callback_error(self,kind,value,tb):
        detail = "".join(traceback.format_exception(kind,value,tb))
        try:
            log_path("application_error.log").write_text(detail,encoding="utf-8")
        except OSError:
            pass
        self.busy = False
        self.root.configure(cursor="")
        messagebox.showerror("操作エラー",str(value)+"\n\n詳細: application_error.log",parent=self.root)

    def make_menus(self):
        bar = tk.Frame(self.root,bg=BG,relief="raised",bd=1)
        bar.pack(fill="x",pady=(2,0))
        for title,items in [
            ("ファイル(F)",[("新規実験",self.new,"Ctrl+N"),("実験を開く…",self.open_project,"Ctrl+O"),
                           ("実験を保存",self.save_project,"Ctrl+S"),
                           ("名前を付けて実験を保存…",self.save_project_as,"Ctrl+Shift+S"),("図を保存…",self.save_figure,""),
                           ("データをすべて保存…",self.save_results,""),
                           (None,None,None),("終了",self.close,"Alt+F4")]),
            ("表示(V)",[("実験条件",self.show_setup,""),("画像の配置",self.navigate_grid,""),("解析結果",self.navigate_results,"")]),
            ("ヘルプ(H)",[("使い方",self.help,"F1"),("ライセンス",self.show_license,""),("バージョン情報",self.about,"")])]:
            mb = tk.Menubutton(bar,text=title,font=FONT,bg=BG,activebackground=NAVY,activeforeground="white",padx=8,pady=3)
            menu = tk.Menu(mb,tearoff=False,font=FONT,bg=BG,activebackground=NAVY,activeforeground="white",bd=2,relief="raised")
            for text,cmd,acc in items:
                if text is None:
                    menu.add_separator()
                else:
                    menu.add_command(label=text,command=cmd,accelerator=acc)
            mb.configure(menu=menu)
            mb.pack(side="left")
        button(bar,"デモ実験",self.open_demo,padx=8,pady=0,bd=0).pack(side="right",padx=7)

    def show_license(self):
        folder = resource_dir()
        text = (folder/'COPYRIGHT').read_text(encoding='utf-8')+'\n\n'+(folder/'LICENSE').read_text(encoding='utf-8')
        messagebox.showinfo('ライセンス',text,parent=self.root)

    def open_demo(self):
        if self.busy:
            return
        path = demo_project()
        if path.is_file():
            self.load_project(path)
        else:
            messagebox.showinfo("デモ画像","make_demo.pyを実行すると模擬画像を生成できます。",parent=self.root)

    def clear(self,page):
        if self.page==2:
            self.commit_figure_title()
        if getattr(self,"resize_job",None):
            self.root.after_cancel(self.resize_job)
            self.resize_job = None
        self.page = page
        if self.figure is not None:
            self.figure.clear()
            self.figure = None
        for child in self.content.winfo_children():
            child.destroy()
        self.update_sidebar()

    def update_sidebar(self):
        for child in self.sidebar.winfo_children():
            child.destroy()
        head = tk.Frame(self.sidebar,bg=NAVY,height=86)
        head.pack(fill="x",padx=5,pady=5)
        tk.Label(head,text="WSP",font=("Courier New",30,"bold"),bg=NAVY,fg="white",anchor="w").pack(anchor="w",padx=12,pady=(8,0))
        tk.Label(head,text="A N A L Y Z E R   9 5",font=("Courier New",10),bg=NAVY,fg="white").pack(anchor="w",padx=12,pady=(0,10))
        label(self.sidebar,"解析の手順",font=BOLD,anchor="w").pack(fill="x",padx=12,pady=(18,8))
        for i,text in enumerate(["実験条件の設定","感水紙画像の入力","解析結果・保存"]):
            row = tk.Frame(self.sidebar,bg=NAVY if i==self.page else BG,bd=1,relief="sunken" if i==self.page else "flat")
            row.pack(fill="x",padx=6,pady=3)
            tk.Label(row,text=f"{i+1:02d}",font=("Courier New",16,"bold"),fg="white" if i==self.page else "#606060",bg=NAVY if i==self.page else BG,width=3).pack(side="left",padx=3,pady=9)
            tk.Label(row,text=text,font=SMALL,fg="white" if i==self.page else "black",bg=NAVY if i==self.page else BG).pack(side="left")
        summary = group(self.sidebar,"実験情報")
        summary.pack(fill="x",padx=8,pady=(22,8))
        for text in [self.config.name,f"配置   {self.config.rows} 行 × {self.config.cols} 列",
                     f"間隔   Y {self.config.dy:g} / X {self.config.dx:g} m",f"散布量   {self.config.liters:g} L",
                     f"画像   {len(self.cards)} / {self.config.rows*self.config.cols} 枚"]:
            label(summary,text,font=SMALL,anchor="w",wraplength=155,justify="left").pack(fill="x",pady=4)
        label(self.sidebar,"26 × 76 mm\n感水試験紙 / 2676",font=SMALL,fg="#404040",justify="left",anchor="sw").pack(side="bottom",fill="x",padx=13,pady=15)

    def heading(self,title,subtitle):
        label(self.content,title,font=("MS UI Gothic",17,"bold"),fg=NAVY,anchor="w").pack(fill="x",pady=(7,6))
        label(self.content,subtitle,font=SMALL,anchor="w",justify="left").pack(fill="x",pady=(0,12))
        tk.Frame(self.content,height=2,bg="#808080",relief="sunken",bd=1).pack(fill="x",pady=(0,10))

    def show_setup(self):
        if self.busy:
            return
        self.clear(0)
        self.heading("実験条件の設定","感水紙の枚数・中心間隔と、この実験で散布した液量を入力してください。")
        bottom = tk.Frame(self.content,bg=BG)
        bottom.pack(side="bottom",fill="x",pady=(12,0))
        button(bottom,"確定して画像入力へ(N)",self.confirm_setup,default="active",width=24).pack(side="right")
        work = tk.Frame(self.content,bg=BG)
        work.pack(fill="both",expand=True)
        form = tk.Frame(work,bg=BG,width=340)
        form.pack(side="left",fill="y",padx=(0,14))
        form.pack_propagate(False)
        self.variables = {key:tk.StringVar(self.root,value=str(getattr(self.config,key))) for key in ("name","rows","cols","dy","dx","liters")}
        title = group(form,"実験")
        title.pack(fill="x",pady=(0,10))
        label(title,"実験名").pack(anchor="w",pady=(0,5))
        entry(title,self.variables["name"],28).pack(fill="x")
        placement = group(form,"感水紙の配置")
        placement.pack(fill="x",pady=(0,10))
        for r,(key,text,unit) in enumerate([("rows","縦の枚数","枚"),("cols","横の枚数","枚"),("dy","縦の配置間隔","m"),("dx","横の配置間隔","m")]):
            label(placement,text,anchor="w").grid(row=r,column=0,sticky="w",pady=7)
            entry(placement,self.variables[key],8).grid(row=r,column=1,padx=(12,6),pady=7)
            label(placement,unit).grid(row=r,column=2,sticky="w")
        amount = group(form,"総散布量")
        amount.pack(fill="x",pady=(0,10))
        label(amount,"実験全体で散布した液量").grid(row=0,column=0,columnspan=2,sticky="w",pady=(0,8))
        entry(amount,self.variables["liters"],15).grid(row=1,column=0,sticky="w")
        label(amount,"L").grid(row=1,column=1,sticky="w",padx=8)
        label(form,"※ 間隔は感水紙の中心から中心まで。\n各紙は「縦間隔 × 横間隔」の区画を代表します。",font=SMALL,justify="left",anchor="w",wraplength=330).pack(fill="x",pady=8)
        preview = group(work,"配置プレビュー")
        preview.pack(side="left",fill="both",expand=True)
        self.layout_canvas = tk.Canvas(preview,bg="white",bd=2,relief="sunken",highlightthickness=0)
        self.layout_canvas.pack(fill="both",expand=True)
        self.layout_info = tk.StringVar(self.root)
        label(preview,textvariable=self.layout_info,font=SMALL,anchor="w",justify="left",wraplength=440).pack(fill="x",pady=(10,0))
        for var in self.variables.values():
            var.trace_add("write",lambda *args:self.setup_edited())
        self.layout_canvas.bind("<Configure>",lambda e:self.draw_layout())
        self.defer_idle(self.draw_layout)
        self.status.set("実験条件を入力してください。")

    def setup_edited(self):
        self.changed = True
        self.invalidate()
        self.draw_layout()

    def read_config(self):
        v = self.variables
        cfg = Config(rows=int(v["rows"].get()),cols=int(v["cols"].get()),dy=float(v["dy"].get()),
                     dx=float(v["dx"].get()),liters=float(v["liters"].get()),name=v["name"].get().strip() or "散布実験",
                     figure_titles=dict(self.config.figure_titles),smooth_heatmap=self.config.smooth_heatmap,
                     figure_text=dict(self.config.figure_text),
                     coverage_vmin=self.config.coverage_vmin,coverage_vmax=self.config.coverage_vmax,
                     **color_settings(self.config))
        cfg.validate()
        return cfg

    def draw_layout(self):
        if self.page!=0 or not hasattr(self,"layout_canvas") or not self.layout_canvas.winfo_exists():
            return
        canvas = self.layout_canvas
        canvas.delete("all")
        try:
            cfg = self.read_config()
        except (ValueError,OverflowError):
            self.layout_info.set("枚数・間隔・液量に有効な数値を入力してください。")
            return
        w,h = canvas.winfo_width(),canvas.winfo_height()
        if min(w,h)<40:
            return
        rows,cols = min(cfg.rows,20),min(cfg.cols,20)
        cell = min((w-65)/cols,(h-70)/rows)
        left,top = (w-cell*cols)/2,(h-cell*rows)/2
        for r in range(rows):
            for c in range(cols):
                x,y = left+(c+.5)*cell,top+(r+.5)*cell
                cw,ch = max(4,cell*.62),max(3,cell*.24)
                canvas.create_rectangle(x-cw/2,y-ch/2,x+cw/2,y+ch/2,fill="#fff2a0",outline="#808000")
        canvas.create_text(w/2,18,text="横方向 X（右向き）",font=SMALL,fill=NAVY)
        canvas.create_text(15,h/2,text="Y",font=BOLD,fill=NAVY)
        canvas.create_text(left+cell/2,top-10,text="原点 (0, 0)",font=SMALL,anchor="w",fill="#606060")
        extra = "\n※ 大きな配置は先頭20行・20列までを表示。" if max(cfg.rows,cfg.cols)>20 else ""
        self.layout_info.set(f"{cfg.rows*cfg.cols} 枚  /  代表領域 {cfg.cols*cfg.dx:g} × {cfg.rows*cfg.dy:g} m\n総面積 {cfg.rows*cfg.cols*cfg.dx*cfg.dy:g} m²  /  総散布量 {cfg.liters:g} L"+extra)

    def confirm_setup(self):
        if self.busy:
            return
        try:
            cfg = self.read_config()
        except (ValueError,OverflowError) as exc:
            messagebox.showerror("入力を確認してください",str(exc) if "invalid literal" not in str(exc) and "could not convert" not in str(exc) else "枚数は整数、間隔・散布量は正の数値で入力してください。",parent=self.root)
            return
        outside = [(r,c) for r,c in self.cards if r>=cfg.rows or c>=cfg.cols]
        if outside and not messagebox.askyesno("配置を縮小",f"新しい配置の外側にある{len(outside)}枚の登録を外します。続けますか？\n元画像ファイルは保持されます。",parent=self.root):
            return
        for position in outside:
            self.cards.pop(position)
        self.config = cfg
        self.changed = True
        self.invalidate()
        self.show_grid()

    def invalidate(self):
        self.coverage = self.volumes = None

    def navigate_grid(self):
        if self.page==0:
            self.confirm_setup()
        elif not self.busy:
            self.show_grid()

    def show_grid(self):
        if self.busy:
            return
        self.clear(1)
        self.heading("感水紙画像の入力","区画をクリックして画像を登録します。画像のない区画は no data として保持されます。")
        footer = tk.Frame(self.content,bg=BG)
        footer.pack(side="bottom",fill="x",pady=(12,0))
        button(footer,"実験条件に戻る(B)",self.show_setup).pack(side="left")
        button(footer,"全画像を濃淡補正に変更…",self.apply_local_classification).pack(side="left",padx=8)
        button(footer,"確定して解析する(N)",self.process,width=22,default="active").pack(side="right")
        info = tk.Frame(self.content,bg=BG)
        info.pack(fill="x",pady=(0,8))
        label(info,f"登録済 {len(self.cards)} / {self.config.rows*self.config.cols} 枚",font=BOLD,fg=NAVY).pack(side="left")
        label(info,"左上が R01 / C01   |   右クリック: 画像を変更・登録解除",font=SMALL).pack(side="right")
        frame = tk.Frame(self.content,bg=BG,bd=2,relief="sunken")
        frame.pack(fill="both",expand=True)
        self.grid_canvas = tk.Canvas(frame,bg="#808080",highlightthickness=0)
        xs = tk.Scrollbar(frame,orient="horizontal",command=self.grid_canvas.xview)
        ys = tk.Scrollbar(frame,orient="vertical",command=self.grid_canvas.yview)
        self.grid_canvas.configure(xscrollcommand=xs.set,yscrollcommand=ys.set)
        xs.pack(side="bottom",fill="x")
        ys.pack(side="right",fill="y")
        self.grid_canvas.pack(fill="both",expand=True)
        self.grid_canvas.bind("<Configure>",lambda e:self.draw_cards())
        self.grid_canvas.bind("<Button-1>",self.click_card)
        self.grid_canvas.bind("<Button-3>",self.card_menu)
        self.grid_canvas.bind("<MouseWheel>",lambda e:self.grid_canvas.yview_scroll(-int(e.delta/120),"units"))
        label(self.content,"黄色: 登録済み   /   白: no data   /   数値: 被覆率 (%)   /   ＊: 判定変更後の確認待ち",font=SMALL,anchor="w").pack(fill="x",pady=(8,0))
        self.defer_idle(self.draw_cards)
        self.status.set("区画を選択して感水紙の画像を指定してください。")

    def draw_cards(self):
        if self.page!=1 or not self.grid_canvas.winfo_exists():
            return
        canvas = self.grid_canvas
        canvas.delete("all")
        cfg = self.config
        self.cw = max(94,min(152,(max(600,canvas.winfo_width())-58)//min(cfg.cols,8)))
        self.ch = 96
        canvas.configure(scrollregion=(0,0,58+cfg.cols*self.cw,42+cfg.rows*self.ch))
        for c in range(cfg.cols):
            canvas.create_text(48+(c+.5)*self.cw,17,text=f"C{c+1:02d}",fill="white",font=SMALL)
        for r in range(cfg.rows):
            canvas.create_text(21,34+(r+.5)*self.ch,text=f"R{r+1:02d}",fill="white",font=SMALL)
            for c in range(cfg.cols):
                x,y = 48+c*self.cw,34+r*self.ch
                card = self.cards.get((r,c))
                fill = "#fff7c8" if card else "#efefef"
                canvas.create_rectangle(x+3,y+3,x+self.cw-5,y+self.ch-5,fill=fill,outline="white",width=2)
                canvas.create_line(x+3,y+self.ch-5,x+self.cw-5,y+self.ch-5,x+self.cw-5,y+3,fill="#404040",width=2)
                if card:
                    canvas.create_rectangle(x+15,y+14,x+self.cw-17,y+35,fill="#f4dc75",outline="#808000")
                    for px,py in [(22,18),(40,23),(60,18),(30,28),(75,28)]:
                        if px<self.cw-20:
                            canvas.create_rectangle(x+px,y+py,x+px+3,y+py+3,fill=NAVY,outline="")
                    pct = "未解析" if card.coverage is None else f"{card.coverage:.2f} %"
                    if not card.confirmed:
                        pct += " ＊"
                    canvas.create_text(x+self.cw/2,y+51,text=pct,fill=NAVY,font=BOLD)
                    name = Path(card.path).name
                    if len(name)>15:
                        name = name[:12]+"…"
                    canvas.create_text(x+self.cw/2,y+75,text=name,fill="#404040",font=("MS UI Gothic",9))
                else:
                    canvas.create_text(x+self.cw/2,y+39,text="no data",fill="#808080",font=("Courier New",12))
                    canvas.create_text(x+self.cw/2,y+67,text="クリックして画像入力",fill="#606060",font=("MS UI Gothic",9))

    def position_at(self,event):
        x,y = self.grid_canvas.canvasx(event.x),self.grid_canvas.canvasy(event.y)
        c,r = int((x-48)//self.cw),int((y-34)//self.ch)
        return (r,c) if 0<=r<self.config.rows and 0<=c<self.config.cols else None

    def click_card(self,event):
        position = self.position_at(event)
        if position is not None:
            self.edit_card(position)

    def edit_card(self,position,change=False):
        if self.busy:
            return
        previous = self.cards.get(position) if not change else None
        path = previous.path if previous else filedialog.askopenfilename(parent=self.root,title=f"R{position[0]+1} C{position[1]+1} の画像",filetypes=IMAGE_TYPES)
        if not path:
            return
        try:
            editor = CardEditor(self,position,path,previous)
            self.root.wait_window(editor)
        except Exception as exc:
            messagebox.showerror("画像を開けませんでした",str(exc),parent=self.root)

    def card_menu(self,event):
        position = self.position_at(event)
        if position is None:
            return
        menu = tk.Menu(self.root,tearoff=False,bg=BG,font=FONT)
        menu.add_command(label="画像を選択・変更…",command=lambda:self.edit_card(position,True))
        if position in self.cards:
            menu.add_command(label="四隅・判定を編集…",command=lambda:self.edit_card(position))
            menu.add_command(label="登録を外す（no data）",command=lambda:self.remove_card(position))
        menu.tk_popup(event.x_root,event.y_root)

    def remove_card(self,position):
        if self.busy:
            return
        self.cards.pop(position,None)
        self.changed = True
        self.invalidate()
        self.show_grid()

    def apply_local_classification(self):
        if self.busy or not self.cards:
            return
        if not messagebox.askyesno("全画像の判定方式",f"登録済み{len(self.cards)}枚を濃淡補正・光沢自動除外に切り替えて再解析します。\n四隅と手動除外範囲は引き継ぎます。\n変更後は各画像の判定を確認してください。",parent=self.root):
            return
        cards = {p:replace(c,classification_mode='local_yellow',exclude_glare=True) for p,c in self.cards.items()}
        def work():
            for index,((r,c),card) in enumerate(sorted(cards.items()),1):
                self.progress(f"判定方式を変更中… {index}/{len(cards)}  [R{r+1} C{c+1}]")
                card.coverage = analyze_card(checked_image(card),card)[0]
                card.confirmed = False
            return cards
        def complete(updated):
            self.cards = updated
            self.changed = True
            self.invalidate()
            self.show_grid()
            self.status.set("濃淡補正に変更しました。各画像のピンクと水色の範囲を確認してください。")
        self.begin_work("全画像の判定方式を変更しています…",work,complete)

    def begin_work(self,text,work,complete):
        if self.busy:
            return
        self.busy = True
        self.status.set(text)
        self.root.configure(cursor="watch")
        def run():
            try:
                result = work()
                self.messages.put(("done",complete,result))
            except Exception as exc:
                self.messages.put(("error",str(exc),traceback.format_exc()))
        threading.Thread(target=run,daemon=True).start()

    def progress(self,text):
        self.messages.put(("progress",text,None))

    def poll(self):
        self.poll_job = None
        if self.closed:
            return
        try:
            while True:
                kind,a,b = self.messages.get_nowait()
                if kind=="progress":
                    self.status.set(a)
                else:
                    self.busy = False
                    self.root.configure(cursor="")
                    if kind=="done":
                        a(b)
                    else:
                        self.status.set("処理に失敗しました。入力画像・保存先を確認してください。")
                        messagebox.showerror("処理エラー",a,parent=self.root)
        except queue.Empty:
            pass
        if not self.closed:
            self.poll_job = self.root.after(80,self.poll)

    def process(self):
        if self.busy:
            return
        if not self.cards:
            messagebox.showinfo("画像がありません","少なくとも1枚の感水紙画像を登録してください。",parent=self.root)
            return
        # Snapshot all inputs: the worker never mutates UI state or live cards.
        cfg = replace(self.config)
        cards = {p:replace(card) for p,card in self.cards.items()}
        def work():
            for index,((r,c),card) in enumerate(sorted(cards.items()),1):
                self.progress(f"画像解析中… {index}/{len(cards)}  [R{r+1} C{c+1}]")
                try:
                    card.coverage,*_ = analyze_card(checked_image(card),card)
                except Exception as exc:
                    raise ValueError(f"R{r+1} C{c+1}: {exc}") from exc
            cov = coverage_grid(cfg,cards)
            return cards,cov,volume_grid(cfg,cov)
        def done(result):
            self.cards,self.coverage,self.volumes = result
            self.changed = True
            self.show_results()
        self.begin_work("画像を解析しています…",work,done)

    def navigate_results(self):
        if self.busy:
            return
        if self.coverage is None:
            messagebox.showinfo("解析は未実行です","画像入力画面で「確定して解析する」を押してください。",parent=self.root)
            return
        self.show_results()

    def show_results(self):
        if self.busy or self.coverage is None:
            return
        self.clear(2)
        self.heading("解析結果","「図を保存」は表示中の図だけを、「データをすべて保存」は解析結果一式を保存します。")
        footer = tk.Frame(self.content,bg=BG)
        footer.pack(side="bottom",fill="x",pady=(10,0))
        button(footer,"画像入力に戻る(B)",self.show_grid).pack(side="left")
        button(footer,"データをすべて保存…",self.save_results,width=20,default="active").pack(side="right")
        self.figure_save_button = button(footer,"図を保存…",self.save_figure,width=13)
        self.figure_save_button.pack(side="right",padx=8)
        self.metric = tk.StringVar(self.root,value="coverage")
        self.view = tk.StringVar(self.root,value="heatmap")
        self.smooth = tk.BooleanVar(self.root,value=self.config.smooth_heatmap)
        self.numbers = tk.BooleanVar(self.root,value=True)
        tabs = tk.Frame(self.content,bg=BG)
        tabs.pack(fill="x")
        for text,value in [("被覆率 (%)","coverage"),("推定散布量 (L/m²)","volume")]:
            tk.Radiobutton(tabs,text=text,variable=self.metric,value=value,indicatoron=False,
                           command=self.render_result,bg=BG,selectcolor=BG,font=BOLD,bd=2,
                           relief="raised",padx=16,pady=6).pack(side="left",padx=(0,3))
        stats = tk.Frame(self.content,bg=BG,bd=2,relief="sunken")
        stats.pack(fill="x",pady=(7,6))
        values = self.coverage[np.isfinite(self.coverage)]
        mean = values.mean()
        cv = f"{values.std()/mean*100:.1f}%" if mean>0 else "算出不能"
        summary = f"有効 {values.size} / {self.coverage.size} 区画     平均被覆率 {mean:.2f}%     CV {cv}     総散布量 {self.config.liters:g} L"
        label(stats,summary,font=SMALL,anchor="w",padx=7,pady=5).pack(fill="x")
        controls = tk.Frame(self.content,bg=BG)
        controls.pack(fill="x",pady=(0,6))
        for text,value in [("ヒートマップ","heatmap"),("方向別グラフ","profiles"),("数値表","table")]:
            tk.Radiobutton(controls,text=text,variable=self.view,value=value,command=self.render_result,
                           bg=BG,font=SMALL,activebackground=BG).pack(side="left",padx=(0,10))
        map_controls = tk.Frame(self.content,bg=BG)
        map_controls.pack(fill="x",pady=(0,7))
        label(map_controls,"ヒートマップの表示:",font=SMALL).pack(side="left",padx=(0,8))
        self.cell_display_button = tk.Radiobutton(map_controls,text="区画ごと（補間なし）",variable=self.smooth,
            value=False,command=self.render_result,bg=BG,activebackground=BG,font=SMALL)
        self.smooth_display_button = tk.Radiobutton(map_controls,text="滑らか（補間あり）",variable=self.smooth,
            value=True,command=self.render_result,bg=BG,activebackground=BG,font=SMALL)
        self.cell_display_button.pack(side="left",padx=(0,10))
        self.smooth_display_button.pack(side="left")
        self.map_numbers_button = tk.Checkbutton(map_controls,text="数値を表示",variable=self.numbers,
            command=self.render_result,bg=BG,activebackground=BG,font=SMALL)
        self.map_numbers_button.pack(side="right")
        palette_controls = tk.Frame(self.content,bg=BG)
        palette_controls.pack(fill="x",pady=(0,7))
        label(palette_controls,"配色:",font=SMALL).pack(side="left",padx=(0,8))
        self.palette_preview = tk.Canvas(palette_controls,width=80,height=12,bd=0,
            highlightthickness=1,highlightbackground="#808080")
        self.palette_preview.pack(side="left",padx=(0,8))
        self.palette_description = tk.StringVar(self.root)
        label(palette_controls,textvariable=self.palette_description,font=SMALL).pack(side="left")
        self.palette_reset_button = button(palette_controls,"デフォルトに戻す",self.reset_heatmap_colors,
            font=SMALL,padx=8,pady=1)
        self.palette_reset_button.pack(side="right")
        self.palette_settings_button = button(palette_controls,"配色設定…",self.edit_heatmap_colors,
            font=SMALL,padx=8,pady=1)
        self.palette_settings_button.pack(side="right",padx=6)
        self.coverage_range_controls = tk.Frame(self.content,bg=BG)
        self.coverage_range_controls.pack(fill="x",pady=(0,7))
        self.coverage_range_description = tk.StringVar(self.root)
        label(self.coverage_range_controls,textvariable=self.coverage_range_description,font=SMALL).pack(side="left")
        self.coverage_range_button = button(self.coverage_range_controls,"被覆率の表示範囲…",self.edit_coverage_range,
                                            font=SMALL,padx=8,pady=1)
        self.coverage_range_button.pack(side="right")
        title_controls = tk.Frame(self.content,bg=BG)
        self.figure_title_controls = title_controls
        title_controls.pack(fill="x",pady=(0,7))
        label(title_controls,"図のタイトル\n（空欄で非表示）",font=SMALL,justify="left").grid(row=0,column=0,sticky="w",padx=(0,8))
        self.figure_title_text = tk.Text(title_controls,height=2,width=30,wrap="word",font=FONT,
                                         bg="white",fg="black",relief="sunken",bd=2,undo=True)
        self.figure_title_text.grid(row=0,column=1,sticky="ew")
        self.figure_title_text.bind("<Control-Return>",lambda e:(self.apply_figure_title(),"break")[1])
        self.title_apply_button = button(title_controls,"適用",self.apply_figure_title,width=6)
        self.title_apply_button.grid(row=0,column=2,padx=6)
        self.title_reset_button = button(title_controls,"標準に戻す",self.reset_figure_title,width=10)
        self.title_reset_button.grid(row=0,column=3)
        self.figure_text_button = button(title_controls,"図中文字…",self.edit_figure_text,width=9,font=SMALL,padx=5)
        self.figure_text_button.grid(row=0,column=4,padx=(6,0))
        title_controls.columnconfigure(1,weight=1)
        self.title_edit_key = None
        self.title_edit_initial = ""
        self.result_frame = tk.Frame(self.content,bg="white",relief="sunken",bd=2)
        self.result_frame.pack(fill="both",expand=True)
        self.result_frame.bind("<Configure>",self.result_resized)
        self.resize_job = None
        self.render_result()
        self.status.set("解析完了。「図を保存」で表示中の図を、「データをすべて保存」で画像・CSV・元画像などをZIPに保存します。")

    def result_resized(self,event):
        if self.busy or self.page!=2:
            return
        if self.resize_job:
            self.root.after_cancel(self.resize_job)
        self.resize_job = self.root.after(120,self.resize_result_image)

    def resize_result_image(self):
        if self.resize_job:
            self.root.after_cancel(self.resize_job)
        self.resize_job = None
        if self.page!=2 or self.view.get()=="table" or not hasattr(self,"plot_image") or not hasattr(self,"plot_label") or not self.plot_label.winfo_exists():
            return
        w,h = self.result_frame.winfo_width()-6,self.result_frame.winfo_height()-6
        if min(w,h)<20:
            return
        im = self.plot_image.copy()
        im.thumbnail((w,h),Image.Resampling.LANCZOS)
        self.plot_photo = ImageTk.PhotoImage(im,master=self.root)
        self.plot_label.configure(image=self.plot_photo)

    def render_result(self):
        if self.busy or self.coverage is None or self.page!=2:
            return
        self.commit_figure_title()
        for child in self.result_frame.winfo_children():
            child.destroy()
        mode,view = self.metric.get(),self.view.get()
        if mode=='coverage' and view in {'heatmap','profiles'}:
            self.coverage_range_controls.pack(fill="x",pady=(0,7),before=self.figure_title_controls)
            self.coverage_range_button.configure(state='normal')
        else:
            self.coverage_range_controls.pack_forget()
            self.coverage_range_button.configure(state='disabled')
        self.coverage_range_description.set(f"被覆率の表示範囲:  {self.config.coverage_vmin:g} ～ {self.config.coverage_vmax:g} %")
        if self.config.smooth_heatmap != self.smooth.get():
            self.config.smooth_heatmap = self.smooth.get()
            self.changed = True
        for control in (self.cell_display_button,self.smooth_display_button,self.map_numbers_button,
                        self.palette_settings_button,self.palette_reset_button):
            control.configure(state="normal" if view=="heatmap" else "disabled")
        self.palette_description.set(palette_name(self.config))
        cmap = heatmap_colormap(self.config)
        self.palette_preview.delete("all")
        for x in range(80):
            self.palette_preview.create_line(x,0,x,12,fill=to_hex(cmap(x/79)))
        self.sync_figure_title_editor(mode,view)
        self.figure_save_button.configure(state="disabled" if view=="table" else "normal")
        grid = self.coverage if mode=="coverage" else self.volumes
        if self.figure is not None:
            self.figure.clear()
            self.figure = None
        if view=="table":
            text = tk.Text(self.result_frame,wrap="none",font=("MS Gothic",11),bg="white",fg="black",bd=0)
            sy = tk.Scrollbar(self.result_frame,orient="vertical",command=text.yview)
            sx = tk.Scrollbar(self.result_frame,orient="horizontal",command=text.xview)
            text.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
            sx.pack(side="bottom",fill="x")
            sy.pack(side="right",fill="y")
            text.pack(fill="both",expand=True)
            text.insert("end"," 行    列       X(m)       Y(m)        被覆率(%)       推定(L/区画)     推定(L/m²)\n")
            text.insert("end","-"*91+"\n")
            for r in range(self.config.rows):
                for c in range(self.config.cols):
                    def fmt(v):
                        return f"{v:.5g}" if np.isfinite(v) else "no data"
                    cov,vol = self.coverage[r,c],self.volumes[r,c]
                    voltext = "算出不能" if np.isfinite(cov) and not np.isfinite(vol) else fmt(vol)
                    dentext = "算出不能" if np.isfinite(cov) and not np.isfinite(vol) else fmt(vol/(self.config.dx*self.config.dy))
                    text.insert("end",f"{r+1:3}   {c+1:3}  {c*self.config.dx:10.4g} {r*self.config.dy:10.4g}  {fmt(cov):>13}  {voltext:>15}  {dentext:>14}\n")
            text.configure(state="disabled")
        else:
            self.figure = heatmap(self.config,grid,mode,self.smooth.get(),self.numbers.get()) if view=="heatmap" else profiles(self.config,grid,mode)
            self.plot_image = figure_image(self.figure)
            self.plot_label = tk.Label(self.result_frame,bg="white",bd=0)
            self.plot_label.pack(fill="both",expand=True)
            self.resize_result_image()
            self.defer_idle(self.resize_result_image)

    def apply_heatmap_colors(self,settings):
        candidate = replace(self.config,**settings)
        candidate.validate()
        changed = color_settings(candidate)!=color_settings(self.config)
        for key,value in color_settings(candidate).items():
            setattr(self.config,key,value)
        self.changed |= changed
        self.render_result()

    def apply_coverage_range(self,settings):
        candidate = replace(self.config,**settings)
        candidate.validate()
        changed = (candidate.coverage_vmin,candidate.coverage_vmax)!=(self.config.coverage_vmin,self.config.coverage_vmax)
        self.config.coverage_vmin,self.config.coverage_vmax = candidate.coverage_vmin,candidate.coverage_vmax
        self.changed |= changed
        self.render_result()

    def edit_coverage_range(self):
        if self.busy or self.page!=2 or self.metric.get()!='coverage' or self.view.get() not in {'heatmap','profiles'}:
            return
        dialog = CoverageRangeDialog(self.root,self.config)
        settings = dialog.show(focus=dialog.entries[0])
        if settings is not None:
            self.apply_coverage_range(settings)

    def edit_figure_text(self):
        if self.busy or self.page!=2 or self.view.get()=='table':
            return
        self.commit_figure_title()
        kind,view = self.metric.get(),self.view.get()
        grid = self.coverage if kind=='coverage' else self.volumes
        dialog = FigureTextDialog(self.root,self.config,kind,view,grid)
        settings = dialog.show(focus=dialog.editor)
        if settings is not None:
            self.config.figure_text = {**self.config.figure_text,f'{kind}_{view}':settings}
            self.changed = True
            self.render_result()

    def edit_heatmap_colors(self):
        if self.busy or self.page!=2 or self.view.get()!="heatmap":
            return
        dialog = HeatmapColorDialog(self.root,self.config)
        settings = dialog.show(focus=dialog.map_choice)
        if settings is not None:
            self.apply_heatmap_colors(settings)

    def reset_heatmap_colors(self):
        if not self.busy and self.page==2 and self.view.get()=="heatmap":
            self.apply_heatmap_colors(DEFAULT_COLORS)

    def commit_figure_title(self):
        key = getattr(self,"title_edit_key",None)
        editor = getattr(self,"figure_title_text",None)
        if not key or editor is None or not editor.winfo_exists():
            return False
        text = editor.get("1.0","end-1c")
        if text == self.title_edit_initial:
            return False
        self.config.figure_titles = {**self.config.figure_titles,key:text if text.strip() else ""}
        self.title_edit_initial = text
        self.changed = True
        return True

    def sync_figure_title_editor(self,kind,view):
        is_figure = view!="table"
        self.figure_title_text.configure(state="normal")
        self.figure_title_text.delete("1.0","end")
        self.title_edit_key = f"{kind}_{view}" if is_figure else None
        self.title_edit_initial = figure_title(self.config,kind,view) if is_figure else ""
        self.figure_title_text.insert("1.0",self.title_edit_initial)
        self.figure_title_text.edit_reset()
        state = "normal" if is_figure else "disabled"
        self.figure_title_text.configure(state=state)
        self.title_apply_button.configure(state=state)
        self.title_reset_button.configure(state=state)
        self.figure_text_button.configure(state=state)

    def apply_figure_title(self):
        if not self.busy and self.page==2 and self.title_edit_key:
            self.render_result()

    def reset_figure_title(self):
        if self.busy or self.page!=2 or not self.title_edit_key:
            return
        self.config.figure_titles = {key:value for key,value in self.config.figure_titles.items() if key!=self.title_edit_key}
        # Ignore the old draft so rendering can restore the automatic title.
        self.title_edit_key = None
        self.changed = True
        self.render_result()

    def choose_save_path(self, title, initialfile, filetypes, project=False):
        selected = tk.StringVar(self.root,value=filetypes[0][0])
        options = {'initialdir':str(self.project_path.parent)} if project and self.project_path else {}
        raw = filedialog.asksaveasfilename(parent=self.root,title=title,initialfile=initialfile,
                                          defaultextension="",filetypes=filetypes,typevariable=selected,**options)
        if not raw:
            return None
        try:
            path = resolve_save_path(raw,selected.get(),project=project,formats=filetypes)
            if path.is_dir():
                raise ValueError("保存ファイル名を指定してください。フォルダ名は使用できません。")
            # The native dialog confirms an existing literal name. If an extension
            # was appended afterwards, confirm that newly resolved target as well.
            if path != Path(raw) and path.exists():
                if not messagebox.askyesno("上書きの確認",f"{path.name}\n\n既存のファイルを上書きしますか？",parent=self.root):
                    return None
            return path
        except (ValueError,OSError) as exc:
            messagebox.showerror("保存名を確認してください",str(exc),parent=self.root)
            return None

    def save_figure(self):
        if self.busy:
            return
        if self.page!=2 or self.coverage is None or self.view.get()=="table":
            messagebox.showinfo("図を保存","結果画面で保存したいヒートマップまたは方向別グラフを表示してください。",parent=self.root)
            return
        if self.commit_figure_title():
            self.render_result()
        kind,view = self.metric.get(),self.view.get()
        suffix = ("被覆率" if kind=="coverage" else "推定散布量")+("_ヒートマップ" if view=="heatmap" else "_方向別グラフ")
        path = self.choose_save_path("図を保存",safe_basename(self.config.name)+"_"+suffix,FIGURE_TYPES)
        if path is None:
            return
        cfg = replace(self.config)
        cards = {p:replace(card) for p,card in self.cards.items()}
        cov,vol = self.coverage.copy(),self.volumes.copy()
        smooth,numbers = self.smooth.get(),self.numbers.get()
        def work():
            return export_file(path,cfg,cards,cov,vol,kind,view,smooth,numbers,self.progress)
        def done(saved):
            self.last_output = saved
            self.status.set(f"図の保存完了: {saved}")
            messagebox.showinfo("図を保存しました",f"{saved.name}\n\n保存先: {saved.parent}",parent=self.root)
        self.begin_work("表示中の図を保存しています…",work,done)

    def save_results(self):
        if self.busy:
            return
        if self.coverage is None:
            messagebox.showinfo("解析結果がありません","画像入力を確定して解析を実行してください。",parent=self.root)
            return
        if self.page==2 and self.commit_figure_title():
            self.render_result()
        path = self.choose_save_path("データをすべて保存",safe_basename(self.config.name)+"_全データ",DATA_TYPES)
        if path is None:
            return
        cfg = replace(self.config)
        cards = {p:replace(card) for p,card in self.cards.items()}
        cov,vol = self.coverage.copy(),self.volumes.copy()
        def work():
            return export_file(path,cfg,cards,cov,vol,progress=self.progress)
        def done(saved):
            self.last_output = saved
            self.status.set(f"保存完了: {saved}")
            messagebox.showinfo("データをすべて保存しました",f"{saved.name}\n\n保存先: {saved.parent}",parent=self.root)
        self.begin_work("すべてのデータを保存しています…",work,done)

    def save_project_as(self):
        return self.save_project(save_as=True)

    def save_project(self,save_as=False):
        if self.busy:
            return False
        if self.page==2 and self.commit_figure_title():
            self.render_result()
        cfg = self.config
        if self.page==0:
            try:
                cfg = self.read_config()
            except (ValueError,OverflowError) as exc:
                messagebox.showerror("入力を確認してください",str(exc),parent=self.root)
                return False
            if any(r>=cfg.rows or c>=cfg.cols for r,c in self.cards):
                messagebox.showinfo("配置の確定が必要です","「確定して画像入力へ」で配置の変更を確定してください。",parent=self.root)
                return False
        path = self.project_path if self.project_path and not save_as else self.choose_save_path(
            "実験に名前を付けて保存",self.project_path.name if self.project_path else "experiment",
            [("WSP95 実験ファイル","*.wsp95.json"),("JSON","*.json")],project=True)
        if path is None:
            return False
        temp = None
        try:
            dest = Path(path).resolve()
            payload = project_payload(cfg,self.cards)
            with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',prefix='.wsp95-',suffix='.tmp',
                                             dir=dest.parent,delete=False) as stream:
                temp = Path(stream.name)
                json.dump(payload,stream,ensure_ascii=False,indent=2,allow_nan=False)
            temp.replace(dest)
            if cfg!=self.config:
                self.config = cfg
                self.invalidate()
            self.project_path = dest
            self.changed = False
            self.update_sidebar()
            self.status.set(f"実験を保存しました: {dest}")
            return True
        except (OSError,ValueError,TypeError) as exc:
            messagebox.showerror("保存できませんでした",str(exc),parent=self.root)
            return False
        finally:
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass

    def may_discard(self):
        if self.busy:
            return False
        if self.page==2 and self.commit_figure_title():
            self.render_result()
        # Detect edits still present in the setup form, before they are confirmed.
        if self.page==0 and hasattr(self,"variables"):
            try:
                self.changed |= self.read_config()!=self.config
            except (ValueError,OverflowError):
                self.changed = True
        if not self.changed:
            return True
        answer = messagebox.askyesnocancel("実験の保存","変更した実験を保存しますか？",parent=self.root)
        if answer is None:
            return False
        return self.save_project() if answer else True

    def new(self):
        if not self.may_discard():
            return
        self.config,self.cards = Config(),{}
        self.project_path = None
        self.changed = False
        self.invalidate()
        self.show_setup()

    def open_project(self):
        if self.busy:
            return
        path = filedialog.askopenfilename(parent=self.root,title="実験を開く",filetypes=[("WSP95 実験ファイル","*.wsp95.json"),("JSON","*.json")])
        if path:
            self.load_project(path)

    def load_project(self,path):
        if not self.may_discard():
            return
        try:
            base = Path(path).resolve().parent
            cfg,cards = parse_project(json.loads(Path(path).read_text(encoding="utf-8-sig")))
            for card in cards.values():
                source = Path(card.path)
                card.path = str((base/source).resolve() if not source.is_absolute() else source)
            self.config,self.cards,self.project_path = cfg,cards,Path(path).resolve()
            self.changed = False
            self.invalidate()
            self.show_grid()
            missing = sum(not Path(c.path).is_file() for c in cards.values())
            if missing:
                messagebox.showwarning("元画像が見つかりません",f"{missing}枚の画像が見つかりません。該当区画を右クリックし「画像を選択・変更」で再登録してください。",parent=self.root)
        except Exception as exc:
            messagebox.showerror("実験を開けませんでした",str(exc),parent=self.root)

    def help(self):
        messagebox.showinfo("WSP Analyzer 95 — 使い方",
            "1. 縦横の枚数、中心間隔(m)、総散布量(L)を入力して確定します。\n\n"
            "2. 区画をクリックして画像を指定します。四隅をドラッグし、紙だけを囲みます。"
            "長辺の端から外周に沿って4点指定することもできます。"
            "濃淡補正で暗い染みをピンクに表示し、しきい値を調整します。"
            "光沢の自動除外、または元画像をドラッグする手動除外で、水色の除外範囲を確認します。"
            "除外部分は被覆率の分母・分子から外します。\n\n"
            "3. 確認欄にチェックして登録し、全体の入力を確定すると解析します。"
            "未入力はno data、被覆率0%の測定とは区別します。\n\n"
            "4. 「図を保存」では表示中の図だけをPNG/JPEG/TIFF/PDF/SVGに保存できます。ファイル名と拡張子を選べます。"
            "「データをすべて保存」では2種類の分布・グラフ・CSV、元画像と判定記録などをZIPでまとめて保存します。\n\n"
            "推定散布量 V_i = 総散布量 × 被覆率_i / 有効区画の被覆率合計。"
            "実際の付着量を測定するには別途校正が必要です。\n\n"
            "推奨撮影: 1画像に紙1枚、影・反射を避け、無彩色の背景、均一な照明。"
            "実験はCtrl+Sで保存し、Ctrl+Oで再開できます。",parent=self.root)

    def about(self):
        messagebox.showinfo("バージョン情報",f"WSP Analyzer 95\n感水紙・散布分布解析システム\nVersion {VERSION}\n\n感水試験紙 AS ONE 2676 / 26×76 mm\nローカル処理・外部送信なし",parent=self.root)

    def close(self):
        if self.busy:
            messagebox.showinfo("処理中","解析または保存が終わるまでお待ちください。",parent=self.root)
            return
        if self.may_discard():
            self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description="感水紙・散布分布解析")
    parser.add_argument("project",nargs="?",help="開く .wsp95.json ファイル")
    parser.add_argument("--self-test",metavar="REPORT_JSON",help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.self_test:
        from frozen_checks import run_checks
        sys.exit(run_checks(Path(args.self_test)))
    if sys.platform=="win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError,OSError):
            pass
    root = tk.Tk()
    app = Application(root)
    if args.project:
        root.after(250,lambda:app.load_project(args.project))
    root.mainloop()


if __name__=="__main__":
    main()
