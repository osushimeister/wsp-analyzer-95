# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Image analysis and spatial models, independent of the desktop interface."""
from __future__ import annotations
from dataclasses import asdict, dataclass, field
import hashlib
import math
import numpy as np
from PIL import Image, ImageOps, ImageDraw
from scipy import ndimage
from scipy.spatial import ConvexHull, QhullError

VERSION = "1.0.8"
ASSUMPTION = (
    "被覆率に比例して総散布量を有効区画に配分した推定値。"
    "全散布量が有効区画内に到達し、被覆率と付着量が比例すると仮定する。"
    "実際の付着液量の測定値ではない。未入力区画と区域外への飛散・損失は推定しない。"
)

@dataclass
class Config:
    rows: int = 5
    cols: int = 7
    dy: float = 1.0
    dx: float = 1.0
    liters: float = 10.0
    name: str = "散布実験 01"
    # Missing keys use the standard title; an explicit empty string hides it.
    figure_titles: dict[str,str] = field(default_factory=dict)
    smooth_heatmap: bool = True
    heatmap_color_mode: str = "colormap"
    heatmap_colormap: str = "cividis"
    heatmap_color_min: str = "#00224e"
    heatmap_color_max: str = "#fee838"
    figure_text: dict = field(default_factory=dict)
    coverage_vmin: float = 0.0
    coverage_vmax: float = 100.0

    def validate(self):
        from heatmap_colors import validate_colors,coverage_limits
        validate_colors(self)
        coverage_limits(self)
        from figure_text import validate_figure_text
        validate_figure_text(self.figure_text)
        if type(self.smooth_heatmap) is not bool:
            raise ValueError("ヒートマップの表示方式の設定が不正です。")
        title_keys = {"coverage_heatmap","coverage_profiles","volume_heatmap","volume_profiles"}
        if not isinstance(self.figure_titles,dict) or any(
                key not in title_keys or not isinstance(value,str) for key,value in self.figure_titles.items()):
            raise ValueError("図のタイトルの設定が不正です。タイトルは文字列で指定してください。")
        if type(self.rows) is not int or type(self.cols) is not int:
            raise ValueError("縦・横の枚数は整数で入力してください。")
        if not (1 <= self.rows <= 100 and 1 <= self.cols <= 100):
            raise ValueError("縦・横の枚数は1～100枚で指定してください。")
        if self.rows * self.cols > 2500:
            raise ValueError("合計枚数は2,500枚以下にしてください。")
        if not all(math.isfinite(v) and 0 < v <= 1e9 for v in (self.dx, self.dy, self.liters)):
            raise ValueError("配置間隔と散布量は0より大きい有限の数値で入力してください（上限10億）。")

@dataclass
class Card:
    path: str
    corners: list[list[float]]
    threshold: float = 0.02
    margin: float = 2.0
    coverage: float | None = None
    source_size: list[int] = field(default_factory=list)
    detection: str = "manual"
    confirmed: bool = True
    source_sha256: str = ""
    classification_mode: str = "yellow"
    yellow_threshold: float = 0.15
    local_threshold: float = 0.65
    exclude_glare: bool = False
    exclusion_regions: list[list[float]] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)

def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def checked_image(card):
    if card.source_sha256 and file_hash(card.path) != card.source_sha256:
        raise ValueError("登録後に画像ファイルが変更されています。画像を再登録してください。")
    image = load_image(card.path)
    if card.source_size and list(image.size) != card.source_size:
        raise ValueError("元画像のサイズが変わっています。画像を再登録してください。")
    return image

def load_image(path):
    with Image.open(path) as src:
        image = ImageOps.exif_transpose(src)
        if image.width * image.height > 80_000_000:
            raise ValueError("画像が大きすぎます。8,000万画素以下に縮小してください。")
        if "A" in image.getbands():
            base = Image.new("RGBA", image.size, "white")
            image = Image.alpha_composite(base, image.convert("RGBA"))
        return image.convert("RGB").copy()

def _color_properties(rgb):
    a = np.asarray(rgb, dtype=np.float32) / 255
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    hi, lo = a.max(axis=-1), a.min(axis=-1)
    sat = (hi - lo) / np.maximum(hi, 1 / 255)
    yellow = (r > b + .12) & (g > b + .10) & (r > .28) & (g > .24)
    blue = (b > r + .015) & (b >= g * .80) & (sat > .12) & (hi > .08)
    return a, yellow, blue

def default_corners(image):
    w, h = image.size
    return [[w*.08, h*.08], [w*.92, h*.08], [w*.92, h*.92], [w*.08, h*.92]]

def detect_paper(image):
    """Propose a minimum-area rectangle around a paper-colored component.
    All proposals require visual review. Perspective is corrected after the
    operator adjusts the four corners; no background classifier is universal.
    """
    small = image.copy()
    small.thumbnail((1000, 1000))
    _, yellow, blue = _color_properties(small)
    mask = ndimage.binary_fill_holes(ndimage.binary_closing(yellow | blue, iterations=3))
    labels, _ = ndimage.label(mask)
    sizes = np.bincount(labels.ravel())
    if len(sizes) < 2:
        return default_corners(image), "not_found"
    best = None
    for label in np.argsort(sizes[1:])[-12:] + 1:
        if sizes[label] < max(120, small.width * small.height * .003):
            continue
        yy, xx = np.nonzero(labels == label)
        pts = np.column_stack([xx, yy])
        try:
            hull = pts[ConvexHull(pts).vertices]
        except QhullError:
            continue
        edges = np.diff(np.vstack([hull, hull[:1]]), axis=0)
        angles = np.unique(np.arctan2(edges[:, 1], edges[:, 0]) % (np.pi / 2))
        bbox = None
        for angle in angles:
            c, s = np.cos(angle), np.sin(angle)
            rot = np.array([[c, -s], [s, c]])
            q = hull @ rot
            lo, hi = q.min(0), q.max(0)
            area = np.prod(hi - lo)
            if bbox is None or area < bbox[0]:
                bbox = area, lo, hi, rot
        area, lo, hi, rot = bbox
        sides = hi - lo
        if min(sides) < 8:
            continue
        ratio = max(sides) / min(sides)
        if not 1.45 < ratio < 5.2:
            continue
        score = sizes[label] * math.exp(-abs(math.log(ratio / (76 / 26))))
        if best is None or score > best[0]:
            rect = np.array([[lo[0], lo[1]], [hi[0], lo[1]], [hi[0], hi[1]], [lo[0], hi[1]]]) @ rot.T
            if sides[1] > sides[0]:
                rect = np.roll(rect, -1, axis=0)
            rect *= [image.width / small.width, image.height / small.height]
            rect[:, 0] = np.clip(rect[:, 0], 0, image.width - 1)
            rect[:, 1] = np.clip(rect[:, 1], 0, image.height - 1)
            best = score, rect
    return (best[1].tolist(), "color_rectangle") if best else (default_corners(image), "not_found")

def validate_corners(corners, size):
    p = np.asarray(corners, dtype=float)
    if p.shape != (4, 2) or not np.isfinite(p).all():
        raise ValueError("紙の四隅を4点指定してください。")
    if (p < 0).any() or (p[:, 0] > size[0]-1).any() or (p[:, 1] > size[1]-1).any():
        raise ValueError("四隅は画像の内側に指定してください。")
    e = np.roll(p, -1, axis=0) - p
    cross = e[:, 0]*np.roll(e, -1, axis=0)[:, 1] - e[:, 1]*np.roll(e, -1, axis=0)[:, 0]
    area = abs(np.sum(p[:, 0]*np.roll(p[:, 1], -1) - p[:, 1]*np.roll(p[:, 0], -1))) / 2
    if not ((cross > 0).all() or (cross < 0).all()) or area < 100:
        raise ValueError("四隅を紙の外周に沿った順序で指定してください。交差や極端に小さい領域は使えません。")
    return p

def rectify(image, corners, width=1520):
    """Projective transform, preserving the 76:26 paper aspect ratio."""
    src = validate_corners(corners, image.size)
    height = round(width * 26 / 76)
    dst = [(0, 0), (width-1, 0), (width-1, height-1), (0, height-1)]
    a, b = [], []
    for (u, v), (x, y) in zip(dst, src):
        a.extend([[u,v,1,0,0,0,-x*u,-x*v], [0,0,0,u,v,1,-y*u,-y*v]])
        b.extend([x, y])
    try:
        coeff = np.linalg.solve(np.asarray(a), np.asarray(b))
    except np.linalg.LinAlgError as exc:
        raise ValueError("四隅の位置を確認してください。") from exc
    return image.transform((width, height), Image.Transform.PERSPECTIVE, coeff, Image.Resampling.BICUBIC)

def validate_classification(card):
    if card.classification_mode not in ("yellow", "blue", "local_yellow"):
        raise ValueError("液滴判定方式が不正です。")
    if not math.isfinite(card.threshold) or not -.3 <= card.threshold <= .4:
        raise ValueError("液滴判定しきい値は-0.30～0.40にしてください。")
    if not math.isfinite(card.yellow_threshold) or not 0 <= card.yellow_threshold <= 1:
        raise ValueError("黄色の判定しきい値は0～1にしてください。")
    if not math.isfinite(card.local_threshold) or not 0 <= card.local_threshold <= 1:
        raise ValueError("濃淡補正のしきい値は0～1にしてください。")
    if type(card.exclude_glare) is not bool:
        raise ValueError("光沢除外の設定が不正です。")
    if not isinstance(card.exclusion_regions,list):
        raise ValueError("手動除外範囲の設定が不正です。")
    for region in card.exclusion_regions:
        try:
            x0,y0,x1,y1 = region
            good = all(math.isfinite(v) for v in region) and 0<=x0<x1<=1 and 0<=y0<y1<=1
        except (TypeError,ValueError):
            good = False
        if not good:
            raise ValueError("手動除外範囲は画像内の長方形で指定してください。")


def inner_area(size,margin):
    w,h = size
    mx,my = round(w*margin/100),round(h*margin/100)
    valid = np.zeros((h,w),dtype=bool)
    valid[my:h-my or None,mx:w-mx or None] = True
    return valid


def analyze_card(image, card, width=1520):
    validate_classification(card)
    if not math.isfinite(card.margin) or not 0 <= card.margin <= 15:
        raise ValueError("縁の除外率は0～15%にしてください。")
    crop = rectify(image, card.corners, width)
    a = np.asarray(crop, dtype=np.float32) / 255
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    hi,lo = a.max(-1),a.min(-1)
    sat = (hi-lo)/np.maximum(hi,1/255)
    if card.classification_mode == "local_yellow":
        strength = np.maximum(np.minimum(r,g)-b,0)
        window = max(3,round(crop.width*81/1520)) | 1
        reference = ndimage.grey_closing(strength,size=(window,window),mode="nearest")
        reference = ndimage.gaussian_filter(reference,sigma=max(.5,crop.width*12/1520),mode="nearest")
        mask = strength/np.maximum(reference,.03) <= card.local_threshold
    elif card.classification_mode == "yellow":
        # Normalized yellow excess stays stable under uniform dimming. A
        # neutral or black pixel has zero excess and is counted as wet.
        yellow_score = (np.minimum(r,g)-b) / np.maximum(a.max(-1),1/255)
        mask = yellow_score <= card.yellow_threshold
    else:
        mask = ((b-r) > card.threshold) & (b >= g*.80) & (sat > .12) & (a.max(-1) > .08)
    inner = inner_area(crop.size,card.margin)
    valid = inner.copy()
    if card.exclusion_regions:
        manual = Image.new('L',image.size,0)
        draw = ImageDraw.Draw(manual)
        for x0,y0,x1,y1 in card.exclusion_regions:
            draw.rectangle((round(x0*(image.width-1)),round(y0*(image.height-1)),
                            round(x1*(image.width-1)),round(y1*(image.height-1))),fill=255)
        valid &= np.asarray(rectify(manual,card.corners,width)) < 128
    if card.exclude_glare and valid.any():
        bright_limit = max(.88,float(np.median(hi[valid]))+.10)
        sat_limit = min(.65,float(np.median(sat[valid]))-.15)
        glare = (hi>=bright_limit)&(sat<=sat_limit)&(r>=.75)&(g>=.70)
        valid &= ~glare
    if not valid.any():
        raise ValueError("除外後に解析可能な領域がありません。四隅・手動除外・光沢除外を確認してください。")
    coverage = 100 * np.count_nonzero(mask & valid) / np.count_nonzero(valid)
    overlay = np.asarray(crop).copy()
    overlay[mask & valid] = [255, 0, 160]
    overlay[inner & ~valid] = [0,210,255]
    overlay[~inner] = (overlay[~inner].astype(float)*.35).astype(np.uint8)
    return float(coverage), crop, Image.fromarray(overlay), mask & valid, valid

def coverage_grid(config, cards):
    config.validate()
    grid = np.full((config.rows, config.cols), np.nan)
    for (r, c), card in cards.items():
        if not (0 <= r < config.rows and 0 <= c < config.cols):
            raise ValueError("画像の区画番号が配置範囲を超えています。")
        if card.coverage is not None:
            if not math.isfinite(card.coverage) or not 0 <= card.coverage <= 100:
                raise ValueError("被覆率は0～100%の有限値である必要があります。")
            grid[r, c] = card.coverage
    return grid

def volume_grid(config, coverage):
    """L per equal-area cell; missing cells remain NaN, never zero."""
    coverage = np.asarray(coverage, dtype=float)
    total = float(np.nansum(coverage))
    if not np.isfinite(coverage).any() or total <= 0:
        return np.full_like(coverage, np.nan)
    return np.where(np.isfinite(coverage), coverage / total * config.liters, np.nan)

def smooth_grid(grid, config, resolution=240):
    """Normalized bilinear interpolation; each missing cell stays fully blank.
    Quantitative CSVs always contain measured cells, not interpolated pixels.
    """
    rows, cols = grid.shape
    width = max(cols, min(600, round(resolution*max(1, cols/max(rows, 1))**.5)))
    height = max(rows, min(600, round(resolution*max(1, rows/max(cols, 1))**.5)))
    xs, ys = np.linspace(-.5, cols-.5, width), np.linspace(-.5, rows-.5, height)
    x, y = np.meshgrid(xs, ys)
    valid = np.isfinite(grid)
    coordinates = np.array([np.clip(y, 0, rows-1), np.clip(x, 0, cols-1)])
    weights = ndimage.map_coordinates(valid.astype(float), coordinates, order=1, mode="nearest")
    values = ndimage.map_coordinates(np.nan_to_num(grid), coordinates, order=1, mode="nearest")
    ri = np.clip(np.floor(y+.5).astype(int), 0, rows-1)
    ci = np.clip(np.floor(x+.5).astype(int), 0, cols-1)
    out = np.divide(values, weights, out=np.full_like(values, np.nan), where=weights > 1e-12)
    out[~valid[ri, ci]] = np.nan
    return xs*config.dx, ys*config.dy, out

def project_payload(config, cards):
    return {"format":"WSP95", "version":VERSION, "config":asdict(config),
            "cards":[{"row":r,"col":c, **card.to_dict()} for (r,c),card in sorted(cards.items())]}

def parse_project(payload):
    if payload.get("format") != "WSP95":
        raise ValueError("WSP95形式の実験ファイルではありません。")
    config = Config(**payload["config"])
    config.validate()
    cards = {}
    for item in payload.get("cards", []):
        data = dict(item)
        row, col = data.pop("row"), data.pop("col")
        if type(row) is not int or type(col) is not int or not (0 <= row < config.rows and 0 <= col < config.cols):
            raise ValueError("実験ファイルの区画番号が不正です。")
        if (row, col) in cards:
            raise ValueError("実験ファイルに重複した区画があります。")
        # Old projects have blue thresholds and cached coverages: retain
        # their original method until the operator explicitly changes it.
        data.setdefault("classification_mode", "blue")
        card = Card(**data)
        if len(card.source_size) != 2:
            raise ValueError("元画像サイズが記録されていません。")
        validate_corners(card.corners, card.source_size)
        validate_classification(card)
        if not math.isfinite(card.margin) or not 0 <= card.margin <= 15:
            raise ValueError("縁の除外率が不正です。")
        cards[row, col] = card
    coverage_grid(config, cards)
    return config, cards
