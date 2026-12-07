"""
MailFlow - main entry point (end-to-end test runner)

Pipeline:
  Google Sheet (SheetFunctionalities) -> filter + dedupe -> EMAIL objects
  -> validate (EmailSender) -> scheduler gates (hours, hourly/daily caps)
  -> send (EmailSender / yagmail) -> human-like pause -> summary

SAFE BY DEFAULT: this is a DRY RUN. Nothing is sent unless you pass --send.

Examples
  python main.py                                    # dry run, first 5 contacts
  python main.py --category vip --country DZ        # dry run, filtered
  python main.py --check-connection                 # also smoke-test GoogleSheetConnection
  python main.py --send --redirect-to me@gmail.com --limit 2 --ignore-hours \
                 --no-initial-delay --min-delay 3 --max-delay 6
                                                    # LIVE test, but every mail goes to YOU
  python main.py --send --category vip              # real send (asks you to type YES)
"""

# --- MODULE IMPORTS  ------------------------------

from __future__ import annotations
import argparse
import sys
import time
from datetime import datetime
from pathlib import Path
# ------------------------------------------------------------------------------




# --- ADJUST THESE IMPORTS TO YOUR PROJECT LAYOUT ------------------------------
from app.Emails_Functionality.functionalities import SheetFunctionalities
from app.GoogleConnection.google_sheet_connection import GoogleSheetConnection
from app.Mailer.sender import EMAIL, EmailSender
from utils.valid_email_check import EmailManager
from app.Scheduler.scheduler import EmailScheduler
# ------------------------------------------------------------------------------


DEFAULT_SHEET = "test_contacts"
DEFAULT_SUBJECT = "MailFlow test message now with resume and cover letter"
DEFAULT_BODY = "Hello,\n\nThis is a test message sent by MailFlow if this message reaches you this is good news.\n"

# CLI filter -> SheetFunctionalities method
FILTER_METHODS = {
    "category": "grab_emails_by_category",
    "language": "grab_emails_by_language",
    "source": "grab_emails_by_source",
    "country": "grab_emails_by_country",
}


def heading(title: str) -> None:
    print(f"\n=== {title} ===")


# ------------------------------------------------------------------ arguments
def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="MailFlow end-to-end test runner (dry run unless --send)."
    )
    p.add_argument("--send", action="store_true", help="really send (default: dry run)")
    p.add_argument("--yes", action="store_true", help="skip the YES prompt for a real send")
    p.add_argument(
        "--redirect-to",
        metavar="ADDRESS",
        help="deliver every email to this address instead of the real contact (safe live test)",
    )
    p.add_argument("--sheet-name", default=DEFAULT_SHEET, help=f"default: {DEFAULT_SHEET}")
    for field in FILTER_METHODS:
        p.add_argument(f"--{field}", help=f"only contacts whose {field} matches (case-insensitive)")
    p.add_argument("--limit", type=int, default=5, help="max emails to process, 0 = no limit (default 5)")
    p.add_argument("--subject", default=DEFAULT_SUBJECT)
    p.add_argument("--body", default=DEFAULT_BODY)
    p.add_argument("--attachment", metavar="PATH", help="file to attach")
    p.add_argument("--ignore-hours", action="store_true", help="skip the business-hours gate")
    p.add_argument("--no-delay", action="store_true", help="skip ALL human-like waits")
    p.add_argument("--no-initial-delay", action="store_true", help="skip only the long start-up wait")
    p.add_argument("--min-delay", type=int, help="min seconds between emails (default 15 live / 1 dry run)")
    p.add_argument("--max-delay", type=int, help="max seconds between emails (default 90 live / 3 dry run)")
    p.add_argument("--check-connection", action="store_true", help="smoke-test GoogleSheetConnection (gspread)")
    args = p.parse_args(argv)

    if args.min_delay is None:
        args.min_delay = 15 if args.send else 1
    if args.max_delay is None:
        args.max_delay = 90 if args.send else 3
    if args.min_delay > args.max_delay:
        p.error("--min-delay cannot be greater than --max-delay")
    if args.limit < 0:
        p.error("--limit cannot be negative")
    return args


# ------------------------------------------------------------------ contacts
def load_contacts(sheet_name: str):
    """Sheet name -> (SheetFunctionalities, data_rows, column_map)."""
    sheet_fx = SheetFunctionalities()
    drive = sheet_fx.get_drive_service()
    meta = sheet_fx.find_file(drive, sheet_name)
    sheets = sheet_fx.get_sheets_service()
    rows = sheet_fx.read_google_sheet(sheets, meta["id"])
    if len(rows) < 2:
        raise ValueError("the sheet has no data rows (header only or empty)")
    column_map = sheet_fx.normalize_headers(rows[0])
    return sheet_fx, rows[1:], column_map


def select_emails(sheet_fx, data_rows, column_map, args) -> list[str]:
    """Apply every active filter (AND), then dedupe case-insensitively, keeping order."""
    active = {f: getattr(args, f) for f in FILTER_METHODS if getattr(args, f)}

    if not active:
        emails = sheet_fx.listing_emails(data_rows, column_map)
    else:
        emails = None
        for field, value in active.items():
            found = getattr(sheet_fx, FILTER_METHODS[field])(data_rows, column_map, value)
            if emails is None:
                emails = found
            else:
                keep = {e.lower() for e in found}
                emails = [e for e in emails if e.lower() in keep]

    seen, unique = set(), []
    for e in emails:
        if e.lower() not in seen:
            seen.add(e.lower())
            unique.append(e)
    if len(unique) != len(emails):
        print(f"Removed {len(emails) - len(unique)} duplicate address(es)")
    return unique


def build_emails(contacts: list[str], args) -> list[tuple[str, EMAIL]]:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return [
        (
            contact,
            EMAIL(
                to=args.redirect_to or contact,
                subject=args.subject,
                body=args.body,
                # a list, so validate_email_structure iterates paths, not characters
                attachments=[args.attachment] if args.attachment else None,
                created_at=now,
            ),
        )
        for contact in contacts
    ]


# ------------------------------------------------------------------ scheduler
def can_send_now(scheduler: EmailScheduler, ignore_hours: bool) -> tuple[bool, str]:
    # The scheduler never resets its own counters - do it before every check.
    scheduler._reset_daily_counter_if_needed()
    scheduler._reset_hourly_counter_if_needed()

    ok, msg = scheduler.check_daily_email_rate_limit()
    if not ok:
        return False, f"daily limit - {msg.strip()}"
    ok, msg = scheduler.check_hourly_email_rate_limit()
    if not ok:
        return False, f"hourly limit - {msg.strip()}"
    if not ignore_hours and not scheduler.checking_buisness_hours():
        start = scheduler.buisness_hours_starting.strftime("%H:%M")
        end = scheduler.buisness_hours_ending.strftime("%H:%M")
        return False, f"outside business hours (Mon-Fri {start}-{end}); use --ignore-hours to override"
    return True, "ok"


def initial_wait(scheduler: EmailScheduler, args) -> None:
    delay = scheduler.add_random_delay_after_init()
    if args.send and not (args.no_delay or args.no_initial_delay):
        print(f"Start-up delay: waiting {delay} before the first send (Ctrl+C to abort, "
              f"--no-initial-delay to skip)")
        time.sleep(max(0, int(delay.total_seconds())))
    else:
        print(f"Start-up delay would be {delay} (skipped)")


# ------------------------------------------------------------------ campaign
def make_sender(args):
    try:
        return EmailSender()
    except Exception as exc:  # noqa: BLE001 - surface any init failure clearly
        if args.send:
            print(f"ERROR: could not initialise EmailSender: {exc}")
            print("Check EMAIL / GMAIL_APP_PASSWORD in your environment.")
        else:
            print(f"WARNING: EmailSender unavailable ({exc}); "
                  f"dry run continues without structure validation.")
        return None


def run_campaign(pairs, scheduler, sender, args, stats: dict) -> None:
    total = len(pairs)
    for idx, (contact, email) in enumerate(pairs, start=1):
        tag = f"[{idx}/{total}] {contact}"
        if args.redirect_to:
            tag += f" -> {email.to}"

        # 1. validation
        if sender is not None and not sender.validate_email_structure(email):
            print(f"{tag}: SKIPPED (failed structure validation)")
            stats["skipped"] += 1
            continue
        if not EmailManager.valid_email_pattern(email.to):
            print(f"{tag}: SKIPPED (invalid address)")
            stats["skipped"] += 1
            continue

        # 2. scheduler gates
        ok, reason = can_send_now(scheduler, args.ignore_hours)
        if not ok:
            print(f"{tag}: STOP - {reason}")
            stats["not_attempted"] = total - idx + 1
            return

        # 3. send (or simulate)
        counters = (f"hour {scheduler.email_sent_during_an_hour + 1}/{scheduler.max_email_an_hour}, "
                    f"day {scheduler.email_sent_during_a_day + 1}/{scheduler.max_email_a_day}")
        if args.send:
            if sender.send_single_email(email):
                scheduler.increment_counters()
                stats["sent"] += 1
                print(f"{tag}: SENT ({counters})")
            else:
                stats["failed"] += 1
                print(f"{tag}: FAILED ({email.error_message})")
        else:
            scheduler.increment_counters()
            stats["simulated"] += 1
            print(f"{tag}: DRY-RUN would send '{email.subject}' ({counters})")

        # 4. human-like pause before the next one
        if idx < total and not args.no_delay:
            scheduler.random_email_interval_between_delivery(
                max_seconds=args.max_delay, min_seconds=args.min_delay
            )


def print_summary(stats: dict, scheduler: EmailScheduler, args, interrupted: bool) -> None:
    heading("Summary")
    print(f"mode           : {'SEND' if args.send else 'DRY-RUN'}"
          + ("  (interrupted)" if interrupted else ""))
    print(f"sent           : {stats['sent']}")
    print(f"simulated      : {stats['simulated']}")
    print(f"failed         : {stats['failed']}")
    print(f"skipped        : {stats['skipped']}")
    print(f"not attempted  : {stats['not_attempted']}")
    print(f"scheduler      : hour {scheduler.email_sent_during_an_hour}/{scheduler.max_email_an_hour}, "
          f"day {scheduler.email_sent_during_a_day}/{scheduler.max_email_a_day} "
          f"(in-memory only - resets on every run)")


# ------------------------------------------------------------------ main
def main(argv=None) -> int:
    args = parse_args(argv)
    print(f"MailFlow - mode: {'SEND' if args.send else 'DRY-RUN'}"
          + (f" (redirecting all mail to {args.redirect_to})" if args.redirect_to else ""))

    # 0. optional gspread smoke test
    if args.check_connection:
        heading("GoogleSheetConnection (gspread) check")
        try:
            ws = GoogleSheetConnection().get_worksheet(args.sheet_name, 0)
            print(f"OK - worksheet '{ws.title}' ({ws.row_count} x {ws.col_count} grid)")
        except Exception as exc:  # noqa: BLE001
            print(f"FAILED - {type(exc).__name__}: {exc}")
            return 1

    # 1. contacts
    heading("1. Contacts")
    try:
        sheet_fx, data_rows, column_map = load_contacts(args.sheet_name)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR loading '{args.sheet_name}': {type(exc).__name__}: {exc}")
        return 1
    if "email" not in column_map.values():
        print("ERROR: no 'email' column recognised in the header row")
        return 1

    contacts = select_emails(sheet_fx, data_rows, column_map, args)
    print(f"{len(contacts)} contact(s) selected")
    if args.limit:
        contacts = contacts[: args.limit]
        print(f"limited to the first {len(contacts)}")
    if not contacts:
        print("nothing to do")
        return 0
    pairs = build_emails(contacts, args)

    # 2. components
    heading("2. Components")
    sender = make_sender(args)
    if args.send and sender is None:
        return 1
    scheduler = EmailScheduler()
    initial_wait(scheduler, args)

    if args.send and not args.redirect_to and not args.yes:
        answer = input(f"\nAbout to send {len(pairs)} REAL email(s). Type YES to continue: ").strip().lower()
        if answer.strip() != "YES".strip().lower():
            print("Aborted - nothing was sent.")
            return 0

    # 3. run
    heading("3. Sending" if args.send else "3. Dry run")
    stats = {"sent": 0, "simulated": 0, "failed": 0, "skipped": 0, "not_attempted": 0}
    interrupted = False
    try:
        run_campaign(pairs, scheduler, sender, args, stats)
    except KeyboardInterrupt:
        interrupted = True
        print("\nInterrupted by user.")

    print_summary(stats, scheduler, args, interrupted)
    return 1 if (stats["failed"] or interrupted) else 0


if __name__ == "__main__":
    sys.exit(main())
