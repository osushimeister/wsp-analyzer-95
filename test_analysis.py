# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Meaningful numerical and file-output regression tests. Run with unittest."""
from dataclasses import replace
import csv
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw

from analysis import (Config,Card,analyze_card,checked_image,coverage_grid,detect_paper,
                      file_hash,parse_project,project_payload,smooth_grid,volume_grid)
from outputs import export_results


def synthetic(fraction,background=True):
    """Exact rectangular stains: independent ground truth, not the classifier."""
    paper = Image.new("RGB",(760,260),(242,214,65))
    if fraction:
        ImageDraw.Draw(paper).rectangle((0,0,round(760*fraction)-1,259),fill=(33,67,155))
    if background:
        img = Image.new("RGB",(1100,600),(225,225,225))
        img.paste(paper,(170,170))
        corners = [[170,170],[929,170],[929,429],[170,429]]
        return img,corners
    return paper,[[0,0],[759,0],[759,259],[0,259]]


class ImageTests(unittest.TestCase):
    def test_known_coverage_with_background(self):
        for fraction in (0,.1,.25,.5,.8,1):
            with self.subTest(fraction=fraction):
                image,corners = synthetic(fraction)
                pct,*_ = analyze_card(image,Card("",corners,margin=0))
                self.assertAlmostEqual(pct,100*fraction,delta=.15)

    def test_auto_detection_rotated_dry_and_wet(self):
        for fraction in (0,.25,1):
            image,_ = synthetic(fraction)
            image = image.rotate(23,resample=Image.Resampling.BICUBIC,expand=True,fillcolor=(230,230,230))
            corners,method = detect_paper(image)
            self.assertEqual(method,"color_rectangle")
            pct,*_ = analyze_card(image,Card("",corners,margin=2))
            expected = max(0,min(1,(fraction-.02)/.96))*100
            self.assertAlmostEqual(pct,expected,delta=1.5)

    def test_no_paper_is_flagged(self):
        _,method = detect_paper(Image.new("RGB",(600,300),"white"))
        self.assertEqual(method,"not_found")

    def test_legacy_gray_not_stain(self):
        image = Image.new("RGB",(760,260),(45,45,45))
        pct,*_ = analyze_card(image,Card("",[[0,0],[759,0],[759,259],[0,259]],margin=0,classification_mode="blue"))
        self.assertEqual(pct,0)

    def test_crossed_corners_rejected(self):
        image,corners = synthetic(.5)
        corners[1],corners[2] = corners[2],corners[1]
        with self.assertRaises(ValueError):
            analyze_card(image,Card("",corners))

    def test_perspective_warp(self):
        # Render a known 25% paper into a trapezoid using the independent PIL
        # QUAD mapping, then recover it using the app's solved homography.
        from analysis import rectify
        paper,_ = synthetic(.25,False)
        # Forward project using explicit projective coefficients.
        # x=(u+80)/(0.0003*u+1), y=(v+50)/(0.0003*u+1).
        canvas = paper.transform((950,400),Image.Transform.PERSPECTIVE,
                                 (1,0,-80,.015,1,-51.2,-.0003,0,1.024),Image.Resampling.BICUBIC,fillcolor="white")
        # Invert the mapping exactly at the source corners.
        coeff = np.array([[1,0,-80],[.015,1,-51.2],[-.0003,0,1]])
        inverse = np.linalg.inv(coeff)
        points = []
        for x,y in [(0,0),(759,0),(759,259),(0,259)]:
            p = inverse@np.array([x,y,1.])
            points.append((p[:2]/p[2]).tolist())
        pct,*_ = analyze_card(canvas,Card("",points,margin=0))
        self.assertAlmostEqual(pct,25,delta=.3)


class SpatialTests(unittest.TestCase):
    def test_normalization_preserves_total_and_nodata(self):
        cfg = Config(rows=2,cols=3,dx=2,dy=3,liters=12)
        cov = np.array([[0,10,np.nan],[20,30,np.nan]])
        volume = volume_grid(cfg,cov)
        np.testing.assert_allclose(volume[:,:2],[[0,2],[4,6]])
        self.assertTrue(np.isnan(volume[:,2]).all())
        self.assertAlmostEqual(np.nansum(volume),12)
        self.assertEqual(np.nansum(volume/(cfg.dx*cfg.dy))*cfg.dx*cfg.dy,12)

    def test_zero_coverage_undefined_volume(self):
        cfg = Config(rows=1,cols=2)
        grid = np.array([[0,np.nan]])
        self.assertTrue(np.isnan(volume_grid(cfg,grid)).all())
        self.assertEqual(grid[0,0],0)

    def test_missing_cell_footprints_stay_missing(self):
        cfg = Config(rows=3,cols=3,dx=2,dy=4)
        grid = np.array([[0,20,40],[10,np.nan,60],[20,50,100]])
        xs,ys,result = smooth_grid(grid,cfg,101)
        xx,yy = np.meshgrid(xs,ys)
        missing = (xx>=1)&(xx<3)&(yy>=2)&(yy<6)
        self.assertTrue(np.isnan(result[missing]).all())
        self.assertGreater(np.isfinite(result).sum(),0)
        self.assertGreaterEqual(np.nanmin(result),0)
        self.assertLessEqual(np.nanmax(result),100)

    def test_linear_interpolation_matches_centers(self):
        cfg = Config(rows=1,cols=2)
        xs,ys,result = smooth_grid(np.array([[0.,100.]]),cfg,101)
        # Evaluate rows at locations inside center-to-center interval.
        middle = (xs>=0)&(xs<=1)
        np.testing.assert_allclose(result[result.shape[0]//2,middle],xs[middle]*100,atol=1e-10)

    def test_single_cell_rows_columns(self):
        for shape in [(1,1),(1,5),(5,1)]:
            cfg = Config(rows=shape[0],cols=shape[1])
            grid = np.full(shape,17.)
            _,_,out = smooth_grid(grid,cfg,41)
            np.testing.assert_allclose(out,17.)

    def test_invalid_inputs(self):
        for changes in [{"rows":0},{"cols":1.5},{"dx":0},{"dy":float("nan")},
                        {"liters":float("inf")},{"rows":100,"cols":100}]:
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                replace(Config(),**changes).validate()

    def test_grid_missing_and_zero_differ(self):
        cfg = Config(rows=1,cols=2)
        grid = coverage_grid(cfg,{(0,0):Card("",[],coverage=0)})
        self.assertEqual(grid[0,0],0)
        self.assertTrue(np.isnan(grid[0,1]))


class ExportTests(unittest.TestCase):
    def test_full_export_and_project_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cards = {}
            cfg = Config(rows=2,cols=2,dx=2,dy=3,liters=7,name="試験/特殊:名前")
            for pos,fraction in [((0,0),0),((0,1),.25),((1,0),.5)]:
                image,corners = synthetic(fraction)
                path = root/f"{pos[0]}_{pos[1]}.png"
                image.save(path)
                card = Card(str(path),corners,margin=0,source_size=list(image.size),source_sha256=file_hash(path))
                card.coverage,*_ = analyze_card(image,card)
                cards[pos] = card
            cov = coverage_grid(cfg,cards)
            vol = volume_grid(cfg,cov)
            out = export_results(root,cfg,cards,cov,vol)
            self.assertTrue((out/"coverage_heatmap.png").is_file())
            self.assertTrue((out/"estimated_volume_profiles.png").is_file())
            with (out/"estimated_volume.csv").open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(rows[-1]["status"],"no data")
            self.assertEqual(rows[-1]["estimated_L_per_cell"],"")
            self.assertEqual(rows[0]["estimated_L_per_cell"],"0.0")
            self.assertAlmostEqual(sum(float(r["estimated_L_per_cell"]) for r in rows if r["estimated_L_per_cell"]),7)
            self.assertEqual(len(list((out/"image_audit").glob("*.png"))),12)
            payload = json.loads((out/"experiment.wsp95.json").read_text(encoding="utf-8"))
            cfg2,cards2 = parse_project(payload)
            self.assertEqual(cfg,cfg2)
            for card in cards2.values():
                card.path = str(out/card.path)
                self.assertIsNotNone(checked_image(card))
            metadata = json.loads((out/"metadata.json").read_text(encoding="utf-8"))
            self.assertAlmostEqual(metadata["estimated_total_L"],7)
            self.assertEqual(metadata["no_data_cells"],1)
            # Export twice never overwrites an earlier run.
            out2 = export_results(root,cfg,cards,cov,vol)
            self.assertNotEqual(out,out2)

    def test_source_change_is_detected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"card.png"
            img,corners = synthetic(.25)
            img.save(path)
            card = Card(str(path),corners,source_size=list(img.size),source_sha256=file_hash(path))
            synthetic(.5)[0].save(path)
            with self.assertRaises(ValueError):
                checked_image(card)

    def test_duplicate_project_positions_rejected(self):
        img,corners = synthetic(.25)
        payload = project_payload(Config(),{(0,0):Card("a.png",corners,source_size=list(img.size))})
        payload["cards"].append(payload["cards"][0].copy())
        with self.assertRaises(ValueError):
            parse_project(payload)


if __name__=="__main__":
    unittest.main(verbosity=2)
