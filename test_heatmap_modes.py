# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Uninterpolated measurements, visible mode switching, and saved results agree."""
import json
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch
import zipfile

import numpy as np
from analysis import Config,parse_project,project_payload,volume_grid
from app import Application
from outputs import export_file,heatmap


class HeatmapModeTests(unittest.TestCase):
    def test_cells_preserve_values_gaps_and_geometry_in_both_metrics(self):
        cfg = Config(rows=2,cols=3,dx=2,dy=3,smooth_heatmap=False)
        data = np.array([[0.,40.,80.],[20.,np.nan,60.]])
        for kind in ("coverage","volume"):
            cells = heatmap(cfg,data,kind,numbers=False)
            smooth = heatmap(cfg,data,kind,smooth=True,numbers=False)
            try:
                a,b = cells.axes[0].images[0],smooth.axes[0].images[0]
                expected = data if kind=="coverage" else data/6
                np.testing.assert_allclose(a.get_array().filled(np.nan),expected,equal_nan=True)
                self.assertEqual(a.get_interpolation(),"nearest")
                self.assertNotEqual(b.get_array().shape,data.shape)
                self.assertEqual(a.get_extent(),b.get_extent())
                self.assertEqual(a.get_clim(),b.get_clim())
            finally:
                cells.clear()
                smooth.clear()

    def test_mode_roundtrip_legacy_default_and_validation(self):
        cfg = Config(smooth_heatmap=False)
        payload = json.loads(json.dumps(project_payload(cfg,{})))
        loaded,_ = parse_project(payload)
        self.assertFalse(loaded.smooth_heatmap)
        del payload["config"]["smooth_heatmap"]
        legacy,_ = parse_project(payload)
        self.assertTrue(legacy.smooth_heatmap)
        with self.assertRaises(ValueError):
            Config(smooth_heatmap="false").validate()

    def test_zip_uses_selected_mode_and_records_it_for_reopening(self):
        cfg = Config(rows=2,cols=2,smooth_heatmap=False)
        cov = np.array([[0.,40.],[80.,np.nan]])
        vol = volume_grid(cfg,cov)
        drawn = []
        def record(*args,**kwargs):
            fig = heatmap(*args,**kwargs)
            drawn.append(fig.axes[0].images[0].get_array().copy())
            return fig
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)/"cells.zip"
            with patch("outputs.heatmap",side_effect=record):
                export_file(target,cfg,{},cov,vol)
            with zipfile.ZipFile(target) as archive:
                meta = json.loads(archive.read("metadata.json"))
                saved,_ = parse_project(json.loads(archive.read("experiment.wsp95.json")))
            self.assertFalse(saved.smooth_heatmap)
            self.assertEqual(meta["heatmap_rendering"],"cell_values")
            self.assertTrue(meta["interpolation"].startswith("None;"))
        self.assertEqual(len(drawn),2)
        np.testing.assert_allclose(drawn[0].filled(np.nan),cov,equal_nan=True)
        np.testing.assert_allclose(drawn[1].filled(np.nan),vol,equal_nan=True)

    def test_explicit_figure_export_can_override_the_saved_mode(self):
        cfg = Config(rows=1,cols=2,smooth_heatmap=True)
        cov = np.array([[10.,90.]])
        with tempfile.TemporaryDirectory() as directory,patch("outputs.heatmap",wraps=heatmap) as draw:
            export_file(Path(directory)/"cells.svg",cfg,{},cov,cov,smooth=False)
            self.assertFalse(draw.call_args.args[3])
        self.assertTrue(cfg.smooth_heatmap)

    def test_visible_controls_switch_and_survive_navigation_and_setup(self):
        root = tk.Tk()
        root.withdraw()
        try:
            app = Application(root)
            app.config = Config(rows=2,cols=2)
            app.coverage = np.array([[0.,30.],[90.,np.nan]])
            app.volumes = volume_grid(app.config,app.coverage)
            app.show_results()
            root.update_idletasks()
            app.cell_display_button.invoke()
            self.assertFalse(app.config.smooth_heatmap)
            np.testing.assert_allclose(app.figure.axes[0].images[0].get_array().filled(np.nan),app.coverage,equal_nan=True)
            app.metric.set("volume")
            app.render_result()
            np.testing.assert_allclose(app.figure.axes[0].images[0].get_array().filled(np.nan),app.volumes,equal_nan=True)
            for view in ("profiles","table"):
                app.view.set(view)
                app.render_result()
                self.assertEqual(str(app.cell_display_button.cget("state")),"disabled")
            app.view.set("heatmap")
            app.render_result()
            self.assertEqual(str(app.cell_display_button.cget("state")),"normal")
            app.show_grid()
            app.show_results()
            self.assertFalse(app.smooth.get())
            app.show_setup()
            self.assertFalse(app.read_config().smooth_heatmap)
            app.show_results()
            app.smooth_display_button.invoke()
            self.assertTrue(app.config.smooth_heatmap)
            self.assertNotEqual(app.figure.axes[0].images[0].get_array().shape,(2,2))
        finally:
            root.destroy()


if __name__=="__main__":
    unittest.main(verbosity=2)
