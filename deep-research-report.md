# Executive Summary  
Designing a desktop data-quality tool like **Import Doctor** means balancing power and usability. Key UX goals are **clarity** (present issues and fixes clearly), **efficiency** (minimize clicks and waiting), and **trust** (show progress and allow easy undo). We recommend adopting Nielsen’s heuristics (visibility of status, match real-world language, easy undo/redo). For users across HR, recruiting, finance, IT, etc., interfaces should feel familiar (spreadsheet-like) while guiding them through error correction. Common spreadsheet issues to handle include large files, mismatched columns/headers, encoding/format errors, type mismatches, missing fields, and Excel-specific features (formulas, pivot tables). 

Our proposed UX follows a clear workflow (see **User Flow** below): after file upload, the app **parses and validates** in background (with progress feedback). Issues are listed in a virtualized table that can be filtered and sorted. Users can preview diffs side-by-side for any selected issue. Bulk-fix actions are offered (e.g. trim whitespace on all rows) with immediate undo. A **data health score** gauges overall quality, broken into dimensions (Accuracy, Completeness, etc) so teams can focus on the worst areas. We include rich keyboard shortcuts (e.g. Ctrl+Z for undo) and ensure accessibility. Onboarding consists of a lightweight tutorial and empty-state guidance. For export, users choose format, delimiter, and encoding, with sensible defaults (UTF-8, CSV). 

Below, we detail UX principles, user mental models, UI patterns (issues list, filters, diff view, bulk fixes, undo history, performance feedback, and more), and lessons from tools like Excel, Power Query, VS Code, TablePlus, Flatfile, and OneSchema. Each recommendation includes rationale and trade-offs. We conclude with a feature-prioritization matrix and suggested next steps.

## UX Goals & Heuristics  
- **Visibility & Feedback.** Always show system status: a progress bar or spinner for parsing/validation, and feedback when fixes are applied. Keep users informed to build trust.  
- **User Control & Undo.** Support multi-level Undo/Redo (Ctrl+Z/Ctrl+Y) for any change. Provide a history panel where users can review and revert individual fixes.  
- **Match Mental Models.** Use familiar spreadsheet terminology and layouts. For example, show sheets and columns by name, allow inline editing like Excel. Tailor language to user roles (e.g. “Employee ID” for HR, “SKU” for inventory).  
- **Consistency & Standards.** Follow desktop UI conventions (menus, shortcuts, dialogs) and maintain consistency across views.  
- **Error Prevention.** Pre-validate inputs (e.g. check file format on load). Provide clear error messages.  
- **Minimal Cognitive Load.** Display only essential information. Use progressive disclosure for advanced options (e.g. “Show advanced filters”).  
- **Help & Documentation.** Contextual help and tooltips should be available (e.g. explaining each column or rule).

## User Personas & Mental Models  
- **HR/Recruiters:** Familiar with Excel for employee/candidate lists. They expect “upload file → fix errors → import” to save manual data entry. They care about names, dates, emails. Pain points: wrong date formats, missing fields, duplicate entries. They dread rigid templates. A key need is a **simple wizard** that maps their columns to fields.  
- **Accountants/Finance:** Excel power users. They deal with numeric data (currency, quantities). Common errors: numeric formats (commas/decimals), leading zeros, currency symbols. They expect precise validation (no “NaN”) and often use macros, so advanced mode or macro import assistance could help.  
- **Small Business Owners/Inventory:** Often use CSVs for products and sales. Issues: inconsistent SKUs, duplicates, missing price data. They want quick import, so bulk fixes (e.g. fill missing price with default) and clear visuals are crucial.  
- **Data Analysts:** Comfortable with tools and filters. They value power and flexibility (multiple filters, sampling), but want guidance. Will use keyboard and expect shortcuts. They form the “power user” group that can exploit advanced filters and custom scripts.  
- **SAP Consultants/IT:** Importing to rigid systems. They handle many related files (e.g. inventory + orders with foreign keys). They need to define mappings and see relational errors (e.g. parent-child mismatches). Will appreciate previews of relational data.  
- **QA Engineers:** They find data inconsistencies (e.g. UI tests, logs in spreadsheets). They think in terms of test results (pass/fail rows). Likely to use health scores and want batch undo when tests fail.  
- **Key Insights:** All users share the **spreadsheet mental model** but hate manual cleaning. They want to spend time on business logic, not format fixes. So UX should abstract away low-level fixes (e.g. auto-trim whitespace, standardize date format) while letting expert users drill into details.

## Issue List & Exploration Patterns  
When thousands of issues are found, use a **virtualized table** (load only visible rows) for performance. Columns might include: **Severity** (error/warning icon), **Type** (rule name), **Description**, **Row number**, **Column name**. Provide the ability to **group by type** or **column**. For example, group all “Missing Required Field” errors together. The filter panel (always visible on sidebar or top bar) lets users filter by issue type, severity, or text search. Good filter design (mirroring data schema) drastically speeds triage. For instance, for date issues, provide date-picker filter; for booleans, use dropdown {True, False}. Filters should use semantic controls (sliders for ranges, checkboxes for categories). 

**Infinite scroll vs pagination:** While continuous scrolling feels smooth, it can disorient users when dealing with specific records. We recommend a **“Load More”** approach or classic pagination. This provides clear context and prevents “lost place” issues. Alternatively, allow the user to **jump to page** or anchor (especially for “Find next issue” functionality). Provide a search (Ctrl+F) to quickly locate specific records.

**Sampling & Highlights:** For very large datasets, show a sample preview (first 100 rows) while parsing the full file in background. Highlight the first occurrence of each issue in the preview. Color-code issues (e.g. red for high severity, orange for warnings). Use icons (⚠️, ❌) and concise text so the list isn’t cluttered. Provide inline tooltips with examples of fix (or “Why is this flagged?”).

## Filters, Grouping & Sorting  
- Offer **multifaceted filters**: by severity, type, column, confidence (see below).  
- Allow **column search** (type in the field name or value to find relevant issues).  
- Provide **predefined groups** (e.g. “All duplicates”, “Empty fields”). These act like presets for common tasks.  
- Filter logic should be clear: after user selects filters, require an explicit **Apply Filters** click if performance is a concern (or apply live with debounce).  
- Show **active filter chips** above the list, removable with a click. This makes the filter state visible and modifiable, helping users feel in control.  
- Sorting: default by severity and then by row number. Allow users to sort by any column (e.g. sort by column name to group all issues in one column).

## Data Health Score  
A **single-number health score** (0–100%) gives a quick overview of data quality. We propose breaking it into dimensions such as **Completeness, Uniqueness (no duplicates), Validity (format rules), Consistency, Freshness, Accuracy**. Display this with a visual (e.g. a gauge or large percentage) and small sparkline of history/trend. Below it, list dimension scores as bars or donuts. For example, *“Completeness: 89%, Uniqueness: 75%…”*. This follows industry best practice (dbt’s Data Quality Dimensions). 

Scoring formula: sum the pass/fail tests. One method (as done by Elementary/Data Observability tools) is **Passed=1, Warning=0.5, Failed=0**, and average. (E.g., 3 passes + 1 warning yields ~87.5%.) Alternatively, weight by number of rows affected (fail-row-count approach). Make weights configurable (e.g. missing mandatory fields might count more). 

**Drill-down:** Clicking a dimension (e.g. “Uniqueness”) filters the issue list to only that category. Show hover tooltips explaining each dimension (e.g. “Uniqueness: checks for duplicate keys”). This scorecard approach helps prioritize high-impact problems and avoids scope loss.

## Duplicate Detection UX  
Duplicates deserve a dedicated view. In the issue list, allow grouping by duplicate group: e.g. show **one representative row**, expandable to reveal all duplicates of that record. Provide actions: *“Mark all but one as duplicates”* or *“Merge duplicates”*. If merging, open a sub-dialog showing the two (or more) records side-by-side for that group. Let the user choose which fields to keep from each (for numbers: sum or average; for text: choose one or concatenate). For bulk merge, allow batch selecting multiple groups and auto-merge by predefined rules (e.g. latest timestamp wins).  

A key guideline: flag duplicates upfront (with a *duplicate count badge*), rather than leaving it to user search, since “importing data that already exists is the most common issue”. Consider **fuzzy matching** for names/addresses (integrate known algorithms). Show confidence levels (e.g. 90% match). Offer to skip uncertain duplicates or review them one-by-one.

## Diff/Preview UX (Side-by-Side)  
For each issue, allow a **diff view** showing “Before vs After” or “Current vs Imported”. We recommend a **side-by-side grid** (two tables aligned row-by-row) since this mirrors familiar tools. Highlight changed cells in color (e.g. green fill for fixed values) with a legend. Non-formula cells might get a green background when changed. Formulas vs values can be shown by toggling “Show Formulas”. The Spreadsheet Compare feature in Excel works similarly. Alternatively, an **inline diff** view (one table with marked changes) can be useful for smaller edits. 

Include a **confidence/quality indicator** for each suggested fix (e.g. a “magic wand” fix might have 80% confidence; manual edits 100%). Show icons or bars for confidence, which helps users trust auto-fixes. Always allow the user to *confirm or revert* fixes from this view.

## Bulk-Fix & “Safe-Fix” Workflows  
Provide quick **bulk actions** for common fixes: e.g. “Trim whitespace in all cells”, “Convert all dates to ISO format”, “Fill missing country by IP lookup”. Bulk actions should show a confirmation of how many items will be changed. Use **progressive disclosure**: a big “Fix All Errors” button that suggests common fixes, but also an **advanced mode** with a script editor (in PySide6 we could integrate a Python console). 

To avoid catastrophic changes, use a **staging area**: apply fixes to an in-memory copy first, show a diff summary (“You are about to change 350 values across 200 rows”), then let user apply or cancel. Always support Undo (even after export) with a full log. We should provide an **explicit “Save Changes” vs “Discard Changes”** option. This safe-fix pattern reassures users and adheres to Nielsen’s control heuristic.

## Undo/Redo & History UI  
Implement **linear undo/redo** (Ctrl+Z / Ctrl+Y) for every user action (filtering, edits, fixes). Maintain an **Action History pane** (like a vertical list of changes) where users can see and jump to any previous state. Each history item should label the action (e.g. “Trim whitespace on rows 1–100”). This supports data forensic needs (like audit trails). 

If possible, allow branching (e.g. a “snapshot” before major fix). At minimum, provide **versioning** of the dataset so users can revert to earlier versions or reopen a previous session. (Design trade-off: full version control is complex, but a simple “Checkpoint” feature could be a start.)

## Performance & Feedback Patterns  
For large files (tens of thousands of rows), ensure UI remains responsive. Use **chunked loading** and **worker threads** to parse/validate without freezing the UI. Show a determinate progress bar during parsing (e.g. “Importing: 25%”). For long operations (filtering huge list), use spinner overlays or “loading” lines, and perhaps a “Cancel” button (again Nielsen’s feedback/exit). 

Stream results gradually: as each validation rule finishes, append its issues to the list, rather than waiting for all rules. This gives incremental feedback and lets users start working before full analysis completes. Use data virtualization (e.g. Qt’s `QTableView` with `QAbstractItemModel`) to handle thousands of rows smoothly.

Minimize UI blocking: e.g. do not freeze the grid on resort or filter. Show a light overlay “Updating…” if needed. Allow editing even while some background checks continue (later findings can highlight new issues live).

## Accessibility & Keyboard Shortcuts  
Design for keyboard-centric use. Provide shortcuts: **Ctrl+O** (Open file), **Ctrl+F** (find in issues), **Ctrl+Z/Y** (undo/redo), **Ctrl+E** (export), **Space/Enter** to toggle fix or expand row, arrow keys to navigate tables. Ensure all interactive elements have keyboard focus and tab order. Use clear, high-contrast colors (with colorblind-friendly palette) for status/warnings. Make sure any icons have tooltips or text labels for screen readers. E.g., mark **Warning** column with a warning icon that has `accessibleName="Error"`.

Labels and tooltips should be concise and jargon-free. For example, label a “Fix All Dates” button as such, and tooltip “Convert all dates in column X to YYYY-MM-DD”.

## Onboarding, Empty & Error States  
On first launch or empty screen, show a **welcome overlay**: a brief description of Import Doctor’s purpose and a big “Open File” button (drag-drop area). The onboarding can include a **tour** or **initial tutorial** that highlights main UI parts (issues table, preview, fix button). Provide sample files/demo data for users to try immediately. Also link to a quick-start guide or short video.

Empty states: e.g. if a file has no errors, show a friendly graphic and text “No issues found – your data looks good!” and options (Re-scan, Export). If filtering yields no results, indicate “No issues match these filters.” If a fix results in no change (idempotent), indicate accordingly.

Error states: show clear messages (e.g. “Failed to read file: Unsupported format.”). Guide the user: “Ensure the first sheet is selected or export to CSV.” Include “Help” links in messages. Use non-technical language (avoid stack traces).

## Export Flows & Settings  
After cleaning, the user will export the corrected file. Provide an **Export dialog** with: **File format** (CSV/XLSX), **Delimiter** (comma/semicolon/tab for CSV), **Encoding** (UTF-8 default; allow others), and **Sheet name**. Show a preview of first rows. Also allow exporting a **change-log** (a summary file of edits made). Default to “always ask” for location or remember last-used folder. 

Save settings between sessions (persist user’s delimiter choice, etc.). Include an “Advanced” collapse with data type options (force quoting all text fields, etc.) for power users. The design should mimic other export wizards (like in Excel/Access).

## Competitive UX Analysis & Best Practices  
- **Excel:** Ubiquitous and spreadsheet-familiar, but lacks guided import fixes. Users expect Excel-like features (grid editing, formulas), so Import Doctor uses a grid. Excel’s **Spreadsheet Compare** shows a side-by-side diff with color highlights; we adopt this pattern. However, Excel’s UI can be overwhelming; we limit toolbars and focus on validation tasks.  
- **Power Query:** Powerful data transformer, but its UI (query editor & M code) is complex. Its “Applied Steps” panel is good for tracking changes; a similar history sidebar could inspire our undo history. Many users find Power Query unintuitive (complex language), so our UX must stay simpler.  
- **VS Code / Sublime:** Text diff tools (especially inline with +/- marks) inspire our preview. VS Code’s side-by-side diff with sync-scrolling and colored highlights is a good model for our diff viewer. VS Code’s keybindings (Ctrl+Z, Ctrl+Y) and command palette suggest we include quick command search.  
- **TablePlus / DBeaver:** DB clients allow CSV import wizards with field mapping. TablePlus uses a simple dialog for matching CSV columns to DB columns; we should similarly let users drag-drop map column headers. TablePlus’s preview pane helps catch misalignments. DBeaver has incremental commit and abort; similarly we offer staging before final commit.  
- **Flatfile (Obvious):** Their marketing highlights an “elegant mapping experience” and AI. They handle errors in-line. We cannot use their AI, but we replicate the idea of auto-matching columns and suggesting fixes. Flatfile’s blog lists top CSV/Excel errors (file too large, encoding, missing headers, values out-of-range) — our validator covers all those.  
- **OneSchema:** They emphasize a “guided CSV import” wizard. We emulate this by step-wise guidance (e.g. wizard mode: Upload → Validate → Map Fields → Fix → Export). OneSchema’s embeddable UI means simplicity and integration; we should ensure our desktop UI feels integrated (e.g. system theme, native dialogs).

Each of these tools teaches that **immediacy and guidance are key**: users should feel “I’m being walked through this” without needing manuals. Trade-offs: adding features (like staging, health scores) adds complexity, so place advanced options behind “Show advanced” toggles. 

## UI Component Specs  

| Component           | Description & Behavior                                                                                                                   | Key Fields/Labels                                   | Shortcut     |
|---------------------|-------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------|--------------|
| **File Drop Area**  | Large central panel on startup: “Drop spreadsheet here or click to select.” Accept .csv/.xlsx/.xls/.tsv. Shows spinner if parsing.     | Label: *Drop or Select File*. Valid file icons.     | Enter (opens dialog) |
| **Issues Table**    | Paginated or “Load More” table with columns: **Severity** (icon), **Rule**, **Description**, **Row** (clickable), **Column** (clickable). Double-click on row opens diff.  | Column headers clickable for sort. Filter icon.     | Arrow keys navigate, F2 to edit issue note |
| **Filter Panel**    | Sidebar with checkboxes/inputs: *Severity*, *Rule type*, *Column name*, *Status (Fixed/Unfixed)*, *Confidence*. “Apply” button. Shows count of active filters. | Filter label = property (e.g. “Column contains”), dropdowns for values. | Ctrl+F (focus search) |
| **Diff Viewer**     | Split-pane grid showing Original (left) vs Fixed (right) values for selected row(s). Highlight changed cells (green for auto-fix, yellow for manual edit). Legends below grid. Buttons: *Accept*, *Revert*. | Buttons: “Accept Fix (✔)”, “Undo (⎌)”, “Save Row” label. Checkbox to hide auto-applied fixes. | Ctrl+Enter (apply fix), Esc (close diff) |
| **Health Score**    | Top-right panel: big % gauge (green/orange/red zones), “Overall Health: 80%”. Below: dimension bars (e.g. Completeness 92%). Hover = definition. | Labels: dimension names, “Score”. Tooltip: dimension meaning. | N/A |
| **Bulk Actions Bar**| Above issues list: dropdown “Bulk actions” with items like *Trim Whitespace*, *Fill Missing Emails*, *Remove Duplicates*. Each shows expected count. | Dropdown label: “Actions:”. Each action has icon. Confirmation dialog if >100 changes. | (None or first letter key) |
| **Undo/History Pane** | Right sidebar or bottom: list of recent actions (e.g. “Trim whitespace on col B”). Clicking an action reverts to that point. Also “Undo” and “Redo” buttons in toolbar. | “Undo” (↶), “Redo” (↷) buttons. History list items text. | Ctrl+Z, Ctrl+Y |
| **Export Dialog**   | After fixes, modal with options: *Format* (CSV/XLSX), *Delimiter*, *Encoding*, *File name*. Shows sample of first row. “Export” and “Cancel”. | Labels next to fields (Delimiter: comma/semicolon/tab). OK/Cancel buttons. | Enter (confirm), Esc (cancel) |

*(Note: All component labels should use clear, unambiguous language. Errors or warnings use an “!” icon with ARIA label for screen readers.)*

## Feature Prioritization  
Below is a rough prioritization by **User Value** vs **Implementation Complexity**:

| Feature                          | User Value (1–5) | Complexity (1–5) |
|----------------------------------|:----------------:|:----------------:|
| File import (CSV/XLSX)           | 5                | 2                |
| Issue detection rules (basic)    | 5                | 3                |
| Issue list with filters/sorting  | 5                | 2                |
| Side-by-side diff view           | 4                | 3                |
| Bulk-fix actions (whitespace, type conversions) | 5 | 3       |
| Undo/Redo with history UI        | 5                | 4                |
| Keyboard shortcuts               | 4                | 1                |
| Data health score dashboard      | 3                | 2                |
| Duplicate group/merge UI         | 4                | 4                |
| Encoding/Delimiter options       | 3                | 2                |
| Sample data onboarding           | 2                | 1                |
| Advanced fixes (regex, custom scripts) | 3        | 5                |

Core value comes from robust import+fix flows. We recommend delivering import, validation, filtering, diff, fixes, undo first, then polish health scores and onboarding.  

## Proposed User Flow (Mermaid)  
```mermaid
flowchart LR
  A[Launch Import Doctor] --> B[User drops/selects file]
  B --> C[Parse file & run validations]
  C --> D{Issues found?}
  D -- No --> E[Show "No issues" message]
  D -- Yes --> F[Display issue list + health score]
  F --> G[User filters/sorts issues]
  G --> H[User selects an issue]
  H --> I[Show side-by-side preview of issue]
  I --> J{User applies fix?}
  J -- Yes --> K[Apply fix (in preview or bulk)]
  K --> L[Update issue list & health score]
  J -- No --> M[User navigates away]
  L --> N{More issues?}
  M --> N
  N -- Yes --> H
  N -- No --> O[User exports clean file]
  O --> P[End]
```

## Onboarding Timeline (Mermaid Gantt)  
```mermaid
gantt
    title Onboarding & First Use Timeline
    dateFormat  YYYY-MM-DD
    axisFormat  %b %d
    section Setup
    Install App           :done,    des1, 2026-06-29, 1d
    section First Use
    Open App & Tutorial   :active,  des2, 2026-06-30, 1d
    First Import Test     :        des3, after des2, 1d
    Review Issues         :        des4, after des3, 1d
    Apply Fix & Export    :        des5, after des4, 1d
```

## Next Research Steps  
- **User Testing:** Prototype the UI and conduct usability tests with representatives of each persona (e.g. HR manager, data analyst) to validate flows and language.  
- **Accessibility Audit:** Ensure compliance with WCAG (keyboard nav, color contrast, screen reader labels).  
- **Expand Rule Library:** Investigate niche validation rules (e.g. address normalization, currency conversion) from community or standards (ISO, Google’s `libphonenumber` for phone).  
- **Performance Profiling:** Test with large files (100k+ rows) to refine virtualization and async processing.  
- **Integration Study:** Explore simple connectors (e.g. one-click import into QuickBooks/SAP) or API exposure.  
- **AI Assistance (Long-term):** Research if AI (like GPT) can suggest fixes for ambiguous issues (e.g. guessing header mappings) without compromising determinism.

**Sources:** We analyzed product sites, help docs, and user feedback to inform these recommendations. For example, Excel’s Spreadsheet Compare guides our diff UX, NNGroup articles supply core UX principles, and industry blogs (Flatfile, Elementary Data) reveal common data errors and health metrics. 

