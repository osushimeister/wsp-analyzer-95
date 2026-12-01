# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Custom, blank and legacy figure titles survive display, export and reload."""
import json
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

import numpy as np
from analysis import Config,parse_project,project_payload,volume_grid
from outputs import export_file,figure_image,figure_title,heatmap,profiles
from app import Application


class FigureTitleTests(unittest.TestCase):
    def test_blank_title_never_falls_back_to_experiment_or_default(self):
        grid = np.array([[10.,20.],[30.,40.]])
        cfg = Config(rows=2,cols=2,figure_titles={
            "coverage_heatmap":"", "coverage_profiles":"", "volume_heatmap":"  ", "volume_profiles":"\n"})
        for kind in ("coverage","volume"):
            for view,make in [("heatmap",heatmap),("profiles",profiles)]:
                with self.subTest(kind=kind,view=view):
                    self.assertEqual(figure_title(cfg,kind,view),"")
                    fig = make(cfg,grid,kind)
                    try:
                        if view=="heatmap":
                            self.assertEqual(fig.axes[0].get_title(),"")
                        else:
                            self.assertFalse(fig.texts)
                        self.assertGreater(figure_image(fig).width,100)
                    finally:
                        fig.clear()

    def test_title_is_literal_and_only_replaces_the_selected_figure(self):
        title = "任意の図タイトル $text$\n2行目"
        cfg = Config(rows=2,cols=2,figure_titles={"coverage_heatmap":title})
        cov = np.array([[10.,20.],[30.,40.]])
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)/"custom.svg"
            export_file(target,cfg,{},cov,volume_grid(cfg,cov))
            svg = target.read_text(encoding="utf-8")
            self.assertIn("任意の図タイトル $text$",svg)
            self.assertIn("2行目",svg)
            self.assertNotIn("被覆率分布",svg)
        self.assertEqual(figure_title(cfg,"coverage","profiles"),cfg.name)
        self.assertIn("散布量分布",figure_title(cfg,"volume","heatmap"))

    def test_title_settings_roundtrip_and_old_projects_remain_readable(self):
        cfg = Config(figure_titles={"coverage_heatmap":"", "volume_profiles":"自由なタイトル"})
        payload = json.loads(json.dumps(project_payload(cfg,{}),ensure_ascii=False))
        loaded,_ = parse_project(payload)
        self.assertEqual(loaded.figure_titles,cfg.figure_titles)
        self.assertEqual(figure_title(loaded),"")
        del payload["config"]["figure_titles"]
        legacy,_ = parse_project(payload)
        self.assertIn("被覆率分布",figure_title(legacy))


class TitleEditorTests(unittest.TestCase):
    def make_app(self):
        root = tk.Tk()
        app = Application(root)
        app.config = Config(rows=2,cols=2)
        app.coverage = np.array([[10.,20.],[30.,40.]])
        app.volumes = volume_grid(app.config,app.coverage)
        app.show_results()
        root.update()
        return root,app

    def test_switching_titles_blank_reset_and_setup_preservation(self):
        root,app = self.make_app()
        try:
            app.figure_title_text.delete("1.0","end")
            app.figure_title_text.insert("1.0","入力したタイトル")
            # Switching tabs must commit the previous figure's draft.
            app.metric.set("volume")
            app.render_result()
            self.assertEqual(app.config.figure_titles["coverage_heatmap"],"入力したタイトル")
            app.metric.set("coverage")
            app.render_result()
            self.assertEqual(app.figure.axes[0].get_title(),"入力したタイトル")
            app.figure_title_text.delete("1.0","end")
            app.apply_figure_title()
            self.assertEqual(app.config.figure_titles["coverage_heatmap"],"")
            self.assertEqual(app.figure.axes[0].get_title(),"")
            app.show_setup()
            self.assertEqual(app.read_config().figure_titles["coverage_heatmap"],"")
            app.show_results()
            self.assertEqual(app.figure.axes[0].get_title(),"")
            app.reset_figure_title()
            self.assertNotIn("coverage_heatmap",app.config.figure_titles)
            self.assertIn("被覆率分布",app.figure.axes[0].get_title())
        finally:
            root.destroy()

    def test_saving_a_blank_draft_without_applying_exports_no_title(self):
        root,app = self.make_app()
        try:
            app.figure_title_text.delete("1.0","end")
            with tempfile.TemporaryDirectory() as directory:
                target = Path(directory)/"without_title.svg"
                with patch.object(app,"choose_save_path",return_value=target), \
                     patch.object(app,"begin_work",side_effect=lambda text,work,done:done(work())), \
                     patch("app.messagebox.showinfo"):
                    app.save_figure()
                self.assertEqual(app.figure.axes[0].get_title(),"")
                svg = target.read_text(encoding="utf-8")
                self.assertNotIn(app.config.name,svg)
                self.assertNotIn("被覆率分布",svg)
                project = Path(directory)/"experiment.json"
                with patch.object(app,"choose_save_path",return_value=project):
                    self.assertTrue(app.save_project())
                loaded,_ = parse_project(json.loads(project.read_text(encoding="utf-8")))
                self.assertEqual(loaded.figure_titles["coverage_heatmap"],"")
        finally:
            root.destroy()


if __name__=="__main__":
    unittest.main(verbosity=2)
