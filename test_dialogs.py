# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Regression tests for the classic, owner-embedded file and message dialogs."""
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from classic_dialogs import ClassicFileDialog,ClassicMessage


class DialogTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.geometry("1000x750")
        self.root.update()
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name).resolve()

    def tearDown(self):
        self.root.destroy()
        self.temp.cleanup()

    def show_and_accept(self,dialog):
        self.root.after(25,dialog.accept)
        return dialog.show()

    def test_open_multisuffix_project_filter(self):
        wanted = self.folder/"実験.wsp95.json"
        wanted.write_text("{}",encoding="utf-8")
        (self.folder/"other.json").write_text("{}")
        dialog = ClassicFileDialog(self.root,"実験を開く",initialdir=self.folder,
                                   filetypes=[("実験","*.wsp95.json")])
        self.assertEqual([p.name for p,isdir in dialog.items if not isdir],[wanted.name])
        dialog.filename.set(wanted.name)
        self.assertEqual(Path(self.show_and_accept(dialog)),wanted)

    def test_image_filter_and_folder_navigation(self):
        (self.folder/"写真.PNG").write_bytes(b"test")
        (self.folder/"skip.txt").write_text("test")
        nested = self.folder/"内側"
        nested.mkdir()
        dialog = ClassicFileDialog(self.root,"画像",initialdir=self.folder,
                                   filetypes=[("画像","*.png *.jpg *.tif")])
        self.assertEqual(len(dialog.items),2)
        dialog.browse(nested)
        self.assertEqual(dialog.directory,nested)
        dialog.up()
        self.assertEqual(dialog.directory,self.folder)
        self.root.after(25,dialog.cancel)
        self.assertEqual(dialog.show(),"")

    def test_folder_selection_current_and_child(self):
        child = self.folder/"結果"
        child.mkdir()
        for name,expected in [("",self.folder),("結果",child)]:
            dialog = ClassicFileDialog(self.root,"保存先",mode="folder",initialdir=self.folder)
            dialog.filename.set(name)
            self.assertEqual(Path(self.show_and_accept(dialog)),expected)

    def test_save_extension_and_invalid_input(self):
        dialog = ClassicFileDialog(self.root,"保存",mode="save",initialdir=self.folder,
                                   defaultextension=".wsp95.json")
        dialog.accept()
        self.assertFalse(dialog.done.get())
        dialog.filename.set("新しい実験")
        self.assertEqual(Path(self.show_and_accept(dialog)),self.folder/"新しい実験.wsp95.json")

    def test_open_missing_file_does_not_finish(self):
        dialog = ClassicFileDialog(self.root,"画像",initialdir=self.folder)
        dialog.filename.set("missing.png")
        dialog.accept()
        self.assertFalse(dialog.done.get())
        self.root.after(25,dialog.cancel)
        self.assertEqual(dialog.show(),"")

    def test_message_returns_all_confirmation_states(self):
        for answer in (True,False,None):
            dialog = ClassicMessage(self.root,"確認","確認メッセージ",kind="question",buttons="yesnocancel")
            self.root.after(25,lambda d=dialog,v=answer:d.finish(v))
            self.assertIs(dialog.show(),answer)

    def test_nested_modal_restores_grab(self):
        outer = ClassicMessage(self.root,"外側","テスト")
        outer.frame.grab_set()
        inner = ClassicMessage(self.root,"内側","テスト")
        self.root.after(25,lambda:inner.finish(True))
        self.assertTrue(inner.show())
        self.assertEqual(self.root.grab_current(),outer.frame)
        self.root.after(25,lambda:outer.finish(True))
        self.assertTrue(outer.show())

    def test_long_help_message_constructs(self):
        dialog = ClassicMessage(self.root,"使い方","説明\n"*150)
        self.root.after(25,dialog.default_button.invoke)
        self.assertTrue(dialog.show())


if __name__=="__main__":
    unittest.main(verbosity=2)
