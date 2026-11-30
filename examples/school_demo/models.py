from dataclasses import dataclass
@dataclass
class Student:
    student_id: str
    name: str
    major: str
@dataclass
class Course:
    course_id: str
    title: str
    credits: int
    capacity: int
@dataclass
class Enrollment:
    student_id: str
    course_id: str
    grade: float | None = None
