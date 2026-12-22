import copy
from collections import Counter
from dataclasses import dataclass, field


@dataclass
class Attached:
    features: list = field(default_factory=list)
    shapes_without_data: dict = field(default_factory=dict)   # layer -> [codes]
    data_without_shape: dict = field(default_factory=dict)    # layer -> [codes]
    problems: dict = field(default_factory=dict)              # reason -> [codes or names]


def normalise_code(code):
    """' e05000001 ' -> 'E05000001'; None for a missing or blank code."""
    if not isinstance(code, str) or not code.strip():
        return None
    return code.strip().upper()


def _context(feature, context_property):
    """A short place hint (the council, the county) to tell same-named areas apart; None if there is none."""
    value = feature["properties"].get(context_property) if context_property else None
    return value.strip() if isinstance(value, str) and value.strip() else None


def attach_layers(features, layers, code_property, name_property, context_property=None):
    result = Attached()
    shape_codes = [normalise_code(f["properties"].get(code_property)) for f in features]
    seen = Counter(c for c in shape_codes if c)
    duplicated = {c for c, n in seen.items() if n > 1}

    def problem(reason, what):
        if what not in result.problems.setdefault(reason, []):
            result.problems[reason].append(what)

    normalised_layers = {}
    conflicts = {}
    for layer, data in layers.items():
        clean, conflicted = {}, set()
        for code, value in data.items():
            key = normalise_code(code)
            if key in clean:
                conflicted.add(key)
            clean[key] = value
        for key in conflicted:       # two entries for one code: use neither, say so
            del clean[key]
            problem("duplicate_data_code", f"{layer}:{key}")
        normalised_layers[layer] = clean
        conflicts[layer] = conflicted

    for f, code in zip(features, shape_codes):
        name = f["properties"].get(name_property)
        properties = {"code": code, "name": name, "context": _context(f, context_property)}
        usable = code is not None and code not in duplicated
        if code is None:
            problem("no_code", name)
        elif not usable:
            problem("duplicate_shape_code", code)
        for layer, data in normalised_layers.items():
            properties[layer] = data.get(code) if usable else None
            if usable and code not in data and code not in conflicts[layer]:
                result.shapes_without_data.setdefault(layer, []).append(code)
        result.features.append({
            "type": "Feature",
            "properties": properties,
            "geometry": copy.deepcopy(f["geometry"]),
        })

    known = set(seen)
    for layer, data in normalised_layers.items():
        orphans = [code for code in data if code not in known]
        if orphans:
            result.data_without_shape[layer] = orphans
    return result
