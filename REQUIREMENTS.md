# School Management System requirements

**Status** Draft v0.1 · Proposed MVP for review  
**Product** Multi-tenant school management web application

## 1. Purpose and scope

Each school gets its own workspace for administration, academic operations and basic fee management. School staff, teachers and students sign in with individual credentials and see the records and actions permitted by their school membership. A student can view their own published academic information, and a teacher can manage the classes and subjects assigned to them.

**Working assumptions.** One school is one tenant. A school group and its campuses are deferred until the organization model is confirmed. The MVP is a responsive web application. A platform operator initially onboards schools, while school administrators manage day-to-day operations. Grading, school calendars and fee policies vary by school. This draft assumes manual recording of payments, with card processing deferred.

## 2. Roles and permissions

| Role | Permitted scope |
| --- | --- |
| Platform operator | Provision, suspend and reactivate schools, invite the first school admin and see platform operational metrics. Access to school records requires an explicitly authorized, time-limited and audited support workflow if that capability is introduced. |
| School administrator | Manage their school's profile, accounts, roles, academic structure, rosters, admissions, schedules, announcements and authorized reports. Assign specific approval and finance permissions to named staff. |
| Office staff | Maintain student and staff records, enrollments and imports where delegated. Finance actions require a separate finance permission. |
| Finance staff | Manage fees, payments, receipts and finance reports for their school. Academic record access is limited to the identifying and enrollment details required for billing. |
| Teacher | View assigned rosters and timetable, record attendance for assigned classes, enter marks for assigned assessments and post classwork to assigned classes. Publication and correction rights depend on delegated permissions. |
| Student | View their own profile, attendance, timetable, assignments, published results and targeted announcements. Update only explicitly allowed contact or account preferences. |
| Parent or guardian | Guardian contact details can be maintained by staff in the MVP. A separate login and verified student linking are proposed for a later phase. |

Permissions are denied by default. Every server-side action checks active school membership, role and resource scope, including when a user holds more than one role. A school-specific sign-in route or school selector sets the workspace context. A user with approved memberships in multiple schools must explicitly switch context.

## 3. Functional requirements

All requirements in this table are proposed for the MVP. Each acceptance check is an example for implementation and testing.

| ID | Requirement | Acceptance check |
| --- | --- | --- |
| SMS-01 | Provision a school with a unique school code, lifecycle status, timezone, locale, currency and initial admin invitation. Record provisioning and status changes. | A new admin accepts their invitation and configures the school. Suspending the school blocks its active sessions and tenant processing, and reactivation preserves history. |
| SMS-02 | Enforce tenant isolation on reads and writes, including record lookup, search, exports, files, background jobs, notifications and caches. Resolve tenant scope from verified membership. Prevent relationships that join records across schools. | With two populated tenants, staff in one tenant cannot read, change, download or receive records belonging to the other, even when a valid foreign record ID is supplied. |
| SMS-03 | Issue personal credentials using expiring invitations or one-time activation. Support a school-scoped username and an approved recovery flow for students without email. Require MFA for platform and school administrators. Log invitations, resets, role changes and deactivations. | Deactivating a teacher revokes access for that school without removing their historical work. Reusing an activation link fails. A student can recover access using the school's approved process. |
| SMS-04 | Configure academic years, terms, holidays, grade levels, sections, subjects, grading rules and teacher assignments. Keep historical years accessible to authorized staff. | An admin opens a new academic year and assigns a teacher to a subject and section without changing the previous year's roster. |
| SMS-05 | Admit and maintain students, guardian contacts, school admission numbers, staff profiles and enrollment history. Support joining, promotion, transfer and withdrawal with effective dates. Provide CSV imports with preview, validation and row-level feedback. | Import detects duplicate admission numbers within the school. A transferred student leaves the current roster on the effective date and retains historical attendance and results. |
| SMS-06 | Build and publish timetables with periods, sections, teachers and optional rooms. Detect teacher, section and room conflicts. Teachers and students can view their own published schedules. | A schedule with the same teacher assigned to two simultaneous periods cannot be published until resolved. |
| SMS-07 | Capture daily attendance per section with present, absent, late and excused states. Limit marking to assigned teachers or delegated staff. Record correction reason, actor and timestamps. | Saving the same roster twice creates one attendance record per student per school day. A permitted correction appears in the audit history and attendance report. |
| SMS-08 | Let teachers post homework with instructions, due dates and authorized attachments for assigned classes. Display published work in student accounts. | A teacher posts homework to their section and only eligible students and permitted staff can retrieve it or its attachments. |
| SMS-09 | Configure assessments, maximum marks, grading scales and exceptions such as absent or exempt. Support draft marks, validation, review, publication and report cards. Require approval and audit history for corrections after publication. | Draft marks are hidden from students. An assigned teacher can enter valid marks, an authorized approver can publish, and each student sees their own report card. |
| SMS-10 | Define fee schedules, issue charges, apply authorized concessions, record partial or full manual payments and issue receipts. Preserve transaction history through reversals and record the reason. | Retrying a payment submission does not create a second payment or receipt. A reversal restores the correct outstanding balance while preserving both entries. |
| SMS-11 | Publish announcements to a school, section or role. Show notifications in the portal and support scheduled publishing in the school's timezone. | A section announcement appears at the scheduled time for its intended audience only. |
| SMS-12 | Provide role-scoped dashboards and reports for enrollment, attendance, results and fees, with date or term filters and authorized CSV exports. | An office user can export a permitted enrollment report. A teacher cannot export another teacher's roster without delegation. |
| SMS-13 | Maintain school-scoped audit events for sensitive administrative actions, including role changes, exports, enrollment changes, fee reversals and published grade corrections. Capture actor, action, target, timestamp and reason when applicable. | An authorized reviewer can see who changed a published grade, when and why. Ordinary school users cannot modify audit entries. |

## 4. Core data and business rules

- **Identity and membership.** School, User, SchoolMembership, Role, Permission and Invitation. Store identity separately from school membership so a user can be deactivated in one school without losing other authorized memberships.
- **People and academics.** Student, GuardianContact, StaffProfile, AcademicYear, Term, GradeLevel, Section, Subject, Enrollment and TeachingAssignment. Each enrollment has effective dates. Student admission numbers are unique within a school. Keep academic history when a student changes section or leaves.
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

A guardian portal, online payments, assignments with student submissions and feedback, self-service school registration, subscriptions, multi-campus governance, native mobile apps, email or SMS notification integrations, library, transport, hostel, inventory, staff leave, payroll, and accounting integrations. Prioritize these with pilot schools based on their day-to-day needs.

## 8. Decisions to confirm

| Decision | Draft assumption or input needed |
| --- | --- |
| Launch market | Confirm country or region, applicable student-data obligations, languages, currency and retention periods. |
| Tenant model | Confirm whether branches of a school group must share users or reporting at launch. |
| Sign-in and recovery | Confirm whether teachers use email, whether students have email or admission-number usernames, and who can verify recovery and issue one-time activation. |
| Approvals | Confirm who publishes grades, corrects attendance, reverses fees and can export records. |
| Academic and finance policy | Confirm daily versus period attendance, grading and report-card formats, fee schedules, concessions, receipt numbering and whether students should see fee balances. |
| Pilot sizing and data migration | Confirm school count, students per school, concurrent users, legacy data sources, CSV fields and onboarding support needs. |
| MVP scope | Confirm whether parent access, online payments, online admissions or any proposed follow-on module is required for the first release. |
