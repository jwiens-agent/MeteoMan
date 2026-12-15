# T35 owner guide: reading DDY files

## What changed and why
MeteoMan could only write design-day (DDY) files. The new DDY viewer (v1.1) must also read files made by other tools, such as ASHRAE-style ones. T35 adds the reader: `read_ddy(...)` turns the text or bytes of a DDY file into plain Python objects, one per design day, with every field's text, parsed value and line number. It also adds the field tables (names, units, limits, choices, defaults) copied from the EnergyPlus IDD, and a test checks the tables against the vendored IDD extract. A bad file is rejected whole, with a message such as `line 41: Maximum Dry-Bulb Temperature 95 is above the EnergyPlus maximum of 70 C`. The writer and its model are untouched. Nothing in the app calls the reader yet; T37-T39 will.

One difference from the plan text: `Site:Location` has 6 IDD fields, not 5 (the sixth, "Keep Site Location Information", is optional). The tables follow the IDD.

## Run it
```
cd /Users/jwiens/hermes-workspace/repos/MeteoMan/.worktrees/t_983a2feb
uv run pytest -q tests/unit/ddy
uv run python -c "
from meteoman.ddy import read_ddy
p = read_ddy(open('tests/fixtures/ddy/ashrae_style_synthetic.ddy','rb').read())
print(len(p.days), 'days;', p.location.name)
print(p.notes)
for d in p.days[:3]: print(d.line, d.name, d.fields['max_dry_bulb'].value)
"
```

## Manual checks
1. The command above prints `14 days; Port Ann Synthetic Ap_NY_USA Design_Conditions`, one note saying 2 other objects were ignored, and three day lines with 24, 52, 56.
2. Break a file on purpose: copy the synthetic fixture to `~/scratch/x.ddy`, change a `-17.1` on line 29 to `-170`, and read it. Expected: `DdyParseError: line 29: Maximum Dry-Bulb Temperature -170 is below the EnergyPlus minimum of -90 C`.
3. Delete the last `;` of the file: the error names the first line of the last object (`line 187`).
4. Read `golden_four_days.ddy` (written by MeteoMan): 4 days, no notes.
5. `git diff main --stat` must not list `ddy/model.py`, `ddy/writer.py`, `pyproject.toml` or `uv.lock`.

## Files worth reading, in order
1. `src/meteoman/ddy/fields.py`: the two field tables, one line per IDD field.
2. `tests/unit/ddy/test_fields.py`: parses the IDD extract and proves the tables equal it.
3. `src/meteoman/ddy/reader.py`: `_tokenize` (comments, separators, line numbers), `_convert` (type, range, choice checks), `read_ddy` (objects, notes, errors).
4. `src/meteoman/ddy/__init__.py`: the new exports.
5. `tests/fixtures/ddy/ashrae_style_synthetic.ddy`: the invented ASHRAE-style file (14 days, odd formatting on purpose).
6. `tests/unit/ddy/test_reader.py`: expected tables, formatting variations, every error class with its line.

## Known limits
- Only `Site:Location` and `SizingPeriod:DesignDay` are read; other objects are listed and skipped. Schedule contents are not read, so a day that uses a schedule is read but cannot be charted later.
- No real ASHRAE or TMYx file was tested, by licence rule; the fixture is synthetic. Real files on the owner's drive arrive with T39's external test.
- A missing `;` is reported on the object's first line, for every object including ignored ones. Two rules find it: (a) a field with text on both sides of a line break means a `;` was deleted; (b) a field that starts a new line and is exactly `Site:Location` or `SizingPeriod:DesignDay` means the `;` was typed as `,`. Known limits: a deleted `;` after an ignored object (for example `Version,26.2`) followed by a day on the same line can swallow that day; and a day named exactly `Site:Location` on its own line is rejected. Other kinds of mistakes may be reported as "more fields" or at the end of the file.
- The day-of-month check uses a non-leap year (Feb 29 is rejected), the same rule as the writer.
- An extra blank field after the last IDD field counts as "more fields" (EnergyPlus does too).
- Not tested: files over 10 MB (the size limit belongs to T39's upload route).
