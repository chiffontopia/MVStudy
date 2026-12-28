"""单调度器，按先后顺序一次领取一个任务。没有事务跨越算法进程。"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import time
from datetime import datetime, timezone
from io import BytesIO

from PIL import Image
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from mvstudy.db import build_engine
from mvstudy.domains.platform import FileTooLarge, file_transaction, read_file

from . import events, registry
from .course_catalog import WORKER_ALGORITHMS
from .jobs import RUNNER_LOCK, RunError
from .models import Algorithm, Run, RunOutput

log = logging.getLogger(__name__)
COMMAND = [sys.executable, "-m", "mvstudy.domains.experiments.compute"]


def claim(session: Session) -> Run | None:
    with session.begin():
        run = session.scalar(
            select(Run).where(Run.status == "queued").order_by(Run.created_at, Run.run_id)
            .limit(1).with_for_update(skip_locked=True)
        )
        if run:
            run.status = "running"
            run.started_at = datetime.now(timezone.utc)
    return run


def compute(run: Run, entry: str, source: bytes) -> bytes:
    header = json.dumps({"entry": entry, "params": run.params}).encode()
    try:
        result = subprocess.run(
            COMMAND, input=header + b"\n" + source, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            check=True, timeout=run.timeout_s,
        )
    except subprocess.TimeoutExpired as exc:
        raise RunError("timeout", f"运行超时（{run.timeout_s} 秒）。") from exc
    except OSError as exc:
        raise RunError("start_failed", "算法进程未能启动，请联系管理员。") from exc
    except subprocess.CalledProcessError as exc:
        message = "算法执行失败，请检查图片与参数后重试。"
        if entry == "local_camera_calib":
            message = "未能提取角点，请检查棋盘格和内角点行列数。"
        log.warning("算子 %s 退出码 %s", entry, exc.returncode)
        raise RunError("algorithm_error", message) from exc
    try:
        with Image.open(BytesIO(result.stdout), formats=("PNG",)) as image:
            image.verify()
    except (OSError, SyntaxError, ValueError) as exc:
        raise RunError("algorithm_error", "算法未返回完整的 PNG 图片。") from exc
    return result.stdout


def execute_one(session: Session, run: Run) -> None:
    run_id = run.run_id
    active = (Run.run_id == run_id, Run.status == "running")
    try:
        spec = registry.get_algorithm(run.algorithm_id, run.algorithm_version)
        if not spec or not registry.available(spec):
            raise RunError("service_unavailable", "该算法版本暂不可用，请联系管理员。")
        with session.begin():
            source = read_file(session, {"user_id": run.owner_id}, run.input_file_id)
            if source is None:
                raise RunError("input_missing", "输入文件已不可用，请重新上传。")
        output = compute(run, spec["entry"], source[1])
        with file_transaction(session) as stage:
            current = session.scalar(select(Run).where(*active).with_for_update())
            if current is None:
                return
            file = stage({"user_id": run.owner_id}, name=f"{run_id}.png",
                         media_type="image/png", data=output)
            session.add(RunOutput(run_id=run_id, file_id=file.file_id, label=spec["name"]))
            current.status = "succeeded"
            current.ended_at = datetime.now(timezone.utc)
        return
    except RunError as error:
        code, message = error.code, str(error)
    except FileTooLarge:
        code, message = "output_too_large", "结果图片超出文件大小上限，请缩小输入图片后重试。"
    except Exception:
        log.exception("无法登记运行产物：%s", run_id)
        code, message = "storage_error", "无法读取或保存文件，请稍后重试。"
    with session.begin():
        session.execute(update(Run).where(*active).values(
            status="failed", error_code=code, error_message=message, ended_at=datetime.now(timezone.utc),
        ))


def run_forever(*, once: bool = False) -> int:
    from mvstudy.domains.submissions import publish_submission_events

    engine = build_engine()
    try:
        with engine.connect() as conn:
            # 会话锁直到专用连接关闭才释放。第二个调度器不能把活跃任务判为遗留任务。
            if not conn.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": RUNNER_LOCK}):
                raise RuntimeError("当前数据库已有实验调度器运行。")
            # Web 与算法环境隔离，只由拿到锁的 worker 报告可运行版本。
            for spec in WORKER_ALGORITHMS:
                conn.execute(update(Algorithm).where(
                    Algorithm.algorithm_id == spec["algorithm_id"],
                    Algorithm.algorithm_version == spec["algorithm_version"],
                ).values(deployed=registry.available(spec)))
            conn.execute(update(Run).where(Run.status == "running").values(
                status="failed", error_code="worker_lost", error_message="运行进程中断，请重新提交。",
                ended_at=datetime.now(timezone.utc),
            ))
            conn.commit()
            while True:
                with Session(conn, expire_on_commit=False) as session:
                    run = claim(session)
                    if run:
                        execute_one(session, run)
                    events.deliver_pending(session)
                    publish_submission_events(session)
                if once:
                    return int(run is not None)
                if not run:
                    time.sleep(0.5)
    finally:
        engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_forever()
