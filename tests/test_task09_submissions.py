"""Task 09 HTTP and service acceptance against migrated PostgreSQL."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url

from mvstudy.domains.platform import load_current_actor
from mvstudy.domains.platform.seed import seed
from mvstudy.domains.submissions import read_submission_text, SubmissionError
from mvstudy.domains.submissions.demo import (
    DEMO_ASSIGNMENT, DEMO_CLOSED, DEMO_FRESH, create_demo_app, seed_demo_data,
)
from mvstudy.domains.submissions.models import Submission, SubmissionEvent


@pytest.fixture
def app(monkeypatch, tmp_path):
    dsn = os.getenv("TASK09_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set TASK09_TEST_DATABASE_URL to a dedicated local *_task09_demo database.")
    url = make_url(dsn)
    assert (url.database or "").endswith("_task09_demo")
    assert url.host in {"127.0.0.1", "localhost", "::1"}
    schema = f"task09_test_{uuid4().hex}"
    base = create_engine(url)
    with base.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        scoped = url.update_query_dict({"options": f"-csearch_path={schema}"})
        scoped_dsn = scoped.render_as_string(hide_password=False)
        monkeypatch.setenv("DATABASE_URL", scoped_dsn)
        command.upgrade(Config("alembic.ini"), "head")
        instance = create_demo_app({
            "DATABASE_URL": scoped_dsn, "TESTING": True, "FILE_STORAGE_DIR": str(tmp_path),
            "JWT_SECRET": "task09-only-test-key-with-32-or-more-characters",
        })
        try:
            factory = instance.extensions["session_factory"]
            with factory() as session:
                seed(session)
                session.commit()
            with instance.app_context():
                seed_demo_data(factory)
            yield instance
        finally:
            instance.extensions["engine"].dispose()
    finally:
        with base.begin() as connection:
            connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        base.dispose()


def login(client, username="s01", password="Stud@123"):
    response = client.post("/api/login", json={"login": username, "password": password})
    return {"Authorization": f"Bearer {response.json['access_token']}"}


def upload(client, headers, name, data):
    response = client.post("/api/files", headers=headers, data={"file": (BytesIO(data), name)})
    assert response.status_code == 201
    return response.json["file_id"]


def submit(client, headers, aid, *files, note=""):
    return client.post(f"/api/assignments/{aid}/submissions", headers=headers, json={
        "files": [{"file_id": file_id, "kind": kind} for file_id, kind in files],
        "note": note,
    })


def zip_bytes(entries):
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for name, source in entries:
            archive.writestr(name, source)
    return data.getvalue()


def test_browser_api_chain_version_grade_source_and_permissions(app):
    client = app.test_client()
    student = login(client)
    other = login(client, "s02")
    teacher = login(client, "t01", "Teach@123")
    outside_teacher = login(client, "t02", "Teach@123")
    assignments = client.get("/api/assignments", headers=student).json["items"]
    assert len(assignments) == 3
    assert client.get("/api/assignments", headers=other).json["items"] == []
    assert client.get(f"/api/assignments/{DEMO_ASSIGNMENT}", headers=other).status_code == 404
    endpoint = f"/api/assignments/{DEMO_ASSIGNMENT}/submissions"
    v1, = client.get(endpoint, headers=student).json["items"]
    new_archive = zip_bytes([("main.py", "x = 2"), ("src/main.py", "x = 3")])
    file_id = upload(client, student, "assignment.zip", new_archive)
    result = submit(client, student, DEMO_ASSIGNMENT, (file_id, "archive"), note="第二版")
    assert result.status_code == 201, result.json
    v2, history_v1 = client.get(endpoint, headers=student).json["items"]
    assert v2["revision"] == 2 and v2["note"] == "第二版"
    assert history_v1 == v1
    assert len(client.get(endpoint, headers=teacher).json["items"]) == 2
    assert client.get(endpoint, headers=outside_teacher).status_code == 404
    assert client.get(endpoint + "?student_id=u-s02", headers=student).status_code == 404

    old, new = (f"/api/submissions/{version['submission_id']}" for version in (v1, v2))
    grade = client.get(old + "/grade", headers=student).json
    assert grade["score"] == 0 and grade["status"] == "graded" and grade["comment"]
    assert client.get(new + "/grade", headers=student).json["status"] == "pending"
    assert client.put(old + "/grade", headers=teacher, json={"score": 99}).status_code == 409
    assert client.get(old + "/grade", headers=student).json == grade
    assert client.get(old + "/grade", headers=outside_teacher).status_code == 404
    assert client.get(old + "/grade", headers=other).status_code == 404
    assert client.get(new, headers=other).status_code == 404
    assert client.get(new + f"/files/{file_id}", headers=other).status_code == 404
    assert client.get(old + f"/files/{file_id}", headers=student).status_code == 404
    assert client.get(new + f"/files/{file_id}", headers=teacher).data == new_archive

    members = {file["name"]: file for file in v2["files"] if file["parent_file_id"]}
    assert len({file["file_id"] for file in members.values()}) == 2
    factory = app.extensions["session_factory"]
    with app.app_context(), factory() as session:
        actor = load_current_actor(session, "u-t01")
        for path, source in [("main.py", "x = 2"), ("src/main.py", "x = 3")]:
            assert read_submission_text(session, actor, v2["submission_id"], members[path]["file_id"])["source"] == source
        old_source = read_submission_text(session, actor, v1["submission_id"], v1["files"][0]["file_id"])
        assert old_source["source"] == "threshold = 128\n"
        with pytest.raises(SubmissionError, match="不可读|不在可读范围"):
            read_submission_text(session, actor, v1["submission_id"], members["main.py"]["file_id"])

    with factory.begin() as session:
        session.execute(text("DELETE FROM class_members WHERE user_id = 'u-s01' AND class_id = 'c1'"))
    assert client.get("/api/assignments", headers=student).json["items"] == []
    assert client.get(f"/api/assignments/{DEMO_ASSIGNMENT}", headers=student).status_code == 404
    assert client.get(old + "/grade", headers=student).status_code == 404
    assert client.get(new, headers=student).status_code == 404
    assert submit(client, student, DEMO_ASSIGNMENT, (file_id, "archive")).status_code == 404


def test_failed_submission_is_atomic_and_does_not_emit(app):
    client = app.test_client()
    student = login(client)
    other = login(client, "s02")
    valid = upload(client, student, "ok.zip", zip_bytes([("src/main.py", "x = 1")]))
    invalid = upload(client, student, "invalid.zip", zip_bytes([("../main.py", "x = 1")]))
    unknown = upload(client, other, "private.py", b"x = 1")
    storage = Path(app.config["FILE_STORAGE_DIR"])
    before = set(path for path in storage.rglob("*") if path.is_file())
    oversized = client.post("/api/files", headers=student, data={
        "file": (BytesIO(b"x" * (10 * 1024**2 + 1)), "oversize.py"),
    })
    assert oversized.status_code == 413
    assert submit(client, student, DEMO_CLOSED, (valid, "archive")).status_code == 409
    assert submit(client, student, DEMO_FRESH, (unknown, "code")).status_code == 404
    assert submit(client, student, DEMO_FRESH, (valid, "archive"), (invalid, "archive")).status_code == 400
    assert set(path for path in storage.rglob("*") if path.is_file()) == before
    with app.extensions["session_factory"]() as session:
        assert session.scalar(select(func.count()).select_from(Submission)) == 1
        assert session.scalar(select(func.count()).select_from(SubmissionEvent)) == 1


def test_concurrent_submit_and_event_retry(app, monkeypatch):
    from mvstudy.domains import analytics
    from mvstudy.domains.experiments.worker import run_forever
    from mvstudy.domains.submissions import publish_submission_events

    receiver = analytics.record_event

    def unavailable(event, session):
        raise RuntimeError("sink unavailable")

    monkeypatch.setattr(analytics, "record_event", unavailable)
    client = app.test_client()
    student = login(client)
    f1 = upload(client, student, "a.py", b"x = 1")
    f2 = upload(client, student, "b.py", b"x = 2")

    def send(file_id):
        response = submit(app.test_client(), student, DEMO_FRESH, (file_id, "code"))
        assert response.status_code == 201, response.json
        return response.json["revision"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(send, (f1, f2))) == [1, 2]

    factory = app.extensions["session_factory"]
    monkeypatch.setattr(analytics, "record_event", receiver)
    monkeypatch.setenv("DATABASE_URL", app.config["DATABASE_URL"])
    assert run_forever(once=True) == 0
    with factory() as session:
        assert publish_submission_events(session) == 0
        assert session.scalar(text("""
            SELECT count(*) FROM learning_events WHERE type = 'submission.created'
        """)) == 3


def test_submit_automatically_delivers_persistent_event(app):
    client = app.test_client()
    student = login(client)
    file_id = upload(client, student, "submission.py", b"x = 1")
    response = submit(client, student, DEMO_FRESH, (file_id, "code"))
    assert response.status_code == 201, response.json
    with app.extensions["session_factory"]() as session:
        event = session.execute(text("""
            SELECT e.status, o.delivered_at
            FROM learning_events e JOIN submission_events o USING (event_id)
            WHERE e.type = 'submission.created' AND e.submission_id = :submission_id
        """), {"submission_id": response.json["submission_id"]}).one()
        assert event.status == "submitted"
        assert event.delivered_at is not None


def test_published_assignment_grade_round_trip(app):
    from datetime import datetime, timedelta, timezone
    from mvstudy.domains.cases.seed import seed as seed_case

    with app.app_context(), app.extensions["session_factory"]() as session:
        case_id = seed_case(session)
    client = app.test_client()
    student = login(client)
    teacher = login(client, "t01", "Teach@123")
    outside = login(client, "t02", "Teach@123")
    published = client.post("/api/assignments", headers=teacher, json={
        "class_id": "c1", "case_id": case_id, "version": 1, "kind": "experiment",
        "title": "实验", "instructions": "上传源码",
        "due_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        "allow_late": True, "allow_resubmit_after_grade": True,
    })
    assert published.status_code == 201, published.json
    aid = published.json["assignment_id"]
    path = f"/api/assignments/{aid}"
    task = client.get(path, headers=student).json
    assert task["title"] == "实验" and task["allow_late"] is True and task["allow_resubmit_after_grade"] is True

    def gradebook():
        rows = client.get(path + "/gradebook", headers=teacher).json["items"]
        assert len(rows) == published.json["recipient_count"]
        return {row["student_id"]: row["status"] for row in rows}

    assert gradebook()["u-s01"] == "missing"
    fid = upload(client, student, "main.py", b"x = 1")
    sid = submit(client, student, aid, (fid, "code")).json["submission_id"]
    grade_path = f"/api/submissions/{sid}/grade"
    assert gradebook()["u-s01"] == "pending"
    assert client.get(grade_path, headers=student).json == {
        "submission_id": sid, "status": "pending", "score": None, "comment": None,
    }
    payload = {"score": 0, "comment": "请复查参数"}
    assert client.put(grade_path, headers=outside, json=payload).status_code == 404
    assert client.put(grade_path, headers=teacher, json=payload).status_code == 200
    assert gradebook()["u-s01"] == "graded"
    for reader in (student, teacher):
        assert client.get(grade_path, headers=reader).json == {
            "submission_id": sid, "status": "graded", **payload,
        }

    replacement = upload(client, student, "main.py", b"x = 2")
    second = submit(client, student, aid, (replacement, "code"))
    assert second.status_code == 201 and second.json["revision"] == 2
    latest = second.json["submission_id"]
    assert latest != sid
    assert gradebook()["u-s01"] == "pending"
    history = client.get(path + "/submissions", headers=student).json["items"]
    assert [item["submission_id"] for item in history] == [latest, sid]
    assert client.get(f"/api/submissions/{latest}/grade", headers=student).json == {
        "submission_id": latest, "status": "pending", "score": None, "comment": None,
    }
    assert client.put(grade_path, headers=teacher, json={"score": 90}).status_code == 409
    assert client.get(grade_path, headers=student).json == {
        "submission_id": sid, "status": "graded", **payload,
    }
    peer = login(client, "s02")
    assert client.get(path, headers=peer).status_code == 200
    assert client.get(path + "/submissions", headers=peer).json["items"] == []
    for version, file_id in [(sid, fid), (latest, replacement)]:
        base = f"/api/submissions/{version}"
        for suffix in ("", "/grade", f"/files/{file_id}"):
            assert client.get(base + suffix, headers=peer).status_code == 404


def test_teacher_can_change_rules_without_rewriting_prior_submissions(app):
    client = app.test_client()
    student = login(client)
    teacher = login(client, "t01", "Teach@123")
    other = login(client, "t02", "Teach@123")
    task = f"/api/assignments/{DEMO_ASSIGNMENT}"
    version, = client.get(task + "/submissions", headers=student).json["items"]
    sid = version["submission_id"]
    grade = f"/api/submissions/{sid}/grade"
    previous_grade = client.get(grade, headers=student).json
    assert previous_grade["score"] == 0 and previous_grade["status"] == "graded"
    default = client.get(task, headers=student).json
    assert default["allow_late"] is False and default["allow_resubmit_after_grade"] is True
    assert "can_edit" not in default

    assert client.patch(task, headers=student, json={"allow_late": True}).status_code == 403
    assert client.patch(task, headers=other, json={"allow_late": True}).status_code == 404
    with app.extensions["session_factory"].begin() as session:
        session.execute(text("INSERT INTO class_members (class_id, user_id, relation) VALUES ('c1', 'u-t02', 'teacher')"))
    assert client.get("/api/assignments", headers=other).json["items"] == []
    assert DEMO_ASSIGNMENT in {
        a["assignment_id"] for a in client.get("/api/assignments?scope=teaching&class_id=c1", headers=other).json["items"]
    }
    assert client.get(task, headers=other).json["can_edit"] is False
    assert client.get(task + "/gradebook", headers=other).json["items"][0]["submission_id"] == sid
    assert client.patch(task, headers=other, json={"allow_late": True}).status_code == 403

    for invalid in [{"class_id": "c2"}, {"version": 2}, {"allow_late": "true"}, {"title": " "}, []]:
        assert client.patch(task, headers=teacher, json=invalid).status_code == 400

    # The latest version is graded, so disabling retries preserves a zero and rejects new work.
    edited = client.patch(task, headers=teacher, json={
        "title": "改期后的任务", "instructions": "交源码及结果图", "allow_resubmit_after_grade": False,
    })
    assert edited.status_code == 200 and edited.json["can_edit"] is True
    assert edited.json["due_at"] == default["due_at"]
    fid = upload(client, student, "revision.py", b"x = 2")

    def attempt():
        return submit(client, student, DEMO_ASSIGNMENT, (fid, "code"))

    assert attempt().json["error"]["code"] == "resubmit_after_grade_forbidden"
    with app.extensions["session_factory"].begin() as session:
        session.execute(text("UPDATE assignments SET due_at = now() - interval '1 day' WHERE assignment_id = :aid"),
                        {"aid": DEMO_ASSIGNMENT})
    assert attempt().json["error"]["code"] == "deadline_passed"
    assert client.patch(task, headers=teacher, json={"allow_late": True}).status_code == 200
    assert attempt().json["error"]["code"] == "resubmit_after_grade_forbidden"
    assert client.patch(task, headers=teacher, json={"allow_resubmit_after_grade": True}).status_code == 200
    accepted = attempt()
    assert accepted.status_code == 201 and accepted.json["revision"] == 2
    opened = client.patch(task, headers=teacher, json={
        "due_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(), "allow_late": False,
    })
    assert opened.status_code == 200 and attempt().json["revision"] == 3
    current = client.get(task, headers=student).json
    assert current["title"] == "改期后的任务" and current["allow_late"] is False
    for key in ("assignment_id", "class_id", "case_id", "version", "kind"):
        assert current[key] == default[key]
    assert client.get(f"/api/submissions/{sid}", headers=student).json == version
    assert client.get(grade, headers=student).json == previous_grade
    assert len(client.get(task + "/gradebook", headers=teacher).json["items"]) == 1
    with app.extensions["session_factory"].begin() as session:
        session.execute(text("DELETE FROM class_members WHERE class_id = 'c1' AND user_id = 'u-t01'"))
    assert client.patch(task, headers=teacher, json={"allow_late": True}).status_code == 404


def test_grade_waits_for_inflight_resubmission(app):
    """Pause S1 before commit and verify T4 actually waits on its transaction."""
    from threading import Event
    from time import monotonic, sleep
    from sqlalchemy import event

    client = app.test_client()
    student = login(client)
    teacher = login(client, "t01", "Teach@123")
    endpoint = f"/api/assignments/{DEMO_ASSIGNMENT}/submissions"
    old, = client.get(endpoint, headers=student).json["items"]
    grade_path = f"/api/submissions/{old['submission_id']}/grade"
    original = client.get(grade_path, headers=student).json
    fid = upload(client, student, "revision.py", b"x = 2")
    inserted, release = Event(), Event()
    writer_pid = None

    def pause_insert(mapper, connection, target):
        nonlocal writer_pid
        writer_pid = connection.scalar(text("SELECT pg_backend_pid()"))
        inserted.set()
        assert release.wait(15), "test failed to release submission"

    def grade_old():
        return app.test_client().put(grade_path, headers=teacher, json={"score": 99})

    event.listen(Submission, "after_insert", pause_insert)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            writer = pool.submit(submit, app.test_client(), student, DEMO_ASSIGNMENT, (fid, "code"))
            try:
                assert inserted.wait(5)
                grader = pool.submit(grade_old)
                deadline = monotonic() + 5
                with app.extensions["engine"].connect() as observer:
                    while not observer.scalar(text("""
                        SELECT EXISTS (
                            SELECT 1 FROM pg_stat_activity
                            WHERE datname = current_database()
                              AND :writer = ANY(pg_blocking_pids(pid))
                        )
                    """), {"writer": writer_pid}):
                        observer.rollback()
                        assert not grader.done(), "grading returned before the submission committed"
                        assert monotonic() < deadline, "no grading transaction waiting on S1"
                        sleep(0.02)
            finally:
                release.set()
            assert writer.result().status_code == 201
            response = grader.result()
            assert response.status_code == 409
            assert response.json["error"]["code"] == "stale_submission"
    finally:
        event.remove(Submission, "after_insert", pause_insert)
    assert client.get(grade_path, headers=student).json == original


def test_latest_versions_exclude_history_and_attachments(app):
    from sqlalchemy import event
    from mvstudy.domains.submissions import list_latest_submissions

    client = app.test_client()
    student = login(client)
    peer = login(client, "s02")
    factory = app.extensions["session_factory"]
    with factory.begin() as session:
        session.execute(text("""
            INSERT INTO assignment_recipients (assignment_id, student_id)
            VALUES (:aid, 'u-s02')
        """), {"aid": DEMO_FRESH})

    def send(headers, source):
        fid = upload(client, headers, "main.py", source)
        result = submit(client, headers, DEMO_FRESH, (fid, "code"))
        assert result.status_code == 201
        return result.json["submission_id"]

    send(student, b"x = 1")
    peer_id = send(peer, b"x = 2")
    student_id = send(student, b"x = 3")
    expected = [
        {"student_id": "u-s01", "submission_id": student_id, "revision": 2},
        {"student_id": "u-s02", "submission_id": peer_id, "revision": 1},
    ]
    with factory() as session:
        teacher = load_current_actor(session, "u-t01")
        owner = load_current_actor(session, "u-s01")
        outside = load_current_actor(session, "u-t02")
        statements = []

        @event.listens_for(session.connection(), "before_cursor_execute")
        def capture(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement.lower())

        assert list_latest_submissions(session, teacher, DEMO_FRESH) == expected
        assert sum("from submissions" in sql for sql in statements) == 1
        assert not any("submission_files" in sql for sql in statements)
        assert list_latest_submissions(session, teacher, DEMO_FRESH, "u-s02") == expected[1:]
        assert list_latest_submissions(session, owner, DEMO_FRESH) == expected[:1]
        for actor, target in [(owner, "u-s02"), (outside, None)]:
            with pytest.raises(SubmissionError) as error:
                list_latest_submissions(session, actor, DEMO_FRESH, target)
            assert error.value.status == 404
