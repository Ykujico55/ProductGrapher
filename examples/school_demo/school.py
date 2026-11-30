"""教务业务图演示入口。运行：py school.py（Python 3.10+）。"""
from reports import ReportService
from services import SchoolService
from store import SchoolStore

def main():
    store = SchoolStore()
    school = SchoolService(store)
    reports = ReportService(store)
    while True:
        print("\n1 注册学生  2 开设课程  3 选课  4 退课  5 录入成绩")
        print("6 学生成绩单  7 课程统计  0 退出")
        choice = input("请选择：").strip()
        try:
            if choice == "1":
                school.register_student(input("学号：").strip(), input("姓名：").strip(), input("专业：").strip())
            elif choice == "2":
                school.open_course(input("课程号：").strip(), input("课程名：").strip(), int(input("学分：")), int(input("容量：")))
            elif choice == "3":
                school.enroll(input("学号：").strip(), input("课程号：").strip())
            elif choice == "4":
                school.withdraw(input("学号：").strip(), input("课程号：").strip())
            elif choice == "5":
                school.record_grade(input("学号：").strip(), input("课程号：").strip(), float(input("成绩：")))
            elif choice == "6":
                print(reports.transcript(input("学号：").strip()))
            elif choice == "7":
                print(reports.course_summary(input("课程号：").strip()))
            elif choice == "0":
                return
            else:
                print("无效选项")
                continue
            if choice in "12345":
                print("操作成功")
        except ValueError as exc:
            print(f"操作失败：{exc}")

if __name__ == "__main__":
    main()
