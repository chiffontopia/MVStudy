"""04 号业务域：发布任务、固定应交名单、教师批改、成绩写入。"""
from .models import Assignment, AssignmentRecipient, Grade
from .routes import teaching_api
from .services import (
    TeachingError, 
    count_pending_grades,
    create_assignment, 
    get_gradebook, 
    grade_submission,
    experiment_recipients,
    submission_scores,
    list_assignments, # <--- 新增
    get_assignment,   # <--- 新增
    read_grade
)

__all__ = [
    "Assignment",
    "AssignmentRecipient",
    "Grade",
    "teaching_api",
    "TeachingError",
    "count_pending_grades",
    "create_assignment",
    "get_gradebook",
    "grade_submission",
    "experiment_recipients",
    "submission_scores",
    "list_assignments",
    "get_assignment",
    "read_grade"
]
