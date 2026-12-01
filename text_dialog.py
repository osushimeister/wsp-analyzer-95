# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""A classic editor for the text of the selected scientific figure."""
from copy import deepcopy
from dataclasses import replace
import tkinter as tk
from tkinter import ttk
from PIL import Image,ImageTk
from matplotlib.font_manager import fontManager
from classic_dialogs import Modal
from figure_text import item_settings,text_items

BG = '#c0c0c0'
FONT = ('MS UI Gothic',10)


class FigureTextDialog(Modal):
    def __init__(self,parent,config,kind,view,grid):
        super().__init__(parent,'図中文字の設定',width=760)
        self.config,self.kind,self.view,self.grid = config,kind,view,grid
        self.figure_key = f'{kind}_{view}'
        self.definitions = text_items(kind,view)
        self.keys = list(self.definitions)
        self.settings = deepcopy(config.figure_text.get(self.figure_key,{}))
        self.current = None
        body = self.body
        style = ttk.Style(self.owner)
        if 'classic' in style.theme_names():
            style.theme_use('classic')
        top = tk.Frame(body,bg=BG)
        top.pack(fill='x')
        tk.Label(top,text='編集する文字:',bg=BG,font=FONT).pack(side='left')
        self.target = ttk.Combobox(top,values=[v[0] for v in self.definitions.values()],state='readonly',width=28,font=FONT)
        self.target.pack(side='left',padx=8)
        self.target.current(0)
        self.target.bind('<<ComboboxSelected>>',lambda _event:self.select())
        self.content_label = tk.StringVar(self.owner)
        tk.Label(body,textvariable=self.content_label,bg=BG,font=FONT,anchor='w').pack(fill='x',pady=(8,3))
        self.editor = tk.Text(body,height=2,wrap='word',font=('MS Gothic',11),bg='white',fg='black',bd=2,relief='sunken',undo=True)
        self.editor.pack(fill='x')
        options = tk.Frame(body,bg=BG)
        options.pack(fill='x',pady=7)
        self.family = tk.StringVar(self.owner)
        self.size = tk.StringVar(self.owner)
        self.italic = tk.BooleanVar(self.owner)
        self.math = tk.BooleanVar(self.owner)
        tk.Label(options,text='フォント:',bg=BG,font=FONT).pack(side='left')
        families = sorted({font.name for font in fontManager.ttflist})
        ttk.Combobox(options,textvariable=self.family,values=families,width=22,font=FONT,height=10).pack(side='left',padx=5)
        tk.Label(options,text='サイズ (pt):',bg=BG,font=FONT).pack(side='left',padx=(8,0))
        tk.Spinbox(options,from_=4,to=72,textvariable=self.size,width=4,font=FONT,bg='white').pack(side='left',padx=5)
        tk.Checkbutton(options,text='斜体',variable=self.italic,bg=BG,font=FONT).pack(side='left',padx=6)
        tk.Checkbutton(options,text='数式を有効',variable=self.math,bg=BG,font=FONT).pack(side='left')
        tk.Label(body,text='数式は $...$ で囲みます。例: 距離 $x$ (m)、$\\alpha_i$、$\\frac{L}{m^2}$\n日本語は $ の外に入力できます。斜体は日本語にも適用されます。',bg=BG,font=FONT,anchor='w',justify='left').pack(fill='x')
        preview_row = tk.Frame(body,bg=BG)
        preview_row.pack(fill='x',pady=6)
        self.error = tk.StringVar(self.owner)
        tk.Label(preview_row,textvariable=self.error,bg=BG,fg='#800000',font=FONT,anchor='w',wraplength=540).pack(side='left',fill='x',expand=True)
        tk.Button(preview_row,text='プレビュー',command=self.preview,bg=BG,font=FONT,bd=2,relief='raised').pack(side='right')
        self.preview_label = tk.Label(body,bg='white',bd=2,relief='sunken')
        self.preview_label.pack(fill='x')
        actions = tk.Frame(body,bg=BG)
        actions.pack(fill='x',pady=(8,0))
        tk.Button(actions,text='選択項目を標準に戻す',command=self.reset,bg=BG,font=FONT,bd=2,padx=8,pady=3).pack(side='left')
        tk.Button(actions,text='キャンセル',command=self.cancel,bg=BG,font=FONT,bd=2,padx=12,pady=3).pack(side='right')
        tk.Button(actions,text='適用',command=self.apply,bg=BG,font=FONT,bd=2,padx=18,pady=3,default='active').pack(side='right',padx=8)
        self.select()
        self.preview()

    def store(self):
        if self.current is None:
            return
        try:
            size = float(self.size.get())
        except ValueError:
            raise ValueError('文字サイズは4～72 ptで指定してください。')
        self.settings[self.current] = dict(text=self.editor.get('1.0','end-1c'),family=self.family.get().strip(),
            size=size,italic=self.italic.get(),math=self.math.get())

    def select(self):
        try:
            self.store()
        except ValueError as exc:
            self.error.set(str(exc))
            self.target.current(self.keys.index(self.current))
            return
        self.current = self.keys[self.target.current()]
        temporary = replace(self.config,figure_text={**self.config.figure_text,self.figure_key:self.settings})
        settings = item_settings(temporary,self.kind,self.view,self.current)
        self.editor.delete('1.0','end')
        self.editor.insert('1.0',settings['text'])
        self.family.set(settings['family'])
        self.size.set(f"{settings['size']:g}")
        self.italic.set(settings['italic'])
        self.math.set(settings['math'])
        numeric = self.definitions[self.current][3]
        self.content_label.set('数値の書式（例: {value:.2f}、空欄なら自動）:' if numeric else '表示する文字（日本語・改行可、空欄で非表示）:')
        self.error.set('')

    def candidate(self):
        self.store()
        candidate = replace(self.config,figure_text={**self.config.figure_text,self.figure_key:deepcopy(self.settings)})
        candidate.validate()
        return candidate

    def preview(self):
        fig = None
        try:
            from outputs import heatmap,profiles,figure_image
            candidate = self.candidate()
            fig = heatmap(candidate,self.grid,self.kind) if self.view=='heatmap' else profiles(candidate,self.grid,self.kind)
            image = figure_image(fig)
            image.thumbnail((660,190),Image.Resampling.LANCZOS)
            self.photo = ImageTk.PhotoImage(image,master=self.owner)
            self.preview_label.configure(image=self.photo)
            self.error.set('')
            return candidate
        except (ValueError,TypeError) as exc:
            self.error.set(str(exc).splitlines()[0])
            return None
        finally:
            if fig is not None:
                fig.clear()

    def reset(self):
        self.settings.pop(self.current,None)
        self.current = None
        self.select()
        self.preview()

    def apply(self):
        candidate = self.preview()
        if candidate is not None:
            self.finish(deepcopy(candidate.figure_text[self.figure_key]))
