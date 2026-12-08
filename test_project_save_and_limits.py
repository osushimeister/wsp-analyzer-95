# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Save/overwrite failure safety and heatmap bounds across display and exports."""
import csv
import json
from dataclasses import replace
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

import numpy as np

from analysis import Card,Config,analyze_card,parse_project,project_payload,coverage_grid,volume_grid
from app import Application
from color_dialog import CoverageRangeDialog
from outputs import heatmap,profiles,export_file,export_results
from test_analysis import synthetic


class SaveTests(unittest.TestCase):
    def test_ctrl_s_first_chooses_path_then_overwrites_and_save_as_can_cancel(self):
        with tempfile.TemporaryDirectory() as folder:
            root=tk.Tk()
            try:
                app=Application(root);root.update();root.focus_force();root.update()
                path=Path(folder)/'experiment.wsp95.json'
                with patch.object(app,'choose_save_path',return_value=path) as picker:
                    root.event_generate('<Control-s>');root.update()
                    picker.assert_called_once()
                self.assertEqual(app.project_path,path.resolve())
                self.assertTrue(path.is_file())
                app.show_grid();app.config.name='saved update';app.changed=True
                with patch.object(app,'choose_save_path',side_effect=AssertionError('Overwrite must not ask for a filename')):
                    root.event_generate('<Control-s>');root.update()
                self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['config']['name'],'saved update')
                self.assertFalse(app.changed)
                app.changed=True
                with patch.object(app,'choose_save_path',return_value=None):
                    self.assertFalse(app.save_project_as())
                self.assertEqual(app.project_path,path.resolve())
                self.assertTrue(app.changed)
                second=Path(folder)/'second.json'
                with patch.object(app,'choose_save_path',return_value=second):
                    root.event_generate('<Control-Shift-S>');root.update()
                self.assertEqual(app.project_path,second.resolve())
                self.assertTrue(path.is_file() and second.is_file())
            finally:
                root.destroy()

    def test_opened_project_overwrite_preserves_existing_file_on_failed_replace(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'existing.json'
            path.write_text(json.dumps(project_payload(Config(),{})),encoding='utf-8')
            original=path.read_bytes()
            root=tk.Tk()
            try:
                app=Application(root);root.update();app.load_project(path)
                app.config.name='edited';app.changed=True
                with patch.object(app,'choose_save_path',side_effect=AssertionError('Existing file')),patch('app.Path.replace',side_effect=OSError('write failed')),patch('app.messagebox.showerror'):
                    self.assertFalse(app.save_project())
                self.assertEqual(path.read_bytes(),original)
                self.assertTrue(app.changed)
                self.assertEqual(app.project_path,path.resolve())
                self.assertEqual(list(Path(folder).glob('.wsp95-*.tmp')),[])
                self.assertTrue(app.save_project())
                self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['config']['name'],'edited')
            finally:
                root.destroy()


class CoverageLimitTests(unittest.TestCase):
    def test_profiles_share_bounds_and_keep_means_missing_data_and_volume_scale(self):
        data=np.array([[0.,8.,np.nan],[2.,20.,np.nan]])
        cfg=Config(rows=2,cols=3,dx=2.,dy=3.,coverage_vmin=1.,coverage_vmax=5.)
        expected=([1.,14.,np.nan],[4.,11.])
        for lo,hi in ((1.,5.),(-5.,120.),(0.,100.)):
            fig=profiles(replace(cfg,coverage_vmin=lo,coverage_vmax=hi),data)
            for ax,mean in zip(fig.axes,expected):
                self.assertEqual(ax.get_ylim(),(lo,hi))
                np.testing.assert_allclose(ax.lines[0].get_ydata(),mean,equal_nan=True)
            fig.clear()
        fig=profiles(cfg,np.full(data.shape,np.nan))
        self.assertTrue(all(ax.get_ylim()==(1.,5.) for ax in fig.axes));fig.clear()
        default=profiles(Config(rows=2,cols=3,dx=2.,dy=3.),data,'volume')
        custom=profiles(cfg,data,'volume')
        self.assertEqual([ax.get_ylim() for ax in default.axes],[ax.get_ylim() for ax in custom.axes])
        default.clear();custom.clear()

    def test_bounds_change_colors_without_changing_values_or_volume_scale(self):
        data=np.array([[0.,2.],[6.,np.nan]])
        cfg=Config(rows=2,cols=2,coverage_vmin=1.,coverage_vmax=5.)
        for smooth in (False,True):
            fig=heatmap(cfg,data,smooth=smooth)
            self.assertEqual(fig.axes[0].images[0].get_clim(),(1.,5.))
            self.assertEqual(fig.axes[0].images[0].colorbar.extend,'both')
            if not smooth:
                np.testing.assert_allclose(fig.axes[0].images[0].get_array().filled(np.nan),data,equal_nan=True)
            fig.clear()
        fig=heatmap(cfg,data,'volume',smooth=False)
        self.assertEqual(fig.axes[0].images[0].get_clim(),(0.,6.));fig.clear()
        fig=heatmap(replace(cfg,coverage_vmin=-1.,coverage_vmax=110.),data,smooth=False)
        self.assertEqual(fig.axes[0].images[0].get_clim(),(-1.,110.));fig.clear()

    def test_validation_legacy_defaults_and_project_roundtrip(self):
        cfg=Config(coverage_vmin=.123456789,coverage_vmax=2.345678901)
        payload=project_payload(cfg,{})
        self.assertEqual(parse_project(json.loads(json.dumps(payload)))[0],cfg)
        del payload['config']['coverage_vmin'];del payload['config']['coverage_vmax']
        old,_=parse_project(payload)
        self.assertEqual((old.coverage_vmin,old.coverage_vmax),(0.,100.))
        for lo,hi in ((1,1),(2,1),(float('nan'),5),(0,float('inf')),(False,5),('x',5)):
            with self.subTest(lo=lo,hi=hi),self.assertRaises(ValueError):
                replace(cfg,coverage_vmin=lo,coverage_vmax=hi).validate()

    def test_dialog_cancel_validation_default_reset_and_setup_persistence(self):
        root=tk.Tk()
        try:
            app=Application(root);app.config=Config(rows=1,cols=2,coverage_vmin=.123456789,coverage_vmax=5.)
            app.coverage=np.array([[0.,2.]]);app.volumes=volume_grid(app.config,app.coverage)
            app.show_results();root.update()
            dialog=CoverageRangeDialog(root,app.config)
            self.assertEqual(dialog.draft()['coverage_vmin'],.123456789)
            dialog.variables['coverage_vmin'].set('10')
            self.assertEqual(str(dialog.apply_button.cget('state')),'disabled')
            dialog.cancel();self.assertIsNone(dialog.result);dialog.frame.destroy()
            self.assertEqual(app.config.coverage_vmin,.123456789)
            dialog=CoverageRangeDialog(root,app.config)
            dialog.reset_button.invoke();dialog.apply()
            self.assertEqual(dialog.result,{'coverage_vmin':0.,'coverage_vmax':100.});dialog.frame.destroy()
            app.apply_coverage_range({'coverage_vmin':.5,'coverage_vmax':3.})
            self.assertEqual(app.figure.axes[0].images[0].get_clim(),(.5,3.))
            self.assertTrue(app.changed)
            app.palette_reset_button.invoke()
            self.assertEqual(app.figure.axes[0].images[0].get_clim(),(.5,3.))
            app.view.set('profiles');app.render_result();root.update()
            self.assertEqual(str(app.coverage_range_button.cget('state')),'normal')
            self.assertTrue(app.coverage_range_controls.winfo_ismapped())
            self.assertTrue(all(ax.get_ylim()==(.5,3.) for ax in app.figure.axes))
            with patch('app.CoverageRangeDialog') as dialog_class:
                dialog_class.return_value.show.return_value={'coverage_vmin':1.,'coverage_vmax':4.}
                app.coverage_range_button.invoke()
                dialog_class.assert_called_once_with(root,app.config)
            self.assertTrue(all(ax.get_ylim()==(1.,4.) for ax in app.figure.axes))
            app.view.set('heatmap');app.render_result()
            self.assertEqual(app.figure.axes[0].images[0].get_clim(),(1.,4.))
            app.view.set('table');app.render_result()
            self.assertEqual(str(app.coverage_range_button.cget('state')),'disabled')
            app.show_setup()
            self.assertEqual((app.read_config().coverage_vmin,app.read_config().coverage_vmax),(1.,4.))
            app.show_results();app.metric.set('volume');app.render_result()
            self.assertEqual(str(app.coverage_range_button.cget('state')),'disabled')
        finally:
            root.destroy()

    def test_export_preserves_measured_coverage_and_records_display_limits(self):
        with tempfile.TemporaryDirectory() as folder:
            image,corners=synthetic(.25)
            path=Path(folder)/'sample.png';image.save(path)
            card=Card(str(path),corners,margin=0,source_size=list(image.size))
            card.coverage=analyze_card(image,card)[0]
            cfg=Config(rows=1,cols=1,coverage_vmin=5.,coverage_vmax=15.)
            cards={(0,0):card};cov=coverage_grid(cfg,cards)
            rendered=[]
            def checked_profiles(config,grid,kind='coverage'):
                fig=profiles(config,grid,kind)
                if kind=='coverage':
                    rendered.append([ax.get_ylim() for ax in fig.axes])
                return fig
            volumes=volume_grid(cfg,cov)
            with patch('outputs.profiles',side_effect=checked_profiles):
                export_file(Path(folder)/'profile.svg',cfg,cards,cov,volumes,view='profiles')
                out=export_results(folder,cfg,cards,cov,volumes)
            self.assertEqual(rendered,[[(5.,15.),(5.,15.)]]*2)
            self.assertIn('<svg',(Path(folder)/'profile.svg').read_text(encoding='utf-8'))
            with (out/'coverage.csv').open(encoding='utf-8-sig') as f:row=next(csv.DictReader(f))
            self.assertEqual(float(row['coverage_percent']),card.coverage)
            metadata=json.loads((out/'metadata.json').read_text(encoding='utf-8'))
            self.assertEqual(metadata['coverage_heatmap_limits_percent'],{'min':5.,'max':15.})
            saved,_=parse_project(json.loads((out/'experiment.wsp95.json').read_text(encoding='utf-8')))
            self.assertEqual((saved.coverage_vmin,saved.coverage_vmax),(5.,15.))


if __name__=='__main__':
    unittest.main(verbosity=2)
