from app.domain.contract_types import ConsentPurpose, DataCategory

# V1 is a fixed scope. New purposes/categories require a new explicit grant.
CATEGORIES: dict[ConsentPurpose, tuple[DataCategory, ...]] = {
    "material_processing": ("course_text", "source_metadata"),
    "assessment_generation": ("course_text", "source_metadata", "knowledge_summary"),
    "plan_generation": (
        "knowledge_summary",
        "mastery_summary",
        "exam_schedule",
        "availability",
        "task_progress",
    ),
    "course_question": ("course_text", "source_metadata", "user_question"),
}


V1_PURPOSES = ("material_processing", "assessment_generation", "plan_generation", "course_question")
CATEGORIES["ai_learning_v1"] = (
    "course_text",
    "source_metadata",
    "knowledge_summary",
    "mastery_summary",
    "exam_schedule",
    "availability",
    "task_progress",
    "user_question",
)
