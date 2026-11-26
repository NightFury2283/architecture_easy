from pydantic import BaseModel


class Step(BaseModel):
    store: str
    action: str
    result: str


class GroupAudience(BaseModel):
    """Уникальные слушатели группы по всем проведениям."""
    is_special_discipline: bool
    group_id: str
    group_name: str
    enrollment_year: int
    listeners_count: int
    scheduled_classes_count: int


class LectureAudience(BaseModel):
    """Полные предметные поля lecture и слушатели назначенных занятий."""
    lecture_id: str
    course_id: str
    title: str
    annotation: str | None = None
    lecture_type: str
    order_number: int
    requires_equipment: bool
    is_special_discipline: bool | None
    department_id: str
    department_name: str
    institute_name: str
    university_name: str
    scheduled_classes_count: int
    total_listeners_count: int
    required_room_capacity: int
    groups: list[GroupAudience]


class CourseAudience(BaseModel):
    """Полные предметные поля курса, специальность и итог по возвращённым занятиям."""
    course_id: str
    course_name: str
    semester: int
    total_hours: int | None = None
    is_elective: bool
    specialty_id: str
    specialty_name: str
    specialty_code: str
    degree_level: str
    specialty_duration_years: int | None = None
    total_enrolled_students: int
    required_room_capacity: int
    lectures: list[LectureAudience]


class ReportResponse(BaseModel):
    semester: int
    enrollment_year: int
    courses: list[CourseAudience]
    steps: list[Step]
