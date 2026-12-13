"""Drift check (DEC-117, ج2): compare the Hijri date the published months imply with Dar al-Ifta's page header.

Run it on the file the app actually downloads (the served docs/hijri.json), after the update steps.
Exit codes: 0 = same (or nothing due), 2 = the page could not be read (nothing compared),
3 = drift: the published data and the official page disagree about today's Hijri date.
"""
import argparse
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hijri_lib as lib  # noqa: E402
from hijri_update import cairo_today  # noqa: E402


def run(state_path, today, hourly=False, fetch=lib.fetch_page):
    """Returns True when the data agrees with the page (or the check is not due)."""
    state = lib.load_state(state_path)
    if not lib.drift_due(state, today, hourly):
        print("skip: the evening drift check only runs around the month boundary")
        return True
    obs = lib.parse_page(fetch())
    if obs.greg != today:
        raise lib.DataError("page date %s is not today (%s): stale page" % (obs.greg, today))
    expected = lib.derive_date(state, today)
    page = (obs.year, obs.month, obs.day)
    if expected == page:
        print("same: %d-%02d-%02d" % page)
        return True
    print("DRIFT: published data says %s, Dar al-Ifta says %s"
          % ("%d-%02d-%02d" % expected if expected else "nothing (not covered)", "%d-%02d-%02d" % page))
    return False


def main(argv=None, fetch=lib.fetch_page):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--state", default="docs/hijri.json")
    ap.add_argument("--today", help="YYYY-MM-DD (default: today in Cairo)")
    ap.add_argument("--hourly", action="store_true", help="evening run: only around the month boundary")
    args = ap.parse_args(argv)
    try:
        today = dt.date.fromisoformat(args.today) if args.today else cairo_today()
        same = run(args.state, today, args.hourly, fetch)
    except (lib.DataError, ValueError) as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2
    return 0 if same else 3


if __name__ == "__main__":
    sys.exit(main())
