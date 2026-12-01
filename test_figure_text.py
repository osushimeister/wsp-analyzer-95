# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Editable Japanese labels, equations, oblique glyphs, and saved figure text."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch
import zipfile
import numpy as np
from analysis import Config,parse_project,project_payload,volume_grid
from figure_text import item_settings,validate_figure_text
from outputs import heatmap,profiles,figure_image,export_file
from app import Application
from text_dialog import FigureTextDialog


class FigureTextTests(unittest.TestCase):
    def config(self):
        return Config(rows=2,cols=2,figure_text={
            'coverage_heatmap':{
                'x_label':dict(text=r'測定位置 $x_i$ (m)',italic=True,size=12),
                'y_label':dict(text='',size=10),
                'colorbar_label':dict(text=r'被覆率 $C=\frac{A_d}{A}\times100$ (%)',size=11),
                'missing_legend':dict(text='観測なし',italic=True),
                'x_ticks':dict(text='{value:.2f}',size=8,italic=True),
                'cell_values':dict(text='{value:.2f}',size=8),
            },
            'volume_profiles':{
                'x1_label':dict(text=r'風下方向 $x$ (m)',italic=True),
                'y1_label':dict(text=r'液量 $\mathrm{L}\,\mathrm{m}^{-2}$'),
                'panel1_title':dict(text='(a) 横方向'),
                'x2_label':dict(text='縦方向 (m)'),
                'y2_label':dict(text='平均散布量'),
                'panel2_title':dict(text='(b) 縦方向'),
            }})

    def test_labels_math_japanese_oblique_ticks_and_data_remain_consistent(self):
        cfg = self.config()
        cfg.validate()
        data = np.array([[10.,20.],[np.nan,40.]])
        fig = heatmap(cfg,data,smooth=False)
        try:
            ax,bar = fig.axes
            self.assertEqual(ax.get_xlabel(),r'測定位置 $x_i$ (m)')
            self.assertEqual(ax.get_ylabel(),'')
            self.assertTrue(ax.xaxis.label.get_path_effects())
            self.assertTrue(ax.xaxis.label.get_parse_math())
            self.assertEqual(bar.get_legend().get_texts()[0].get_text(),'観測なし')
            self.assertIn('10.00',[t.get_text() for t in ax.texts])
            self.assertEqual(ax.xaxis.get_major_formatter()(1.25),'1.25')
            self.assertGreater(figure_image(fig).width,200)
            np.testing.assert_allclose(ax.images[0].get_array().filled(np.nan),data,equal_nan=True)
        finally:
            fig.clear()
        fig = profiles(cfg,data,'volume')
        try:
            self.assertEqual(fig.axes[0].get_title(loc='left'),'(a) 横方向')
            self.assertEqual(fig.axes[1].get_xlabel(),'縦方向 (m)')
            self.assertEqual(fig.axes[1].get_ylabel(),'平均散布量')
            self.assertGreater(figure_image(fig).width,200)
        finally:
            fig.clear()

    def test_math_can_be_disabled_and_invalid_drafts_are_rejected(self):
        cfg = Config(rows=1,cols=1,figure_text={'coverage_heatmap':{'x_label':dict(text='$ literal $',math=False,italic=True)}})
        cfg.validate()
        fig = heatmap(cfg,np.array([[1.]]))
        try:
            self.assertFalse(fig.axes[0].xaxis.label.get_parse_math())
            self.assertGreater(figure_image(fig).width,100)
        finally:
            fig.clear()
        for item,setting in [('x_label',dict(text=r'$\notACommand{x}$')),
                             ('x_label',dict(text='$unclosed')),
                             ('x_label',dict(text='x',size=0)),
                             ('x_ticks',dict(text='{value.real}')),
                             ('cell_values',dict(text='{wrong}'))]:
            with self.subTest(setting=setting),self.assertRaises(ValueError):
                validate_figure_text({'coverage_heatmap':{item:setting}})

    def test_roundtrip_legacy_and_vector_raster_zip_exports(self):
        cfg = self.config()
        loaded,_ = parse_project(json.loads(json.dumps(project_payload(cfg,{}))))
        self.assertEqual(loaded.figure_text,cfg.figure_text)
        payload = project_payload(cfg,{})
        del payload['config']['figure_text']
        self.assertEqual(parse_project(payload)[0].figure_text,{})
        cov = np.array([[10.,20.],[np.nan,40.]])
        vol = volume_grid(cfg,cov)
        with tempfile.TemporaryDirectory() as folder,patch('outputs.EXPORT_DPI',110):
            for suffix in ('png','svg','pdf'):
                file = Path(folder)/('text.'+suffix)
                export_file(file,cfg,{},cov,vol)
                self.assertGreater(file.stat().st_size,100)
            file = Path(folder)/'all.zip'
            export_file(file,cfg,{},cov,vol)
            with zipfile.ZipFile(file) as archive:
                saved,_ = parse_project(json.loads(archive.read('experiment.wsp95.json')))
            self.assertEqual(saved.figure_text,cfg.figure_text)

    def test_dialog_preview_cancel_apply_and_setup_preservation(self):
        root = tk.Tk()
        try:
            app = Application(root)
            app.config = Config(rows=2,cols=2)
            app.coverage = np.array([[10.,20.],[30.,40.]])
            app.volumes = volume_grid(app.config,app.coverage)
            app.show_results()
            root.update_idletasks()
            dialog = FigureTextDialog(root,app.config,'coverage','heatmap',app.coverage)
            dialog.editor.delete('1.0','end')
            dialog.editor.insert('1.0',r'距離 $x$ (m)')
            dialog.italic.set(True)
            self.assertIsNotNone(dialog.preview())
            self.assertFalse(app.config.figure_text)
            dialog.apply()
            settings = dialog.result
            self.assertTrue(settings['x_label']['italic'])
            dialog.frame.destroy()
            with patch('app.FigureTextDialog') as factory:
                factory.return_value.show.return_value = settings
                app.edit_figure_text()
            self.assertEqual(app.figure.axes[0].get_xlabel(),r'距離 $x$ (m)')
            app.show_setup()
            self.assertEqual(app.read_config().figure_text,app.config.figure_text)
            app.show_results()
            app.view.set('table')
            app.render_result()
            self.assertEqual(str(app.figure_text_button.cget('state')),'disabled')
        finally:
            root.destroy()


if __name__=='__main__':
    unittest.main(verbosity=2)
