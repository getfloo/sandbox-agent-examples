# Can a morning briefing reopen yesterday's notes after midnight?

Run a short job on [Floo cron](https://getfloo.com/docs/guides/cron-jobs) when the laptop can be off. Save the approved note bytes in Storage and keep the schedule, revision, digest and report in Postgres. The app records the intended slot before work starts. The next process can then pick up an overdue slot.

From the repository root with Python 3.10+ and IANA time zone data, run

```bash
python3 -B benchmarks/morning-briefing/check.py
```

Expect six passing tests and one saved briefing.

```text
2026-12-23 from 2026-12-22: Pack the telescope | revision 3 | one report
```

The intended time is 07:00 in Tokyo on December 23. Revision 3 is missing at first. By 01:05 on December 24, revisions 3 and 4 are both available. The [job](briefing.py) checks the December 22 bytes against the approved digest, even though the retry clock and the latest revision have changed. A missing or changed copy leaves the slot open. Even a matching digest needs nonblank UTF-8 text. Correct the notes and approve the new revision and digest before retrying.

The [tests](check.py) also start two processes for the same slot and discard the receipt from a committed write. The database key limits the reader to one report per briefing date. It cannot deduplicate messages sent to another system. Check the destination receipt before retrying an uncertain send.

This local replay uses a temporary SQLite database for both records and bytes. Each job starts a new Python process. It runs no scheduler, model or delivery service. SQLite serializes writers here. For remote work, [claim the slot](https://getfloo.com/docs/guides/prevent-overlapping-cron-runs) in a short transaction, release the lock before a network call and verify ownership again before saving.
