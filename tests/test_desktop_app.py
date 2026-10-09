import os
import tempfile
import unittest
from pathlib import Path

import desktop_app


class DesktopAppConfigTests(unittest.TestCase):
    def test_normalize_remote_path_windows_style(self):
        self.assertEqual(
            desktop_app.normalize_remote_path(r"annotation_nas\ai_data_collection\test\images_yolo8", "annotation_nas"),
            "ai_data_collection/test/images_yolo8",
        )

    def test_validate_config_rejects_invalid_local_root(self):
        cfg = {
            "REMOTE": "annotation_nas",
            "DATASET": "ai_data_collection/test/images_yolo8",
            "ROOT": "/proc",
            "BATCH_SIZE": "200",
            "RCLONE_BIN": "rclone",
            "XANYLABELING": "xanylabeling",
        }
        self.assertFalse(desktop_app.validate_config(cfg)[0])

    def test_save_config_round_trip_preserves_unrelated_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.env"
            path.write_text(
                '# sample\nREMOTE="old"\nDATASET="example"\nROOT="/tmp/work"\nBATCH_SIZE=200\n',
                encoding="utf-8",
            )
            values = {
                "REMOTE": "annotation_nas",
                "DATASET": "ai_data_collection/test/images_yolo8",
                "ROOT": "/tmp/work",
                "BATCH_SIZE": "100",
            }
            desktop_app.save_config(path, values)
            content = path.read_text(encoding="utf-8")
            self.assertIn('REMOTE="annotation_nas"', content)
            self.assertIn('BATCH_SIZE=100', content)
            self.assertIn('# sample', content)

    def test_parse_status_ignores_plain_text_after_json(self):
        output = '''{
  "catalog": 670,
  "done": 0,
  "batch": 1,
  "state": "ANNOTATING"
}

Local root: /tmp/work
Current batch: 1 (ANNOTATING)
'''
        self.assertEqual(desktop_app.parse_status(output)["state"], "ANNOTATING")

    def test_build_xanylabeling_command_uses_working_directory(self):
        cmd = desktop_app.build_xanylabeling_command(
            "xanylabeling",
            "/tmp/local/batch_000001",
            "source ~/xanylabeling-venv-new/bin/activate",
        )
        self.assertEqual(cmd[0], "bash")
        self.assertEqual(cmd[1], "-lc")
        self.assertIn("/tmp/local/batch_000001", cmd[2])
        self.assertIn("QT_OPENGL=software xanylabeling --qt-platform xcb", cmd[2])


if __name__ == "__main__":
    unittest.main()
