"""Seam 5: boundary shapes + results/prices keyed by area code -> shapes carrying both layers.

features: GeoJSON features. layers: {"election": {code: {...}}, "price": {code: {...}}}.
Run: PYTHONPATH=src python3 -m pytest -q tests
"""
import copy
import unittest

from votemap.attach import attach_layers

SQUARE = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]}


def feature(code, name="Somewhere", **extra):
    props = {"WD26CD": code, "WD26NM": name, "BNG_E": 1, "BNG_N": 2, "GlobalID": "x"}
    props.update(extra)
    return {"type": "Feature", "properties": props, "geometry": copy.deepcopy(SQUARE)}


def attach(features, layers):
    return attach_layers(features, layers, code_property="WD26CD", name_property="WD26NM")


class MatchingByCode(unittest.TestCase):
    def test_each_shape_gets_its_own_layers_and_only_the_properties_the_map_needs(self):
        features = [feature("E05000001", "Abbey"), feature("E05000002", "Bridge")]
        layers = {
            "election": {"E05000001": {"winner": "Labour"}, "E05000002": {"winner": "Green Party"}},
            "price": {"E05000001": {"median": 250_000, "count": 40}},   # Bridge has no price
        }
        before = copy.deepcopy(features)

        result = attach(features, layers)

        self.assertEqual(features, before, "the input features must not be modified")
        self.assertEqual([f["properties"] for f in result.features], [
            {"code": "E05000001", "name": "Abbey", "context": None,
             "election": {"winner": "Labour"}, "price": {"median": 250_000, "count": 40}},
            {"code": "E05000002", "name": "Bridge", "context": None,
             "election": {"winner": "Green Party"}, "price": None},
        ])
        self.assertEqual(result.features[0]["geometry"], SQUARE)
        self.assertEqual(result.features[0]["type"], "Feature")

    def test_both_sides_of_every_mismatch_are_reported_by_code_and_layer(self):
        features = [feature("E05000001"), feature("E05000002"), feature("E05000003")]
        layers = {
            "election": {"E05000001": {"winner": "Labour"}, "E05999999": {"winner": "Reform UK"}},
            "price": {"E05000001": {"median": 1}, "E05000002": {"median": 2}, "E06000000": {"median": 3}},
        }

        result = attach(features, layers)

        self.assertEqual(result.shapes_without_data, {
            "election": ["E05000002", "E05000003"],
            "price": ["E05000003"],
        })
        self.assertEqual(result.data_without_shape, {
            "election": ["E05999999"],
            "price": ["E06000000"],
        })
        self.assertEqual(len(result.features), 3, "unmatched shapes stay on the map")


class Context(unittest.TestCase):
    def test_a_context_property_is_carried_when_asked_for_and_is_none_otherwise(self):
        features = [feature("E05000001", "Abbey", LAD26NM="Barking and Dagenham"),
                    feature("E05000002", "Abbey", LAD26NM="Newham"),
                    feature("E05000003", "Bridge")]            # no LAD26NM at all
        layers = {"election": {}}

        with_context = attach_layers(features, layers, code_property="WD26CD", name_property="WD26NM",
                                     context_property="LAD26NM")
        without = attach(features, layers)

        self.assertEqual([f["properties"]["context"] for f in with_context.features],
                         ["Barking and Dagenham", "Newham", None])
        self.assertEqual([f["properties"]["context"] for f in without.features], [None, None, None])
        self.assertEqual([f["properties"]["name"] for f in with_context.features], ["Abbey", "Abbey", "Bridge"])

    def test_a_blank_context_is_none_not_an_empty_string(self):
        features = [feature("E05000001", "Abbey", LAD26NM="   "), feature("E05000002", "Bridge", LAD26NM="")]

        result = attach_layers(features, {"election": {}}, code_property="WD26CD", name_property="WD26NM",
                               context_property="LAD26NM")

        self.assertEqual([f["properties"]["context"] for f in result.features], [None, None])


class ConflictingDataCodes(unittest.TestCase):
    def test_two_data_entries_for_one_code_are_not_silently_resolved_by_last_one_wins(self):
        features = [feature("E05000001"), feature("E05000002")]
        layers = {"election": {
            "E05000001": {"winner": "Labour"},
            "e05000001 ": {"winner": "Reform UK"},       # same code, different value
            "E05000002": {"winner": "Green Party"},
        }}

        result = attach(features, layers)

        self.assertEqual([f["properties"]["election"] for f in result.features],
                         [None, {"winner": "Green Party"}])
        self.assertEqual(result.problems, {"duplicate_data_code": ["election:E05000001"]})
        self.assertEqual(result.shapes_without_data, {})   # a conflict is reported once, not twice


class DirtyInput(unittest.TestCase):
    def test_a_code_shared_by_two_shapes_gets_no_data_on_either_and_is_reported_once(self):
        features = [feature("E05000001", "First"), feature("E05000001", "Second"),
                    feature("E05000002", "Other")]
        layers = {"election": {"E05000001": {"winner": "Labour"}, "E05000002": {"winner": "Reform UK"}}}

        result = attach(features, layers)

        self.assertEqual([f["properties"]["election"] for f in result.features],
                         [None, None, {"winner": "Reform UK"}])
        self.assertEqual(result.problems, {"duplicate_shape_code": ["E05000001"]})
        # the data was not lost for lack of a shape: it is the shape side that is ambiguous
        self.assertEqual(result.data_without_shape, {})
        self.assertEqual(result.shapes_without_data, {})

    def test_shapes_with_a_blank_none_or_missing_code_stay_on_the_map_and_are_reported_by_name(self):
        missing = feature("X", "Missing")
        del missing["properties"]["WD26CD"]
        features = [feature("", "Blank"), feature(None, "None"), missing, feature("E05000001", "Fine")]
        layers = {"election": {"E05000001": {"winner": "Labour"}}}

        result = attach(features, layers)

        self.assertEqual(len(result.features), 4)
        self.assertEqual(result.problems, {"no_code": ["Blank", "None", "Missing"]})
        self.assertEqual([f["properties"]["election"] for f in result.features],
                         [None, None, None, {"winner": "Labour"}])
        self.assertEqual(result.shapes_without_data, {})   # a shape with no code is a problem, not a gap

    def test_data_codes_with_stray_spaces_or_lower_case_still_match(self):
        features = [feature("E05000001"), feature("E05000002")]
        layers = {"election": {" e05000001 ": {"winner": "Labour"}, "E05000002\n": {"winner": "Green Party"}}}

        result = attach(features, layers)

        self.assertEqual([f["properties"]["election"]["winner"] for f in result.features],
                         ["Labour", "Green Party"])
        self.assertEqual(result.data_without_shape, {})


if __name__ == "__main__":
    unittest.main()
