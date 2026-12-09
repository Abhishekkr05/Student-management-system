# School Management System requirements

**Status** Draft v0.2 · First-release scope updated
**Product** Multi-tenant school management web application

## 1. Purpose and scope

Each school gets its own workspace for administration, academic operations and basic fee management. School staff, teachers and students sign in with individual credentials and see the records and actions permitted by their school membership. A student can view their own published academic information, and a teacher can manage the classes and subjects assigned to them.

**Launch decisions.** The first release targets India, supports English and Hindi, and uses INR (₹). Each branch is a school tenant. A school group can contain multiple branches and share user identities through explicit memberships and group reports through a separate permission. The initial sizing baseline is 10 schools with up to 2,000 students each. The first release includes a parent portal, online admissions and online payments alongside manual payment recording.

**Working assumptions.** The application is a responsive web app. A platform operator initially onboards schools and school administrators manage their daily operations. Use daily attendance as the initial workflow. School-specific grading, report card formats, fee schedules, concessions and receipt numbering remain configurable pending pilot confirmation.

## 2. Roles and permissions

| Role | Permitted scope |
| --- | --- |
| Platform operator | Provision, suspend and reactivate schools, invite the first school admin and see platform operational metrics. Access to school records requires an explicitly authorized, time-limited and audited support workflow if that capability is introduced. |
| School administrator | Manage their school's profile, accounts, roles, academic structure, rosters, admissions, schedules, announcements and authorized reports. Assign specific approval and finance permissions to named staff. |
| Office staff | Maintain student and staff records, enrollments and imports where delegated. Finance actions require a separate finance permission. |
| Finance staff | Manage fees, payments, receipts and finance reports for their school. Academic record access is limited to the identifying and enrollment details required for billing. |
| Teacher | View assigned rosters and timetable, record attendance for assigned classes, enter marks for assigned assessments and post classwork to assigned classes. Teachers can publish grades and correct attendance for their assigned classes, with audited changes. |
| Student | View their own profile, attendance, timetable, assignments, published results and targeted announcements. Update only explicitly allowed contact or account preferences. |
| Parent or guardian | Parents sign in independently and access records and fee information only for students linked through a verified guardian relationship. |

Permissions are denied by default. Every server-side action checks active school membership, role and resource scope, including when a user holds more than one role. A school-specific sign-in route or school selector sets the workspace context. A user with approved memberships in multiple schools must explicitly switch context.

## 3. Functional requirements

All requirements in this table are proposed for the MVP. Each acceptance check is an example for implementation and testing.

| ID | Requirement | Acceptance check |
| --- | --- | --- |
| SMS-01 | Provision a school with a unique school code, lifecycle status, timezone, locale, currency and initial admin invitation. Record provisioning and status changes. | A new admin accepts their invitation and configures the school. Suspending the school blocks its active sessions and tenant processing, and reactivation preserves history. |
| SMS-02 | Enforce tenant isolation on reads and writes, including record lookup, search, exports, files, background jobs, notifications and caches. Resolve tenant scope from verified membership. Prevent relationships that join records across schools. | With two populated tenants, staff in one tenant cannot read, change, download or receive records belonging to the other, even when a valid foreign record ID is supplied. |
| SMS-03 | Issue personal credentials using expiring invitations or one-time activation. Support email or Indian mobile number sign-in. Students must have at least one verified recovery contact. Support verified email and SMS recovery and school administrator–verified one-time activation. Recovery for a shared account must protect all linked school memberships. Require MFA for platform and school administrators. Log invitations, resets, role changes and deactivations. | Deactivating a teacher revokes access for that school without removing their historical work. Reusing an activation link fails. A student can recover access using the school's approved process. |
| SMS-04 | Configure academic years, terms, holidays, grade levels, sections, subjects, grading rules and teacher assignments. Keep historical years accessible to authorized staff. | An admin opens a new academic year and assigns a teacher to a subject and section without changing the previous year's roster. |
| SMS-05 | Admit and maintain students, guardian contacts, school admission numbers, staff profiles and enrollment history. Support joining, promotion, transfer and withdrawal with effective dates. Provide CSV imports with preview, validation and row-level feedback. | Import detects duplicate admission numbers within the school. A transferred student leaves the current roster on the effective date and retains historical attendance and results. |
| SMS-06 | Build and publish timetables with periods, sections, teachers and optional rooms. Detect teacher, section and room conflicts. Teachers and students can view their own published schedules. | A schedule with the same teacher assigned to two simultaneous periods cannot be published until resolved. |
| SMS-07 | Capture daily attendance per section with present, absent, late and excused states. Limit marking to assigned teachers or delegated staff. Record correction reason, actor and timestamps. | Saving the same roster twice creates one attendance record per student per school day. A permitted correction appears in the audit history and attendance report. |
| SMS-08 | Let teachers post homework with instructions, due dates and authorized attachments for assigned classes. Display published work in student accounts. | A teacher posts homework to their section and only eligible students and permitted staff can retrieve it or its attachments. |
| SMS-09 | Configure assessments, maximum marks, grading scales and exceptions such as absent or exempt. Support draft marks, validation, review, publication and report cards. Require approval and audit history for corrections after publication. | Draft marks are hidden from students. An assigned teacher can enter valid marks, the assigned teacher can publish, and each student sees their own report card. |
| SMS-10 | Define fee schedules, issue charges, apply authorized concessions, record partial or full manual payments and issue receipts. Preserve transaction history through reversals and record the reason. | Retrying a payment submission does not create a second payment or receipt. A reversal restores the correct outstanding balance while preserving both entries. |
| SMS-11 | Publish announcements to a school, section or role. Show notifications in the portal and support scheduled publishing in the school's timezone. | A section announcement appears at the scheduled time for its intended audience only. |
| SMS-12 | Provide role-scoped dashboards and reports for enrollment, attendance, results and fees, with date or term filters and authorized CSV exports. | An office user can export a permitted enrollment report. A teacher cannot export another teacher's roster without delegation. |
| SMS-13 | Maintain school-scoped audit events for sensitive administrative actions, including role changes, exports, enrollment changes, fee reversals and published grade corrections. Capture actor, action, target, timestamp and reason when applicable. | An authorized reviewer can see who changed a published grade, when and why. Ordinary school users cannot modify audit entries. |

## 4. Core data and business rules

- **Identity and membership.** School, User, SchoolMembership, Role, Permission and Invitation. Store identity separately from school membership so a user can be deactivated in one school without losing other authorized memberships.
- **People and academics.** Student, GuardianContact, StaffProfile, AcademicYear, Term, GradeLevel, Section, Subject, Enrollment and TeachingAssignment. Each enrollment has effective dates. Student admission numbers are unique within a school. Keep academic history when a student changes section or leaves. Group reporting scope is granted independently of branch memberships.
- **Operations.** TimetableEntry, AttendanceRecord, Assignment, Assessment, Mark, ReportCard and Announcement. Draft and published states control student visibility. Attendance uses the school's local date. A student needs a valid enrollment on the applicable date for roster-based actions.
- **Finance.** FeeSchedule, Charge, Concession, Payment, PaymentAllocation and Receipt. Use fixed-precision amounts and school currency. Payment recording and receipt issuance succeed as one operation. Payment allocations and reversals determine the outstanding balance.
- **Files and audits.** Attachments, export jobs and audit events carry tenant scope. Authorize file access at download time. Keep audit events append-only and avoid storing credentials or unnecessary student information in logs.
- **Retry and concurrency.** Imports, payment submissions and publication jobs must tolerate retries. Concurrent edits to marks, attendance and finance records must prevent silent overwrites or duplicate records.

## 5. Non-functional requirements

| ID | Requirement |
| --- | --- |
| NFR-01 | Encrypt traffic, stored sensitive data and backups. Use secure sessions, approved password hashing or managed identity, rate limits, and prompt invalidation after password resets and permission changes. Test authenticated and unauthorized access to every tenant-facing resource type. |
| NFR-02 | Collect the minimum student and guardian information needed. Define retention, archival, correction and deletion workflows, including access requests and backups, once the launch jurisdiction and school obligations are confirmed. Limit access to minors' records by role and purpose. |
| NFR-03 | Support keyboard navigation, visible focus, labeled forms, understandable errors and responsive layouts. Target WCAG 2.2 AA for key workflows. |
| NFR-04 | Proposed pilot targets are 99.9% monthly availability, a 95th-percentile response time under 2 seconds for common interactive operations under an agreed peak load, and background processing for large imports and exports. Confirm the load profile, dataset size and measurement method before setting a release threshold. |
| NFR-05 | Proposed recovery targets are a maximum of 24 hours of data loss and service restoration within 8 hours. Run a restore exercise before the pilot and verify restored records, permissions and tenant isolation. |
| NFR-06 | Monitor errors, job failures and key workflow latency. Alert operators on service and backup failures. Use correlation IDs for investigation and keep sensitive payloads out of logs and metrics. |
| NFR-07 | Apply school-specific timezone, academic calendar, grading and currency display consistently across screens, reports and notifications. |

## 6. Development sequence and release acceptance

1. **Tenant and identity foundation.** Provision schools, implement personal sign-in and school-scoped permissions, and verify isolation using two seeded tenants.
2. **School setup and enrollment.** Configure academic structure, import people and rosters, assign teachers and publish timetables.
3. **Teacher and student workflows.** Record attendance, publish classwork and announcements, enter marks and publish report cards to student accounts.
4. **Finance, reporting and pilot readiness.** Record fees and payments, run exports, verify audit trails, exercise backup restoration and validate accessibility and performance targets.

The MVP is ready for a school pilot when an administrator can onboard and configure a school, a teacher can run a class workflow, and a student can sign in and view their own published records. Acceptance must also verify data isolation across schools and between students in the same school, revoked access for disabled accounts, continued access to historical records after year rollover, accurate payment balances and recovery from backup.

## 7. Proposed follow-on scope

Assignments with student submissions and feedback, self-service school registration, subscriptions, multi-campus governance, native mobile apps, email or SMS notification integrations, library, transport, hostel, inventory, staff leave, payroll, and accounting integrations. Prioritize these with pilot schools based on their day-to-day needs.

## 8. Additional first-release requirements

| ID | Requirement | Acceptance check |
| --- | --- | --- |
| SMS-14 | Support school groups with explicit multi-branch memberships and separate group reporting grants. | A shared teacher uses one account for assigned branches. A group reporter can view permitted aggregates without receiving access to individual records. |
| SMS-15 | Offer a guardian portal with a verified, revocable link between a guardian account and each student. | A guardian can access a linked student's published records and fees. Revoking the link removes access immediately. |
| SMS-16 | Accept online school admission applications, securely collect required information and documents, and let office staff review, approve or reject and convert an approved application to an enrollment. | Repeated approval creates one student enrollment. Applicants can see only their own application status. |
| SMS-17 | Accept INR payments through a selected payment gateway. Verify signed callbacks, match the amount and school, process events idempotently and reconcile charges, payments and refunds. Finance staff authorize and audit reversals and fee exports. | A duplicate callback produces a single receipt. A cross-school or mismatched callback cannot change the balance. |
| SMS-18 | Support English and Hindi for key school and family workflows, INR display, and India-local date and time conventions. | The same fee balance and due date display correctly in both languages, and a language switch preserves the selected school. |
| SMS-19 | Confirm applicable Indian student-data obligations, including the Digital Personal Data Protection Act and Rules and their effective dates before pilot use. Map notices, child and guardian workflows, retention, rights requests and incident handling to applicable obligations. | The launch team signs off on a documented privacy review and tests any required guardian verification and consent flows. |

## 9. School pages and ID cards

| ID | Requirement | Acceptance check |
| --- | --- | --- |
| SMS-20 | Give each school module its own page and show navigation according to the current school membership and role. | A teacher can open academic pages and receives no access to branch account administration. Switching schools changes module scope. |
| SMS-21 | Allow school administrators and office staff to create, edit and print student, teacher and staff ID cards. Offer Classic, Modern and Portrait layouts with selectable color palettes and a live preview. | Saving a Portrait card preserves its color and fields. It can be re-opened and printed from the issuing school only. Duplicate ID numbers for the same holder type and school are rejected. |

## 10. Open pilot decisions

- Confirm whether any schools need period attendance. Confirm grading scales, report-card layouts, fee schedules, concessions, receipt series and whether students themselves can see balances.
- Confirm concurrent load, legacy data sources, import format and onboarding needs separately from the 20,000-student sizing baseline.
- Choose the email, SMS and payment providers, and confirm additional modules if required for the first release.
