# Student Management System

Django web application for school groups in India. See [REQUIREMENTS.md](REQUIREMENTS.md) for the first-release scope and policy decisions.

## Run locally

Python 3.12 or later is required.

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
export SMS_DEVELOPMENT=1
python manage.py migrate
python manage.py provision_school north "North Campus" admin@example.test --group-slug example --group-name "Example Schools"
python manage.py runserver
```

Open the printed activation path under `http://127.0.0.1:8000` in a signed-out browser. Set the administrator's password, sign in with the email address, and create invitations in the school workspace. Deliver each 24-hour link privately after checking the recipient's identity. Teachers, students and delegated staff can sign in with their invited email address or Indian mobile number. An existing account must sign in before accepting access to another school.

To add another branch, provision it with the same group slug. To grant a verified account the group's aggregate reporting permission, run `python manage.py grant_group_reporting example admin@example.test`. A school administrator's access to their own branch does not itself grant group reporting access.

Run `python manage.py test` with the same development settings. Use synthetic data for development. SQLite and manual invitation delivery are development choices. The first-release gates include a production database, administrator MFA, authentication rate limiting, verified email and SMS recovery, complete Hindi translations, and privacy review before handling real student data.

## School pages and ID cards

Open a school workspace to navigate to dedicated pages. Student and staff pages currently list accounts, and Reports shows active account totals. Pages for the academic, admissions and finance workflows are present while those features are developed.

School admins and office staff can open **ID cards** to create a card, choose a layout and color, and see a live preview. After saving, use **Print or save PDF** from the card page. In the print dialog select actual size or 100% scale and enable background graphics when required by the browser. Only authorized staff at the issuing school can access a saved card.

Set `SMS_PUBLIC_ORIGIN` to the HTTPS site origin behind a preview or reverse proxy so invitation URLs use the correct public origin.

## Academic setup and attendance

1. In **Academic setup**, add an academic year and a section.
2. In **Accounts**, invite the teachers and students who need access. After they activate, assign the teachers to a section and enroll its students with the dates they attend.
3. Open **Attendance**, choose a section and date, and mark each student. School administrators and assigned teachers can write attendance. Office staff can view registers.
4. Correct an existing status with a reason. Students see their own saved statuses in **Attendance**.

Enrollment dates are inclusive. This increment supports daily attendance, with class and section names configured per academic year. Period attendance, attendance exports and a transfer or withdrawal editor are future work.

## Homework

Assign a teacher to a section in **Academic setup**. The teacher can then open **Homework**, select that section, add instructions and a due date, and save a draft. Open the draft and select **Publish homework** to share it with students enrolled in that section on the publication date. Published homework stays available to those students while their school membership remains active. Published assignments cannot currently be edited. Attachments and student submissions are planned separately.

## Account security

School administrators, group reporters, and platform superusers use an authenticator app outside development. Set `SMS_REQUIRE_ADMIN_MFA=1` to test this locally. After password sign-in, enter the displayed setup key into a time-based authenticator and verify its six-digit code. Each subsequent sign-in requires a fresh code.

Use **Forgot your password?** to request a 15-minute link sent to an email address or mobile number already registered on the account. Possession of the link verifies the contact for that reset. A password reset invalidates password sessions and keeps any confirmed authenticator. A school administrator can still issue a one-time invitation to activate a new account or add a branch membership. The invitation cannot reset a shared account's password.

For local testing, set `SMS_DEVELOPMENT=1` and `SMS_RECOVERY_CONSOLE=1` to see synthetic recovery links in the terminal. Sign-in limits apply per login identifier and source address. Deployments should run `python manage.py purge_security_attempts` periodically to remove expired counters.

## Private staging

Use synthetic data and a private HTTPS ingress. Install `requirements-staging.txt` on Linux, and set these variables through the host's secret and configuration management.

| Purpose | Variables |
| --- | --- |
| Site | `SMS_SECRET_KEY`, `SMS_ALLOWED_HOSTS`, `SMS_PUBLIC_ORIGIN` and `SMS_TRUSTED_ORIGINS`. Set the public origin and trusted origins to the external HTTPS origin. Leave `SMS_DEVELOPMENT` unset. |
| PostgreSQL | `SMS_POSTGRES_HOST`, `SMS_POSTGRES_PORT` (default 5432), `SMS_POSTGRES_DB`, `SMS_POSTGRES_USER` and `SMS_POSTGRES_PASSWORD`. Use a private database connection. |
| Reverse proxy | Set `SMS_TRUST_HTTPS_PROXY=1` only when the private ingress overwrites the forwarded protocol header and controls access to the backend. Rate limits use the source address presented by the immediate connection. |
| SMTP email | `SMS_SMTP_HOST`, `SMS_SMTP_PORT`, `SMS_SMTP_USER`, `SMS_SMTP_PASSWORD`, `SMS_SMTP_TLS` and `SMS_FROM_EMAIL`. Verify using a staging SMTP account. |
| SMS | `SMS_TWILIO_ACCOUNT_SID`, `SMS_TWILIO_AUTH_TOKEN` and `SMS_TWILIO_SENDER`. Verify delivery and sender eligibility in the intended market before enabling live recovery. |

Run `python manage.py migrate`, provision a synthetic school, then serve `sms.wsgi:application` with Gunicorn. Bind only to the interface needed by the private ingress. Share activation links privately and avoid reporting reset or activation URLs in access logs.

## Terms, timetables and classroom tools

- In **Academic setup**, office staff can add terms within an academic year and add subjects to the school's catalog. Use **Transfer or withdraw** to end a roster entry without deleting its attendance history. Choose a destination section to start a new enrollment on the effective date.
- In **Timetable**, open a term, add recurring periods, resolve conflicts, and publish the schedule. Teachers see their own periods. Students see their enrolled section's timetable for the selected date. Published timetables are read-only in this increment.
- In **Homework**, drafts may contain one PDF of up to 2 MB. The download uses the same school, role and enrollment checks as the assignment page.
- In **Announcements**, administrators and office staff can target the school, a role or a section. Assigned teachers can post to their sections. Scheduled notices appear in the portal at the selected school-local time.
- In a section's **Attendance** register, select a date and use **Download CSV** to export that day's roster and statuses. Staff permissions are the same as for the register.

## Exams and report cards

1. A school administrator opens **Exams**, adds a grading scale, and creates an assessment for a term, section, and subject. Assign a teacher from that section. The scale uses minimum percentages and includes a grade starting at 0.
2. The assigned teacher opens the assessment on or after its date. Record a score, absence, or exemption for each student enrolled on that date. Review the marks before publishing.
3. **Report cards** shows published results grouped by student and term, including results from different sections after a transfer. Students can open only their own report cards and can print them from the browser.
4. To correct a published result, open the mark, add the requested result and reason, and submit it. A different school administrator reviews and approves or rejects the request. The previous result stays visible to the student until approval. Staff can see the before and after values, requester, reviewer, timestamps, and reason in **Correction history**.

An administrator can edit a draft assessment before marks are entered and reassign its teacher after marks exist. Grade scales are preserved for historical results. Create a new scale to change thresholds for future assessments.
