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

    def test_repeat_reminder_ack_advances_once(self):
        from datetime import datetime, timezone, timedelta
        with tempfile.TemporaryDirectory() as d:
            s=State(Path(d)/"repeat.db")
            r=s.add_reminder("repeat",datetime.now(timezone.utc)+timedelta(minutes=1),1)
            past=datetime.now(timezone.utc)-timedelta(minutes=1)
            s.execute("UPDATE reminders SET due=? WHERE id=?",(past.isoformat(),r["id"]))
            self.assertTrue(s.acknowledge(r["id"]))
            self.assertFalse(s.acknowledge(r["id"]))
            self.assertEqual(s.due(),[])
            new=datetime.fromisoformat(s.reminders()[0]["due"])
            self.assertEqual(new,past+timedelta(days=1))
