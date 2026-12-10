from earthkit.plots.metadata.labels import extract


class FakeSource:
    def __init__(self, md):
        self.md = md

    def metadata(self, key, default=None):
        return self.md.get(key, default)

    def is_vector(self):
        return False


def title(md):
    return extract(FakeSource(md), "variable_name")


def test_soil_layer_grib_keys():
    md = {"name": "Soil temperature", "typeOfLevel": "soilLayer", "level": 2}
    assert title(md) == "Soil temperature level 2"


def test_soil_layer_component_keys():
    md = {"name": "Soil temperature", "vertical.level_type": "soil_layer", "vertical.level": 3}
    assert title(md) == "Soil temperature level 3"


def test_name_already_has_level():
    md = {"name": "Soil temperature level 2", "typeOfLevel": "soilLayer", "level": 2}
    assert title(md) == "Soil temperature level 2"


def test_non_soil_level_unchanged():
    md = {"name": "Temperature", "typeOfLevel": "isobaricInhPa", "level": 850}
    assert title(md) == "Temperature"


def test_soil_layer_without_level_unchanged():
    md = {"name": "Soil temperature", "typeOfLevel": "soilLayer"}
    assert title(md) == "Soil temperature"


def test_soil_layer_equal_lists_collapse():
    md = {"name": "Soil temperature", "typeOfLevel": ["soilLayer", "soilLayer"], "level": [1, 1]}
    assert title(md) == "Soil temperature level 1"


def test_soil_layer_differing_levels_unchanged():
    md = {"name": "Soil temperature", "typeOfLevel": "soilLayer", "level": [1, 2]}
    assert title(md) == "Soil temperature"


def test_sea_ice_layer_grib_keys():
    md = {"name": "Sea ice temperature", "typeOfLevel": "seaIceLayer", "level": 3}
    assert title(md) == "Sea ice temperature level 3"


def test_sea_ice_layer_component_keys():
    md = {"name": "Sea ice temperature", "vertical.level_type": "sea_ice_layer", "vertical.level": 1}
    assert title(md) == "Sea ice temperature level 1"
