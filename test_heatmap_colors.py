# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Palette editing must agree with the saved image, project, and default colors."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch
import zipfile
import numpy as np
from PIL import Image
import matplotlib
from matplotlib.colors import to_hex
from analysis import Config,parse_project,project_payload,volume_grid
from app import Application
from color_dialog import HeatmapColorDialog
from heatmap_colors import DEFAULT_COLORS,color_settings,heatmap_colormap
from outputs import export_file,heatmap


class HeatmapColorTests(unittest.TestCase):
    def test_default_is_the_existing_cividis_and_named_maps_preserve_values(self):
        cfg = Config(rows=2,cols=2)
        samples = np.linspace(0,1,256)
        np.testing.assert_array_equal(heatmap_colormap(cfg)(samples),matplotlib.colormaps['cividis'](samples))
        data = np.array([[0.,100.],[np.nan,50.]])
        for smooth in (False,True):
            for kind in ('coverage','volume'):
                fig = heatmap(replace(cfg,heatmap_colormap='viridis'),data,kind,smooth=smooth)
                try:
                    image = fig.axes[0].images[0]
                    self.assertEqual(image.get_cmap().name,'viridis')
                    self.assertEqual(image.get_clim(),(0,100))
                    self.assertTrue(np.ma.getmaskarray(image.get_array()).any())
                    if not smooth:
                        np.testing.assert_allclose(image.get_array().filled(np.nan),data,equal_nan=True)
                finally:
                    fig.clear()

    def test_endpoint_colors_reach_both_ends_and_do_not_recolor_missing_cells(self):
        cfg = Config(rows=2,cols=2,heatmap_color_mode='endpoints',heatmap_color_min='#0000FF',heatmap_color_max='#FF0000')
        fig = heatmap(cfg,np.array([[0.,100.],[np.nan,50.]]),smooth=False)
        try:
            image = fig.axes[0].images[0]
            self.assertEqual(to_hex(image.cmap(0.)),'#0000ff')
            self.assertEqual(to_hex(image.cmap(1.)),'#ff0000')
            self.assertEqual(to_hex(image.cmap.get_bad()),'#e6e6e6')
            self.assertEqual(image.get_clim(),(0,100))
        finally:
            fig.clear()

    def test_roundtrip_legacy_defaults_and_invalid_input(self):
        cfg = Config(heatmap_color_mode='endpoints',heatmap_colormap='plasma',heatmap_color_min='#123456',heatmap_color_max='#ABCDEF')
        payload = json.loads(json.dumps(project_payload(cfg,{})))
        loaded,_ = parse_project(payload)
        self.assertEqual(color_settings(loaded),color_settings(cfg))
        for key in DEFAULT_COLORS:
            del payload['config'][key]
        legacy,_ = parse_project(payload)
        self.assertEqual(color_settings(legacy),DEFAULT_COLORS)
        for changes in ({'heatmap_colormap':'does_not_exist'},{'heatmap_color_min':'#ZZZZZZ'},
                        {'heatmap_color_max':'red'},{'heatmap_color_mode':'unexpected'}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                replace(cfg,**changes).validate()

    def test_saved_png_and_zip_use_the_actual_custom_colors(self):
        cfg = Config(rows=2,cols=2,smooth_heatmap=False,heatmap_color_mode='endpoints',heatmap_color_min='#0000ff',heatmap_color_max='#ff0000')
        cov = np.array([[0.,100.],[np.nan,50.]])
        vol = volume_grid(cfg,cov)
        with tempfile.TemporaryDirectory() as directory,patch('outputs.EXPORT_DPI',96):
            path = Path(directory)/'custom.png'
            export_file(path,cfg,{},cov,vol,numbers=False)
            with Image.open(path) as image:
                rgb = np.asarray(image.convert('RGB'))
            self.assertGreater(np.all(rgb==[0,0,255],axis=2).sum(),500)
            self.assertGreater(np.all(rgb==[255,0,0],axis=2).sum(),500)
            archive_path = Path(directory)/'all.zip'
            export_file(archive_path,cfg,{},cov,vol)
            with zipfile.ZipFile(archive_path) as archive:
                saved,_ = parse_project(json.loads(archive.read('experiment.wsp95.json')))
                meta = json.loads(archive.read('metadata.json'))
            self.assertEqual(color_settings(saved),color_settings(cfg))
            self.assertEqual(meta['heatmap_colors'],color_settings(cfg))

    def test_dialog_draft_cancel_validation_and_default_reset(self):
        root = tk.Tk()
        try:
            root.geometry('1000x740')
            root.update_idletasks()
            cfg = Config(heatmap_colormap='plasma')
            dialog = HeatmapColorDialog(root,cfg)
            root.update_idletasks()
            dialog.variables['heatmap_color_mode'].set('endpoints')
            dialog.variables['heatmap_color_min'].set('#0')
            self.assertEqual(str(dialog.apply_button.cget('state')),'disabled')
            self.assertTrue(dialog.validation.get())
            self.assertEqual(cfg.heatmap_colormap,'plasma')
            dialog.variables['heatmap_color_mode'].set('colormap')
            self.assertEqual(str(dialog.apply_button.cget('state')),'normal')
            dialog.reset_button.invoke()
            self.assertEqual(color_settings(dialog.draft()),DEFAULT_COLORS)
            self.assertEqual(str(dialog.apply_button.cget('state')),'normal')
            dialog.variables['heatmap_colormap'].set('viridis')
            dialog.cancel()
            self.assertIsNone(dialog.result)
            self.assertEqual(cfg.heatmap_colormap,'plasma')
            dialog.frame.destroy()
        finally:
            root.destroy()

    def test_app_reset_only_changes_palette_and_survives_setup(self):
        root = tk.Tk()
        try:
            app = Application(root)
            app.config = Config(rows=2,cols=2,smooth_heatmap=False,figure_titles={'coverage_heatmap':''})
            app.coverage = np.array([[0.,100.],[np.nan,50.]])
            app.volumes = volume_grid(app.config,app.coverage)
            app.show_results()
            root.update_idletasks()
            colors = dict(DEFAULT_COLORS,heatmap_color_mode='endpoints',heatmap_color_min='#0000ff',heatmap_color_max='#ff0000')
            app.apply_heatmap_colors(colors)
            self.assertEqual(to_hex(app.figure.axes[0].images[0].cmap(1.)),'#ff0000')
            app.metric.set('volume')
            app.render_result()
            self.assertEqual(to_hex(app.figure.axes[0].images[0].cmap(0.)),'#0000ff')
            app.show_setup()
            self.assertEqual(color_settings(app.read_config()),colors)
            app.show_results()
            app.palette_reset_button.invoke()
            self.assertEqual(color_settings(app.config),DEFAULT_COLORS)
            self.assertFalse(app.config.smooth_heatmap)
            self.assertEqual(app.config.figure_titles['coverage_heatmap'],'')
            self.assertEqual(app.figure.axes[0].images[0].cmap.name,'cividis')
            for view in ('profiles','table'):
                app.view.set(view)
                app.render_result()
                self.assertEqual(str(app.palette_settings_button.cget('state')),'disabled')
                self.assertEqual(str(app.palette_reset_button.cget('state')),'disabled')
        finally:
            root.destroy()


if __name__=='__main__':
    unittest.main(verbosity=2)
