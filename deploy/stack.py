"""Local Compose lifecycle. Each loopback port owns one project and two private volumes."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys

DEPLOY = Path(__file__).resolve().parent
RUN = ("run", "--rm", "--no-deps", "-T", "api")
DB = ("exec", "-T", "db")
WAIT = ("--wait", "--wait-timeout", "120")


def read_accounts(path):
    """Read a private roster without echoing a credential on errors."""
    accounts = {}
    with path.open(encoding="utf-8") as fp:
        mode = os.fstat(fp.fileno()).st_mode
        if not stat.S_ISREG(mode) or (os.name == "posix" and mode & 0o077):
            raise ValueError("账号文件须为私有普通文件（Linux 使用 chmod 600）。")
        for number, line in enumerate(fp, 1):
            fields = line.split()
            if len(fields) != 3 or fields[0] in accounts:
                raise ValueError(f"账号文件第 {number} 行格式错误或编号重复。")
            uid, login, password = fields
            if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{2,31}", login):
                raise ValueError(f"账号文件第 {number} 行登录名无效。")
            if not 20 <= len(password) <= 128 or len(set(password)) < 10:
                raise ValueError(f"账号文件第 {number} 行请使用至少 20 位的随机密码。")
            accounts[uid] = (login, password)
    expected = {"u-a01", "u-t01", "u-t02", *(f"u-s{i:02}" for i in range(1, 9))}
    if accounts.keys() != expected:
        raise ValueError("请按原编号提供全部 11 个账号。")
    names = {login.lower() for login, _ in accounts.values()}
    if len(names) != len(accounts) or names.intersection(uid[2:] for uid in expected):
        raise ValueError("登录名不能重复或使用本机演示名。")
    if len({password for _, password in accounts.values()}) != len(accounts):
        raise ValueError("每个账号须使用不同的密码。")
    return accounts


def backup(compose, directory, upgrading):
    running = compose("ps", "--status", "running", "--services", stdout=subprocess.PIPE)
    if set(running.stdout.split()) != {b"db", b"web", b"api", b"worker"}:
        raise SystemExit("请先启动全部服务。")
    directory.mkdir(mode=0o700, parents=True)
    completed = False
    # Stop new writes, drain HTTP, and refuse to interrupt a queued/running experiment.
    try:
        compose("stop", "-t", "95", "web", "api")
        busy = compose(*DB, "psql", "-U", "mvstudy", "-Atc",
                       "SELECT count(*) FROM runs WHERE status IN ('queued','running')",
                       stdout=subprocess.PIPE)
        if busy.stdout.strip() != b"0":
            raise SystemExit("实验未结束，请等待后换新目录备份。")
        compose("stop", "worker")
        with (directory / "database.dump").open("xb") as dump:
            compose(*DB, "pg_dump", "-U", "mvstudy", "-Fc", "mvstudy", stdout=dump)
        pending = directory / "files.partial"
        with pending.open("xb") as archive:
            compose(*RUN, "python", "volume.py", "backup", stdout=archive)
        pending.rename(directory / "files.zip")
        completed = True
        print("备份完成：", directory.resolve(), flush=True)
    finally:
        if not (upgrading and completed):
            compose("start", *WAIT)


def restore(compose, directory):
    with (directory / "database.dump").open("rb") as dump:
        compose(*DB, "pg_restore", "-U", "mvstudy", "-d", "mvstudy", "--no-owner",
                "--no-acl", "--single-transaction", stdin=dump)
    with (directory / "files.zip").open("rb") as archive:
        compose(*RUN, "python", "volume.py", "restore", stdin=archive)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["demo", "up", "down", "status", "upgrade", "backup", "restore"])
    parser.add_argument("directory", type=Path, nargs="?", help="备份新目录，或恢复时的源目录")
    parser.add_argument("--port", type=int, default=18033)
    args = parser.parse_args()
    action, directory = args.action, args.directory
    if not 1024 <= args.port <= 65535:
        parser.error("端口范围 1024–65535")
    if (action in {"backup", "restore", "upgrade"}) != bool(directory):
        parser.error("仅 backup、upgrade 和 restore 需要目录")
    if action == "restore" and not all((directory / f).is_file() for f in ("database.dump", "files.zip")):
        parser.error("缺少完整的数据库或文件备份")

    project = f"mvstudy-{args.port}"
    env = DEPLOY / ".local" / f"{project}.env"
    pending_env = env.with_suffix(".initializing")
    fresh = action in {"demo", "restore"}
    accounts = None
    if action == "demo":
        path = env.parent / "accounts.txt"
        # A broken link to a private roster must never enable the development logins.
        if path.is_symlink() or path.exists():
            try:
                accounts = read_accounts(path)
            except ValueError as exc:
                parser.error(str(exc))
    volumes = subprocess.check_output(["docker", "volume", "ls", "--format", "{{.Name}}"], text=True)
    present = {project + "_pgdata", project + "_files"}.intersection(volumes.splitlines())
    if fresh:
        if present or env.exists() or pending_env.exists():
            parser.error("目标已有卷或配置，拒绝覆盖；请换用新端口")
    elif not env.is_file() or len(present) != 2:
        parser.error("缺少部署配置或持久卷；请检查 Docker 环境，不能用空卷代替")

    def compose(*arguments, **io):
        return subprocess.run(
            ["docker", "compose", "-p", project, "--env-file", config, "-f", DEPLOY / "compose.yaml", *arguments],
            check=True, **io,
        )

    # The shell must not silently override the selected port or the project's secrets.
    for key in ("MV_DB_PASSWORD", "MV_JWT_SECRET", "MV_PORT"):
        os.environ.pop(key, None)
    config = pending_env if fresh else env
    if fresh:
        env.parent.mkdir(mode=0o700, exist_ok=True)
        with os.fdopen(os.open(config, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as fp:
            fp.write(f"MV_PORT={args.port}\nMV_DB_PASSWORD={secrets.token_hex(24)}\n"
                     f"MV_JWT_SECRET={secrets.token_hex(32)}\n")
    if action == "status":
        compose("ps", "-a")
        return
    if action == "down":
        compose("down", "--timeout", "95")
        return
    if action in {"backup", "upgrade"}:
        backup(compose, directory, upgrading=action == "upgrade")
        if action == "backup":
            return
    if fresh or action == "upgrade":
        try:
            compose("build")
        except (subprocess.CalledProcessError, KeyboardInterrupt):
            if action == "upgrade":
                compose("start", *WAIT)
            raise
        if action == "upgrade":
            compose("down", "--timeout", "95")
        compose("up", *WAIT, "db")
        if action == "restore":
            restore(compose, directory)
        compose(*RUN, "alembic", "upgrade", "head")
        if action == "demo":
            if accounts is None:
                compose(*RUN, "python", "demo.py")
            else:
                compose(*RUN, "python", "demo.py", "--accounts", input=json.dumps(accounts).encode())
        if fresh:
            config.rename(env)
            config = env
    compose("up", "--no-build", *WAIT)
    print(f"http://127.0.0.1:{args.port}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
