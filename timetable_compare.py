#!/usr/bin/env python3
"""
UL timetable importer and group availability calculator.
Uses only the Python standard library. Accepts saved UL .mhtml/.mht or .html/.htm
timetable pages. Each file should represent one person's timetable.
"""
from __future__ import annotations
import argparse, csv, email, html, re, sys
from html.parser import HTMLParser
from pathlib import Path
from collections import defaultdict

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
TIME_RE = re.compile(r"(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})")
WEEK_RE = re.compile(r"Wks?\s*:\s*(\d+)\s*-\s*(\d+)", re.I)

class SourceLineParser(HTMLParser):
    """Extract the rendered source text from Chrome's saved View Source MHTML."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_line = False
        self.lines = []
        self.current = []
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "td" and "line-content" in attrs.get("class", "").split():
            self.in_line = True
            self.current = []
        elif self.in_line and tag == "br":
            self.current.append("\n")
    def handle_endtag(self, tag):
        if tag == "td" and self.in_line:
            self.lines.append("".join(self.current))
            self.in_line = False
    def handle_data(self, data):
        if self.in_line:
            self.current.append(data)

class TableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.table_depth = 0
        self.current_table = None
        self.current_row = None
        self.current_cell = None
        self.target = False
        self.cell_tag = None
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table":
            self.table_depth += 1
            if self.table_depth == 1:
                self.current_table = []
                self.target = "StudentTimetableGridView" in a.get("id", "")
        elif self.table_depth and tag == "tr":
            self.current_row = []
        elif self.table_depth and tag in ("td", "th"):
            self.current_cell = []
            self.cell_tag = tag
        elif self.table_depth and tag == "br" and self.current_cell is not None:
            self.current_cell.append("\n")
    def handle_data(self, data):
        if self.current_cell is not None:
            self.current_cell.append(data)
    def handle_endtag(self, tag):
        if self.table_depth and tag in ("td", "th") and self.current_cell is not None:
            text = "".join(self.current_cell)
            text = re.sub(r"[ \t\r\f\v]+", " ", text)
            text = re.sub(r"\n\s*\n+", "\n", text).strip()
            self.current_row.append(text)
            self.current_cell = None
        elif self.table_depth and tag == "tr" and self.current_row is not None:
            self.current_table.append(self.current_row)
            self.current_row = None
        elif tag == "table" and self.table_depth:
            if self.table_depth == 1 and self.target and self.current_table is not None:
                self.tables.append(self.current_table)
            self.table_depth -= 1
            if self.table_depth == 0:
                self.current_table = None
                self.target = False

def read_html(path: Path) -> str:
    raw = path.read_bytes()
    if path.suffix.lower() in (".mhtml", ".mht"):
        msg = email.message_from_bytes(raw)
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                wrapper = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
                src = SourceLineParser()
                src.feed(wrapper)
                # Chrome's view-source page stores the original markup as text in line-content cells.
                if src.lines:
                    return html.unescape("\n".join(src.lines))
                return wrapper
        raise ValueError("No HTML part found in MHTML file.")
    return raw.decode("utf-8-sig", "replace")

def parse_timetable(path: Path, person: str):
    source = read_html(path)
    parser = TableParser()
    parser.feed(source)
    if not parser.tables:
        raise ValueError("Couldn't find the UL StudentTimetableGridView table. Save the actual timetable page using View Source, or export it as HTML.")
    rows = parser.tables[0]
    if not rows:
        raise ValueError("Timetable table is empty.")
    days = [re.sub(r"\s+", "", x).lower() for x in rows[0]]
    day_indexes = {}
    for i, name in enumerate(days):
        for day in DAYS:
            if name == day.lower():
                day_indexes[i] = day
    if not day_indexes:
        raise ValueError("Couldn't identify weekday columns in the timetable.")
    events = []
    for row in rows[1:]:
        for idx, day in day_indexes.items():
            if idx >= len(row): continue
            cell = row[idx].replace("\xa0", " ").strip()
            if not cell: continue
            # Each class block starts with a time range; split cells containing multiple classes.
            matches = list(TIME_RE.finditer(cell))
            for j, match in enumerate(matches):
                block = cell[match.start(): matches[j+1].start() if j+1 < len(matches) else len(cell)]
                time_match = TIME_RE.search(block)
                if not time_match: continue
                start, end = time_match.groups()
                lines = [re.sub(r"\s+", " ", x).strip() for x in block.splitlines()]
                lines = [x for x in lines if x]
                course = lines[1] if len(lines) > 1 else "Class"
                week_match = WEEK_RE.search(block)
                w1, w2 = (int(week_match.group(1)), int(week_match.group(2))) if week_match else (1, 12)
                events.append({
                    "person": person, "day": day, "start": start, "end": end,
                    "course": course, "details": " | ".join(lines[2:]),
                    "week_start": w1, "week_end": w2
                })
    if not events:
        raise ValueError("The timetable table was found, but no class time ranges were recognised.")
    return events

def mins(t):
    h, m = map(int, t.split(":"))
    return h * 60 + m

def clock(m):
    return f"{m//60:02d}:{m%60:02d}"

def write_csv(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

def main():
    ap = argparse.ArgumentParser(description="Compare weekly availability from saved UL timetable pages.")
    ap.add_argument("files", nargs="+", help="One saved timetable file per person (.mhtml, .mht, .html or .htm)")
    ap.add_argument("--names", nargs="*", help="Names in the same order as the files (default: filename)")
    ap.add_argument("--weeks", type=int, default=12, help="Number of teaching weeks to analyse (default: 12)")
    ap.add_argument("--start", default="09:00", help="Earliest meeting time (default: 09:00)")
    ap.add_argument("--end", default="18:00", help="Latest meeting time (default: 18:00)")
    ap.add_argument("--min-duration", type=int, default=60, help="Minimum meeting duration in minutes (default: 60)")
    ap.add_argument("--out", default="timetable_output", help="Output directory")
    args = ap.parse_args()
    if args.weeks < 1 or args.min_duration < 1 or mins(args.start) >= mins(args.end):
        ap.error("Weeks/duration must be positive and --start must be earlier than --end.")
    paths = [Path(x) for x in args.files]
    names = args.names or [p.stem for p in paths]
    if len(names) != len(paths):
        ap.error("Supply exactly one name per file with --names.")
    all_events = []
    for path, name in zip(paths, names):
        try:
            events = parse_timetable(path, name)
            all_events.extend(events)
            print(f"Imported {len(events)} class entries for {name} from {path.name}")
        except Exception as exc:
            print(f"ERROR importing {path}: {exc}", file=sys.stderr)
            sys.exit(2)
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    write_csv(outdir / "classes.csv", all_events,
              ["person","day","start","end","course","details","week_start","week_end"])
    # Calculate each person's availability in each teaching week, then common windows.
    availability = []
    common = []
    start_m, end_m = mins(args.start), mins(args.end)
    for week in range(1, args.weeks + 1):
        for day in DAYS:
            day_events = [e for e in all_events if e["day"] == day and e["week_start"] <= week <= e["week_end"]]
            busy = defaultdict(list)
            for e in day_events:
                busy[e["person"]].append((mins(e["start"]), mins(e["end"])))
            people = list(dict.fromkeys(names))
            free_by_person = {}
            for person in people:
                intervals = sorted(busy.get(person, []))
                merged = []
                for a,b in intervals:
                    if merged and a <= merged[-1][1]:
                        merged[-1] = (merged[-1][0], max(merged[-1][1], b))
                    else:
                        merged.append((a,b))
                free, cursor = [], start_m
                for a,b in merged:
                    a,b = max(a,start_m), min(b,end_m)
                    if b <= start_m or a >= end_m: continue
                    if a > cursor: free.append((cursor,a))
                    cursor = max(cursor,b)
                if cursor < end_m: free.append((cursor,end_m))
                free_by_person[person] = free
                for a,b in free:
                    if b-a >= args.min_duration:
                        availability.append({"week":week,"day":day,"person":person,"free_from":clock(a),"free_until":clock(b),"duration_minutes":b-a})
            # Intersect free intervals for every person.
            common_intervals = free_by_person[people[0]][:] if people else []
            for person in people[1:]:
                intersections = []
                for a,b in common_intervals:
                    for c,d in free_by_person[person]:
                        x,y=max(a,c),min(b,d)
                        if y>x: intersections.append((x,y))
                common_intervals = intersections
            for a,b in common_intervals:
                if b-a >= args.min_duration:
                    common.append({"week":week,"day":day,"start":clock(a),"end":clock(b),
                                   "duration_minutes":b-a,"people_available":len(people),
                                   "attendees": "; ".join(people)})
    common.sort(key=lambda x:(x["week"], DAYS.index(x["day"]), x["start"]))
    availability.sort(key=lambda x:(x["week"], DAYS.index(x["day"]), x["person"], x["free_from"]))
    write_csv(outdir / "individual_free_slots.csv", availability,
              ["week","day","person","free_from","free_until","duration_minutes"])
    write_csv(outdir / "common_free_slots.csv", common,
              ["week","day","start","end","duration_minutes","people_available","attendees"])
    print(f"\nDone. Output written to: {outdir.resolve()}")
    print(f"  classes.csv              ({len(all_events)} class entries)")
    print(f"  individual_free_slots.csv ({len(availability)} free periods)")
    print(f"  common_free_slots.csv     ({len(common)} all-member meeting windows)")
    if len(names) == 1:
        print("Note: only one timetable was imported, so common slots are that person's free periods.")
    print("Important: check the output against the live timetable. Week ranges and one-off changes may not be represented in a saved page.")

if __name__ == "__main__":
    main()
