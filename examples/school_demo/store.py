from models import Student, Course, Enrollment
class SchoolStore:
    def __init__(self):
        self.students: dict[str, Student] = {}
        self.courses: dict[str, Course] = {}
        self.enrollments: dict[tuple[str, str], Enrollment] = {}
    def student(self, student_id):
        if student_id not in self.students:
            raise ValueError("学生不存在")
        return self.students[student_id]
    def course(self, course_id):
        if course_id not in self.courses:
            raise ValueError("课程不存在")
        return self.courses[course_id]
    def enrollment(self, student_id, course_id):
        key = (student_id, course_id)
        if key not in self.enrollments:
            raise ValueError("该学生尚未选修此课程")
        return self.enrollments[key]
    def course_enrollments(self, course_id):
        return [e for e in self.enrollments.values() if e.course_id == course_id]
    def student_enrollments(self, student_id):
        return [e for e in self.enrollments.values() if e.student_id == student_id]
