# PledgePoint Edu: version 1.1

A school platform for students, parents and guardians, teachers and school admins, owned by Pledge Point (Pty) Ltd.
One copy of the software serves many schools. Each school's data is kept separate, and each school is billed
separately for hosting.

It runs in any browser, on computers and phones. On Android and iPhone it can be added to the home screen
straight from the browser ("Install app" / "Add to Home Screen"), and then opens like an app, with the
PledgePoint icon. App Store and Google Play versions are a later phase (see the end of this guide).

---

## What it does

**Joining**
- Teachers invite students by email, a whole class at once. Teachers invite parents and guardians for a
  specific student. School admins invite teachers and other admins.
- Students can also sign up themselves with the school code and class code. Their teacher approves them.
- Parents and guardians sign up and either enter their child's **Family code**, if the child already uses
  PledgePoint, or add the child themselves with the school and class codes. The school approves every
  request. Nobody sees anything about a child until approved.
- **Family Circle:** any number of guardians can follow one child, for example a mother in Johannesburg,
  a father in Leeds and a grandmother in Gweru. Each gets every notification.
- A child added by a guardian has no login of their own at first. The teacher can send them a login
  invitation later.

**Homework**
- Teachers set homework with instructions, attachments, a due date, a maximum mark and syllabus topics.
- Students hand in typed answers, files, or **Snap & Submit** photos of their exercise book. Photos are
  shrunk on the phone before upload (in testing, a 750 KB photo became about 100 KB).
- Teachers mark with a mark and a comment. The student and their whole Family Circle are notified.
  The marking queue runs oldest first and opens the next piece automatically.

**Class library**
- Teachers upload notes, worksheets, audio, video, or links, tagged by topic.
- Only that class and their families can open the files. Every file download checks permission first;
  nothing is on a public link.

**Mock exams and results**
- **Practice papers:** students take them any time, as often as they like, and see the answers and
  explanations straight away.
- **Class mocks:** one attempt each, with an optional time limit and timer, and an open and close time.
  Results stay hidden until the teacher releases them.
- **End-of-term exams** written on paper: the teacher types in marks.
- Multiple-choice and short answers are marked automatically. Written answers go to the teacher's
  Marking page.
- For every mock and term exam, the teacher gives a mark, chooses **topics to improve**, and writes an
  **areas of improvement** comment.
- **Release results:** every student and guardian is notified at the same moment.
- **Progress page:** each subject shows Mock 1, then Mock 2, then the final, with a trend line, the class
  average and, if the school switches it on, the student's position in class.
- **Fix-It Plan:** lists the teacher's chosen topics, plus any topic where the student scored under 60%.
  Each topic links to the library material and practice papers tagged with it. A topic is marked
  "Mastered" once the student scores 75% or more in practice afterwards. These are simple rules, with no
  AI, and every item shows where it came from.

**Parents and communication**
- **Notices** go to a class or the whole school, for parents, students or both. Teachers see exactly who
  has opened each notice. Notices can ask for **"I acknowledge"**, for example for trips or meetings, and
  the teacher sees who has and hasn't confirmed.
- **Messages:** private conversations about one student. A teacher writes to the whole Family Circle; a
  guardian writes to one teacher. Each message shows "Seen by" names.
- Every event shows in the app's notification list and is also emailed. Each person can switch emails off.
- Emails go into a queue and are sent in the background by the **mailer** service, so a notice to a
  whole school doesn't slow the teacher's screen.

**School and platform administration**
- School admins manage the school's details, exam boards (ZIMSEC, Cambridge, or both), their own grading
  scale, terms, staff, students, and whether position in class is shown.
- PledgePoint staff use the **/platform/** pages to add schools, choose each school's hosting (PledgePoint
  cloud on Afrihost, PledgePoint cloud on AWS, or the school's own server), and download a **usage CSV**
  (students, guardians, teachers, classes, storage) for the separate hosting line on each invoice.
  PledgePoint staff see counts only, never pupils' work, marks or messages.

**Added in version 1.1**

*Fees (every role sees what suits them)*
- The school bills one student, a class, a whole level or the whole school: term fees, levies, trips,
  activities, uniform, exam fees. Each charge has a due date and, optionally, a term. Families are notified.
- Several currencies side by side (for example USD and ZiG). Balances are kept per currency and never
  converted, because exchange rates change.
- **Parents** see, per child: what's owed, what's overdue, what's coming next (for example next term's fees
  or a trip), payments waiting for confirmation, and the full statement.
- **Paying:** the school's own Cash, EcoCash, bank transfer and online-payment details are shown. The
  parent pays the school as usual, then taps **I've paid** and adds the reference and, optionally, a photo
  of the slip or EcoCash message. The bursar checks it against the statement and confirms it. Only then
  does the balance change and a numbered receipt (R000001, R000002, ...) go to the family.
- The bursar or admin can also record a cash payment at the office directly.
- **Bursar** is a new staff role that sees fees only: no marks, homework or messages. Teachers never see fees.
- Students see their own fees only if the school switches that on.
- Balances list with search, class filter and "owing only", plus CSV download.
- **Honest note on "online payment":** PledgePoint does not process card or mobile-money payments itself.
  The school can add a link to its own online payment page (for example its bank's or Paynow page).
  Automatic confirmation through a payment gateway such as Paynow needs the school's own merchant
  account and is a later phase.

*Attendance and timetables*
- Teachers take a daily register per class: Present, Late, Absent, or Permission, with an optional note.
  Families are told the first time their child is marked absent or late that day.
- Admins see which classes have taken the register today and can download attendance as CSV.
- Each class has lesson times. Students and parents see the week; teachers see today's lessons on their
  Today screen.

*Finding students in a large school*
- Admins and bursars search the whole school by name or email, filter by class or level, 25 per page.
  The People page no longer lists every student.
- Teachers search only their own classes. A class list filters instantly as you type.

*Student profile: sport, clubs, leadership and awards*
- Each student has a profile with attendance this term, fees (for family and finance), and their sport,
  clubs and societies, leadership roles (class monitor, prefect, head girl...) and awards, each with the
  term and year. Teachers who teach the student and admins can add these.

*PDF and CSV downloads*
- PDFs: student report card (released results, class average and position if the school shows them,
  areas of improvement, attendance, activities), homework sheet, a student's handed-in work with photos,
  fee statement, and payment receipt.
- CSVs: class results, attendance, fee balances, platform usage. Spreadsheet formulas in names are
  neutralised so a CSV can't run anything when opened in Excel.

*Design fixes*
- The red margin line no longer cuts through empty cards and headings; it is drawn only beside the date
  column of each row.

**Design**
- Mobile-first, with a bottom tab bar on phones and a side menu on computers.
- Brand colours and the Lexend typeface, dark mode, and works with a keyboard and screen readers.
- The look is built on the exercise book: ruled lines, a red margin, and the tick that draws itself when
  work is handed in, marked or acknowledged.

**Countries**
- Everything country-specific lives in `schools/curricula.py`.
- Zimbabwe (ZIMSEC + Cambridge) is switched on. South Africa (CAPS, IEB) and Zambia (ECZ) are listed but
  switched off, ready to be completed.
- Grade boundaries and syllabus topics are never built in: each school sets its own grading scale, and
  teachers enter their own topics.

---

## How it was tested

- **85 automated tests** pass on PostgreSQL 16 (`python manage.py test`). 44 cover version 1 and 41 cover
  version 1.1 (fees visibility for each role, receipt numbering including double-clicks, rejecting with a
  reason, proof-of-payment access, billing a class or level, registers notifying families once, search
  limited to a teacher's own classes, activities, PDF access). Version 1 tests cover:
  - who can see what: other classes, other children, other schools, pending and removed guardians,
    private files, platform staff
  - every joining route, including invitations and the child-login invitation
  - login lockout and the redirect protection
  - the full homework cycle, including blocked file types and marks above the maximum
  - practice and mock marking, one attempt per class mock, late hand-ins, results hidden until release,
    and release closing the mock
  - Fix-It Plans, term-exam validation, and teacher corrections not being overwritten
  - notices with receipts and acknowledgement, messaging permissions, and the email queue
  - the usage CSV and creating a school
- **Independent review:** a separate review of the code, done without seeing how it was built, found
  16 issues: 4 high, 6 medium and 6 low. They included a way to take over a child's account through an
  old invitation link, removed guardians still reading messages, and one school's results showing at
  another. **All 16 are fixed** and each has its own test.
- **Version 1.1 review:** a second independent review of the new modules found 6 issues (for example a
  double-click on Confirm could issue two receipt numbers, and students were told about fees when the
  school hides fees from them). **All 6 are fixed**, each with a test.
- **Every page crawled** as student, parent, teacher, admin, bursar and platform staff (about 490 pages,
  PDFs and CSVs included) with no errors.
- **In a real browser (Chromium):**
  - every page opened as a student, parent, teacher, school admin and platform admin
  - Snap & Submit with a real photo, a timed class mock from start to hand-in, and dark mode
- **Production mode:** run with gunicorn, `DEBUG` off, and compressed static files with long-term
  caching. The security headers (Content-Security-Policy, X-Frame-Options, Referrer-Policy) were checked.

**Not yet tested, so check these during your pilot:**
- **Building the Docker image.** The build environment couldn't download images from Docker Hub, so the
  first `docker compose up --build` on your server is the first real build. The Compose file itself was
  validated, and the same steps the image runs were tested directly.
- **Real email delivery** through your SMTP provider.
- **Real phones**, especially iPhones and older Android phones.
- **Performance with a full school's data**, for example 1,000+ students. Search is paged and done in the
  database, but it has not been timed with that many records.
- **PDFs opened on real phones** and printed.

---

## Run it on a laptop (for development)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
# needs PostgreSQL 14+ running locally, with a database and user "pledgepoint"
export DJANGO_DEBUG=1 DJANGO_SECRET_KEY=dev POSTGRES_PASSWORD=yourpassword
python manage.py migrate && python manage.py createcachetable
python manage.py seed_demo          # optional: a clearly labelled sample school with made-up people
python manage.py runserver
python manage.py send_queued_emails   # in another terminal, to send queued notification emails
```

The sample school's accounts all use the password `Sample-2026!`:

| Account | Email |
|---|---|
| Platform admin | `platform@example.com` |
| School admin | `head@example.com` |
| Teacher | `teacher@example.com` |
| Student | `student@example.com` |
| Parent | `parent@example.com` |
| Bursar (fees only) | `bursar@example.com` |

**Never run `seed_demo` on a live server.**

---

## Put it online

The same setup works in all three places. Only the `.env` file differs.

### 1. Get a server

Any Linux server with full admin (root/SSH) access, Ubuntu 24.04 LTS recommended:

- **PledgePoint cloud on Afrihost:** Afrihost's self-managed Cloud Hosting. The **Silver** plan
  (2 vCPU, 4 GB RAM, 200 GB) is a sensible start for the first few schools. Before buying, confirm with
  Afrihost that you get root SSH access and can install Docker.
- **PledgePoint cloud on AWS:** Amazon Lightsail or EC2 with Ubuntu, at least 2 vCPU and 4 GB RAM.
  Choose the Cape Town region (af-south-1) for South African and Zimbabwean users.
- **A school's own server:** any PC or server running Ubuntu, on the school's network, with a UPS.

### 2. Install Docker on the server

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER   # then log out and back in
```

### 3. Copy the app to the server and configure it

```bash
sudo mkdir -p /opt/pledgepoint && sudo chown $USER /opt/pledgepoint
# upload the contents of this folder to /opt/pledgepoint (e.g. with scp or git)
cd /opt/pledgepoint
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(50))"   # use for DJANGO_SECRET_KEY
python3 -c "import secrets; print(secrets.token_urlsafe(24))"   # use for POSTGRES_PASSWORD
nano .env
```

In `.env`, set at least:
- `DOMAIN`, `SITE_URL`, `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS`
- `DJANGO_SECRET_KEY` and `POSTGRES_PASSWORD`
- `ADMIN_PATH`
- the email settings

**PledgePoint cloud:**
1. Point a DNS record (for example `app.pledgepointedu.com`) at the server's IP address first.
2. Set `DOMAIN=app.pledgepointedu.com`. HTTPS certificates are then obtained and renewed automatically.

**A school's own server** with no public domain:
- Set `DOMAIN=:80`, `SECURE_COOKIES=0`, `DEPLOYMENT_MODE=on-premise`, and `SITE_URL` to the server's
  local address, for example `http://192.168.1.20`.
- It is then reachable only inside the school's network.
- For access from home, give it a domain instead, and use the PledgePoint cloud settings.

### 4. Start it

```bash
docker compose up -d --build
docker compose exec web python manage.py createsuperuser   # your own PledgePoint platform admin account
docker compose ps                                           # db, web, mailer and caddy should all be "running"
docker compose logs -f web                                  # watch it start; Ctrl+C to stop watching
```

### 5. Add the first school

1. Sign in at `https://your-domain/` with the account you just created.
2. Open **PledgePoint admin** and click **Add school**.
3. Enter the school's name, exam boards and hosting, plus the school administrator's email. They get an
   invitation.
4. The school admin then invites teachers. Teachers create classes and invite students, or share the
   school and class codes.

### 6. Email

Invitations, password resets and notifications are all sent by email. Use a transactional email
provider (Amazon SES, Brevo, Mailgun or similar) and send from your own domain, with SPF and DKIM set up
for `pledgepointedu.com`. Sending from an ordinary mailbox gets throttled and lands in spam.

### 7. Backups (do this on day one)

```bash
chmod +x deploy/backup.sh
crontab -e
# add:  30 2 * * * cd /opt/pledgepoint && ./deploy/backup.sh >> backup.log 2>&1
```

- This keeps 14 days of database and file backups in `/opt/pledgepoint/backups`.
- Also copy that folder off the server, for example to cloud storage. A backup on the same machine
  doesn't survive that machine failing.
- Test a restore before the first school goes live.

### 8. Updating to a new version

```bash
cd /opt/pledgepoint
./deploy/backup.sh
# upload the new code over the old (keep your .env)
docker compose up -d --build   # database changes are applied automatically on start
```

---

## Hosting fees on invoices

1. Download **PledgePoint admin, then Usage CSV** at the end of each billing period. It has one row per
   school: hosting type, students, guardians, teachers, classes and storage used.
2. Use it for the separate hosting line on each school's invoice.
3. How hosting is priced (per student, per GB, or a fixed band) is a business decision. The CSV gives you
   the numbers either way.

---

## Privacy and legal (please read)

This app stores children's personal information, marks and messages. Before the first real school:

- Have a lawyer check the school contract and privacy notice against **Zimbabwe's Cyber and Data
  Protection Act** and, for South African schools, **POPIA**. That includes the legal basis for
  processing children's data, guardian consent, retention, and where data is stored.
- Decide who at Pledge Point (Pty) Ltd is responsible for data protection, and how schools report a
  problem.
- Keep the `.env` file, the backups and the technical admin path private.
- The technical admin (at `ADMIN_PATH`) shows accounts, schools, classes and memberships for support.
  Pupils' work, marks and messages are deliberately left out of it.

---

## Not in version 1 (planned phases)

| Feature | What it needs |
|---|---|
| App Store and Google Play apps | An Apple Developer account (US$99/year) and a Google Play account (US$25 once), an API for the apps, and app review |
| Push notifications to phones | Comes with the store apps (and web push) |
| Full offline mode (download a class, work offline, sync later) | A sync layer in the store apps, with rules for what happens when two people change the same thing offline. Version 1 caches the app itself and shows an offline page |
| AI study buddy (answers only from the class's own library) | An AI provider, a cost model per school, and child-safety review |
| SMS and WhatsApp alerts | A paid SMS or WhatsApp Business provider |
| Drawing ticks and notes directly on photos | An annotation tool in the marking screen |
| Shona and Ndebele | Professional translations, not machine translations |
| South Africa (CAPS/IEB) and Zambia (ECZ) packs | Grade structures and report formats confirmed with schools there |
| Automatic online payment (Paynow or similar) | The school's own merchant account, and gateway testing with real transactions |
| ECD / kindergarten mode | A daily diary (meals, naps, mood), photos to parents, authorised pick-up list, and developmental milestones instead of marks |

---

## Where things are in the code

| Folder | What's there |
|---|---|
| `core/` | Today screens, permissions (`access.py`), notifications page, private file downloads, the installable-app files, tests, the sample-school command |
| `accounts/` | Sign-in, joining, invitations, password reset |
| `schools/` | Schools, classes, topics, enrolments, Family Circle, approvals, curriculum packs |
| `learning/` | Homework, Snap & Submit, marking, class library |
| `assessments/` | Papers, questions, auto-marking, results, release, progress, Fix-It Plans (`analytics.py`) |
| `comms/` | Notices with receipts, messages, notifications and the email queue (`send_queued_emails`) |
| `fees/` | Charges, payments, receipts, balances, payment details (`services.py` holds the money rules) |
| `attendance/` | Registers, attendance summaries, lesson times |
| `records/` | Sport, clubs, leadership roles and awards |
| `core/pdf.py` | All PDF downloads (ReportLab, Lexend font) |
| `platformadmin/` | PledgePoint's back office: schools and usage CSV |
| `deploy/` | Container start script, web server config, backups |

Built with Django 5.2 LTS (security updates until April 2028), PostgreSQL 16 and Python 3.11 or newer (the container uses 3.12). There is no
JavaScript framework, and every page works without JavaScript; the scripts only add the photo shrinking,
the timer and dark mode.
