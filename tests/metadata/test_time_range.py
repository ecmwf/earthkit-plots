import datetime

import pytest

from earthkit.plots.metadata import labels
from earthkit.plots.metadata.formatters import TimeFormatter, time_range_start

BASE = datetime.datetime(2024, 12, 16)


class FakeSource:
    def __init__(self, md, step=9):
        self.md = md
        self.step = step

    def metadata(self, key, default=None):
        return self.md.get(key, default)

    def datetime(self):
        return {
            "base_time": BASE,
            "valid_time": BASE + datetime.timedelta(hours=self.step),
            "time.step": datetime.timedelta(hours=self.step),
        }


def test_range_detected():
    src = FakeSource({"startStep": 6, "endStep": 9})
    assert time_range_start(src) == datetime.timedelta(hours=6)
    assert TimeFormatter(src).start_lead_time == datetime.timedelta(hours=6)
    assert labels.default_label(src) is labels.DEFAULT_FORECAST_RANGE_TITLE


@pytest.mark.parametrize("md", [{"startStep": 12, "endStep": 12}, {}, {"endStep": 12}, {"startStep": 3}])
def test_no_range(md):
    src = FakeSource(md, step=12)
    assert time_range_start(src) is None
    assert TimeFormatter(src).start_lead_time is None
    assert labels.default_label(src) is labels.DEFAULT_FORECAST_TITLE


@pytest.mark.parametrize(
    "units, expected",
    [
        (0, datetime.timedelta(minutes=6)),
        (1, datetime.timedelta(hours=6)),
        (2, datetime.timedelta(days=6)),
        (10, datetime.timedelta(hours=18)),
        (11, datetime.timedelta(hours=36)),
        (12, datetime.timedelta(hours=72)),
        (13, datetime.timedelta(seconds=6)),
        (None, datetime.timedelta(hours=6)),
        (99, datetime.timedelta(hours=6)),
    ],
)
def test_step_units(units, expected):
    md = {"startStep": 6, "endStep": 9, "stepUnits": units}
    assert time_range_start(FakeSource(md)) == expected


def test_multi_field_equal_and_differing():
    equal = FakeSource({"startStep": [6, 6], "endStep": [9, 9]})
    assert time_range_start(equal) == datetime.timedelta(hours=6)
    differing = FakeSource({"startStep": [6, 3], "endStep": [9, 9]})
    assert time_range_start(differing) is None


def test_format_titles():
    src = FakeSource({"startStep": 6, "endStep": 9, "name": "Gust"})
    text = labels.DEFAULT_FORECAST_RANGE_TITLE.replace("{variable_name}", "Gust")
    out = text.format(
        base_time=BASE,
        valid_time=BASE + datetime.timedelta(hours=9),
        start_lead_time=6,
        lead_time=9,
    )
    assert out.endswith("(T+6 to T+9)")
    assert src is not None
