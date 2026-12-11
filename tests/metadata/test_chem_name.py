from earthkit.plots.metadata.labels import extract


class FakeSource:
    def __init__(self, md):
        self.md = md

    def metadata(self, key, default=None):
        return self.md.get(key, default)

    def is_vector(self):
        return False


NAME = "Total column vertically-integrated mass density"


def title(md):
    return extract(FakeSource(md), "variable_name")


def test_chem_appended():
    assert title({"name": NAME, "chemName": "Carbon monoxide"}) == NAME + " of carbon monoxide"


def test_no_chem():
    assert title({"name": NAME}) == NAME


def test_chem_already_in_name():
    assert title({"name": "Carbon monoxide mass", "chemName": "Carbon monoxide"}) == "Carbon monoxide mass"


def test_acronym_kept():
    assert title({"name": NAME, "chemName": "NOx"}) == NAME + " of NOx"
    assert title({"name": NAME, "chemName": "CO2"}) == NAME + " of CO2"


def test_missing_markers_ignored():
    assert title({"name": NAME, "chemName": "unknown"}) == NAME
    assert title({"name": NAME, "chemName": ""}) == NAME


def test_list_equal():
    assert title({"name": NAME, "chemName": ["Ozone", "Ozone"]}) == NAME + " of ozone"


def test_list_differing():
    assert title({"name": NAME, "chemName": ["Ozone", "Carbon monoxide"]}) == NAME
