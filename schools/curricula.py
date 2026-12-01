"""Curriculum packs: everything country-specific lives here, so new countries are added as data,
not by changing the app.

Only facts we are sure of are recorded. Grade boundaries are deliberately NOT hard-coded: exam boards
set their own and they change, so each school defines its own grading scale (schools.GradeBand).
Syllabus content is never invented: topics are entered by the school/teacher for each class."""

PACKS = {
    "ZW": {
        "country": "Zimbabwe",
        "enabled": True,
        "terms_per_year": 3,
        "boards": {
            "ZIMSEC": "ZIMSEC",
            "CAMBRIDGE": "Cambridge International",
        },
    },
    "ZA": {
        "country": "South Africa",
        "enabled": False,  # planned pack
        "terms_per_year": 4,
        "boards": {
            "CAPS": "CAPS (Department of Basic Education)",
            "IEB": "IEB",
        },
    },
    "ZM": {
        "country": "Zambia",
        "enabled": False,  # planned pack
        "terms_per_year": 3,
        "boards": {
            "ECZ": "Examinations Council of Zambia",
        },
    },
}


def country_choices(enabled_only=True):
    return [(k, v["country"]) for k, v in PACKS.items() if v["enabled"] or not enabled_only]


def board_choices(country):
    return list(PACKS.get(country, {}).get("boards", {}).items())


def all_board_choices():
    seen = {}
    for pack in PACKS.values():
        seen.update(pack["boards"])
    return list(seen.items())
