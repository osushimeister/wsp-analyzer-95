# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Confirmation remains accessible; exclusion statistics use analysis pixels."""
from pathlib import Path
import tempfile
import tkinter as tk
import unittest

from analysis import analyze_card,inner_area
from app import Application,CardEditor
from test_exclusions import sample


class EditorLayoutTests(unittest.TestCase):
    def test_confirmation_stays_visible_when_small_scrolled_and_resized(self):
        with tempfile.TemporaryDirectory() as folder:
            image,_=sample();path=Path(folder)/'sample.png';image.save(path)
            root=tk.Tk()
            try:
                root.tk.call('tk','scaling',1.8)
                app=Application(root)
                editor=CardEditor(app,(0,0),str(path))
                for size in ('850x600+0+0','1000x700+0+0','850x600+0+0'):
                    editor.geometry(size);root.update();editor.preview();root.update()
                    for fraction in (0.,1.):
                        editor.viewport.yview_moveto(fraction);root.update()
                        for widget in (editor.confirm_check,editor.commit_button,editor.cancel_button):
                            self.assertTrue(widget.winfo_ismapped())
                            y=widget.winfo_rooty()-editor.winfo_rooty()
                            self.assertGreaterEqual(y,0)
                            self.assertLessEqual(y+widget.winfo_height(),editor.winfo_height())
                editor.confirm_check.invoke()
                editor.commit_button.invoke()
                root.update()
                self.assertFalse(editor.winfo_exists())
                self.assertIn((0,0),app.cards)
                self.assertTrue(app.changed)
            finally:
                root.destroy()

    def test_exclusion_percentage_is_correct_and_independent_of_preview_size(self):
        with tempfile.TemporaryDirectory() as folder:
            image,_=sample();path=Path(folder)/'sample.png';image.save(path)
            root=tk.Tk()
            try:
                app=Application(root)
                editor=CardEditor(app,(0,0),str(path));root.update()
                editor.use_whole_image()
                editor.exclude_glare.set(False)
                self.assertTrue(editor.preview())
                self.assertEqual(editor.excluded_percent,0.)
                editor.exclude_glare.set(True)
                editor.exclusion_regions=[[.5,0,1,1]]
                card=editor.make_card()
                coverage,crop,_,_,valid=analyze_card(image,card)
                inner=int(inner_area(crop.size,card.margin).sum())
                expected=100*(inner-int(valid.sum()))/inner
                self.assertGreater(expected,49)
                for size in ('850x600+0+0','1000x700+0+0'):
                    editor.geometry(size);root.update()
                    self.assertTrue(editor.preview())
                    self.assertAlmostEqual(editor.excluded_percent,expected,places=10)
                    self.assertAlmostEqual(editor.card.coverage,coverage,places=10)
                    self.assertIn(f'{expected:.2f}%',editor.result_text.get())
                    self.assertGreaterEqual(editor.excluded_percent,0)
                    self.assertLessEqual(editor.excluded_percent,100)
                editor.destroy()
            finally:
                root.destroy()


if __name__=='__main__':
    unittest.main(verbosity=2)
