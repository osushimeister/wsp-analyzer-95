# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Known-area color fixtures, backwards compatibility, and editor behavior."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import tkinter as tk
import unittest

import numpy as np
from PIL import Image,ImageDraw

from analysis import Card,Config,analyze_card,parse_project,project_payload,coverage_grid,volume_grid
from app import Application,CardEditor
from outputs import export_results


def fixture(stain=(12,12,12),dry=(242,214,65),background=False):
    paper = Image.new('RGB',(760,260),dry)
    ImageDraw.Draw(paper).rectangle((0,0,189,259),fill=stain)
    if background:
        image = Image.new('RGB',(1100,600),(180,180,180))
        image.paste(paper,(170,170))
        return image,[[170,170],[929,170],[929,429],[170,429]]
    return paper,[[0,0],[759,0],[759,259],[0,259]]


class ClassificationTests(unittest.TestCase):
    def test_black_dark_blue_and_muted_stains_have_known_area(self):
        for stain in [(0,0,0),(12,12,12),(9,11,14),(45,46,49),(33,67,155),(80,95,110)]:
            with self.subTest(stain=stain):
                image,corners = fixture(stain,background=True)
                pct,crop,overlay,mask,valid = analyze_card(image,Card('',corners,margin=0),width=760)
                self.assertAlmostEqual(pct,25,delta=.15)
                self.assertTrue(mask[130,95])
                self.assertFalse(mask[130,500])
                np.testing.assert_array_equal(np.asarray(overlay)[130,95],[255,0,160])

    def test_yellow_shadows_stay_dry_and_neutral_pixels_count_as_wet(self):
        for dry in [(242,214,65),(121,107,32),(60,53,16),(30,26,8),(245,235,180)]:
            image,corners = fixture(dry=dry)
            pct,*_ = analyze_card(image,Card('',corners,margin=0),width=760)
            self.assertAlmostEqual(pct,25,delta=.15)
        for color in [(0,0,0),(255,255,255),(45,45,45)]:
            image = Image.new('RGB',(760,260),color)
            pct,*_ = analyze_card(image,Card('',corners,margin=0),width=760)
            self.assertEqual(pct,100)

    def test_threshold_direction_and_margin_exclusion(self):
        image,corners = fixture(stain=(210,200,180))
        card = Card('',corners,margin=0,yellow_threshold=.05)
        low,*_ = analyze_card(image,card,width=760)
        high,*_ = analyze_card(image,replace(card,yellow_threshold=.15),width=760)
        self.assertEqual(low,0)
        self.assertAlmostEqual(high,25,delta=.15)
        image,corners = fixture()
        pct,_,_,mask,valid = analyze_card(image,Card('',corners,margin=10),width=760)
        self.assertAlmostEqual(pct,18.75,delta=.2)
        self.assertFalse(mask[0].any())
        self.assertFalse(valid[:,0].any())

    def test_old_project_keeps_blue_and_new_settings_roundtrip(self):
        image,corners = fixture()
        card = Card('sample.png',corners,margin=0,source_size=list(image.size))
        cfg = Config(rows=1,cols=1)
        payload = project_payload(cfg,{(0,0):card})
        _,cards = parse_project(json.loads(json.dumps(payload)))
        self.assertEqual(cards[0,0],card)
        old = json.loads(json.dumps(payload))
        for key in ('classification_mode','yellow_threshold'):
            del old['cards'][0][key]
        old['version'] = '1.0.4'
        _,cards = parse_project(old)
        self.assertEqual(cards[0,0].classification_mode,'blue')
        self.assertEqual(analyze_card(image,cards[0,0],width=760)[0],0)
        for changes in [dict(classification_mode='unknown'),dict(yellow_threshold=float('nan')),
                        dict(yellow_threshold=-.01),dict(yellow_threshold=1.01)]:
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                analyze_card(image,replace(card,**changes))
            invalid = json.loads(json.dumps(payload))
            invalid['cards'][0].update(changes)
            with self.assertRaises(ValueError):
                parse_project(invalid)

    def test_export_records_mixed_methods_and_reproduces_masks(self):
        with tempfile.TemporaryDirectory() as folder:
            image,corners = fixture()
            path = Path(folder)/'source.png'
            image.save(path)
            cfg = Config(rows=1,cols=2)
            cards = {}
            for c,mode in enumerate(('yellow','blue')):
                card = Card(str(path),corners,margin=0,source_size=list(image.size),classification_mode=mode)
                card.coverage = analyze_card(image,card)[0]
                cards[0,c] = card
            coverage = coverage_grid(cfg,cards)
            out = export_results(folder,cfg,cards,coverage,volume_grid(cfg,coverage))
            metadata = json.loads((out/'metadata.json').read_text(encoding='utf-8'))
            self.assertEqual([c['mode'] for c in metadata['card_classification']],['yellow','blue'])
            _,loaded = parse_project(json.loads((out/'experiment.wsp95.json').read_text(encoding='utf-8')))
            for pos,card in loaded.items():
                image = Image.open(out/card.path).convert('RGB')
                pct,_,_,mask,_ = analyze_card(image,card)
                self.assertEqual(pct,card.coverage)
                saved = np.asarray(Image.open(out/f'image_audit/R001_C{pos[1]+1:03d}_droplet_mask.png'))>0
                np.testing.assert_array_equal(mask,saved)

    def test_editor_switch_preserves_both_thresholds_and_requires_review(self):
        with tempfile.TemporaryDirectory() as folder:
            image,corners = fixture()
            path = Path(folder)/'source.png'
            image.save(path)
            root = tk.Tk()
            try:
                app = Application(root)
                editor = CardEditor(app,(0,0),str(path))
                editor.margin.set(0)
                editor.use_whole_image()
                self.assertEqual(editor.corners,corners)
                self.assertAlmostEqual(editor.card.coverage,25,delta=.15)
                editor.yellow_threshold.set(.8)
                editor.threshold.set(-.1)
                editor.confirmed.set(True)
                editor.classification_mode.set('blue')
                self.assertFalse(editor.confirmed.get())
                self.assertEqual(float(editor.threshold_scale.cget('from')),-.3)
                self.assertTrue(editor.preview())
                self.assertEqual(editor.card.classification_mode,'blue')
                editor.classification_mode.set('yellow')
                self.assertEqual(editor.yellow_threshold.get(),.8)
                self.assertEqual(editor.threshold.get(),-.1)
                self.assertTrue(editor.preview())
                self.assertEqual(editor.card.yellow_threshold,.8)
                editor.destroy()
                old = Card(str(path),corners,source_size=list(image.size),classification_mode='blue')
                editor = CardEditor(app,(0,0),str(path),old)
                self.assertEqual(editor.classification_mode.get(),'blue')
                self.assertTrue(editor.preview())
                self.assertEqual(editor.card.coverage,0)
                editor.destroy()
            finally:
                root.destroy()


if __name__=='__main__':
    unittest.main(verbosity=2)
