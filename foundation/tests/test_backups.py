import os
import tempfile
import unittest
from pathlib import Path
from foundation.state import State
from foundation.backup import backup


class BackupTests(unittest.TestCase):
    def test_backup_integrity_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/"state.db"; dst=Path(d)/"backup.db"
            State(src).remember("test","saved")
            backup(src,dst)
            self.assertEqual(State(dst).memories()[0]["content"],"saved")
            self.assertEqual(os.stat(dst).st_mode & 0o777,0o600)
            with self.assertRaises(FileExistsError): backup(src,dst)
