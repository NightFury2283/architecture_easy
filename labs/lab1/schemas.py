from datetime import date
from typing import Optional

from pydantic import BaseModel


class Step(BaseModel):
    store: str
    action: str
    result: str


class StudentReport(BaseModel):
    # полная информация о студенте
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
    # процент посещения
    planned_lectures: int
    attended_lectures: int
    attendance_percent: float
    # период отчёта
    period_start: date
    period_end: date
    # термин в занятиях курса
    term: str
    term_courses: list[str]
    term_lectures: list[str]


class ReportResponse(BaseModel):
    term: str
    period_start: date
    period_end: date
    students: list[StudentReport]
    steps: list[Step]
