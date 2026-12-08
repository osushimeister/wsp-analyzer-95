# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Widget-construction smoke tests; no interaction with other applications."""
import json
import sys
import tempfile
from pathlib import Path
import tkinter as tk
import unittest
from unittest.mock import patch
import numpy as np
from app import Application,CardEditor
from analysis import Config,parse_project,coverage_grid,volume_grid
from outputs import DATA_TYPES,FIGURE_TYPES


class WidgetTests(unittest.TestCase):
    def test_save_figure_uses_only_the_selected_graph_and_settings(self):
        root = tk.Tk()
        try:
            app = Application(root)
            app.config = Config(rows=2,cols=2)
            app.coverage = np.array([[0.,10.],[20.,30.]])
            app.volumes = volume_grid(app.config,app.coverage)
            app.show_results()
            root.update()
            app.metric.set("volume")
            app.view.set("profiles")
            app.smooth.set(False)
            app.numbers.set(False)
            app.render_result()
            def immediately(text,work,done):
                done(work())
            with tempfile.TemporaryDirectory() as directory:
                target = Path(directory)/"選んだ図.svg"
                with patch.object(app,"choose_save_path",return_value=target) as chooser, \
                     patch.object(app,"begin_work",side_effect=immediately), \
                     patch("app.messagebox.showinfo"):
                    app.save_figure()
                self.assertEqual(chooser.call_args.args[2],FIGURE_TYPES)
                self.assertEqual([p.name for p in Path(directory).iterdir()],[target.name])
                svg = target.read_text(encoding="utf-8")
                self.assertIn("(a) $x$方向",svg)
                self.assertIn("平均推定散布量密度",svg)
                self.assertNotIn("被覆率分布",svg)
                self.assertNotIn("有効な感水紙の区画代表値を平均",svg)
        finally:
            root.destroy()

    def test_save_all_is_available_from_table_and_uses_zip(self):
        root = tk.Tk()
        try:
            app = Application(root)
            app.config = Config(rows=1,cols=1)
            app.coverage = np.array([[25.]])
            app.volumes = volume_grid(app.config,app.coverage)
            app.show_results()
            app.view.set("table")
            app.render_result()
            root.update()
            self.assertEqual(str(app.figure_save_button.cget("state")),"disabled")
            with patch.object(app,"choose_save_path",return_value=Path("all.zip")) as chooser,patch.object(app,"begin_work") as worker:
                app.save_results()
                self.assertEqual(chooser.call_args.args[2],DATA_TYPES)
                self.assertEqual(worker.call_count,1)
            with patch("app.messagebox.showinfo"),patch.object(app,"choose_save_path") as chooser:
                app.save_figure()
                chooser.assert_not_called()
        finally:
            root.destroy()

    def test_project_save_accepts_json_name_and_cancel_preserves_previous(self):
        root = tk.Tk()
        try:
            app = Application(root)
            root.update()
            with tempfile.TemporaryDirectory() as directory:
                target = Path(directory)/"任意の実験名"
                def pick(**kwargs):
                    kwargs["typevariable"].set("JSON")
                    return str(target)
                with patch("app.filedialog.asksaveasfilename",side_effect=pick):
                    self.assertTrue(app.save_project())
                saved = target.with_suffix(".json")
                self.assertTrue(saved.is_file())
                config,cards = parse_project(json.loads(saved.read_text(encoding="utf-8")))
                self.assertEqual(config,app.config)
                self.assertEqual(cards,{})
                with patch("app.filedialog.asksaveasfilename",return_value=""):
                    self.assertFalse(app.save_project_as())
                self.assertEqual(app.project_path,saved.resolve())
        finally:
            root.destroy()

    def test_automatic_extension_does_not_overwrite_without_confirmation(self):
        root = tk.Tk()
        try:
            app = Application(root)
            root.update()
            with tempfile.TemporaryDirectory() as directory:
                target = Path(directory)/"既存の結果.csv"
                target.write_text("keep this",encoding="utf-8")
                def pick(**kwargs):
                    kwargs["typevariable"].set("CSVデータ")
                    return str(target.with_suffix(""))
                with patch("app.filedialog.asksaveasfilename",side_effect=pick),patch("app.messagebox.askyesno",return_value=False):
                    self.assertIsNone(app.choose_save_path("保存","result",[("CSVデータ","*.csv")]))
                self.assertEqual(target.read_text(encoding="utf-8"),"keep this")
        finally:
            root.destroy()

    def test_all_screens_and_editor_construct(self):
        root = tk.Tk()
        try:
            app = Application(root)
            root.update()
            self.assertEqual(app.page,0)
            self.assertFalse(root.overrideredirect())
            self.assertEqual(root.resizable(),(1,1))
            path = Path(__file__).resolve().parent/"demo"/"demo.wsp95.json"
            cfg,cards = parse_project(json.loads(path.read_text(encoding="utf-8")))
            for card in cards.values():
                card.path = str(path.parent/card.path)
            app.config,app.cards = cfg,cards
            app.show_grid()
            root.update()
            editor = CardEditor(app,(0,0),cards[0,0].path,cards[0,0])
            root.update()
            self.assertTrue(editor.winfo_ismapped())
            self.assertFalse(editor.overrideredirect())
            self.assertEqual(str(editor.transient()),str(root))
            self.assertTrue(editor.preview())
            self.assertAlmostEqual(editor.card.coverage,cards[0,0].coverage,places=7)
            editor.destroy()
            app.coverage = coverage_grid(cfg,cards)
            app.volumes = volume_grid(cfg,app.coverage)
            app.show_results()
            root.update()
            for metric in ("coverage","volume"):
                app.metric.set(metric)
                for view in ("heatmap","profiles","table"):
                    app.view.set(view)
                    app.render_result()
                    root.update()
                    self.assertTrue(app.result_frame.winfo_children())
        finally:
            root.destroy()

    @unittest.skipUnless(sys.platform=="win32","Windows window-manager behavior")
    def test_native_minimize_maximize_restore_and_resize(self):
        root = tk.Tk()
        try:
            Application(root)
            root.update()
            # Fit the hosted Windows desktop as well as larger local displays.
            width = max(980,min(1120,root.winfo_screenwidth()-60))
            height = max(700,min(780,root.winfo_screenheight()-80))
            root.geometry(f"{width}x{height}+0+0")
            root.update()
            self.assertEqual(root.winfo_width(),width)
            root.state("zoomed")
            root.update()
            self.assertEqual(root.state(),"zoomed")
            root.state("normal")
            root.update()
            self.assertEqual(root.state(),"normal")
            root.iconify()
            root.update()
            self.assertEqual(root.state(),"iconic")
            root.deiconify()
            root.update()
            self.assertEqual(root.state(),"normal")
            self.assertFalse(root.overrideredirect())
            self.assertEqual(root.winfo_width(),width)
        finally:
            root.destroy()


if __name__=="__main__":
    unittest.main(verbosity=2)
