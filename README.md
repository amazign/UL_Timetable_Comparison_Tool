# UL Timetable Comparison Tool
## Please note that this tool was lazily vibecoded - but if it works, it works...

A local Python desktop application for comparing University of Limerick student timetables and finding common meeting windows.

## Requirements

- Python 3.9 or newer
- Tkinter (included with many Python installations)
- Optional: `tkinterdnd2` for drag-and-drop

The program should be compatible with MacOS, Windows and Linux, but only MacOS has been tested.

## Installation

Download or clone this repository.

Check Tkinter:

```bash
python3 -m tkinter
```

On Debian/Ubuntu, if needed, install it with `sudo apt install python3-tk`. On macOS, a Python installation with Tk support is required.

Optionally enable drag-and-drop:

```bash
python3 -m pip install -r requirements.txt
```

The file picker works without this optional dependency. On Windows, substitute `python` for `python3` if necessary.

## Running

```bash
python3 timetable_compare_gui.py
```

## Usage

1. Open each student's UL timetable, select View Page Source and save the page as MHTML or HTML.
2. Launch the application and add the saved files using the file picker or drag-and-drop.
3. Double-click each person's name to edit it. Use distinct names.
4. Configure weeks to examine, earliest/latest meeting times and minimum meeting duration.
5. Choose an output folder and click **Run comparison**.

## Outputs

| File | Description |
| --- | --- |
| `classes.csv` | Extracted scheduled classes and week ranges |
| `individual_free_slots.csv` | Individual free periods by teaching week |
| `common_free_slots.csv` | Meeting windows common to all imported people |

CSV files can be opened in Excel, Numbers or Google Sheets.

## Privacy and limitations

Processing is local. The application does not log in to UL or refresh timetables automatically. Verify results against official timetables, especially unusual week patterns and one-off changes. Website changes may break the importer. The current comparison includes Monday through Friday.

This independent project is not officially affiliated with the University of Limerick.

## Licence

MIT (see `LICENSE`).
