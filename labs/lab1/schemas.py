from datetime import date
from typing import Optional

from pydantic import BaseModel


class Step(BaseModel):
    """Шаг выполнения запроса: хранилище, действие, результат."""
    store: str
    action: str
    result: str


class CourseMatch(BaseModel):
    """Курс с найденными лекциями, назначенными в выбранном периоде."""
    course_id: str
    course_name: str
    semester: int
    lectures_count: int


class StudentReport(BaseModel):
    """Строка отчёта: полная информация о студенте и его посещаемость."""
    student_id: str
    student_card_number: str
    last_name: str
    first_name: str
    patronymic: Optional[str] = None
    email: Optional[str] = None
    enrollment_date: Optional[date] = None
    group_name: str
    specialty_name: str
    specialty_code: str
    degree_level: str
    department_name: str
    institute_name: Optional[str] = None
    university_name: Optional[str] = None
    planned_lectures: int
    attended_lectures: int
    attendance_percent: float


class ReportResponse(BaseModel):
    """Отчёт: период, термин в занятиях курсов, студенты и последовательность выполнения."""
    term: str
    period_start: date
    period_end: date
    matched_lectures: int  # уникальные lecture.id, не занятия всех групп
    matched_courses: list[CourseMatch]
    students: list[StudentReport]
    steps: list[Step]
