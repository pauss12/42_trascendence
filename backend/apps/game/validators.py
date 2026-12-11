"""Pure Battleship board validation and shot helpers."""

from random import shuffle

try:  # Support both package imports and direct module use.
    from .game_settings import BOARD_SIZE, FLEET_SPEC
except ImportError:  # pragma: no cover - exercised by direct script execution
    from game_settings import BOARD_SIZE, FLEET_SPEC


def _validate_configuration(board_size, fleet_spec):
    if isinstance(board_size, bool) or not isinstance(board_size, int) or not 5 <= board_size <= 20:
        raise ValueError("board_size must be an integer between 5 and 20")
    if not isinstance(fleet_spec, list) or not fleet_spec:
        raise ValueError("fleet_spec must be a non-empty list")
    names = set()
    total = 0
    for spec in fleet_spec:
        if not isinstance(spec, dict):
            raise ValueError("each fleet entry must be a dictionary")
        name, length = spec.get("ship_type"), spec.get("length")
        if not isinstance(name, str) or not name:
            raise ValueError("each fleet entry must have a non-empty ship_type")
        if name in names:
            raise ValueError("fleet_spec cannot contain duplicate ship_type values")
        names.add(name)
        if (
            isinstance(length, bool)
            or not isinstance(length, int)
            or not 2 <= length <= board_size // 2
        ):
            raise ValueError(f"ship {name!r} length must be between 2 and {board_size // 2}")
        total += length
    if total > int(0.35 * board_size * board_size):
        raise ValueError("fleet exceeds the 35% board density limit")


def _coordinates(ship):
    row, col, length, orientation = (
        ship["start_row"],
        ship["start_col"],
        ship["length"],
        ship["orientation"],
    )
    if orientation == "H":
        return {(row, col + offset) for offset in range(length)}
    if orientation == "V":
        return {(row + offset, col) for offset in range(length)}
    raise ValueError("orientation must be 'H' or 'V'")


def validate_fleet_placement(placements, board_size=BOARD_SIZE, fleet_spec=FLEET_SPEC):
    _validate_configuration(board_size, fleet_spec)
    if not isinstance(placements, list):
        raise ValueError("placements must be a list")
    expected = {spec["ship_type"]: spec["length"] for spec in fleet_spec}
    if len(placements) != len(expected):
        raise ValueError("placements must contain exactly the ships in fleet_spec")
    seen, occupied = set(), set()
    for ship in placements:
        if not isinstance(ship, dict):
            raise ValueError("each placement must be a dictionary")
        name = ship.get("ship_type")
        if name not in expected or name in seen:
            raise ValueError(f"unexpected or duplicate ship_type: {name!r}")
        seen.add(name)
        if ship.get("length") != expected[name]:
            raise ValueError(f"ship {name!r} length does not match fleet_spec")
        for field in ("start_row", "start_col"):
            value = ship.get(field)
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"{field} must be an integer")
        cells = _coordinates(ship)
        if any(r < 0 or c < 0 or r >= board_size or c >= board_size for r, c in cells):
            raise ValueError(f"ship {name!r} extends outside the board")
        if occupied.intersection(cells):
            raise ValueError(f"ship {name!r} overlaps another ship")
        occupied.update(cells)
    return True


def generate_random_fleet(board_size=BOARD_SIZE, fleet_spec=FLEET_SPEC, *, rng=None):
    _validate_configuration(board_size, fleet_spec)
    shuffle_candidates = shuffle if rng is None else rng.shuffle
    ordered = sorted(fleet_spec, key=lambda spec: spec["length"], reverse=True)
    placements = []

    def place(index, occupied):
        if index == len(ordered):
            return True
        spec = ordered[index]
        candidates = [
            (r, c, orientation)
            for orientation in ("H", "V")
            for r in range(board_size)
            for c in range(board_size)
        ]
        shuffle_candidates(candidates)
        for row, col, orientation in candidates:
            ship = {
                "ship_type": spec["ship_type"],
                "length": spec["length"],
                "start_row": row,
                "start_col": col,
                "orientation": orientation,
                "hits": 0,
                "is_sunk": False,
            }
            cells = _coordinates(ship)
            if any(r >= board_size or c >= board_size for r, c in cells) or occupied.intersection(
                cells
            ):
                continue
            placements.append(ship)
            if place(index + 1, occupied | cells):
                return True
            placements.pop()
        return False

    if not place(0, set()):
        raise ValueError("could not place fleet on the requested board")
    return placements


def resolve_shot(row, col, defender_ships, previous_shots, board_size=BOARD_SIZE):
    if isinstance(board_size, bool) or not isinstance(board_size, int) or not 1 <= board_size:
        raise ValueError("board_size must be a positive integer")
    if any(
        isinstance(v, bool) or not isinstance(v, int) or not 0 <= v < board_size for v in (row, col)
    ):
        raise ValueError("shot coordinates are outside the board")
    if any(shot.get("row") == row and shot.get("col") == col for shot in previous_shots):
        raise ValueError("that cell has already been fired upon")
    shot_result = "MISS"
    sunk_type = ""
    sunk_cells = None
    for ship in defender_ships:
        if ship.get("is_sunk"):
            continue
        cells = _coordinates(ship)
        if (row, col) in cells:
            ship["hits"] = ship.get("hits", 0) + 1
            if ship["hits"] == ship["length"]:
                ship["is_sunk"] = True
                shot_result, sunk_type = "SUNK", ship["ship_type"]
                sunk_cells = sorted(cells)
            else:
                shot_result = "HIT"
            break
    shot = {"row": row, "col": col, "result": shot_result, "sunk_ship_type": sunk_type}
    if sunk_cells is not None:
        shot["sunk_cells"] = sunk_cells
    return {"shot": shot, "all_sunk": all(ship.get("is_sunk", False) for ship in defender_ships)}


def serialize_board_view(ships, shots, hide_unsunk=True):
    visible = [
        dict(ship, hits=ship.get("hits", 0), is_sunk=ship.get("is_sunk", False))
        for ship in ships
        if not hide_unsunk or ship.get("is_sunk")
    ]
    return {"ships": visible, "shots": [dict(shot) for shot in shots]}
