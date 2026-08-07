# Import Doctor — User Guide

**For everyone who prepares spreadsheets for a business system.** No technical background needed.

**Support:** dasarivamsikrishna07@gmail.com
**Response time:** best effort, typically within 1–2 business days.

---

## What this program is for

You have a spreadsheet. It has to go into another system — your accounting package, your CRM, your
HR system. When you upload it, the system rejects it, or worse, accepts it and stores something
wrong.

Import Doctor is the step in between. It reads your file, tells you what is wrong with it in plain
English, offers to fix what can be fixed safely, and gives you a clean file to upload.

**Your file is never changed.** Import Doctor reads it once and leaves it alone. Everything you do
happens to a working copy until you choose to export.

**Your data never leaves your computer.** There is no cloud, no account, no internet connection
required. You can disconnect from the network entirely and it works exactly the same.

---

## Installing

1. Double-click **ImportDoctor-Setup.exe**.
2. Windows may show a blue box saying *"Windows protected your PC."* Click **More info**, then
   **Run anyway**. *(This appears because the installer is not yet code-signed. It is expected.)*
3. Follow the installer. It does not need administrator rights and installs only for you.
4. Import Doctor appears in your Start menu.

To remove it: Settings → Apps → Import Doctor → Uninstall. Your saved sessions and settings are
left in place.

---

## Your first file, in five minutes

### 1 · Open it

Start Import Doctor and either:

- click **Open a file…**, or
- press **Ctrl+O**, or
- **drag your spreadsheet onto the window**.

CSV, Excel (.xlsx and .xls), JSON and XML are all accepted. You do not need to tell it anything
about the file — it works out the encoding, the separator and whether the first row is headings.

> **If it guesses wrong** — the columns look scrambled, or accented letters look like `Ã©` — use
> **File → Reopen with import options…** and set the encoding or separator by hand.

### 2 · Look at what it found

Import Doctor checks the file straight away and shows you a list.

Each line tells you the **severity**, **where** the problem is, **which check** found it, and
**what is wrong** in a sentence:

| | |
|---|---|
| **Error** | This will stop your import, or the value is impossible. Deal with these. |
| **Warning** | This will probably cause trouble. Usually worth fixing. |
| **Info** | A tidiness point. Safe to ignore. |

Errors are always listed first. Use the tick-boxes at the top to hide the severities you do not
want to see, or type in the search box to narrow the list.

If one problem affects hundreds of rows, it collapses to a single summary line with a **▸**.
Click it to expand.

### 3 · Fix what can be fixed

Click **Fix all**.

You are shown exactly what will change and how many cells are affected, **before** anything
happens. Click OK to apply, or Cancel to think again.

> **Import Doctor will not guess.** If a date is `2020-02-30`, there is no way to know whether
> February 29th or March 1st was meant, so it flags it and leaves it alone. Same with an email
> like `radia perlman@example.com` — it could be `radia.perlman@` or `r.perlman@`, so it refuses
> rather than inventing an address that would bounce.
>
> **These are the problems you have to decide yourself.** Everything left in the list after
> Fix all needs a human.

### 4 · Check what changed

Go to **View → Diff**. Every changed cell is listed with its value before and after.

Not happy? **Ctrl+Z** undoes. **Ctrl+Y** puts it back. Nothing is permanent until you export.

### 5 · Save the clean file

**File → Export cleaned data…** (**Ctrl+E**). Choose where to save it and in what format.

Your original file is untouched. The export is a new file.

---

## The other things it does

### Prepare for a specific system

**Tools → Prepare for system…** (**Ctrl+Shift+T**)

Choose where the data is going — QuickBooks, HubSpot, Salesforce, Workday or Shopify — and Import
Doctor matches your columns to that system's fields and tells you whether the file is ready for
*that* system specifically.

Use **View → Mapping** to correct any column it matched wrongly, or to match one it could not
place.

### Find duplicates

**Tools → Find duplicates…** (**Ctrl+D**)

**Read this bit — it is the one thing people get wrong.** Import Doctor asks which columns decide
that two rows are the same record. Every column is ticked to begin with, which finds only rows
that are *completely* identical.

Real duplicates are rarely completely identical. The same customer usually appears twice with
different ID numbers. **So untick the columns that differ between copies** — the ID, a timestamp, a
notes field — and leave the ones that identify the record, such as the email address.

Capital letters and stray spaces are ignored either way, so `JOHN@ACME.COM` matches
`john@acme.com`.

### A report for your records

**File → Export report…** (**Ctrl+R**) writes a document listing what was found, what was changed,
how complete each column is, and the file's quality score. Useful for an audit trail, a change
ticket, or sending to a colleague.

### Pause and come back

**File → Save session…** (**Ctrl+S**) saves your work — the file, your settings and every fix you
have made — as an `.iddoc` file. **File → Open session…** picks it back up.

If Import Doctor closes unexpectedly, it offers to restore your unsaved work next time it starts.

### The quality score

**View → Quality** shows a score out of 100 and a band.

The score answers *"how much of this data is clean?"* The band answers *"can I send it?"* — and
the band will never say **Good** while a single Error remains, however high the number.

### Choosing what gets checked

**View → Rules** lists all 52 checks. Switch any of them off, or point one at particular columns.
Some are off by default because they need to be told what to look for — an allowed-values list, or
a minimum and maximum.

### Preferences

**Edit → Preferences** (**Ctrl+,**) — colour theme, text size, whether to check files automatically
when you open them, and how much detail to record in the log.

---

## Activating a licence

Import Doctor is fully usable for free. A licence unlocks the Pro and Enterprise tiers.

**Help → Licence…** shows what you have and lets you paste in a key.

Your key is checked on your own computer. No licence server is contacted — activation works with
the network unplugged, and nothing about you or your data is sent anywhere.

Lost your key? Email **dasarivamsikrishna07@gmail.com**.

---

## When something goes wrong

| What you see | What to do |
|---|---|
| *"Windows protected your PC"* when installing | Click **More info** → **Run anyway**. The installer is not yet signed |
| Accented letters look like `Ã©` or `Ã¼` | **File → Reopen with import options…** and choose the right encoding |
| Every column crammed into one | Same menu — the separator was guessed wrongly. Try semicolon or tab |
| *"This file ends inside a quoted value"* | A quotation mark is missing in your file. **Check your row count** before using the data — rows may have been merged |
| *"This file is not text"* | The file is not a spreadsheet. Check you picked the right one |
| Find duplicates says none, but you know there are | Untick the columns that differ between copies — usually the ID. See above |
| It seems frozen on a very large file | Checking a million rows takes a couple of minutes. The progress bar is moving |

### Sending a problem report

Email **dasarivamsikrishna07@gmail.com** with:

1. What you were doing.
2. What you expected, and what happened instead.
3. Your log file — press **Windows+R**, paste `%LOCALAPPDATA%\ImportDoctor\logs` and press Enter.

The log records what the program did, not what your data contains. File paths are removed before
anything is written. **Please do not send us your data file** unless we ask and you are sure you
are allowed to.

---

## Keyboard shortcuts

| Key | Action |
|---|---|
| **Ctrl+O** | Open a file |
| **Ctrl+S** | Save session |
| **Ctrl+Shift+O** | Open session |
| **Ctrl+E** | Export cleaned data |
| **Ctrl+R** | Export report |
| **Ctrl+Z** / **Ctrl+Y** | Undo / Redo |
| **Ctrl+D** | Find duplicates |
| **Ctrl+Shift+T** | Prepare for system |
| **Ctrl+,** | Preferences |
| **Ctrl+Shift+P** | Command palette — search every action |
| **Ctrl+/** | List all shortcuts |

---

## Things Import Doctor does not do

Stated plainly so you are not caught out:

- **It does not match similar-but-different text.** `Acme Corp` and `Acme Corp.` are two different
  companies to it.
- **It does not process folders or run on a schedule.** One file at a time, by hand.
- **It only checks dates in columns whose name suggests a date.** If your date column is called
  something unusual, point the date checks at it in **View → Rules**.
- **It runs on Windows.** macOS and Linux are not available yet.

---

*Import Doctor · Copyright © 2026 Vamsi Krishna Dasari*

*Support: dasarivamsikrishna07@gmail.com · best effort, typically within 1–2 business days.*
