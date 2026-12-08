# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Synthetic warm stains, glare/unknown areas, and saved exclusion geometry."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import tkinter as tk
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image,ImageDraw

from analysis import Card,Config,analyze_card,parse_project,project_payload,coverage_grid,volume_grid
from outputs import export_results
from app import Application,CardEditor


def sample():
    image = Image.new('RGB',(760,260),(190,140,2))
    draw = ImageDraw.Draw(image)
    draw.rectangle((180,100,209,129),fill=(45,34,1))
    draw.rectangle((450,30,479,59),fill=(255,240,220))
    card = Card('',[[0,0],[759,0],[759,259],[0,259]],margin=0,
                source_size=list(image.size),classification_mode='local_yellow',exclude_glare=True)
    return image,card


class ExclusionTests(unittest.TestCase):
    def test_warm_dark_stain_is_detected_and_glare_is_unknown(self):
        image,card = sample()
        pct,crop,overlay,mask,valid = analyze_card(image,card,width=760)
        self.assertTrue(mask[115,195])
        self.assertFalse(mask[45,465])
        self.assertFalse(valid[45,465])
        self.assertTrue(valid[115,195])
        self.assertAlmostEqual(pct,100*900/(760*260-900),delta=.05)
        np.testing.assert_array_equal(np.asarray(overlay)[45,465],[0,210,255])
        self.assertFalse(analyze_card(image,replace(card,classification_mode='yellow'),width=760)[3][115,195])

    def test_manual_region_affects_denominator_and_survives_project_roundtrip(self):
        image,card = sample()
        card.exclusion_regions = [[.5,0,1,1]]
        payload = project_payload(Config(rows=1,cols=1),{(0,0):card})
        _,loaded = parse_project(json.loads(json.dumps(payload)))
        self.assertEqual(loaded[0,0],card)
        pct,_,_,mask,valid = analyze_card(image,loaded[0,0],width=760)
        self.assertFalse(valid[:,500:].any())
        self.assertTrue(mask[115,195])
        self.assertAlmostEqual(pct,100*900/(380*260),delta=.05)
        with self.assertRaisesRegex(ValueError,'解析可能'):
            analyze_card(image,replace(card,exclusion_regions=[[0,0,1,1]]))
        for regions in ([[0,0,2,1]],[[.5,0,.1,1]],[[0,0,float('nan'),1]],'bad'):
            with self.subTest(regions=regions),self.assertRaises(ValueError):
                analyze_card(image,replace(card,exclusion_regions=regions))

    def test_uniform_pale_paper_is_not_all_excluded_as_glare(self):
        image,card = sample()
        for color in ((245,235,180),(60,50,10)):
            with self.subTest(color=color):
                pct,_,_,mask,valid = analyze_card(Image.new('RGB',image.size,color),card,width=760)
                self.assertTrue(valid.all())
                self.assertEqual(pct,0)

    def test_export_records_actual_denominator_and_reproduces_excluded_mask(self):
        with tempfile.TemporaryDirectory() as folder:
            image,card=sample()
            path=Path(folder)/'sample.png';image.save(path)
            card=replace(card,path=str(path),exclusion_regions=[[.5,0,1,1]])
            card.coverage=analyze_card(image,card)[0]
            cfg=Config(rows=1,cols=1)
            cards={(0,0):card};cov=coverage_grid(cfg,cards)
            out=export_results(folder,cfg,cards,cov,volume_grid(cfg,cov))
            metadata=json.loads((out/'metadata.json').read_text(encoding='utf-8'))
            record=metadata['exclusions'][0]
            self.assertTrue(record['automatic_glare_exclusion'])
            self.assertGreater(record['excluded_percent_of_inner_area'],49)
            _,loaded=parse_project(json.loads((out/'experiment.wsp95.json').read_text(encoding='utf-8')))
            loaded_card=loaded[0,0]
            loaded_image=Image.open(out/loaded_card.path).convert('RGB')
            pct,_,_,mask,valid=analyze_card(loaded_image,loaded_card)
            self.assertEqual(pct,card.coverage)
            self.assertEqual(record['analyzed_pixels'],int(valid.sum()))
            np.testing.assert_array_equal(np.asarray(Image.open(out/'image_audit/R001_C001_analysis_area.png'))>0,valid)
            self.assertEqual(metadata['card_classification'][0]['mode'],'local_yellow')

    def test_105_project_keeps_its_original_classifier_and_no_glare_exclusion(self):
        image,card = sample()
        payload = project_payload(Config(rows=1,cols=1),{(0,0):replace(card,classification_mode='yellow')})
        payload['version']='1.0.5'
        for field in ('local_threshold','exclude_glare','exclusion_regions'):
            del payload['cards'][0][field]
        _,loaded=parse_project(payload)
        self.assertEqual(loaded[0,0].classification_mode,'yellow')
        self.assertFalse(loaded[0,0].exclude_glare)
        self.assertTrue(analyze_card(image,loaded[0,0],width=760)[4].all())

    def test_editor_region_drag_cancel_clear_and_batch_migration(self):
        with tempfile.TemporaryDirectory() as folder:
            image,card=sample()
            path=Path(folder)/'sample.png';image.save(path)
            root=tk.Tk()
            try:
                app=Application(root)
                editor=CardEditor(app,(0,0),str(path))
                root.update()
                editor.draw_source()
                editor.use_whole_image()
                editor.start_exclusion()
                def event(x,y):
                    return SimpleNamespace(x=x*editor.ratio+editor.offset[0],y=y*editor.ratio+editor.offset[1])
                editor.begin_drag(event(380,0));editor.drag_corner(event(759,259));editor.finish_drag(event(759,259))
                self.assertEqual(len(editor.exclusion_regions),1)
                self.assertTrue(editor.preview())
                self.assertTrue(editor.card.exclude_glare)
                editor.clear_exclusions()
                self.assertEqual(editor.exclusion_regions,[])
                editor.destroy()
                app.cards={(0,0):replace(card,path=str(path),classification_mode='blue',exclude_glare=False)}
                original=app.cards
                with patch('app.messagebox.askyesno',return_value=False):
                    app.apply_local_classification()
                self.assertIs(app.cards,original)
                def immediate(text,work,complete): complete(work())
                with patch('app.messagebox.askyesno',return_value=True),patch.object(app,'begin_work',side_effect=immediate):
                    app.apply_local_classification()
                self.assertEqual(app.cards[0,0].classification_mode,'local_yellow')
                self.assertTrue(app.cards[0,0].exclude_glare)
                self.assertTrue(app.changed)
                self.assertFalse(original[0,0].exclude_glare)
            finally:
                root.destroy()


if __name__=='__main__':
    unittest.main(verbosity=2)
