"""Exercise deployment guards without Docker or access to the operator's volumes."""
import json
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, call, patch

from deploy import stack


class DeploymentTest(unittest.TestCase):
    def test_demo_private_accounts_only_on_stdin_and_no_fallback(self):
        names = ["u-a01", "u-t01", "u-t02", *(f"u-s{i:02}" for i in range(1, 9))]
        rows = {uid: [f"user{i}", secrets.token_urlsafe(24)] for i, uid in enumerate(names)}
        data = "".join(f"{uid} {login} {password}\n" for uid, (login, password) in rows.items())
        with (
            TemporaryDirectory() as tmp,
            patch.object(stack, "DEPLOY", Path(tmp)),
            patch("sys.argv", ["stack.py", "demo"]),
            patch.dict(os.environ),
            patch("subprocess.check_output", return_value="") as volumes,
            patch("subprocess.run") as run,
            patch("sys.stderr"),
        ):
            path = Path(tmp) / ".local" / "accounts.txt"
            path.parent.mkdir()
            path.write_text(data, encoding="utf-8")
            path.chmod(0o600)
            for bad in ("", data + data, data.replace("user0 ", "a01 "),
                        data.replace(rows["u-a01"][1], "short"),
                        data.replace(rows["u-a01"][1], rows["u-t01"][1])):
                path.write_text(bad, encoding="utf-8")
                with self.assertRaises(SystemExit):
                    stack.main()
            volumes.assert_not_called()
            run.assert_not_called()
            path.write_text(data, encoding="utf-8")
            stack.main()
            [bootstrap] = [c for c in run.call_args_list if "demo.py" in c.args[0]]
            self.assertEqual(bootstrap.args[0][-1], "--accounts")
            self.assertEqual(json.loads(bootstrap.kwargs["input"]), rows)
            self.assertFalse(any(p in str(c.args) for _, p in rows.values() for c in run.call_args_list))

    def test_local_demo_still_uses_development_seed(self):
        with (
            TemporaryDirectory() as tmp,
            patch.object(stack, "DEPLOY", Path(tmp)),
            patch("sys.argv", ["stack.py", "demo"]),
            patch.dict(os.environ),
            patch("subprocess.check_output", return_value=""),
            patch("subprocess.run") as run,
        ):
            stack.main()
            [bootstrap] = [c for c in run.call_args_list if "demo.py" in c.args[0]]
            self.assertEqual(bootstrap.args[0][-1], "demo.py")
            self.assertNotIn("input", bootstrap.kwargs)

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
