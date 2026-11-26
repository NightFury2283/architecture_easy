import json
import random
import uuid
from datetime import date, datetime, time, timedelta

from faker import Faker

SEMESTER_START = date(2025, 9, 8)       # понедельник, первая партиция attendance
WEEKS = 20                              # число партиций attendance
LECTURE, PRACTICE = "Лекция", "Практика"
LESSON_LENGTH = timedelta(minutes=90)
ELECTIVE_SHARE = 0.5                    # доля студентов, выбравших курс по выбору

# (название, семестр, часы, курс по выбору)
COURSES = [("Архитектура бизнеса в высокотехнологичных отраслях", 5, 72, False),
           ("Разработка мобильных приложений", 5, 144, False),
           ("Базы данных", 5, 108, False),
           ("Машинное обучение", 5, 72, True)]
TOPICS = ["Введение", "Архитектура", "Проектирование", "Реализация", "Тестирование",
          "Оптимизация", "Безопасность", "Масштабирование", "Развертывание",
          "Мониторинг", "Интеграция", "Итоги"]
SLOTS = [time(9, 0), time(10, 40), time(12, 40), time(14, 20)]   # слот времени на курс

# По умолчанию 2000 студентов: 40 групп по 50 человек.
def build_dataset(seed=42, n_groups=40, students_per_group=50):
    rnd = random.Random(seed)
    fake = Faker("ru_RU")
    Faker.seed(seed)

    def new_id():  # детерминированный UUID4: один seed - одни и те же ID
        return str(uuid.UUID(int=rnd.getrandbits(128), version=4))

    # --- Оргструктура ---
    univ_id, inst_id, spec_id = new_id(), new_id(), new_id()
    universities = [{"id": univ_id, "name": "РТУ МИРЭА", "short_name": "МИРЭА",
                     "address": "Москва, пр. Вернадского, 78", "founded_year": 1947}]
    institutes = [{"id": inst_id, "university_id": univ_id, "short_name": "ИКБ",
                   "name": "Институт кибербезопасности и цифровых технологий",
                   "dean": "Неизвестный Д.Д."}]
    departments = [{"id": new_id(), "institute_id": inst_id, "name": n, "short_name": s, "head": h}
                   for n, s, h in [("Кафедра финансового учета и контроля", "ФУиК", "Иванов И.И."),
                                   ("Кафедра КБ-3 «Разработка программных решений»", "КБ-3", "Петров П.П."),
                                   ("Кафедра КБ-9", "КБ-9", "Сидоров С.С.")]]
    main_dep_id = departments[1]["id"]
    specialties = [{"id": spec_id, "name": "Информационные системы и технологии", "code": "09.03.02",
                    "degree_level": "Бакалавриат", "duration_years": 4}]
    department_specialty = [{"id": new_id(), "department_id": main_dep_id,
                             "specialty_id": spec_id, "is_primary": True}]

    # --- Группы и студенты: кафедра группы = основная кафедра специальности ---
    groups, students = [], []
    for g in range(n_groups):
        group = {"id": new_id(), "specialty_id": spec_id, "department_id": main_dep_id,
                 "name": f"БСБО-{g + 1:02d}-23", "enrollment_year": 2023, "curator": fake.name()}
        groups.append(group)
        for _ in range(students_per_group):
            male = rnd.random() < 0.5
            students.append({
                "id": new_id(), "group_id": group["id"], "department_id": group["department_id"],
                "first_name": fake.first_name_male() if male else fake.first_name_female(),
                "last_name": fake.last_name_male() if male else fake.last_name_female(),
                "patronymic": fake.middle_name_male() if male else fake.middle_name_female(),
                "student_card_number": f"23Б{1000 + len(students):04d}",  # уникальный ключ Redis
                "email": fake.unique.email(),
                "enrollment_date": date(2023, 9, 1)})

    # --- Курсы и запись на курсы по выбору ---
    lecture_courses = [{"id": new_id(), "specialty_id": spec_id, "name": n, "semester": s,
                        "total_hours": h, "is_elective": e,
                        "department_id": departments[0]["id"] if idx == 0 else main_dep_id}
                       for idx, (n, s, h, e) in enumerate(COURSES)]
    student_courses = [{"id": new_id(), "student_id": s["id"], "course_id": c["id"]}
                       for c in lecture_courses if c["is_elective"]
                       for s in students if rnd.random() < ELECTIVE_SHARE]
    elected = {(x["student_id"], x["course_id"]) for x in student_courses}

    # --- Лекции, материалы, расписание ---
    lectures, lecture_materials, schedules = [], [], []
    for c_idx, course in enumerate(lecture_courses):
        for order, topic in enumerate(TOPICS, 1):
            # название курса и тема в тексте: по ним работает полнотекстовый поиск
            text = f"Курс «{course['name']}». Тема: {topic}. {fake.text(max_nb_chars=250)}"
            lecture = {"id": new_id(), "course_id": course["id"],
                       "department_id": course["department_id"],
                       "title": f"{course['name']}: {topic}", "annotation": text,
                       "lecture_type": PRACTICE if order % 4 == 0 else LECTURE,
                       "order_number": order, "requires_equipment": rnd.random() < 0.4}
            lectures.append(lecture)
            lecture_materials.append({
                "id": new_id(), "lecture_id": lecture["id"], "content_type": "PDF",
                "content_text": text, "file_url": f"http://cdn/{lecture['id']}.pdf",
                "metadata": json.dumps({"pages": rnd.randint(5, 40)})})

            # темы идут по порядку через весь семестр, курсы сдвинуты на неделю:
            # вместе они покрывают все 20 недель (партиций)
            week = (order - 1) * (WEEKS - len(COURSES)) // (len(TOPICS) - 1) + c_idx
            week_start = SEMESTER_START + timedelta(weeks=week)
            lesson_date = week_start + timedelta(days=rnd.randint(0, 4))
            start = SLOTS[c_idx]
            end = (datetime.combine(lesson_date, start) + LESSON_LENGTH).time()
            # каждое занятие проходит у каждой группы в один и тот же день
            for group in groups:
                schedules.append({
                    "id": new_id(), "lecture_id": lecture["id"], "group_id": group["id"],
                    "scheduled_date": lesson_date, "week_start_date": week_start,
                    "start_time": start, "end_time": end,
                    "classroom": f"А-{rnd.randint(100, 399)}"})

    # --- Посещаемость: у каждого студента своя ---
    students_by_group = {}
    for s in students:
        students_by_group.setdefault(s["group_id"], []).append(s)
    diligence = {s["id"]: rnd.uniform(0.3, 0.98) for s in students}
    course_of = {lec["id"]: lec["course_id"] for lec in lectures}
    elective_ids = {c["id"] for c in lecture_courses if c["is_elective"]}

    attendances = []
    for sc in schedules:
        course_id = course_of[sc["lecture_id"]]
        lesson_start = datetime.combine(sc["scheduled_date"], sc["start_time"])
        for s in students_by_group[sc["group_id"]]:
            if course_id in elective_ids and (s["id"], course_id) not in elected:
                continue  # на курс по выбору ходят только записавшиеся
            attendances.append({
                "id": new_id(), "schedule_id": sc["id"], "student_id": s["id"],
                "week_start_date": sc["week_start_date"],
                "is_present": rnd.random() < diligence[s["id"]],
                "marked_at": lesson_start + timedelta(minutes=rnd.randint(0, 15))})

    return dict(universities=universities, institutes=institutes, departments=departments,
                specialties=specialties, department_specialty=department_specialty,
                groups=groups, students=students, lecture_courses=lecture_courses,
                student_courses=student_courses, lectures=lectures,
                lecture_materials=lecture_materials, schedules=schedules, attendances=attendances)
