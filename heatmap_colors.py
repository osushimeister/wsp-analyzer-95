# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Shared palette settings for previews, saved plots, and experiment files."""
import re
import math
from numbers import Real
import matplotlib
from matplotlib.colors import LinearSegmentedColormap

DEFAULT_COLORS = {
    "heatmap_color_mode":"colormap",
    "heatmap_colormap":"cividis",
    "heatmap_color_min":"#00224e",
    "heatmap_color_max":"#fee838",
}


def coverage_limits(config):
    lower,upper = config.coverage_vmin,config.coverage_vmax
    if any(isinstance(v,bool) or not isinstance(v,Real) or not math.isfinite(v) for v in (lower,upper)):
        raise ValueError("被覆率の表示下限・上限は有限の数値で指定してください。")
    if not lower<upper or not math.isfinite(upper-lower):
        raise ValueError("被覆率の表示下限は上限より小さくしてください。")
    return float(lower),float(upper)


def color_settings(config):
    return {key:getattr(config,key) for key in DEFAULT_COLORS}


def validate_colors(config):
    if config.heatmap_color_mode not in ("colormap","endpoints"):
        raise ValueError("配色の指定方法が不正です。")
    if not isinstance(config.heatmap_colormap,str) or config.heatmap_colormap not in matplotlib.colormaps:
        raise ValueError("カラーマップ名を一覧から選択してください。")
    for value in (config.heatmap_color_min,config.heatmap_color_max):
        if not isinstance(value,str) or not re.fullmatch(r"#[0-9a-fA-F]{6}",value):
            raise ValueError("色は #RRGGBB 形式で入力してください（例: #00224E）。")


def heatmap_colormap(config):
    validate_colors(config)
    if config.heatmap_color_mode=="endpoints":
        return LinearSegmentedColormap.from_list("wsp_custom",[config.heatmap_color_min,config.heatmap_color_max])
    return matplotlib.colormaps[config.heatmap_colormap].copy()


def palette_name(config):
    if config.heatmap_color_mode=="endpoints":
        return f"{config.heatmap_color_min.upper()} → {config.heatmap_color_max.upper()}"
    return "Cividis（標準）" if config.heatmap_colormap=="cividis" else config.heatmap_colormap
