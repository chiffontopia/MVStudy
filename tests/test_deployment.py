"""Exercise backup guards without Docker or access to the operator's volumes."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, call, patch

from deploy import stack


class DeploymentTest(unittest.TestCase):
    def test_busy_worker_blocks_upgrade_and_restarts_stopped_services(self):
        compose = Mock(side_effect=[
            Mock(stdout=b"web\napi\nworker\ndb\n"), None, Mock(stdout=b"1\n"), None,
        ])
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "backup"
            with self.assertRaisesRegex(SystemExit, "实验未结束"):
                stack.backup(compose, target, upgrading=True)
            self.assertEqual(list(target.iterdir()), [])
        self.assertNotIn(call("stop", "worker"), compose.call_args_list)
        compose.assert_called_with("start", *stack.WAIT)

    def test_restore_refuses_even_one_existing_volume(self):
        with TemporaryDirectory() as tmp:
            for name in ("files.zip", "database.dump"):
                (Path(tmp) / name).touch()
            with (
                patch.object(stack, "DEPLOY", Path(tmp)),
                patch("sys.argv", ["stack.py", "restore", tmp]),
                patch("sys.stderr"),
                patch("subprocess.check_output", return_value="mvstudy-18033_files\n"),
                patch("subprocess.run") as run,
                self.assertRaises(SystemExit) as error,
            ):
                stack.main()
            self.assertEqual(error.exception.code, 2)
            run.assert_not_called()
