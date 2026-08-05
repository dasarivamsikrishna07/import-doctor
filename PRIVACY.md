# Privacy Policy — Import Doctor

**Effective 2026. Copyright (c) 2026 Vamsi Krishna Dasari. All rights reserved.**

## The short version

Import Doctor collects nothing. It has no servers, makes no network requests, and
sends no telemetry. Your files, and everything the application derives from them,
stay on your computer.

This is not a policy choice that could quietly change in an update — it is how the
product is built. The application ships with an architectural rule forbidding
network access in its engine, and that rule is enforced by an automated check that
runs on every build.

## What we collect

Nothing.

The Owner receives no data about you, your files, your organisation, or your use of
the application. There is no account, no sign-in, no licence check that phones home,
no crash reporting service, and no analytics.

## What stays on your computer

The application writes several things to your own machine. None of it leaves.

| What | Where | Why |
|---|---|---|
| Settings and preferences | Your user configuration directory | To remember your choices |
| Saved sessions | Where you choose to save them | To resume work later |
| Crash recovery snapshots | Application data directory | To restore unsaved work after a crash |
| Local log file | Application data directory | To diagnose problems on your machine |
| Reports and exports | Where you choose to save them | They are your output |

You can delete any of these at any time. The application never uploads them.

### File paths in logs

The local log can record the path of a file you opened. Because a path can itself be
sensitive — it may contain a client name — path redaction is on by default, and the
log records only the file name. You can change this with the `privacy/redact_paths`
setting.

## Your files

Import Doctor never modifies the file you open. Repairs are applied to an in-memory
working copy, and writing anything back is always an explicit export to a
destination you choose.

## Third-party components

The application is built with third-party open-source libraries, listed in
THIRD-PARTY-NOTICES.txt. They are used locally as part of the application. None of
them is a service, and none transmits data.

## Children

The application is a business tool and is not directed at children.

## Changes to this policy

If this policy ever changes, the change will ship with a new version of the
application and be recorded in CHANGELOG.md. A change that introduced any data
collection would be a change to the product's central promise, and would be stated
plainly rather than buried here.

## Contact

Vamsi Krishna Dasari
dasarivamsikrishna449@gmail.com
dasarivamsikrishna07@gmail.com

---

**Note for the Owner — remove before publication.** Drafted by an engineer, not a
lawyer. The factual claims here are accurate for the software as built, and are
verifiable: the no-network guarantee is enforced by the import-linter contracts and
covered by tests. What has *not* been checked is whether this document satisfies the
disclosure requirements of any particular jurisdiction — UK GDPR, EU GDPR, CCPA and
similar regimes have specific requirements about form and content even for a product
that processes nothing. Have a solicitor confirm before publication, particularly if
you intend to sell into the EU or California.
