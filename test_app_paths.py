# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Packaged resources must outlive one-file extraction and preserve user data."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import app_paths


class AppPathsTests(unittest.TestCase):
    def test_source_demo_uses_original_resources(self):
        with patch.object(app_paths.sys,"frozen",False,create=True):
            project = app_paths.demo_project()
            self.assertEqual(project.parent,Path(app_paths.__file__).resolve().parent/"demo")
            self.assertTrue(project.is_file())

    def test_frozen_demo_is_persistent_and_existing_files_are_not_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = root/"bundle"
            (bundle/"demo").mkdir(parents=True)
            (bundle/"demo"/"demo.wsp95.json").write_text("original project")
            (bundle/"demo"/"card.png").write_bytes(b"original image")
            (bundle/"demo"/"results").mkdir()
            (bundle/"demo"/"results"/"private.csv").write_text("not a bundled sample")
            with patch.object(app_paths.sys,"frozen",True,create=True), \
                 patch.object(app_paths.sys,"_MEIPASS",str(bundle),create=True), \
                 patch.dict(app_paths.os.environ,{"WSP95_DATA_DIR":str(root/"data")}):
                project = app_paths.demo_project()
                self.assertEqual(project,root/"data"/"demo"/"demo.wsp95.json")
                self.assertEqual((project.parent/"card.png").read_bytes(),b"original image")
                self.assertFalse((project.parent/"results").exists())
                project.write_text("user's saved work")
                self.assertEqual(app_paths.demo_project().read_text(),"user's saved work")
                self.assertEqual(app_paths.log_path("startup_error.log"),root/"data"/"startup_error.log")


if __name__=="__main__":
    unittest.main(verbosity=2)
