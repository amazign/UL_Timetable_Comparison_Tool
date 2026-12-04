#!/usr/bin/env python3
"""GUI for comparing university timetables. Python 3.9+, standard library only.

Optional drag-and-drop support:
    python3 -m pip install tkinterdnd2
If tkinterdnd2 is unavailable, use Add timetable files... instead.
"""
from __future__ import annotations

import csv
import os
import re
import sys
import threading
import traceback
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from collections import defaultdict

try:
    from timetable_compare import parse_timetable, mins, clock, DAYS
except ImportError:
    messagebox_text = "Keep timetable_compare_gui.py in the same folder as timetable_compare.py."
    raise SystemExit(messagebox_text)

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    DND_AVAILABLE = True
except ImportError:
    DND_AVAILABLE = False
    TkinterDnD = None
    DND_FILES = None

APP_TITLE = "University Timetable Comparison"
SUPPORTED = {".mhtml", ".mht", ".html", ".htm"}

def write_csv(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

def calculate(events, people, weeks, start_time, end_time, min_duration):
    availability, common = [], []
    start_m, end_m = mins(start_time), mins(end_time)
    for week in range(1, weeks + 1):
        for day in DAYS:
            day_events = [e for e in events if e["day"] == day and e["week_start"] <= week <= e["week_end"]]
            busy = defaultdict(list)
            for e in day_events:
                busy[e["person"]].append((mins(e["start"]), mins(e["end"])))
            free_by_person = {}
            for person in people:
                merged = []
                for a, b in sorted(busy.get(person, [])):
                    if merged and a <= merged[-1][1]:
                        merged[-1] = (merged[-1][0], max(merged[-1][1], b))
                    else:
                        merged.append((a, b))
                free, cursor = [], start_m
                for a, b in merged:
                    a, b = max(a, start_m), min(b, end_m)
                    if b <= start_m or a >= end_m:
                        continue
                    if a > cursor:
                        free.append((cursor, a))
                    cursor = max(cursor, b)
                if cursor < end_m:
                    free.append((cursor, end_m))
                free_by_person[person] = free
                for a, b in free:
                    if b - a >= min_duration:
                        availability.append({
                            "week": week, "day": day, "person": person,
                            "free_from": clock(a), "free_until": clock(b),
                            "duration_minutes": b-a
                        })
            common_intervals = free_by_person[people[0]][:] if people else []
            for person in people[1:]:
                intersections = []
                for a, b in common_intervals:
                    for c, d in free_by_person[person]:
                        x, y = max(a, c), min(b, d)
                        if y > x:
                            intersections.append((x, y))
                common_intervals = intersections
            for a, b in common_intervals:
                if b - a >= min_duration:
                    common.append({
                        "week": week, "day": day, "start": clock(a), "end": clock(b),
                        "duration_minutes": b-a, "people_available": len(people),
                        "attendees": "; ".join(people)
                    })
    common.sort(key=lambda x: (x["week"], DAYS.index(x["day"]), x["start"]))
    availability.sort(key=lambda x: (x["week"], DAYS.index(x["day"]), x["person"], x["free_from"]))
    return availability, common

class TimetableGUI:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("930x700")
        self.root.minsize(760, 590)
        self.rows = []  # each: {"path": str, "name_var": StringVar}
        self.busy = False

        outer = ttk.Frame(root, padding=16)
        outer.pack(fill="both", expand=True)

        heading = ttk.Label(outer, text="Timetable comparison", font=("TkDefaultFont", 18, "bold"))
        heading.pack(anchor="w")
        ttk.Label(outer, text="Add one saved timetable per person, name each person, choose your settings, then compare.").pack(anchor="w", pady=(3, 12))

        settings = ttk.LabelFrame(outer, text="Comparison settings", padding=10)
        settings.pack(fill="x", pady=(0, 12))
        self.weeks_var = tk.StringVar(value="12")
        self.start_var = tk.StringVar(value="09:00")
        self.end_var = tk.StringVar(value="18:00")
        self.duration_var = tk.StringVar(value="60")
        self.output_var = tk.StringVar(value=str(Path.cwd() / "timetable_results"))

        def field(parent, label, var, width=10, col=0):
            box = ttk.Frame(parent)
            box.grid(row=0, column=col, sticky="w", padx=(0, 16))
            ttk.Label(box, text=label).pack(anchor="w")
            ttk.Entry(box, textvariable=var, width=width).pack(anchor="w", pady=(3, 0))
        field(settings, "Teaching weeks", self.weeks_var, 9, 0)
        field(settings, "Earliest meeting (HH:MM)", self.start_var, 12, 1)
        field(settings, "Latest meeting (HH:MM)", self.end_var, 12, 2)
        field(settings, "Minimum slot (minutes)", self.duration_var, 12, 3)

        output_frame = ttk.Frame(settings)
        output_frame.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(12, 0))
        output_frame.columnconfigure(1, weight=1)
        ttk.Label(output_frame, text="Save results to").grid(row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(output_frame, textvariable=self.output_var).grid(row=0, column=1, sticky="ew")
        ttk.Button(output_frame, text="Browse…", command=self.choose_output).grid(row=0, column=2, padx=(8, 0))

        people_frame = ttk.LabelFrame(outer, text="Timetable files and people", padding=10)
        people_frame.pack(fill="both", expand=True)
        toolbar = ttk.Frame(people_frame)
        toolbar.pack(fill="x", pady=(0, 8))
        ttk.Button(toolbar, text="Add timetable files…", command=self.add_files).pack(side="left")
        ttk.Button(toolbar, text="Remove selected", command=self.remove_selected).pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="Clear all", command=self.clear_all).pack(side="left", padx=(8, 0))

        columns = ("name", "file")
        self.tree = ttk.Treeview(people_frame, columns=columns, show="headings", selectmode="extended", height=9)
        self.tree.heading("name", text="Person's name")
        self.tree.heading("file", text="Timetable file")
        self.tree.column("name", width=190, stretch=False)
        self.tree.column("file", width=580, stretch=True)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", self.edit_name)

        self.drop_label = ttk.Label(
            people_frame,
            text=("Drop timetable files here" if DND_AVAILABLE else
                  "Drag-and-drop is optional: install tkinterdnd2 to enable it. You can always use “Add timetable files…” above."),
            anchor="center", padding=12, relief="groove"
        )
        self.drop_label.pack(fill="x", pady=(8, 0))
        if DND_AVAILABLE:
            self.drop_label.drop_target_register(DND_FILES)
            self.drop_label.dnd_bind("<<Drop>>", self.on_drop)
            self.tree.drop_target_register(DND_FILES)
            self.tree.dnd_bind("<<Drop>>", self.on_drop)

        bottom = ttk.Frame(outer)
        bottom.pack(fill="x", pady=(12, 0))
        self.status_var = tk.StringVar(value="Ready. Add at least one timetable file to begin.")
        ttk.Label(bottom, textvariable=self.status_var, wraplength=650).pack(side="left", fill="x", expand=True)
        self.run_button = ttk.Button(bottom, text="Run comparison", command=self.run_comparison)
        self.run_button.pack(side="right", padx=(12, 0))
        ttk.Label(outer, text="Supported files: .mhtml, .mht, .html, .htm  •  Output files open in Excel, Numbers, or Google Sheets.", foreground="#555").pack(anchor="w", pady=(8, 0))

    def choose_output(self):
        folder = filedialog.askdirectory(title="Choose results folder")
        if folder:
            self.output_var.set(folder)

    def add_files(self):
        paths = filedialog.askopenfilenames(
            title="Choose saved timetable files",
            filetypes=[("Saved timetable pages", "*.mhtml *.mht *.html *.htm"), ("All files", "*.*")]
        )
        self.add_paths(paths)

    def add_paths(self, paths):
        existing = {r["path"] for r in self.rows}
        added = 0
        for value in paths:
            path = str(Path(value).expanduser().resolve())
            if Path(path).suffix.lower() not in SUPPORTED or path in existing:
                continue
            suggested = Path(path).name
            suggested = re.sub(r"^view-source[_-]?", "", suggested, flags=re.I)
            suggested = re.sub(r"\.(mhtml|mht|html|htm)$", "", suggested, flags=re.I)
            suggested = re.sub(r"[_-]+", " ", suggested).strip()
            # Avoid using a generic website filename as a person's name.
            if "StudentTimetable" in suggested or "timetable.ul.ie" in suggested.lower():
                suggested = f"Person {len(self.rows)+1}"
            var = tk.StringVar(value=suggested or f"Person {len(self.rows)+1}")
            self.rows.append({"path": path, "name_var": var})
            existing.add(path)
            self.tree.insert("", "end", iid=str(len(self.rows)-1), values=(var.get(), path))
            added += 1
        if added:
            self.status_var.set(f"Added {added} timetable file(s). Double-click a person's name to edit it.")
        elif paths:
            self.status_var.set("No new supported files were added (duplicates are ignored).")

    def on_drop(self, event):
        try:
            paths = self.root.tk.splitlist(event.data)
            self.add_paths(paths)
        except Exception as exc:
            messagebox.showerror("Drop failed", f"Could not read the dropped files:\n{exc}")

    def edit_name(self, event):
        region = self.tree.identify("region", event.x, event.y)
        column = self.tree.identify_column(event.x)
        item = self.tree.identify_row(event.y)
        if region != "cell" or column != "#1" or not item:
            return
        x, y, w, h = self.tree.bbox(item, column)
        current = self.tree.set(item, "name")
        editor = ttk.Entry(self.tree)
        editor.insert(0, current)
        editor.place(x=x, y=y, width=w, height=h)
        editor.focus_set()
        def save(_event=None):
            new_name = editor.get().strip()
            if new_name:
                self.tree.set(item, "name", new_name)
                idx = int(item)
                self.rows[idx]["name_var"].set(new_name)
            editor.destroy()
        editor.bind("<Return>", save)
        editor.bind("<FocusOut>", save)
        editor.bind("<Escape>", lambda _e: editor.destroy())

    def remove_selected(self):
        selected = list(self.tree.selection())
        if not selected:
            return
        for iid in selected:
            self.tree.delete(iid)
            self.rows[int(iid)] = None
        self.rows = [r for r in self.rows if r is not None]
        self.rebuild_tree()
        self.status_var.set(f"{len(self.rows)} timetable file(s) ready.")

    def clear_all(self):
        self.rows.clear()
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        self.status_var.set("All timetable files removed.")

    def rebuild_tree(self):
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        for idx, row in enumerate(self.rows):
            self.tree.insert("", "end", iid=str(idx), values=(row["name_var"].get(), row["path"]))

    def validate_settings(self):
        try:
            weeks = int(self.weeks_var.get())
            duration = int(self.duration_var.get())
            start, end = self.start_var.get().strip(), self.end_var.get().strip()
            if weeks < 1 or duration < 1:
                raise ValueError("Teaching weeks and minimum slot duration must be positive whole numbers.")
            if not re.fullmatch(r"\d{1,2}:\d{2}", start) or not re.fullmatch(r"\d{1,2}:\d{2}", end):
                raise ValueError("Enter times in 24-hour HH:MM format, for example 09:00 and 18:00.")
            if not (0 <= mins(start) < 24*60 and 0 <= mins(end) < 24*60 and mins(start) < mins(end)):
                raise ValueError("The start time must be earlier than the end time, both within the same day.")
            if duration > mins(end) - mins(start):
                raise ValueError("Minimum slot duration cannot exceed the daily comparison window.")
            return weeks, start, end, duration
        except ValueError as exc:
            messagebox.showerror("Check comparison settings", str(exc))
            return None

    def run_comparison(self):
        if self.busy:
            return
        rows = [r for r in self.rows if r]
        if not rows:
            messagebox.showwarning("No timetables", "Add at least one timetable file first.")
            return
        names = [r["name_var"].get().strip() for r in rows]
        if any(not name for name in names):
            messagebox.showwarning("Missing name", "Every timetable needs a person's name.")
            return
        if len({n.casefold() for n in names}) != len(names):
            if not messagebox.askyesno("Duplicate names", "Some people have the same name. Continue anyway?"):
                return
        settings = self.validate_settings()
        if not settings:
            return
        outdir = Path(self.output_var.get()).expanduser()
        if not str(outdir).strip():
            messagebox.showerror("Missing output folder", "Choose a folder for the results.")
            return
        self.busy = True
        self.run_button.configure(state="disabled")
        self.status_var.set("Importing timetable files and calculating availability…")
        threading.Thread(target=self.worker, args=(rows, names, settings, outdir), daemon=True).start()

    def worker(self, rows, names, settings, outdir):
        try:
            weeks, start, end, duration = settings
            events = []
            imported = []
            for row, name in zip(rows, names):
                parsed = parse_timetable(Path(row["path"]), name)
                events.extend(parsed)
                imported.append(f"{name}: {len(parsed)} class entries")
            people = list(names)
            availability, common = calculate(events, people, weeks, start, end, duration)
            outdir.mkdir(parents=True, exist_ok=True)
            write_csv(outdir / "classes.csv", events,
                      ["person","day","start","end","course","details","week_start","week_end"])
            write_csv(outdir / "individual_free_slots.csv", availability,
                      ["week","day","person","free_from","free_until","duration_minutes"])
            write_csv(outdir / "common_free_slots.csv", common,
                      ["week","day","start","end","duration_minutes","people_available","attendees"])
            result = (outdir.resolve(), imported, len(events), len(availability), len(common))
            self.root.after(0, lambda: self.finished(result))
        except Exception as exc:
            detail = f"{exc}\n\n{traceback.format_exc(limit=3)}"
            self.root.after(0, lambda d=detail: self.failed(d))

    def finished(self, result):
        self.busy = False
        self.run_button.configure(state="normal")
        outdir, imported, event_count, free_count, common_count = result
        self.status_var.set(f"Finished: {common_count} common meeting windows found. Results: {outdir}")
        messagebox.showinfo(
            "Comparison complete",
            "Timetables imported successfully:\n\n" + "\n".join(imported) +
            f"\n\nClass entries: {event_count}\nIndividual free periods: {free_count}"
            f"\nCommon meeting windows: {common_count}\n\nSaved to:\n{outdir}"
        )

    def failed(self, detail):
        self.busy = False
        self.run_button.configure(state="normal")
        self.status_var.set("Comparison failed. See the error message.")
        messagebox.showerror(
            "Could not complete comparison",
            "One or more files could not be imported or processed.\n\n"
            + detail + "\n\nCheck that the file is a saved timetable page and try again."
        )

def main():
    if DND_AVAILABLE:
        root = TkinterDnD.Tk()
    else:
        root = tk.Tk()
    app = TimetableGUI(root)
    if not DND_AVAILABLE:
        root.after(500, lambda: None)
    root.mainloop()

if __name__ == "__main__":
    main()
