# Static configuration for the Battleship engine.

BOARD_SIZE = 10

FLEET_SPEC = [
    {"ship_type": "carrier", "length": 5},
    {"ship_type": "battleship", "length": 4},
    {"ship_type": "cruiser", "length": 3},
    {"ship_type": "submarine", "length": 3},
    {"ship_type": "destroyer", "length": 2},
]

# Ship identifiers are unique within each fleet, even when lengths repeat.
MATCH_PRESETS = {
    "small": (8, [
        {"ship_type": "battleship", "length": 4},
        {"ship_type": "cruiser", "length": 3},
        {"ship_type": "destroyer_1", "length": 2},
        {"ship_type": "destroyer_2", "length": 2},
    ]),
    "classic": (BOARD_SIZE, FLEET_SPEC),
    "big": (12, [
        {"ship_type": "carrier_2", "length": 6},
        *FLEET_SPEC,
        {"ship_type": "destroyer_2", "length": 2},
    ]),
    "d-day": (15, [
        {"ship_type": "carrier_1", "length": 7},
        {"ship_type": "carrier_2", "length": 6},
        {"ship_type": "battleship_1", "length": 5},
        {"ship_type": "battleship_2", "length": 4},
        {"ship_type": "battleship_3", "length": 4},
        {"ship_type": "cruiser_1", "length": 3},
        {"ship_type": "cruiser_2", "length": 3},
        {"ship_type": "submarine", "length": 3},
        {"ship_type": "destroyer_1", "length": 2},
        {"ship_type": "destroyer_2", "length": 2},
    ]),
}

LINE_SHOT_BOARD_SIZES = frozenset(MATCH_PRESETS[name][0] for name in ("big", "d-day"))

AI_HUMAN_NOISE = 0.20

# Select the AI strategy used by the game and sandbox: "easy", "medium", or "expert".
AI_DIFFICULTY = "easy"
