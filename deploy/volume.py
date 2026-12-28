"""Copy only registered F1 objects. Binary stdout is reserved for the archive."""
import shutil
import sys
from tempfile import TemporaryFile
from zipfile import ZipFile

from sqlalchemy import select

from mvstudy.db import build_engine
from mvstudy.domains.platform import File, storage


def copy_files(archive, *, restore):
    count = 0
    with build_engine().connect() as db:
        for key, size in db.execute(select(File.storage_key, File.byte_size)):
            data = archive.read(key) if restore else storage.load(key)
            if len(data) != size:
                raise ValueError(f"文件长度不符：{key}")
            if restore:
                storage.save(data, key)
            else:
                archive.writestr(key, data)
            count += 1
    if len(archive.infolist()) != count:
        raise ValueError("数据库与文件备份不匹配")
    print(f"F1: {count} files", file=sys.stderr)


if sys.argv[1:] == ["backup"]:
    with ZipFile(sys.stdout.buffer, "w") as archive:
        copy_files(archive, restore=False)
elif sys.argv[1:] == ["restore"]:
    with TemporaryFile() as fp:
        shutil.copyfileobj(sys.stdin.buffer, fp)
        with ZipFile(fp) as archive:
            copy_files(archive, restore=True)
else:
    raise SystemExit("expected backup or restore")
