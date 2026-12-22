"""The Excel report: a Summary sheet (header, key figures, per-employee and per-type tables, native Excel charts) and a Tasks sheet laid out like the classic tracker."""
import io
from datetime import datetime, date
from openpyxl import Workbook
from openpyxl.chart import BarChart, DoughnutChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.series import DataPoint
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.pagebreak import Break

NAVY, BLUE, BAND, HEAD2 = "1F4E78", "2F5597", "F2F7FA", "D9E1F2"
STATUS = {"pending": ("Pending", "FCE4D6"), "in_progress": ("In-Progress", "DDEBF7"), "done": ("Complete", "E2EFDA")}
thin = Side(style="thin", color="BFC9D6")
BOX = Border(left=thin, right=thin, top=thin, bottom=thin)
HEAD = dict(font=Font(bold=True, color="FFFFFF", name="Calibri"), fill=PatternFill("solid", fgColor=NAVY),
            alignment=Alignment(horizontal="center", vertical="center", wrap_text=True), border=BOX)


def style(cell, **kw):
    for k, v in kw.items():
        setattr(cell, k, v)
    return cell


def safe(v):
    """Text typed by people (names, types, remarks) must never run as an Excel formula."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else v


def table(ws, top, left, head, rows):
    """A navy-headed, banded, boxed table; returns (first data row, last data row)."""
    for j, h in enumerate(head):
        style(ws.cell(top, left + j, h), **HEAD)
    for i, row in enumerate(rows, 1):
        for j, v in enumerate(row):
            style(ws.cell(top + i, left + j, safe(v)), border=BOX, fill=PatternFill("solid", fgColor=BAND if i % 2 else "FFFFFF"),
                  font=Font(bold=(j == 0), name="Calibri"), alignment=Alignment(horizontal="left" if j == 0 else "center"))
    return top + 1, top + len(rows)


def metrics(a, today):
    """Same figures as the printed report: completion, on time (completed on or before the due date), average Start->Complete."""
    done = [t for t in a if t["status"] == "done"]
    opened = [t for t in a if t["status"] != "done"]
    due = [t for t in done if t["due"]]
    timed = [t for t in done if t["started"] and t["done"] >= t["started"]]
    return dict(total=len(a), done=len(done), open=len(opened), pend=sum(t["status"] == "pending" for t in a),
                prog=sum(t["status"] == "in_progress" for t in a), late=sum(bool(t["due"] and t["due"] < today) for t in opened),
                rate=len(done) / len(a) if a else None,
                ontime=sum(datetime.fromtimestamp(t["done"]).date().isoformat() <= t["due"] for t in due) / len(due) if due else None,
                avg=sum(t["done"] - t["started"] for t in timed) / len(timed) / 3600 if timed else None)


def section(ws, row, text):
    style(ws.cell(row, 1, text.upper()), font=Font(bold=True, size=11, color=NAVY, name="Calibri"))
    for col in range(1, 10):
        ws.cell(row, col).border = Border(bottom=Side(style="medium", color=NAVY))
    return row + 1


def build(items, org, period, person, made_by, today):
    """items: every open task plus those completed in the period. person: an employee's name, or None for the whole department."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.sheet_view.showGridLines = False
    m = metrics(items, today)
    pc = lambda v: f"{round(100 * v)}%" if v is not None else "–"
    late = lambda t: t["status"] != "done" and t["due"] and t["due"] < today
    count = lambda st, a: sum(t["status"] == st for t in a)
    people = sorted({t["assignee"] for t in items}, key=lambda n: -sum(t["assignee"] == n for t in items))

    # header: what this is, for whom, when
    style(ws["A1"], value="EMPLOYEE TASK REPORT" if person else "DEPARTMENT TASK REPORT", font=Font(bold=True, size=10, color=BLUE, name="Calibri"))
    style(ws["A2"], value=safe(person or org), font=Font(bold=True, size=22, color=NAVY, name="Calibri"))
    style(ws["A3"], value=safe(org if person else f"All employees · {len(people)} {'person' if len(people) == 1 else 'people'}"), font=Font(color="6B7786", name="Calibri"))
    for r, (k, v) in enumerate((("Period", period), ("Prepared", f"{datetime.now():%d %b %Y} by {made_by}"), ("Tasks", m["total"])), 1):
        style(ws.cell(r, 7, k), font=Font(color="6B7786", name="Calibri"), alignment=Alignment(horizontal="right"))
        style(ws.cell(r, 8, safe(v)), font=Font(bold=True, name="Calibri"), alignment=Alignment(horizontal="left"))
    for col in range(1, 10):
        ws.cell(4, col).border = Border(bottom=Side(style="thick", color=NAVY))
    lead = (f"{person or org} had {m['total']} tasks in this report: {m['done']} complete ({pc(m['rate'])}) and {m['open']} still open"
            + (f", of which {m['late']} overdue" if m["late"] else "") + "."
            + (f" {pc(m['ontime'])} of completed tasks with a due date were finished on time." if m["ontime"] is not None else "")
            + (f" On average a task took {m['avg']:.1f} hours from start to complete." if m["avg"] is not None else ""))
    ws.merge_cells("A5:I5")
    style(ws["A5"], value=safe(lead), alignment=Alignment(wrap_text=True, vertical="top"), font=Font(name="Calibri", size=11))
    ws.row_dimensions[5].height = 36

    # the six key figures, as boxes
    figs = (("Complete", m["done"], "E2EFDA", "0"), ("Completion rate", m["rate"], "D9E1F2", "0%"), ("On time", m["ontime"], "DDF3EF", "0%"),
            ("Avg. time to complete", m["avg"], "EDE7F6", '0.0 "h"'), ("Still open", m["open"], "FCE4D6", "0"), ("Overdue", m["late"], "F8D7DA", "0"))
    for k, (label, v, fill, fmt) in enumerate(figs):
        col = 2 + k
        style(ws.cell(7, col, label), font=Font(color="44546A", size=9, name="Calibri"), fill=PatternFill("solid", fgColor=fill),
              alignment=Alignment(horizontal="center", wrap_text=True), border=BOX)
        cell = style(ws.cell(8, col, "–" if v is None else v), font=Font(bold=True, size=18, color=NAVY, name="Calibri"),
                     fill=PatternFill("solid", fgColor=fill), alignment=Alignment(horizontal="center"), border=BOX)
        cell.number_format = fmt
    style(ws.cell(8, 1, "Key figures"), font=Font(bold=True, color=NAVY, name="Calibri"), alignment=Alignment(vertical="center"))
    ws.row_dimensions[7].height = 26
    ws.row_dimensions[8].height = 30

    row = 10
    emp_top = emp_end = None
    if not person:                                     # the department view: how each person is doing
        row = section(ws, row, "Performance by employee")
        rows = []
        for n in people:
            pm = metrics([t for t in items if t["assignee"] == n], today)
            rows.append([n, pm["total"], pm["done"], pm["pend"], pm["prog"], pm["late"], pm["rate"], pm["ontime"], pm["avg"]])
        emp_top, emp_end = table(ws, row, 1, ["Employee", "Tasks", "Complete", "Pending", "In-Progress", "Overdue", "Completion", "On time", "Avg. time"], rows)
        for r in range(emp_top, emp_end + 1):
            ws.cell(r, 7).number_format = ws.cell(r, 8).number_format = "0%"
            ws.cell(r, 9).number_format = '0.0 "h"'
            for col in (7, 8, 9):
                if ws.cell(r, col).value is None:
                    ws.cell(r, col).value = "–"
            if ws.cell(r, 6).value:
                ws.cell(r, 6).font = Font(bold=True, color="C00000", name="Calibri")
        row = emp_end + 2

    row = section(ws, row, "By task type")
    kinds = sorted({t["kind"] for t in items}, key=lambda k: -sum(t["kind"] == k for t in items))
    trows = []
    for k in kinds:
        km = metrics([t for t in items if t["kind"] == k], today)
        trows.append([k, km["total"], km["done"], km["open"], km["late"], km["rate"]])
    ty_top, ty_end = table(ws, row, 1, ["Task type", "Tasks", "Complete", "Open", "Overdue", "Completion"], trows)
    for r in range(ty_top, ty_end + 1):
        ws.cell(r, 6).number_format = "0%"
    row = ty_end + 2

    groups = {}                                        # which customer and project the work was for
    for t in items:
        if t["customer"] or t["project"]:
            groups.setdefault((t["customer"].lower(), t["project"].lower()), []).append(t)
    if groups:
        row = section(ws, row, "By customer and project")
        rows = []
        for g in sorted(groups.values(), key=lambda g: (g[0]["customer"].lower(), g[0]["project"].lower())):
            gm = metrics(g, today)
            rows.append([" · ".join(x for x in (g[0]["customer"], g[0]["project"]) if x), gm["total"], gm["done"], gm["open"], gm["late"], gm["rate"],
                         len({t["assignee"].lower() for t in g})])
        a, z = table(ws, row, 1, ["Customer · project", "Tasks", "Complete", "Open", "Overdue", "Completion", "Employees"], rows)
        for r in range(a, z + 1):
            ws.cell(r, 6).number_format = "0%"
            ws.cell(r, 1).alignment = Alignment(wrap_text=True, vertical="top")
        row = z + 2

    row = section(ws, row, "Task status")
    st_top, st_end = table(ws, row, 1, ["Status", "Tasks"], [[STATUS[k][0], count(k, items)] for k in STATUS] + [["Overdue", m["late"]]])
    row = st_end + 2

    for col, w in zip("ABCDEFGHI", (26, 12, 12, 12, 12, 12, 12, 14, 12)):
        ws.column_dimensions[col].width = w

    chart_row = row + 1
    ws.row_breaks.append(Break(id=row))               # charts print on their own page, never split in half
    if items:
        d = DoughnutChart()
        d.title, d.height, d.width, d.holeSize = "Task status", 7.5, 11, 50
        d.add_data(Reference(ws, min_col=2, min_row=st_top - 1, max_row=st_top + 2), titles_from_data=True)
        d.set_categories(Reference(ws, min_col=1, min_row=st_top, max_row=st_top + 2))
        d.dataLabels = DataLabelList()
        d.dataLabels.showPercent, d.dataLabels.showVal, d.dataLabels.showSerName, d.dataLabels.showCatName, d.dataLabels.showLeaderLines = True, False, False, False, False
        d.legend.position = "r"
        for n, colour in enumerate(("ED7D31", BLUE, "70AD47")):       # same colours as the status cells and the bar charts
            pt = DataPoint(idx=n)
            pt.graphicalProperties.solidFill = colour
            d.series[0].dPt.append(pt)
        ws.add_chart(d, f"A{chart_row}")
    if emp_top:
        b = BarChart()
        b.type, b.grouping, b.overlap = "bar", "stacked", 100
        b.title, b.height, b.width = "Tasks per employee", max(7.5, 1.1 * (emp_end - emp_top + 1) + 3), 16
        b.add_data(Reference(ws, min_col=3, max_col=5, min_row=emp_top - 1, max_row=emp_end), titles_from_data=True)
        b.set_categories(Reference(ws, min_col=1, min_row=emp_top, max_row=emp_end))
        for s_, colour in zip(b.series, ("70AD47", "ED7D31", BLUE)):
            s_.graphicalProperties.solidFill = colour
        b.y_axis.majorGridlines = None
        b.x_axis.delete = b.y_axis.delete = False      # openpyxl hides axes unless told: the names and numbers must show
        b.legend.position = "b"
        ws.add_chart(b, f"E{chart_row}")
    if trows:
        t = BarChart()
        t.type, t.grouping, t.overlap = "col", "stacked", 100
        t.title, t.height, t.width = "Tasks by type", 7.5, 16
        t.add_data(Reference(ws, min_col=3, max_col=4, min_row=ty_top - 1, max_row=ty_end), titles_from_data=True)
        t.set_categories(Reference(ws, min_col=1, min_row=ty_top, max_row=ty_end))
        for s_, colour in zip(t.series, ("70AD47", "ED7D31")):
            s_.graphicalProperties.solidFill = colour
        t.x_axis.delete = t.y_axis.delete = False
        t.legend.position = "b"
        ws.add_chart(t, f"A{chart_row + 16}" if emp_top else f"E{chart_row}")

    # the task list, in the tracker's column order
    tl = wb.create_sheet("Tasks")
    head = ["Task ID", "Date", "Customer Name", "Task Type", "Assigned Employee", "Priority", "Due Date", "Status", "Remarks",
            "Project", "Location", "Notes", "Started", "Completed"]
    for j, h in enumerate(head, 1):
        style(tl.cell(1, j, h), **HEAD)
    when = lambda v: datetime.fromtimestamp(v) if v else None
    for i, t in enumerate(sorted(items, key=lambda t: t["id"]), 2):     # Task ID order, like the tracker
        due = date.fromisoformat(t["due"]) if t["due"] else None
        vals = [f"TSK-{t['id']:03d}", when(t["created"]).date() if t["created"] else None, t["customer"], t["kind"], t["assignee"],
                t["priority"].title(), due, STATUS.get(t["status"], (t["status"], "FFFFFF"))[0], t["title"], t["project"], t["location"], t["notes"],
                when(t["started"]), when(t["done"])]
        for j, v in enumerate(vals, 1):
            c = style(tl.cell(i, j, safe(v)), border=BOX, fill=PatternFill("solid", fgColor=BAND if i % 2 else "FFFFFF"),
                      alignment=Alignment(vertical="top", wrap_text=j in (9, 10, 12)), font=Font(name="Calibri"))
            if j in (2, 7):
                c.number_format = "dd-mmm-yyyy"
            if j in (13, 14):
                c.number_format = "dd-mmm-yyyy hh:mm"
        st = tl.cell(i, 8)
        st.fill = PatternFill("solid", fgColor=STATUS.get(t["status"], ("", "FFFFFF"))[1])
        st.alignment = Alignment(horizontal="center", vertical="top")
        if t["priority"] == "high":
            tl.cell(i, 6).font = Font(bold=True, color="C00000", name="Calibri")
        if late(t):
            tl.cell(i, 7).font = Font(bold=True, color="C00000", name="Calibri")
    for j, w in enumerate((10, 13, 20, 15, 20, 10, 13, 13, 36, 20, 16, 30, 17, 17), 1):
        tl.column_dimensions[get_column_letter(j)].width = w
    tl.freeze_panes = "A2"
    tl.auto_filter.ref = f"A1:{get_column_letter(len(head))}{max(1, len(items) + 1)}"
    tl.row_dimensions[1].height = 30
    tl.print_title_rows = "1:1"                          # the heading row repeats on every printed page
    for sh in (ws, tl):
        sh.oddFooter.left.text = safe(f"{person or org} · task report · {period}")
        sh.oddFooter.right.text = "Page &P of &N"
        sh.page_setup.paperSize = sh.PAPERSIZE_A4
        sh.page_setup.orientation = "landscape"
        sh.page_setup.fitToWidth = 1
        sh.sheet_properties.pageSetUpPr.fitToPage = True
        sh.page_setup.fitToHeight = 0
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
