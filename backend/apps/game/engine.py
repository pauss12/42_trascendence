"""Stateless Hunt + Target Battleship shot selection."""

import random

try:
    from .game_settings import AI_DIFFICULTY, AI_HUMAN_NOISE, BOARD_SIZE
except ImportError:
    from game_settings import AI_DIFFICULTY, AI_HUMAN_NOISE, BOARD_SIZE


def _known_sunk_cells(history):
    sunk = set()
    for shot in history:
        if shot["result"] == "SUNK":
            sunk.add((shot["row"], shot["col"]))
            sunk.update(tuple(cell) for cell in shot.get("sunk_cells", ()))
    return sunk


def line_footprint(row, col, orientation):
    dr, dc = (1, 0) if orientation == "V" else (0, 1)
    return [(row + offset * dr, col + offset * dc) for offset in (-1, 0, 1, 2)]


def cross_footprint(row, col):
    return [(row - 1, col), (row, col - 1), (row, col), (row, col + 1), (row + 1, col)]


def big_boom_footprint(row, col):
    return [(row + dr, col + dc) for dr in (-1, 0, 1) for dc in (-1, 0, 1)]


def choose_special_shot(
    public_shots_history, board_size, *, line_available, cross_available, big_boom_available=False
):
    """Choose a special shot from public hits, or retain both charges."""
    if not (line_available or cross_available or big_boom_available):
        return None, None
    fired = {(shot["row"], shot["col"]): shot["result"] for shot in public_shots_history}
    sunk = _known_sunk_cells(public_shots_history)
    active = [cell for cell, result in fired.items() if result == "HIT" and cell not in sunk]

    def unshot_cells(footprint):
        if all(0 <= row < board_size and 0 <= col < board_size for row, col in footprint):
            return [cell for cell in footprint if cell not in fired]
        return []

    if line_available:
        for row, col in active:
            for orientation in ("H", "V"):
                for offset in (0, -1, 1, -2):
                    center_row = row + (offset if orientation == "V" else 0)
                    center_col = col + (offset if orientation == "H" else 0)
                    targets = unshot_cells(line_footprint(center_row, center_col, orientation))
                    if len(targets) >= 2:
                        return "line", targets
    if cross_available:
        for row, col in active:
            targets = unshot_cells(cross_footprint(row, col))
            if len(targets) >= 3:
                return "cross", targets
    if big_boom_available:
        for row, col in active:
            targets = unshot_cells(big_boom_footprint(row, col))
            if len(targets) >= 5:
                return "big_boom", targets
    return None, None


def choose_next_shot(
    public_shots_history,
    remaining_ship_lengths,
    board_size=BOARD_SIZE,
    human_noise=AI_HUMAN_NOISE,
    difficulty=AI_DIFFICULTY,
    *,
    rng=None,
):
    if isinstance(board_size, bool) or not isinstance(board_size, int) or board_size < 1:
        raise ValueError("board_size must be a positive integer")
    if not 0 <= human_noise <= 1:
        raise ValueError("human_noise must be between 0 and 1")
    if difficulty not in ("easy", "medium", "expert"):
        raise ValueError("difficulty must be 'easy', 'medium', or 'expert'")
    rng = random.Random() if rng is None else rng
    lengths = tuple(remaining_ship_lengths)
    if any(type(length) is not int or not 1 <= length <= board_size for length in lengths):
        raise ValueError("remaining ship lengths must fit the board")
    fired = {(shot["row"], shot["col"]) for shot in public_shots_history}
    available = [
        (r, c) for r in range(board_size) for c in range(board_size) if (r, c) not in fired
    ]
    if not available:
        raise ValueError("no available cells remain")

    hits = {(s["row"], s["col"]) for s in public_shots_history if s.get("result") == "HIT"}
    sunk = _known_sunk_cells(public_shots_history)
    active = hits - sunk
    misses = {(s["row"], s["col"]) for s in public_shots_history if s["result"] == "MISS"}
    blocked = misses | sunk

    candidates = set(available)
    if difficulty == "expert":
        scores = {cell: 0 for cell in available}
        for length in lengths:
            for orientation in ("H", "V"):
                for r in range(board_size):
                    for c in range(board_size):
                        cells = {
                            (
                                r + (i if orientation == "V" else 0),
                                c + (i if orientation == "H" else 0),
                            )
                            for i in range(length)
                        }
                        if (
                            any(rr >= board_size or cc >= board_size for rr, cc in cells)
                            or cells & blocked
                        ):
                            continue
                        if active and not cells & active:
                            continue
                        for cell in cells & candidates:
                            scores[cell] += 1
        if any(scores.values()):
            best = max(scores.values())
            return rng.choice(sorted(cell for cell, score in scores.items() if score == best))

    if active:
        directions = ((-1, 0), (1, 0), (0, -1), (0, 1))
        directed = set()
        for r, c in active:
            for dr, dc in directions:
                if (r - dr, c - dc) in active:
                    directed.add((r + dr, c + dc))
        directed &= candidates
        adjacent = {(r + dr, c + dc) for r, c in active for dr, dc in directions} & candidates
        targets = adjacent if difficulty == "easy" else directed or adjacent
        if targets:
            return rng.choice(sorted(targets))

    if difficulty != "expert" and rng.random() < human_noise:
        return rng.choice(available)
    if not lengths:
        return rng.choice(available)

    minimum = min(lengths)
    if difficulty == "easy":
        parity = [cell for cell in available if sum(cell) % minimum == 0]
        return rng.choice(available + parity)

    scores = {}
    hunt_lengths = (minimum,) if difficulty == "medium" else lengths
    for length in hunt_lengths:
        for dr, dc in ((0, 1), (1, 0)):
            for r in range(board_size - (length - 1) * dr):
                for c in range(board_size - (length - 1) * dc):
                    cells = {(r + i * dr, c + i * dc) for i in range(length)}
                    if cells.isdisjoint(blocked):
                        for cell in cells & candidates:
                            if difficulty == "expert" or sum(cell) % minimum == 0:
                                scores[cell] = scores.get(cell, 0) + 1
    if not scores:
        return rng.choice(available)
    if difficulty == "medium":
        return rng.choice(sorted(scores))
    best = max(scores.values())
    return rng.choice(sorted(cell for cell, score in scores.items() if score == best))
