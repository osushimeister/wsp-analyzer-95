# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Per-figure labels and typography, with built-in MathText and Japanese oblique."""
import math
import re
import string
from matplotlib.font_manager import FontProperties
from matplotlib.mathtext import MathTextParser
from matplotlib.patheffects import AbstractPathEffect
from matplotlib.ticker import FuncFormatter
from matplotlib.transforms import Affine2D

VOLUME_LABEL = r"推定散布量密度 ($\mathrm{L}\,\mathrm{m}^{-2}$)"
MEAN_VOLUME_LABEL = r"平均推定散布量密度 ($\mathrm{L}\,\mathrm{m}^{-2}$)"


def text_items(kind,view):
    if view=='heatmap':
        return {
            'x_label':('横軸ラベル',r'$x$ (m)',10,False),
            'y_label':('縦軸ラベル',r'$y$ (m)',10,False),
            'colorbar_label':('カラーバーのラベル','被覆率 (%)' if kind=='coverage' else VOLUME_LABEL,10,False),
            'missing_legend':('欠測の凡例','データなし',8,False),
            'x_ticks':('横軸の目盛り','',9,True),
            'y_ticks':('縦軸の目盛り','',9,True),
            'colorbar_ticks':('カラーバーの目盛り','',9,True),
            'cell_values':('区画内の数値','',7,True),
        }
    unit = '平均被覆率 (%)' if kind=='coverage' else MEAN_VOLUME_LABEL
    return {
        'x1_label':('左パネル・横軸',r'$x$ (m)',10,False),
        'y1_label':('左パネル・縦軸',unit,10,False),
        'panel1_title':('左パネル・見出し',r'(a) $x$方向',10,False),
        'x2_label':('右パネル・横軸',r'$y$ (m)',10,False),
        'y2_label':('右パネル・縦軸',unit,10,False),
        'panel2_title':('右パネル・見出し',r'(b) $y$方向',10,False),
        'x1_ticks':('左パネル・横軸目盛り','',9,True),
        'y1_ticks':('左パネル・縦軸目盛り','',9,True),
        'x2_ticks':('右パネル・横軸目盛り','',9,True),
        'y2_ticks':('右パネル・縦軸目盛り','',9,True),
    }


def item_settings(config,kind,view,item):
    _,text,size,_ = text_items(kind,view)[item]
    default = dict(text=text,size=size,family='Yu Gothic',italic=False,math=True)
    return {**default,**config.figure_text.get(f'{kind}_{view}',{}).get(item,{})}


def format_value(pattern,value):
    return pattern.format(value=float(value))


def validate_setting(setting,numeric=False):
    if not isinstance(setting,dict) or set(setting)-{'text','size','family','italic','math'}:
        raise ValueError('図中文字の設定が不正です。')
    text = setting.get('text','')
    if not isinstance(text,str) or len(text)>10000:
        raise ValueError('文字は10,000文字以内で入力してください。')
    if type(setting.get('italic',False)) is not bool or type(setting.get('math',True)) is not bool:
        raise ValueError('斜体・数式の設定が不正です。')
    size = setting.get('size',10)
    if type(size) not in (int,float) or not math.isfinite(size) or not 4<=size<=72:
        raise ValueError('文字サイズは4～72 ptで指定してください。')
    family = setting.get('family','Yu Gothic')
    if not isinstance(family,str) or not family.strip() or len(family)>200 or '\x00' in family:
        raise ValueError('フォント名を指定してください。')
    samples = [text]
    if numeric and text:
        try:
            for _,field,spec,conversion in string.Formatter().parse(text):
                if field is not None and (field!='value' or conversion is not None or '{' in spec or '}' in spec):
                    raise ValueError('数値の書式では {value:.2f} など、valueだけを使用してください。')
            samples = [format_value(text,v) for v in (0,-1.25,10000)]
        except (ValueError,KeyError,IndexError) as exc:
            raise ValueError('数値の書式を確認してください。例: {value:.2f}') from exc
    if setting.get('math',True):
        parser = MathTextParser('path')
        prop = FontProperties(family=[family,'Yu Gothic','MS Gothic','DejaVu Sans'],size=size)
        for sample in samples:
            if len(re.findall(r'(?<!\\)\$',sample))%2:
                raise ValueError('数式は半角の $...$ で囲んでください。')
            try:
                parser.parse(sample,dpi=100,prop=prop)
            except ValueError as exc:
                raise ValueError('数式を確認してください。'+str(exc)) from exc


def validate_figure_text(settings):
    if not isinstance(settings,dict):
        raise ValueError('図中文字の設定が不正です。')
    for figure,items in settings.items():
        if figure not in ('coverage_heatmap','volume_heatmap','coverage_profiles','volume_profiles') or not isinstance(items,dict):
            raise ValueError('図中文字の対象が不正です。')
        kind,view = figure.split('_',1)
        definitions = text_items(kind,view)
        for item,setting in items.items():
            if item not in definitions:
                raise ValueError('図中文字の項目が不正です。')
            validate_setting(setting,definitions[item][3])


class ObliqueText(AbstractPathEffect):
    """Skew outlines so Japanese fonts without an italic face also slant."""
    def draw_path(self,renderer,gc,tpath,affine,rgbFace=None):
        renderer.draw_path(gc,tpath,Affine2D().skew_deg(14,0)+affine,rgbFace)


def style_artist(artist,settings):
    artist.set_fontfamily([settings['family'],'Yu Gothic','MS Gothic','DejaVu Sans'])
    artist.set_fontsize(settings['size'])
    artist.set_parse_math(settings['math'])
    artist.set_fontstyle('normal')
    artist.set_path_effects([ObliqueText()] if settings['italic'] else [])


def label_text(config,kind,view,item):
    return item_settings(config,kind,view,item)['text']


def apply_label(artist,config,kind,view,item):
    if item in config.figure_text.get(f'{kind}_{view}',{}):
        style_artist(artist,item_settings(config,kind,view,item))


def apply_ticks(axis,config,kind,view,item):
    if item not in config.figure_text.get(f'{kind}_{view}',{}):
        return
    settings = item_settings(config,kind,view,item)
    if settings['text']:
        pattern = settings['text']
        axis.set_major_formatter(FuncFormatter(lambda value,pos:format_value(pattern,value)))
    for artist in [*axis.get_ticklabels(),axis.get_offset_text()]:
        style_artist(artist,settings)


def cell_value(config,kind,value,default):
    settings = item_settings(config,kind,'heatmap','cell_values')
    return format_value(settings['text'],value) if settings['text'] else default
