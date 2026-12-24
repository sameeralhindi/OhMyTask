# OhMyTask

<p align="center"><img src="logo-readme.png" alt="OhMyTask" width="180"></p>

*Every task, everyone, one place.*

<p align="center">
<a href="https://github.com/sameeralhindi/OhMyTask/releases/latest"><img src="https://img.shields.io/github/v/release/sameeralhindi/OhMyTask?label=download&color=2f5597" alt="Latest release"></a>
<a href="https://github.com/sameeralhindi/OhMyTask/releases"><img src="https://img.shields.io/github/downloads/sameeralhindi/OhMyTask/total?color=217346" alt="Downloads"></a>
<a href="LICENSE"><img src="https://img.shields.io/github/license/sameeralhindi/OhMyTask?color=1f4e78" alt="License: GPL-3.0"></a>
<img src="https://img.shields.io/badge/platform-Windows%20%7C%20any%20browser-1f4e78" alt="Windows, any browser">
<img src="https://img.shields.io/badge/install-none-217346" alt="No install">
<a href="https://github.com/sameeralhindi/OhMyTask/stargazers"><img src="https://img.shields.io/github/stars/sameeralhindi/OhMyTask?style=social" alt="Stars"></a>
</p>

**Free, self-hosted task tracker for teams and their manager.** Replace the shared Excel tracker with one small app: assign tasks, see everyone's workload, get email notifications, and print clean PDF and Excel reports. No cloud, no subscription, no install.

OhMyTask is a small task tracker for a team and its manager, built first for technical departments (installations, site surveys, support calls, meetings, projects) but usable by any team. It runs as one Windows exe, or as a plain Python script anywhere, and everyone on the network uses it from their browser. It looks and works like the Excel task tracker it replaces, without the copy-paste.

- **Two views:**
  - **Managers** get the navy *Manager console*: everyone's work, and they can give tasks to anyone.
  - **Employees** get the green *My workspace*: their own tasks and nothing else.
- **Excel-style task table:** Task ID (TSK-001), Date, Customer, Task type, Employee, Priority, Due date, Status, Remarks. Click a heading to sort; filter by status, type or person; search by task number, customer or remarks.
- **Tasks per employee:** a chart plus a card per person with their open work and what they completed in the last 30 days.
- **Times saved for you:** *Start* records when work began, ticking *Complete* records when it finished. Only managers set due dates.
- **Calendar:** deadlines and completed work for the whole team or one person, and a two-week calendar on every home page. Managers drag a task to another day: open tasks get that due date, completed tasks that completion date.
- **Reports:**
  - **Save as PDF:** a printable page with status boxes, charts and tables.
  - **Excel report:** a summary sheet with real Excel charts, plus the full task list formatted like the classic tracker.
  - Each report covers the whole team or one person, for any period.
- **Saved customers and places:** pick from a list so names are spelled the same every time. Picking a customer fills in its usual location and shows the contact. New names are saved automatically.
- **Customers and projects:** put each task under a customer and a project. *By customer / project* gathers everyone's tasks for the same job on one card, with who is working on it. Filter any Team tasks view by customer or project, and see the totals per project in the PDF and Excel reports. Employees can group their own tasks the same way.
- **Task types are yours:** start with Meeting, Installation, Site-Survey, Project/SLA and Support Call, then add, rename, reorder or remove them. Anyone can add a new type from the task form.
- **Import from Excel:** load an existing tracker (Task ID, Date, Customer Name, Task Type, Assigned Employee, Priority, Due Date, Status, Remarks). You see a preview first, and rows already imported are skipped.
- **Remarks on every task:** anyone working on a task adds dated remarks ("customer didn't answer, will try tomorrow"), or closes it with a remark. The full history stays on the task, and the latest remark shows in every list, so the manager sees where each job stands.
- **Notifications:** a bell next to your name turns red with a count when something new happens: a task given to you, a task started or completed, a remark or a due date change. Click it to see the latest few and jump to the task. The Notifications tab keeps two months of them, with search and filters by type, person, period and unread.
- **Always up to date:** pages refresh by themselves every 15 seconds, so nobody has to press refresh.
- **Weeks start on Sunday** in the calendar and the "This week" filter.
- **Email when you give someone a task:** tick *Send an email to the employee* on the task form, and they get the task details and a link to OhMyTask. It works with your company mail server, Office 365 or Gmail (Settings > Email notifications, with a test button). Turn on *Also email every update* to send each notification by email too.
- **Settings for everyone:** employees have their own Settings page to save their email address, change their password, send themselves a test email, and pick their own colours: 8 ready-made or any colour from the colour wheel, in light or dark mode.
- **Accounts:** the first account is the manager, created on the server PC. Managers add people with their email address, reset passwords and give manager rights.
- **Updates from the browser:** a manager uploads a new exe and OhMyTask restarts itself with all data kept. The version is in the footer and the About box.
- Right-click menus on every task and calendar day, and light and dark mode.

**Download:** get `OhMyTask.exe` from the [latest release](https://github.com/sameeralhindi/OhMyTask/releases/latest) and run it. No install needed.

## Screenshots

*All names and companies below are made-up demo data.*

![Manager overview: status boxes, tasks per employee, task status and the team's deadlines](docs/screenshots/overview.png)

![Team tasks as an Excel-style table, sorted by due date](docs/screenshots/team-tasks-table.png)

| Tasks per employee | Calendar |
|---|---|
| ![Every employee's open and completed tasks side by side](docs/screenshots/by-employee.png) | ![Month calendar with deadlines and completed work](docs/screenshots/calendar.png) |
| **New task: customer details filled in, email the employee** | **Right-click any task** |
| ![Task form with a saved customer picked](docs/screenshots/task-form.png) | ![Right-click menu: start, complete, priority, due date, give to](docs/screenshots/right-click-menu.png) |
| **Reports (PDF and Excel)** | **Settings: team name, task types, customers, email, import, update** |
| ![Report for the whole team with charts](docs/screenshots/report.png) | ![Settings page](docs/screenshots/settings.png) |
| **Employee: My day** | **Employee: My tasks** |
| ![Employee home page with today's tasks and their calendar](docs/screenshots/employee-my-day.png) | ![Employee task list grouped by due date](docs/screenshots/employee-my-tasks.png) |
| **Team: people and their emails** | **Dark mode** |
| ![Team page with each person's email](docs/screenshots/team.png) | ![Overview in dark mode](docs/screenshots/overview-dark.png) |

## Start

**Windows exe**
1. Put `OhMyTask.exe` in a folder that stays, for example `C:\OhMyTask`. Your data is saved next to it.
2. Run it. It opens its own window and sits in the tray (right-click: Open, Quit).
3. Create the manager account, set your team name in **Settings**, and add people in **Team**.

**From source** (any OS, Python 3.9+): run `python dart.py`, then open http://localhost:8900. The Excel report also needs `pip install openpyxl`.

Others on the network open `http://<this-pc>:8900`. If they can't connect, allow OhMyTask through the Windows Firewall on private networks, or open TCP port 8900:
```
netsh advfirewall firewall add rule name="OhMyTask" dir=in action=allow protocol=TCP localport=8900 profile=domain,private remoteip=localsubnet
```
To use another port, add the number after the exe or script name, e.g. `OhMyTask.exe 8950`.

It runs over plain HTTP. Use it on a trusted office network; don't expose the port to the internet.

## Updating
In **Settings > Update OhMyTask**, pick the new `OhMyTask.exe` and click **Upload and restart**. Everything is kept. Or quit OhMyTask, replace the exe and start it again: a newer copy takes over from an older running one, never the other way round.

## Data and backups
Everything is in `ohmytask.db` next to the program. To back it up, quit OhMyTask from the tray and copy that file. Older DART installs (`dart.db`) are moved over automatically.

## Building and checking
- `python test_dart.py` runs the self-check on a temporary database.
- `python check_upgrade.py` upgrades copies of every saved `dist\backup-before-*` database with this version and confirms nothing is lost.
- `python demo.py` runs a demo with made-up data on port 8901. The password for all demo accounts is at the top of the file.
- `build.bat` builds `dist\OhMyTask.exe` with PyInstaller. Bump `VERSION` in `dart.py` first (date + number, e.g. `2026.12.01.05`).

The code is Python standard library (including smtplib for email) plus openpyxl for the Excel report. The page is a single HTML file with no frameworks.

## License
Free software under the [GNU GPL v3 or later](LICENSE). No warranty.

Created by Sameer Alhindi.

If OhMyTask is useful to your team, a ⭐ on GitHub helps others find it.
