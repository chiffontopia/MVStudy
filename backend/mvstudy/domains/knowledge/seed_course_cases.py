"""把 15 个真实案例（2 号交付 + 项目组补齐）接入 C1 正式案例库。

为什么不改 cases/seed.py：
  demo-edge 是 02 号票的集成测试种子，tests/test_assistant_tools.py 直接断言
  它的 demo-edge-m1 等引用。这里另提供可选的导入命令，供部署真实课程材料时
  执行，不覆盖测试种子、不影响既有集成测试。

来源与边界（与 data/SUPPLEMENT_README.md 一致）：
  - 案例元信息与七段正文来自 2 号交付的 case_registry.csv / cases.md /
    material_ledger.csv；
  - 讲义、习题、参考答案来自项目组围绕正文自编的 supplementary_materials.md，
    不是课程方标注的 gold set；
  - 讲义/习题 visibility=course，参考答案 visibility=staff，
    与 2 号台账预设的可见范围一致；
  - 台账中缺件、无授权文件本体的材料不导入，图片小样本仅用于离线评测留痕。

用法（迁移后的 PostgreSQL 环境）：
    python -m mvstudy.domains.knowledge.seed_course_cases
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from mvstudy.db import build_engine, build_session_factory
from mvstudy.domains.cases import Case, CaseVersion, Material as C1Material
from mvstudy.domains.platform import User, create_file

from .course_data import cases_to_materials, parse_course_data
from .models import Material
from .supplementary_data import to_materials as supplementary_to_materials
from .supplementary_data import parse_supplementary

DATA_DIR = Path(__file__).parent / "data"
MEDIA_TYPE = "text/markdown"


@dataclass(frozen=True)
class C1Payload:
    """一份待写入 C1 的材料：知识域 Material + 写入 F1 的文件名。"""

    item: Material
    filename: str


def build_payloads(data_dir: Path = DATA_DIR) -> dict[str, list[C1Payload]]:
    """把 2 号三份材料 + 补充讲义/习题/答案整理成 case_id -> 材料清单。"""
    cases = parse_course_data(data_dir)
    supplements = {item.case_id: item for item in parse_supplementary(data_dir)}
    supp_materials = supplementary_to_materials(list(supplements.values()), version=1)

    by_case: dict[str, list[C1Payload]] = {}
    for item in cases_to_materials(cases) + supp_materials:
        by_case.setdefault(item.case_id, []).append(
            C1Payload(item=item, filename=f"{item.material_id}.md")
        )
    return by_case


def seed_course_cases(session: Session, data_dir: Path = DATA_DIR) -> list[str]:
    """幂等导入 15 个案例；返回本次导入的 case_id 列表。"""
    cases = parse_course_data(data_dir)
    payloads = build_payloads(data_dir)
    maintainer = session.execute(select(User).where(User.login == "t01")).scalar_one_or_none()
    if maintainer is None:
        raise SystemExit("请先执行平台种子：python -m mvstudy.domains.platform.seed")
    actor = {
        "user_id": maintainer.user_id,
        "display_name": maintainer.display_name,
        "role_id": maintainer.role_id,
        "permissions": ["case.read", "case.write"],
        "classes": [],
    }

    imported: list[str] = []
    for case in cases:
        if session.get(Case, case.case_id) is not None:
            continue
        files = [
            create_file(
                session,
                actor,
                name=payload.filename,
                media_type=MEDIA_TYPE,
                data=payload.item.content.encode("utf-8"),
            )
            for payload in payloads.get(case.case_id, [])
        ]
        session.add(Case(case_id=case.case_id, current_version=case.version))
        session.add(CaseVersion(
            case_id=case.case_id,
            version=case.version,
            title=case.title,
            category=case.category or "视觉课程",
            level=case.level or "课程",
            description=case.description or case.source_paper,
        ))
        session.flush()
        for payload, row in zip(payloads.get(case.case_id, []), files):
            item = payload.item
            session.add(C1Material(
                material_id=item.material_id,
                case_id=case.case_id,
                version=case.version,
                kind=item.kind,
                file_id=row.file_id,
                title=item.title,
                visibility=item.visibility,
            ))
        session.commit()
        imported.append(case.case_id)
    return imported


def main() -> None:
    session = build_session_factory(build_engine())()
    try:
        imported = seed_course_cases(session)
    finally:
        session.close()
    print(f"C1 真实案例导入完成：{len(imported)} 个案例")
    for case_id in imported:
        print(f"  {case_id}")


if __name__ == "__main__":
    main()
