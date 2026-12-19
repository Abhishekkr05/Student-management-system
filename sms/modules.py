from dataclasses import dataclass

from .models import Membership

Role = Membership.Role


@dataclass(frozen=True)
class SchoolModule:
    title: str
    description: str
    roles: tuple
    section: str


DIRECTORY_ROLES = (Role.ADMIN, Role.OFFICE)
ACADEMIC_ROLES = (Role.ADMIN, Role.OFFICE, Role.TEACHER, Role.STUDENT, Role.GUARDIAN)
FINANCE_ROLES = (Role.ADMIN, Role.FINANCE)
ALL_ROLES = tuple(Role)

MODULES = {
    "students": SchoolModule("Students", "Student accounts and their school access.", DIRECTORY_ROLES, "School office"),
    "staff": SchoolModule("Staff", "Teacher and staff accounts in this branch.", DIRECTORY_ROLES, "School office"),
    "admissions": SchoolModule("Admissions", "Applications, reviews and enrollment.", DIRECTORY_ROLES, "School office"),
    "academic-setup": SchoolModule("Academic setup", "Academic years, sections, teacher assignments and enrollment.", DIRECTORY_ROLES, "Academics"),
    "timetable": SchoolModule("Timetable", "Published class and teaching schedules.", (Role.ADMIN, Role.OFFICE, Role.TEACHER, Role.STUDENT), "Academics"),
    "attendance": SchoolModule("Attendance", "Daily attendance and corrections.", (Role.ADMIN, Role.OFFICE, Role.TEACHER, Role.STUDENT), "Academics"),
    "homework": SchoolModule("Homework", "Class assignments and due dates.", (Role.ADMIN, Role.OFFICE, Role.TEACHER, Role.STUDENT), "Academics"),
    "exams": SchoolModule("Exams", "Assessments, marking and grade publication.", (Role.ADMIN, Role.TEACHER), "Academics"),
    "report-cards": SchoolModule("Report cards", "Published results and report cards.", (Role.ADMIN, Role.STUDENT), "Academics"),
    "fees": SchoolModule("Fees", "Charges, payments, concessions and receipts.", FINANCE_ROLES, "Operations"),
    "announcements": SchoolModule("Announcements", "School and class notices.", ALL_ROLES, "Operations"),
    "reports": SchoolModule("Reports", "Account totals and school reports.", (*DIRECTORY_ROLES, Role.FINANCE), "Operations"),
    "id-cards": SchoolModule("ID cards", "Design and print student and staff ID cards.", DIRECTORY_ROLES, "Operations"),
    "accounts": SchoolModule("Accounts", "Invitations and access management.", (Role.ADMIN,), "School office"),
}
