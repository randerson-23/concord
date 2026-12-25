# Quickstart: convert your own FIX specification, on your own machine

`concord roe` reads a specification PDF that you are licensed to use and writes, in one step, the
fields it defines, an audit against the FIX dictionary, a FIX Orchestra file and a small website.
It makes **no network connection** and needs **no API key**.

## Run it

```sh
uv sync
uv run concord roe /path/to/your-spec.pdf --out out/
open out/site/index.html          # or xdg-open on Linux
```

### On Windows (PowerShell)

```powershell
git pull                                   # or: git clone <repository>; cd concord
uv sync
uv run concord roe "C:\path\to\your-spec.pdf" --out out
start out\site\index.html
```

One-time, so Concord can check and type standard FIX tags (this is the only step that uses the network; it
downloads three files from the FIX Trading Community's public repository and checks each against a recorded hash):

```powershell
uv run concord dict fetch
```

Without it everything still runs; tag types the table omits stay text and the audit skips the name and type checks.

Tip: in File Explorer, Shift + right-click the PDF and choose **Copy as path**, then paste it between the
quotes. Concord reads and writes UTF-8 on every platform, so curly quotes in your PDF are kept as they are.

### Or use a page instead of the command line

```powershell
uv run concord app
```

It opens a page in your browser on this computer: choose a PDF, choose **Broker algo spec** or **Rules of
engagement**, press Convert. It is the same offline converter as the commands above, and your uploads and
results stay in the `concord-app` folder next to where you ran it (change it with `--root`). Press Ctrl+C in
the window to stop it.

### Does the broker's FIXatdl match the broker's PDF?

```powershell
uv run concord check "C:\path\to\broker.xml" "C:\path\to\broker.pdf" --out check
```

It reads both files on your computer, and lists each difference as "the FIXatdl says X, the document says Y (page N,
quote)": a parameter or value the PDF has and the FIXatdl lacks, a different tag, type or wire value, a parameter the PDF
calls required. Exit code 0 means no differences, 1 means differences, 2 means the PDF could not be checked (for example
it has no strategy table). `concord app` has the same check as its third choice. A fact the PDF does not quote is listed
as "not judged", never as a mismatch.

### Will a broker's FIXatdl files load?

```powershell
uv run concord doctor "C:\path\to\folder-of-broker-files" --out doctor
```

It reads every `*.xml` file in the folder (or the files you name) on your computer, with no PDF needed, and lists what is
wrong: XML that does not parse, duplicate enum values, a minimum above a maximum, a default outside its range or list,
a required parameter nobody can set, a rule that names a control that does not exist, and standard FIX tags with the wrong
type or name (needs the dictionary; see `concord dict fetch`). Exit code 0 means no errors, 1 means errors, 2 means a path
could not be read. `doctor.html` in the output folder has one table per file.

### FIXatdl files with no PDF, in the page

`uv run concord app` also has a second form, **FIXatdl files (no PDF)**: **Health-check a FIXatdl** (one `.xml` file, the same
checks as `concord doctor`) or **Compare two versions** (an old and a new `.xml`, each change marked breaking, additive or
cosmetic). The same comparison on the command line, with a page: `uv run concord diff old.xml new.xml --out diff`.

Optional:

- `--source-id acme-fix` names the document in citations (default: the file name).
- `--dict-dir DIR` points at the FIX Orchestra dictionary files, for the audit against the standard
  names and types. Without it the audit still runs the checks that need no dictionary, and says so.
- `--old previous-version.pdf` also writes `changes.html`: what changed since that version, as
  breaking, additive and cosmetic changes.

## What you get

| File | What it is |
|---|---|
| `summary.txt` | Counts: tables, rows, fields, messages, rows that could not be quoted, audit findings |
| `fields.json` | Every field row with its section, message type and the verbatim quote and page it came from |
| `audit.html` | Names and types that differ from the dictionary, extension values, custom tags, a tag documented two ways |
| `roe.xml` | A FIX Orchestra 1.0 repository; each element has a `SYNOPSIS` annotation with its source page and quote |
| `site/` | Browsable pages: messages, fields, code sets. Start at `site/index.html` |
| `changes.html` | Only with `--old` |

A row is kept only if its text can be found on its page. Rows that cannot are counted in
`summary.txt` and left out, never guessed.

## Privacy

Everything runs on your machine. The command wraps its work in a guard that makes any network
connection raise an error, and `summary.txt` ends with "No network access was made." Your document
and the outputs are not sent anywhere. No account and no API key is needed.

The FIX dictionary is read only from `--dict-dir` (or `CONCORD_FIX_DICT_DIR`); the command never
downloads it.
