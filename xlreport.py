"""The Excel report: a Summary sheet (figures + native Excel charts) and a Tasks sheet laid out like the department's tracker."""
import io
from datetime import datetime, date
from openpyxl import Workbook
from openpyxl.chart import BarChart, DoughnutChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.series import DataPoint
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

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


def build(items, org, period, who, made_by, today):
    """items: task dicts (open ones plus those completed in the period)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.sheet_view.showGridLines = False
    style(ws["A1"], value=safe(f"{org} · Task report"), font=Font(bold=True, size=18, color=NAVY, name="Calibri"))
    style(ws["A2"], value=safe(f"{period} · {who} · made {datetime.now():%d %b %Y %H:%M} by {made_by}"), font=Font(color="6B7786", name="Calibri"))
    late = lambda t: t["status"] != "done" and t["due"] and t["due"] < today
    count = lambda st, a: sum(t["status"] == st for t in a)

    # status summary, like the tracker's "Task Status Summary"
    st_rows = [[STATUS[k][0], count(k, items)] for k in STATUS] + [["Overdue", sum(map(bool, map(late, items)))]]
    a, z = table(ws, 4, 1, ["Task status", "Tasks"], st_rows)
    style(ws.cell(z + 1, 1, "Total"), font=Font(bold=True), border=BOX)
    style(ws.cell(z + 1, 2, len(items)), font=Font(bold=True), border=BOX, alignment=Alignment(horizontal="center"))

    # per employee
    people = sorted({t["assignee"] for t in items}, key=lambda n: -sum(t["assignee"] == n for t in items))
    emp_rows = [[n] + [count(k, [t for t in items if t["assignee"] == n]) for k in STATUS] +
                [sum(bool(late(t)) for t in items if t["assignee"] == n), sum(t["assignee"] == n for t in items)] for n in people]
    ea, ez = table(ws, 4, 4, ["Employee", "Pending", "In-Progress", "Complete", "Overdue", "Total"], emp_rows)

    # per type
    kinds = sorted({t["kind"] for t in items}, key=lambda k: -sum(t["kind"] == k for t in items))
    type_rows = [[k, sum(t["kind"] == k and t["status"] != "done" for t in items), count("done", [t for t in items if t["kind"] == k]),
                  sum(t["kind"] == k for t in items)] for k in kinds]
    ty_top = max(z + 3, ez + 3)
    ta, tz = table(ws, ty_top, 1, ["Task type", "Open", "Complete", "Total"], type_rows)

    for col, w in zip("ABCDEFGHI", (22, 11, 3, 24, 11, 13, 11, 11, 9)):
        ws.column_dimensions[col].width = w

    chart_row = max(tz, ez) + 3
    if items:
        d = DoughnutChart()
        d.title, d.height, d.width, d.holeSize = "Task status", 7.5, 11, 50
        d.add_data(Reference(ws, min_col=2, min_row=4, max_row=4 + 3), titles_from_data=True)
        d.set_categories(Reference(ws, min_col=1, min_row=5, max_row=7))
        d.dataLabels = DataLabelList()
        d.dataLabels.showPercent, d.dataLabels.showVal, d.dataLabels.showSerName, d.dataLabels.showCatName, d.dataLabels.showLeaderLines = True, False, False, False, False
        d.legend.position = "r"
        for n, colour in enumerate(("ED7D31", BLUE, "70AD47")):       # same colours as the status cells and the bar charts
            pt = DataPoint(idx=n)
            pt.graphicalProperties.solidFill = colour
            d.series[0].dPt.append(pt)
        ws.add_chart(d, f"A{chart_row}")
    if emp_rows:
        b = BarChart()
        b.type, b.grouping, b.overlap = "bar", "stacked", 100
        b.title, b.height, b.width = "Tasks per employee", max(7.5, 1.1 * len(emp_rows) + 3), 16
        b.add_data(Reference(ws, min_col=5, max_col=7, min_row=4, max_row=ez), titles_from_data=True)
        b.set_categories(Reference(ws, min_col=4, min_row=ea, max_row=ez))
        for s, colour in zip(b.series, ("ED7D31", BLUE, "70AD47")):
            s.graphicalProperties.solidFill = colour
        b.y_axis.majorGridlines = None
        b.x_axis.delete = b.y_axis.delete = False      # openpyxl hides axes unless told: the names and numbers must show
        b.legend.position = "r"
        ws.add_chart(b, f"E{chart_row}")
    if type_rows:
        t = BarChart()
        t.type, t.grouping, t.overlap = "col", "stacked", 100
        t.title, t.height, t.width = "Tasks by type", 7.5, 16
        t.add_data(Reference(ws, min_col=2, max_col=3, min_row=ty_top, max_row=tz), titles_from_data=True)
        t.set_categories(Reference(ws, min_col=1, min_row=ta, max_row=tz))
        for s, colour in zip(t.series, ("ED7D31", "70AD47")):
            s.graphicalProperties.solidFill = colour
        t.x_axis.delete = t.y_axis.delete = False
        t.legend.position = "r"
        ws.add_chart(t, f"A{chart_row + 16}")

    # the task list, in the tracker's column order
    tl = wb.create_sheet("Tasks")
    head = ["Task ID", "Date", "Customer Name", "Task Type", "Assigned Employee", "Priority", "Due Date", "Status", "Remarks",
            "Location", "Notes", "Started", "Completed"]
    for j, h in enumerate(head, 1):
        style(tl.cell(1, j, h), **HEAD)
    when = lambda v: datetime.fromtimestamp(v) if v else None
    for i, t in enumerate(sorted(items, key=lambda t: t["id"]), 2):     # Task ID order, like the tracker
        due = date.fromisoformat(t["due"]) if t["due"] else None
        vals = [f"TSK-{t['id']:03d}", when(t["created"]).date() if t["created"] else None, t["customer"], t["kind"], t["assignee"],
                t["priority"].title(), due, STATUS.get(t["status"], (t["status"], "FFFFFF"))[0], t["title"], t["location"], t["notes"],
                when(t["started"]), when(t["done"])]
        for j, v in enumerate(vals, 1):
            c = style(tl.cell(i, j, safe(v)), border=BOX, fill=PatternFill("solid", fgColor=BAND if i % 2 else "FFFFFF"),
                      alignment=Alignment(vertical="top", wrap_text=j in (9, 11)), font=Font(name="Calibri"))
            if j in (2, 7):
                c.number_format = "dd-mmm-yyyy"
            if j in (12, 13):
                c.number_format = "dd-mmm-yyyy hh:mm"
        st = tl.cell(i, 8)
        st.fill = PatternFill("solid", fgColor=STATUS.get(t["status"], ("", "FFFFFF"))[1])
        st.alignment = Alignment(horizontal="center", vertical="top")
        if t["priority"] == "high":
            tl.cell(i, 6).font = Font(bold=True, color="C00000", name="Calibri")
        if late(t):
            tl.cell(i, 7).font = Font(bold=True, color="C00000", name="Calibri")
    for j, w in enumerate((10, 13, 20, 15, 20, 10, 13, 13, 36, 16, 30, 17, 17), 1):
        tl.column_dimensions[get_column_letter(j)].width = w
    tl.freeze_panes = "A2"
    tl.auto_filter.ref = f"A1:{get_column_letter(len(head))}{max(1, len(items) + 1)}"
    tl.row_dimensions[1].height = 30
    for sh in (ws, tl):
        sh.page_setup.orientation = "landscape"
        sh.page_setup.fitToWidth = 1
        sh.sheet_properties.pageSetUpPr.fitToPage = True
        sh.page_setup.fitToHeight = 0
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
