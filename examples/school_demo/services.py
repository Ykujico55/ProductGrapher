from models import Student, Course, Enrollment
from store import SchoolStore
class SchoolService:
    def __init__(self, store: SchoolStore):
        self.store = store
    def register_student(self, student_id, name, major):
        if not all((student_id, name, major)):
            raise ValueError("学号、姓名和专业不能为空")
        if student_id in self.store.students:
            raise ValueError("学号已存在")
        self.store.students[student_id] = Student(student_id, name, major)
    def open_course(self, course_id, title, credits, capacity):
        if not course_id or not title or credits <= 0 or capacity <= 0:
            raise ValueError("课程信息无效")
        if course_id in self.store.courses:
            raise ValueError("课程号已存在")
        self.store.courses[course_id] = Course(course_id, title, credits, capacity)
    def enroll(self, student_id, course_id):
        self.store.student(student_id)
        course = self.store.course(course_id)
        key = (student_id, course_id)
        if key in self.store.enrollments:
            raise ValueError("不可重复选课")
        if len(self.store.course_enrollments(course_id)) >= course.capacity:
            raise ValueError("课程已满")
        self.store.enrollments[key] = Enrollment(student_id, course_id)
    def withdraw(self, student_id, course_id):
        enrollment = self.store.enrollment(student_id, course_id)
        if enrollment.grade is not None:
            raise ValueError("已录入成绩，不能退课")
        del self.store.enrollments[(student_id, course_id)]
    def record_grade(self, student_id, course_id, grade):
        if not 0 <= grade <= 100:
            raise ValueError("成绩须在 0 到 100 之间")
        self.store.enrollment(student_id, course_id).grade = grade
