# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Plots, Excel-friendly CSVs, and reproducible experiment exports."""
from __future__ import annotations
from dataclasses import asdict, replace
from datetime import datetime, timezone, timedelta
from pathlib import Path
import csv
import io
import json
import math
import re
import shutil
import tempfile
import uuid
import zipfile

import numpy as np
import matplotlib
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator,ScalarFormatter
from PIL import Image
from heatmap_colors import color_settings,heatmap_colormap,coverage_limits
from figure_text import apply_label,apply_ticks,cell_value,label_text

from analysis import (VERSION, ASSUMPTION, analyze_card, checked_image,
                      project_payload, smooth_grid, file_hash, inner_area)

EXPORT_TYPES = [
    ("解析結果一式 (ZIP)", "*.zip"),
    ("PNG画像", "*.png"), ("JPEG画像", "*.jpg *.jpeg"),
    ("TIFF画像", "*.tif *.tiff"), ("PDF", "*.pdf"), ("SVG画像", "*.svg"),
    ("CSVデータ", "*.csv"), ("TSVデータ", "*.tsv"),
]
EXPORT_EXTENSIONS = {".zip", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".pdf", ".svg", ".csv", ".tsv"}
FIGURE_TYPES = EXPORT_TYPES[1:-2]
DATA_TYPES = [("すべてのデータ (ZIP)", "*.zip")]
EXPORT_DPI = 600
VOLUME_LABEL = r"推定散布量密度 ($\mathrm{L}\,\mathrm{m}^{-2}$)"
MEAN_VOLUME_LABEL = r"平均推定散布量密度 ($\mathrm{L}\,\mathrm{m}^{-2}$)"


def safe_basename(name):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")[:80] or "experiment"


def resolve_save_path(raw, selected_type="", *, project=False, formats=None):
    """An explicit extension wins; otherwise use the selected native-dialog type."""
    path = Path(raw)
    if not path.suffix:
        if project:
            extension = ".json" if selected_type == "JSON" else ".wsp95.json"
        else:
            choices = formats or EXPORT_TYPES
            extension = next((patterns.split()[0][1:] for title,patterns in choices
                              if selected_type == title), choices[0][1].split()[0][1:])
        path = path.with_name(path.name + extension)
    allowed = ({".json"} if project else
               {pattern[1:].lower() for _,patterns in formats for pattern in patterns.split()} if formats else EXPORT_EXTENSIONS)
    if path.suffix.lower() not in allowed:
        choices = "JSON / WSP95 JSON" if project else " / ".join(sorted(extension[1:].upper() for extension in allowed))
        raise ValueError("この拡張子には対応していません。保存形式を選択してください。\n"+choices)
    if path.name.endswith((" ", ".")):
        raise ValueError("ファイル名の末尾に空白やピリオドは使えません。")
    return path


def _write_cell_data(path, config, cards, coverage, volumes, kind, delimiter=","):
    coverage_mode = kind == "coverage"
    columns = ["row_1based","column_1based","x_m","y_m","cell_area_m2","status"]
    columns += ["coverage_percent","image_filename"] if coverage_mode else ["estimated_L_per_cell","estimated_L_per_m2","estimated_L_per_ha"]
    with open(path,"w",newline="",encoding="utf-8-sig") as f:
        writer = csv.writer(f,delimiter=delimiter)
        writer.writerow(columns)
        for r in range(config.rows):
            for c in range(config.cols):
                cov,vol = coverage[r,c],volumes[r,c]
                row = [r+1,c+1,c*config.dx,r*config.dy,config.dx*config.dy]
                if coverage_mode:
                    card = cards.get((r,c))
                    row += ["valid" if np.isfinite(cov) else "no data",_value(cov),Path(card.path).name if card else ""]
                else:
                    status = "estimated" if np.isfinite(vol) else ("undefined_zero_coverage" if np.isfinite(cov) else "no data")
                    row += [status,_value(vol),_value(vol/(config.dx*config.dy)),_value(vol/(config.dx*config.dy)*10000)]
                writer.writerow(row)


def export_file(destination, config, cards, coverage, volumes, kind="coverage", view="heatmap",
                smooth=None, numbers=True, progress=None):
    """Write actual encoded bytes to a unique temporary file, then replace atomically."""
    destination = resolve_save_path(destination)
    extension = destination.suffix.lower()
    smooth = config.smooth_heatmap if smooth is None else bool(smooth)
    if extension not in {".csv",".tsv",".zip"} and view == "table":
        raise ValueError("画像を保存する場合は、ヒートマップまたは方向別グラフを表示してください。")
    if kind not in {"coverage","volume"} or view not in {"heatmap","profiles","table"}:
        raise ValueError("保存する表示の種類が不正です。")
    temporary = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.saving")
    try:
        if extension == ".zip":
            # Everything, including relative source paths, stays together inside the archive.
            with tempfile.TemporaryDirectory(prefix="wsp95-export-") as folder:
                exported = export_results(folder,replace(config,smooth_heatmap=smooth),cards,coverage,volumes,progress)
                with zipfile.ZipFile(temporary,"w",compression=zipfile.ZIP_DEFLATED) as archive:
                    for path in sorted(exported.rglob("*")):
                        if path.is_file():
                            archive.write(path,path.relative_to(exported).as_posix())
        elif extension in {".csv",".tsv"}:
            _write_cell_data(temporary,config,cards,coverage,volumes,kind,"\t" if extension == ".tsv" else ",")
        else:
            grid = coverage if kind == "coverage" else volumes
            fig = profiles(config,grid,kind) if view == "profiles" else heatmap(config,grid,kind,smooth,numbers)
            try:
                fmt = {".jpg":"jpeg",".jpeg":"jpeg",".tif":"tiff",".tiff":"tiff"}.get(extension,extension[1:])
                fig.savefig(temporary,format=fmt,dpi=EXPORT_DPI,bbox_inches="tight",pad_inches=.06)
            finally:
                fig.clear()
        temporary.replace(destination)
        return destination
    finally:
        temporary.unlink(missing_ok=True)

matplotlib.rcParams.update({
    # MathText resolves the non-math part through the first font; use a face
    # with Japanese glyphs so Japanese labels containing SI formulae stay intact.
    "font.family": ["Yu Gothic", "Arial", "MS Gothic", "DejaVu Sans"],
    "font.size": 10, "axes.labelsize": 10, "axes.titlesize": 11,
    "xtick.labelsize": 9, "ytick.labelsize": 9, "legend.fontsize": 8,
    "axes.unicode_minus": True, "axes.edgecolor": "black", "axes.linewidth": .7,
    "axes.labelpad": 5, "axes.axisbelow": True,
    "xtick.direction": "in", "ytick.direction": "in",
    "xtick.major.width": .7, "ytick.major.width": .7,
    "xtick.major.size": 3.5, "ytick.major.size": 3.5,
    "mathtext.fontset": "dejavusans", "pdf.fonttype": 42, "ps.fonttype": 42,
    "savefig.facecolor": "white", "savefig.dpi": EXPORT_DPI,
})

def _figure(width=6.4, height=5.0):
    fig = Figure(figsize=(width, height), dpi=110, facecolor="white", layout="constrained")
    FigureCanvasAgg(fig)
    return fig


def _number_formatter():
    formatter = ScalarFormatter(useOffset=False,useMathText=True)
    formatter.set_powerlimits((-3,4))
    return formatter


def _position_ticks(axis,count,spacing):
    stride = max(1,math.ceil((count-1)/5))
    axis.set_ticks(np.arange(0,count,stride,dtype=float)*spacing)
    axis.set_major_formatter(_number_formatter())


def figure_title(config,kind="coverage",view="heatmap"):
    key = f"{kind}_{view}"
    if key in config.figure_titles:
        title = config.figure_titles[key]
        return title if title.strip() else ""
    if view == "profiles":
        return config.name
    subtitle = "被覆率分布" if kind == "coverage" else "推定散布量分布"
    return f"{config.name}\n{subtitle}"

def heatmap(config, grid, kind="coverage", smooth=None, numbers=True):
    smooth = config.smooth_heatmap if smooth is None else bool(smooth)
    fig = _figure()
    ax = fig.add_subplot(111)
    coverage = kind == "coverage"
    data = grid if coverage else grid / (config.dx * config.dy)
    if smooth:
        _, _, show = smooth_grid(data, config)
    else:
        show = data
    cmap = heatmap_colormap(config)
    missing_color = "#e6e6e6"
    cmap.set_bad(missing_color)
    maximum = 100 if coverage else (float(np.nanmax(data)) if np.isfinite(data).any() else 1)
    lower,upper = coverage_limits(config) if coverage else (0,max(maximum,1e-12))
    extent = [-config.dx/2, (config.cols-.5)*config.dx,
              (config.rows-.5)*config.dy, -config.dy/2]
    image = ax.imshow(np.ma.masked_invalid(show), cmap=cmap, vmin=lower,
                      vmax=upper, extent=extent, origin="upper",
                      interpolation="nearest", aspect="equal")
    finite = data[np.isfinite(data)]
    under = bool(finite.size and finite.min()<lower)
    over = bool(finite.size and finite.max()>upper)
    extend = "both" if under and over else "min" if under else "max" if over else "neither"
    cb = fig.colorbar(image,ax=ax,shrink=.86,pad=.035,fraction=.045,aspect=25,extend=extend)
    cb.set_label(label_text(config,kind,'heatmap','colorbar_label'),labelpad=7)
    apply_label(cb.ax.yaxis.label,config,kind,'heatmap','colorbar_label')
    cb.locator = MaxNLocator(nbins=5,min_n_ticks=3)
    cb.formatter = _number_formatter()
    cb.update_ticks()
    if not np.isfinite(data).any():
        cb.set_ticks([])
    missing_label = label_text(config,kind,'heatmap','missing_legend')
    if not np.isfinite(data).all() and missing_label:
        legend = cb.ax.legend(handles=[Patch(facecolor=missing_color,edgecolor="0.45",linewidth=.5,label=missing_label)],
                     loc="upper center",bbox_to_anchor=(.5,-.105 if under else -.035),frameon=False,
                     handlelength=1,handletextpad=.4,borderaxespad=0)
        for artist in legend.get_texts():
            apply_label(artist,config,kind,'heatmap','missing_legend')
    _position_ticks(ax.xaxis,config.cols,config.dx)
    _position_ticks(ax.yaxis,config.rows,config.dy)
    apply_ticks(ax.xaxis,config,kind,'heatmap','x_ticks')
    apply_ticks(ax.yaxis,config,kind,'heatmap','y_ticks')
    apply_ticks(cb.ax.yaxis,config,kind,'heatmap','colorbar_ticks')
    if config.rows * config.cols <= 300:
        ax.set_xticks(np.arange(config.cols+1)*config.dx-config.dx/2, minor=True)
        ax.set_yticks(np.arange(config.rows+1)*config.dy-config.dy/2, minor=True)
        ax.grid(which="minor", color="white", linewidth=.35 if smooth else .5, alpha=.3 if smooth else .65)
        ax.tick_params(which="minor", length=0)
    if numbers and config.rows * config.cols <= 150:
        for r in range(config.rows):
            for c in range(config.cols):
                v = data[r,c]
                text = "" if not np.isfinite(v) else (f"{v:.1f}" if coverage else f"{v:.3g}")
                if not text:
                    continue
                text = cell_value(config,kind,v,text)
                r0,g0,b0,_ = cmap(image.norm(v))
                ink = "white" if .2126*r0+.7152*g0+.0722*b0 < .5 else "black"
                artist = ax.text(c*config.dx, r*config.dy, text, ha="center", va="center",
                        fontsize=7,color=ink)
                apply_label(artist,config,kind,'heatmap','cell_values')
    ax.set_xlabel(label_text(config,kind,'heatmap','x_label'))
    ax.set_ylabel(label_text(config,kind,'heatmap','y_label'))
    apply_label(ax.xaxis.label,config,kind,'heatmap','x_label')
    apply_label(ax.yaxis.label,config,kind,'heatmap','y_label')
    title = figure_title(config,kind,"heatmap")
    if title:
        ax.set_title(title,fontsize=11,pad=9,parse_math=False)
    return fig

def _means(grid, axis):
    valid = np.isfinite(grid)
    count = valid.sum(axis=axis)
    return np.divide(np.nansum(grid, axis=axis), count,
                     out=np.full(count.shape, np.nan, dtype=float), where=count > 0)

def profiles(config, grid, kind="coverage"):
    fig = _figure(7.1,3.3)
    coverage = kind == "coverage"
    data = grid if coverage else grid/(config.dx*config.dy)
    unit = "平均被覆率 (%)" if coverage else MEAN_VOLUME_LABEL
    finite = data[np.isfinite(data)]
    if coverage:
        lower,upper = coverage_limits(config)
    else:
        lower = 0
        upper = max(float(np.nanmax(_means(data,0))),float(np.nanmax(_means(data,1))))*1.12 if finite.size else 1
        if upper<=0:
            upper = 1
    for panel,(axis, subplot, spacing, label) in enumerate([(0,121,config.dx,"x"), (1,122,config.dy,"y")]):
        ax = fig.add_subplot(subplot)
        mean = _means(data, axis)
        pos = np.arange(len(mean))*spacing
        ax.plot(pos,mean,"o-",color="black",markersize=4,linewidth=1,
                markerfacecolor="white",markeredgewidth=.8)
        # Gaps remain gaps; lines never bridge entirely missing rows/columns.
        suffix = str(panel+1)
        ax.set_xlabel(label_text(config,kind,'profiles',f'x{suffix}_label'))
        ax.set_ylabel(label_text(config,kind,'profiles',f'y{suffix}_label'))
        panel_title = ax.set_title(label_text(config,kind,'profiles',f'panel{suffix}_title'),fontsize=10,pad=7,loc="left")
        apply_label(ax.xaxis.label,config,kind,'profiles',f'x{suffix}_label')
        apply_label(ax.yaxis.label,config,kind,'profiles',f'y{suffix}_label')
        apply_label(panel_title,config,kind,'profiles',f'panel{suffix}_title')
        ax.set_ylim(lower,upper)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5,min_n_ticks=3))
        ax.yaxis.set_major_formatter(_number_formatter())
        _position_ticks(ax.xaxis,len(mean),spacing)
        apply_ticks(ax.xaxis,config,kind,'profiles',f'x{suffix}_ticks')
        apply_ticks(ax.yaxis,config,kind,'profiles',f'y{suffix}_ticks')
        ax.margins(x=.05)
        ax.spines[["top","right"]].set_visible(False)
        ax.grid(axis="y",color="0.86",linewidth=.5)
    title = figure_title(config,kind,"profiles")
    if title:
        fig.suptitle(title,fontsize=11,parse_math=False)
    return fig

def figure_image(fig):
    # Crop to the plotted artists, including labels and the color bar, rather
    # than the fixed figure canvas whose equal-aspect axes leave a blank side.
    with io.BytesIO() as buffer:
        fig.savefig(buffer,format="png",dpi=fig.dpi,bbox_inches="tight",pad_inches=.08)
        buffer.seek(0)
        with Image.open(buffer) as image:
            return image.convert("RGB").copy()

def _csv(path, header, rows):
    # BOM is intentional: Windows Excel recognizes Japanese headers correctly.
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)

def _value(v):
    return "" if not math.isfinite(float(v)) else float(v)

def export_results(parent, config, cards, coverage, volumes, progress=None):
    """Create a new, unique folder. Originals and past results are never replaced."""
    now = datetime.now(timezone(timedelta(hours=9)))
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", config.name).strip(" .")[:55] or "experiment"
    name = f"WSP95_{safe}_{now:%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}"
    parent = Path(parent)
    staging = parent / ("." + name + ".saving")
    final = parent / name
    staging.mkdir()
    try:
        cells, volrows = [], []
        for r in range(config.rows):
            for c in range(config.cols):
                v, volume = coverage[r,c], volumes[r,c]
                card = cards.get((r,c))
                state = "valid" if np.isfinite(v) else "no data"
                common = [r+1,c+1,c*config.dx,r*config.dy,config.dx*config.dy,state]
                cells.append(common+[_value(v),Path(card.path).name if card else ""])
                status = "estimated" if np.isfinite(volume) else ("undefined_zero_coverage" if np.isfinite(v) else "no data")
                volrows.append(common[:5]+[status,_value(volume),_value(volume/(config.dx*config.dy)),
                                          _value(volume/(config.dx*config.dy)*10000)])
        common_header = ["row_1based","column_1based","x_m","y_m","cell_area_m2","status"]
        _csv(staging/"coverage.csv", common_header+["coverage_percent","image_filename"], cells)
        _csv(staging/"estimated_volume.csv", common_header+["estimated_L_per_cell","estimated_L_per_m2","estimated_L_per_ha"], volrows)
        for title,grid in [("coverage_percent_matrix",coverage),("estimated_L_matrix",volumes)]:
            _csv(staging/(title+".csv"),["Y_m / X_m"]+[c*config.dx for c in range(config.cols)],
                 [[r*config.dy]+[_value(v) for v in grid[r]] for r in range(config.rows)])
        _csv(staging/"profiles.csv",["axis","position_m","valid_count","mean_coverage_percent","mean_estimated_L_per_m2"],
             [[axis,i*spacing,int(np.isfinite(coverage).sum(axis=ax)[i]),_value(_means(coverage,ax)[i]),
               _value(_means(volumes/(config.dx*config.dy),ax)[i])]
              for axis,ax,spacing in [("X",0,config.dx),("Y",1,config.dy)]
              for i in range(config.cols if ax == 0 else config.rows)])
        if progress:
            progress("ヒートマップとグラフを保存しています…")
        for kind,grid in [("coverage",coverage),("estimated_volume",volumes)]:
            mode = "coverage" if kind == "coverage" else "volume"
            for suffix,fig in [("heatmap",heatmap(config,grid,mode)),("profiles",profiles(config,grid,mode))]:
                fig.savefig(staging/f"{kind}_{suffix}.png",dpi=EXPORT_DPI,bbox_inches="tight",pad_inches=.06)
                fig.clear()
        sources, audit = staging/"sources", staging/"image_audit"
        sources.mkdir()
        audit.mkdir()
        saved_cards = {}
        exclusion_audit = []
        for (r,c),card in sorted(cards.items()):
            if progress:
                progress(f"画像と判定記録を保存しています… R{r+1} C{c+1}")
            image = checked_image(card)
            pct,crop,overlay,mask,valid = analyze_card(image,card)
            inner_pixels = int(inner_area(crop.size,card.margin).sum())
            exclusion_audit.append({'row_1based':r+1,'column_1based':c+1,
                'inner_pixels':inner_pixels,'analyzed_pixels':int(valid.sum()),
                'excluded_percent_of_inner_area':100*(inner_pixels-int(valid.sum()))/inner_pixels,
                'automatic_glare_exclusion':card.exclude_glare,'manual_regions':card.exclusion_regions})
            if card.coverage is None or abs(pct-card.coverage) > 1e-7:
                raise ValueError(f"R{r+1} C{c+1}: 画像を再解析してから保存してください。")
            stem = f"R{r+1:03d}_C{c+1:03d}"
            source = sources/(stem+Path(card.path).suffix.lower())
            shutil.copy2(card.path,source)
            digest = file_hash(source)
            if card.source_sha256 and digest != card.source_sha256:
                raise ValueError(f"R{r+1} C{c+1}: 保存中に元画像が変更されました。再登録してください。")
            crop.save(audit/(stem+"_paper.png"))
            overlay.save(audit/(stem+"_overlay.png"))
            Image.fromarray(mask.astype(np.uint8)*255).save(audit/(stem+"_droplet_mask.png"))
            Image.fromarray(valid.astype(np.uint8)*255).save(audit/(stem+"_analysis_area.png"))
            data = card.to_dict()
            data.update(path=str(source.relative_to(staging)), source_sha256=digest)
            saved_cards[r,c] = type(card)(**data)
        payload = project_payload(config,saved_cards)
        (staging/"experiment.wsp95.json").write_text(json.dumps(payload,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
        values = coverage[np.isfinite(coverage)]
        metadata = {"application":"WSP Analyzer 95", "version":VERSION, "created_jst":now.isoformat(),
                    "config":asdict(config), "paper_mm":[26,76], "valid_cells":int(values.size),
                    "no_data_cells":int(coverage.size-values.size),
                    "coverage_mean_percent":float(values.mean()) if values.size else None,
                    "coverage_cv_percent":float(values.std()/values.mean()*100) if values.size and values.mean()>0 else None,
                    "estimated_total_L":float(np.nansum(volumes)) if np.isfinite(volumes).any() else None,
                    "volume_assumption":ASSUMPTION,
                    "volume_formula":"V_i = total_L * coverage_i / sum(coverage_valid); density_i = V_i/(dx*dy)",
                    "cell_geometry":"Each paper represents a full dx*dy cell, including perimeter cells; field bounds extend half a spacing beyond outer centers.",
                    "coordinates":"Top-left paper center is (0,0); X right, Y down; rows and columns in CSV are 1-based.",
                    "heatmap_rendering":"interpolated" if config.smooth_heatmap else "cell_values",
                    "heatmap_colors":color_settings(config),
                    "coverage_heatmap_limits_percent":{"min":config.coverage_vmin,"max":config.coverage_vmax},
                    "interpolation":("Normalized bilinear visualization between valid centers; missing cell footprints stay masked; outside outer centers nearest boundary value is held."
                                     if config.smooth_heatmap else "None; each full cell uses its representative value with no interpolation; missing cells stay masked."),
                    "image_processing":"EXIF orientation; reviewed 4-corner homography to 1520x520; per-card classification method and thresholds; fractional RGB; edge exclusion.",
                    "classification_methods":{
                        "local_yellow":"Wet if positive yellow excess / locally estimated paper yellow excess <= local_threshold. Reference: 81x81 grey closing and Gaussian sigma 12 at width 1520, scaled with width; denominator floor 0.03.",
                        "yellow":"Wet if (min(R,G)-B)/max(max(R,G,B),1/255) <= yellow_threshold. Neutral/black/white pixels count as wet inside the reviewed paper area.",
                        "blue":"Wet if B-R > threshold, B>=0.8G, saturation>0.12, max(RGB)>0.08 (legacy)."},
                    "card_classification":[{"row_1based":r+1,"column_1based":c+1,
                        "mode":card.classification_mode,"threshold":(card.local_threshold if card.classification_mode=='local_yellow' else card.yellow_threshold if card.classification_mode=="yellow" else card.threshold)}
                        for (r,c),card in sorted(cards.items())],
                    "exclusions":exclusion_audit,
                    "glare_rule":"If enabled: max(RGB)>=max(0.88, median max(RGB)+0.10), saturation<=min(0.65, median saturation-0.15), R>=0.75, G>=0.70. Medians use the inner area after manual exclusion.",
                    "coverage_denominator":"Analyzed pixels after edge, optional glare, and manual exclusions. Excluded regions are unknown, never counted as dry paper.",
                    "smoothing_is_mass_conserving":False,
                    "quantitative_source":"Cell CSVs; smoothed heatmaps are visualization only, never integrated to estimate volume.",
                    "references":["https://axel.as-1.co.jp/asone/d/4-5747-01/", "https://www.ars.usda.gov/research/publications/publication/?seqNo115=337949"]}
        (staging/"metadata.json").write_text(json.dumps(metadata,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
        (staging/"お読みください.txt").write_text(
            "WSP Analyzer 95 / ファイルの説明\n\n"
            "coverage.csv: 区画ごとの被覆率(%)。\n"
            "estimated_volume.csv: 推定L/区画、L/m²、L/ha。\n"
            "coverage_percent_matrix.csv: 感水紙の配置に合わせた被覆率の一覧。\n"
            "estimated_L_matrix.csv: 感水紙の配置に合わせた推定L/区画の一覧。\n"
            "profiles.csv: X・Y方向の平均被覆率・平均推定散布量密度と有効枚数。\n"
            "coverage_heatmap.png: 被覆率のヒートマップ。\n"
            "coverage_profiles.png: 被覆率のX・Y方向グラフ。\n"
            "estimated_volume_heatmap.png: 推定散布量密度のヒートマップ。\n"
            "estimated_volume_profiles.png: 推定散布量密度のX・Y方向グラフ。\n"
            "metadata.json: 実験条件・計算方法・解析結果の集計。\n"
            "experiment.wsp95.json: アプリで再編集するための実験データ。\n"
            "sources/: 解析に使用した元画像。\n"
            "image_audit/*_paper.png: 台形補正後の感水紙画像。\n"
            "image_audit/*_overlay.png: 液滴の判定部分をピンクで示した画像。\n"
            "image_audit/*_droplet_mask.png: 液滴と判定した部分の白黒画像。\n"
            "image_audit/*_analysis_area.png: 被覆率の計算対象にした領域の白黒画像。\n",
            encoding="utf-8-sig")
        staging.rename(final)
        return final
    except Exception:
        # Retain an explicitly marked partial folder for diagnosis; never present it as complete.
        try:
            (staging/"SAVE_INCOMPLETE.txt").write_text("保存は完了していません。このフォルダを解析結果として使用しないでください。",encoding="utf-8")
        except OSError:
            pass
        raise
