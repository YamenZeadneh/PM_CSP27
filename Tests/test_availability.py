"""Reporting regressions for NFR-02, using synthetic samples only."""
from datetime import datetime, timedelta

from Operations.monitor import ZONE, report


def test_missing_minutes_offsets_and_duplicates(tmp_path, capsys):
    start = datetime(2026, 11, 9, 7, tzinfo=ZONE)
    rows = tmp_path / "samples.csv"
    days = {0}
    # All 200 service minutes count even before the first probe file exists.
    start_utc = "2026-11-09T04:00:00+00:00"
    end = "2026-11-09T10:20"
    assert report(rows, start_utc, end, days) == 1
    assert "Expected minutes: 200; successful: 0" in capsys.readouterr().out
    rows.write_text("".join(
        f"{(start + timedelta(minutes=i)).isoformat()},1,25\n" for i in range(199)
    ))
    assert report(rows, start_utc, end, days) == 0
    assert "99.500%" in capsys.readouterr().out
    with rows.open("a") as log:
        log.write(f"{start.isoformat()},0,8000\n{start.isoformat()},1,40\n")
    assert report(rows, start_utc, end, days) == 1
    assert "99.000%" in capsys.readouterr().out
