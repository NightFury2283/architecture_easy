from datetime import date

from pydantic import BaseModel


class Step(BaseModel):
    store: str
    action: str
    result: str


class GroupInfo(BaseModel):
    group_id: str
    group_name: str
    enrollment_year: int
    curator: str | None = None
    specialty_id: str
    specialty_name: str
    specialty_code: str
    degree_level: str
    duration_years: int | None = None
    department_id: str
    department_name: str
    institute_id: str
    institute_name: str
    university_id: str
    university_name: str
    student_count: int


class CourseHours(BaseModel):
    course_id: str
    course_name: str
    specialty_id: str
    semester: int
    total_hours: int | None = None
    is_elective: bool
    is_enrolled: bool
    planned_lectures: int
    attended_lectures: int
    planned_hours: int
    attended_hours: int


class StudentHours(BaseModel):
    student_id: str
    student_card_number: str
    first_name: str
    last_name: str
    patronymic: str | None = None
    email: str | None = None
    enrollment_date: date | None = None
    group_id: str
    department_id: str
    courses: list[CourseHours]
    total_planned_hours: int
    total_attended_hours: int


class ReportResponse(BaseModel):
    group: GroupInfo
    period_start: date | None = None
    period_end: date | None = None
    academic_hours_per_lecture: int = 2
    students: list[StudentHours]
    steps: list[Step]
