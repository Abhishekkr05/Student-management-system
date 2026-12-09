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
