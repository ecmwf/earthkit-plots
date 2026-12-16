import numpy as np

from earthkit.plots.metadata.labels import extract


class FakeSource:
    def __init__(self, md):
        self.md = md

    def metadata(self, key, default=None):
        return self.md.get(key, default)

    def is_vector(self):
        return False


NAME = "2D wave spectra (single)"


def title(md):
    return extract(FakeSource(md), "variable_name")


def test_both_present():
    md = {"name": NAME, "parameter.wave_frequency": 0.0345, "parameter.wave_direction": 7.5}
    assert title(md) == NAME + ", 0.0345 Hz, 7.5\N{DEGREE SIGN}"


def test_plain_keys():
    md = {"name": NAME, "wave_frequency": 0.1, "wave_direction": 15}
    assert title(md) == NAME + ", 0.1 Hz, 15\N{DEGREE SIGN}"


def test_only_one():
    assert title({"name": NAME, "wave_frequency": 0.1}) == NAME
    assert title({"name": NAME, "wave_direction": 15.0}) == NAME


def test_neither():
    assert title({"name": NAME}) == NAME


def test_equal_lists_collapse():
    md = {"name": NAME, "wave_frequency": [0.1, 0.1], "wave_direction": [15.0, 15.0]}
    assert title(md) == NAME + ", 0.1 Hz, 15\N{DEGREE SIGN}"


def test_differing_lists():
    md = {"name": NAME, "wave_frequency": [0.1, 0.2], "wave_direction": [15.0, 15.0]}
    assert title(md) == NAME
    md = {"name": NAME, "wave_frequency": [0.1, 0.1], "wave_direction": [15.0, 30.0]}
    assert title(md) == NAME


def test_numpy_scalars():
    md = {"name": NAME, "wave_frequency": np.float32(0.5), "wave_direction": np.int64(30)}
    assert title(md) == NAME + ", 0.5 Hz, 30\N{DEGREE SIGN}"


def test_with_chem_name():
    md = {"name": "Mass density", "chemName": "Ozone", "wave_frequency": 0.1, "wave_direction": 15}
    assert title(md) == "Mass density of ozone, 0.1 Hz, 15\N{DEGREE SIGN}"
