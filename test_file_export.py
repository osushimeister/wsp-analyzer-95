# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Real format encodings, chosen names, atomic saves, and complete ZIP contents."""
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
from PIL import Image
from analysis import Card,Config,analyze_card,coverage_grid,file_hash,volume_grid
from outputs import EXPORT_DPI,DATA_TYPES,FIGURE_TYPES,export_file,figure_image,heatmap,profiles,resolve_save_path
from test_analysis import synthetic


class FileExportTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.folder = Path(self.temporary.name)
        self.cfg = Config(rows=2,cols=2,dx=2,dy=3,liters=7)
        self.cov = np.array([[0.,25.],[50.,np.nan]])
        self.vol = volume_grid(self.cfg,self.cov)

    def tearDown(self):
        self.temporary.cleanup()

    def test_real_raster_formats_and_chosen_name(self):
        for extension,format_name in [("png","PNG"),("jpg","JPEG"),("JPEG","JPEG"),("tif","TIFF"),("tiff","TIFF")]:
            with self.subTest(extension=extension):
                dest = self.folder/f"任意の名前.{extension}"
                self.assertEqual(export_file(dest,self.cfg,{},self.cov,self.vol),dest)
                with Image.open(dest) as image:
                    self.assertEqual(image.format,format_name)
                    self.assertGreater(image.width,500)
                    if extension=="png":
                        self.assertAlmostEqual(image.info["dpi"][0],EXPORT_DPI,delta=.1)
                        self.assertAlmostEqual(image.info["dpi"][1],EXPORT_DPI,delta=.1)
                self.assertFalse(list(self.folder.glob("*.saving")))

    def test_actual_vector_formats(self):
        dest = self.folder/"方向別.pdf"
        export_file(dest,self.cfg,{},self.cov,self.vol,kind="volume",view="profiles")
        self.assertTrue(dest.read_bytes().startswith(b"%PDF-"))
        dest = self.folder/"被覆率.svg"
        export_file(dest,self.cfg,{},self.cov,self.vol)
        self.assertEqual(ET.parse(dest).getroot().tag,"{http://www.w3.org/2000/svg}svg")

    def test_csv_and_tsv_preserve_zeros_nodata_and_total(self):
        for extension,delimiter in [("csv",","),("tsv","\t")]:
            for kind in ("coverage","volume"):
                dest = self.folder/f"{kind}.{extension}"
                export_file(dest,self.cfg,{},self.cov,self.vol,kind=kind,view="table")
                with dest.open(encoding="utf-8-sig",newline="") as f:
                    rows = list(csv.DictReader(f,delimiter=delimiter))
                self.assertEqual(len(rows),4)
                self.assertEqual(rows[-1]["status"],"no data")
                key = "coverage_percent" if kind=="coverage" else "estimated_L_per_cell"
                self.assertEqual(rows[0][key],"0.0")
                self.assertEqual(rows[-1][key],"")
                if kind=="volume":
                    self.assertAlmostEqual(sum(float(r[key]) for r in rows if r[key]),7)

    def test_zip_contains_reusable_project_and_both_distributions(self):
        cfg = Config(rows=1,cols=2,liters=9,figure_titles={"coverage_heatmap":"", "volume_profiles":"散布試験のタイトル"})
        image,corners = synthetic(.25)
        path = self.folder/"original.png"
        image.save(path)
        card = Card(str(path),corners,margin=0,source_size=list(image.size),source_sha256=file_hash(path))
        card.coverage,*_ = analyze_card(image,card)
        cards = {(0,0):card}
        cov = coverage_grid(cfg,cards)
        dest = self.folder/"結果一式.zip"
        export_file(dest,cfg,cards,cov,volume_grid(cfg,cov))
        with zipfile.ZipFile(dest) as archive:
            self.assertIsNone(archive.testzip())
            for expected in ["coverage_heatmap.png","estimated_volume_heatmap.png","coverage_profiles.png",
                             "estimated_volume_profiles.png","coverage.csv","estimated_volume.csv","metadata.json"]:
                self.assertIn(expected,archive.namelist())
            payload = json.loads(archive.read("experiment.wsp95.json"))
            self.assertEqual(payload["config"]["figure_titles"],cfg.figure_titles)
            self.assertIn(payload["cards"][0]["path"].replace("\\","/"),archive.namelist())
            rows = list(csv.DictReader(io.StringIO(archive.read("estimated_volume.csv").decode("utf-8-sig"))))
            self.assertEqual(rows[-1]["status"],"no data")
            self.assertAlmostEqual(float(rows[0]["estimated_L_per_cell"]),9)
            explanation = archive.read("お読みください.txt").decode("utf-8-sig")
            lines = explanation.splitlines()
            self.assertEqual(lines[0],"WSP Analyzer 95 / ファイルの説明")
            self.assertTrue(all(": " in line for line in lines[1:] if line))
            self.assertIn("coverage.csv: 区画ごとの被覆率(%)。",lines)
            self.assertIn("estimated_volume.csv: 推定L/区画、L/m²、L/ha。",lines)
            for name in archive.namelist():
                if "/" not in name and name!="お読みください.txt":
                    self.assertTrue(any(line.startswith(name+": ") for line in lines),name)

    def test_picture_and_data_dialog_formats_are_separate(self):
        self.assertEqual(resolve_save_path("図",formats=FIGURE_TYPES),Path("図.png"))
        self.assertEqual(resolve_save_path("図","PDF",formats=FIGURE_TYPES),Path("図.pdf"))
        self.assertEqual(resolve_save_path("全データ",formats=DATA_TYPES),Path("全データ.zip"))
        for name,formats in [("図.zip",FIGURE_TYPES),("図.csv",FIGURE_TYPES),("全データ.png",DATA_TYPES)]:
            with self.subTest(name=name),self.assertRaises(ValueError):
                resolve_save_path(name,formats=formats)

    def test_exported_plots_have_no_footer_or_large_empty_left_margin(self):
        for kind in ("coverage","volume"):
            grid = self.cov if kind=="coverage" else self.vol
            for make in (heatmap,profiles):
                with self.subTest(kind=kind,make=make.__name__):
                    fig = make(self.cfg,grid,kind)
                    try:
                        texts = " ".join(t.get_text() for t in fig.texts)
                        self.assertNotIn("隣接有効区画",texts)
                        self.assertNotIn("補間",texts)
                        image = figure_image(fig)
                        nonwhite = np.any(np.asarray(image)<240,axis=2)
                        _,xx = np.nonzero(nonwhite)
                        self.assertLess(xx.min(),20)
                        self.assertLess(image.width-1-xx.max(),20)
                    finally:
                        fig.clear()

    def test_extension_inference_and_explicit_override(self):
        self.assertEqual(resolve_save_path("図","PNG画像"),Path("図.png"))
        self.assertEqual(resolve_save_path("図.pdf","PNG画像"),Path("図.pdf"))
        self.assertEqual(resolve_save_path("図","解析結果一式 (ZIP)"),Path("図.zip"))
        self.assertEqual(resolve_save_path("実験","JSON",project=True),Path("実験.json"))
        self.assertEqual(resolve_save_path("実験","WSP95 実験ファイル",project=True),Path("実験.wsp95.json"))
        self.assertEqual(resolve_save_path("実験.json",project=True),Path("実験.json"))
        with self.assertRaises(ValueError):
            resolve_save_path("結果.exe")
        with self.assertRaises(ValueError):
            resolve_save_path("実験.csv",project=True)

    def test_failed_save_preserves_existing_file(self):
        dest = self.folder/"previous.png"
        dest.write_bytes(b"original result")
        fig = Mock()
        def fail(path,**kw):
            Path(path).write_bytes(b"partial output")
            raise OSError("simulated disk failure")
        fig.savefig.side_effect = fail
        with patch("outputs.heatmap",return_value=fig),self.assertRaises(OSError):
            export_file(dest,self.cfg,{},self.cov,self.vol)
        self.assertEqual(dest.read_bytes(),b"original result")
        self.assertFalse(list(self.folder.glob("*.saving")))

    def test_table_cannot_silently_save_an_unrelated_picture(self):
        dest = self.folder/"table.png"
        with self.assertRaises(ValueError):
            export_file(dest,self.cfg,{},self.cov,self.vol,view="table")
        self.assertFalse(dest.exists())


if __name__=="__main__":
    unittest.main(verbosity=2)
