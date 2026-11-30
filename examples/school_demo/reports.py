from store import SchoolStore
class ReportService:
    def __init__(self, store: SchoolStore):
        self.store = store
    def transcript(self, student_id):
        student = self.store.student(student_id)
        rows = []
        for enrollment in self.store.student_enrollments(student_id):
            course = self.store.course(enrollment.course_id)
            rows.append((course.title, course.credits, enrollment.grade))
        graded = [(credits, grade) for _, credits, grade in rows if grade is not None]
        average = sum(c * g for c, g in graded) / sum(c for c, _ in graded) if graded else None
        return student, rows, average
    def course_summary(self, course_id):
        course = self.store.course(course_id)
        enrollments = self.store.course_enrollments(course_id)
        grades = [e.grade for e in enrollments if e.grade is not None]
        average = sum(grades) / len(grades) if grades else None
        return course, len(enrollments), len(grades), average, sum(g >= 60 for g in grades)
