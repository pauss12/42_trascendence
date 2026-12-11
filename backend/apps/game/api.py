import logging
from typing import Literal

from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.security import django_auth
from pydantic import StrictInt, ValidationError

from apps.realtime import expiry
from apps.realtime.notify import notify_match_updated
from apps.realtime.timeout import RECONNECT_GRACE_SECONDS

from .engine import (
    big_boom_footprint,
    choose_next_shot,
    choose_special_shot,
    cross_footprint,
    line_footprint,
)
from .game_settings import AI_DIFFICULTY, LINE_SHOT_BOARD_SIZES, MATCH_PRESETS
from .models import Match, Shot
from .validators import (
    generate_random_fleet,
    resolve_shot,
    serialize_board_view,
    validate_fleet_placement,
)

router = Router(auth=django_auth)
logger = logging.getLogger(__name__)


class PresetIn(Schema):
    preset: Literal["small", "classic", "big", "d-day"] = "classic"


class CreateMatchIn(PresetIn):
    difficulty: Literal["easy", "medium", "expert"] = AI_DIFFICULTY


class PlacementIn(Schema):
    ship_type: str
    length: StrictInt
    start_row: StrictInt
    start_col: StrictInt
    orientation: Literal["H", "V"]


class PlaceShipsIn(Schema):
    placements: list[PlacementIn]


class FireIn(Schema):
    row: StrictInt
    col: StrictInt
    turn_number: StrictInt
    line_orientation: Literal["H", "V"] | None = None
    cross_shot: bool = False
    big_boom: bool = False


def private_json(data, status=200):
    return JsonResponse(data, status=status, headers={"Cache-Control": "private, no-store"})


def locked_match(request, match_id):
    return get_object_or_404(
        Match.objects.select_for_update().filter(
            Q(player1_id=request.user.pk) | Q(player2_id=request.user.pk)
        ),
        pk=match_id,
    )


def player_match(request, match_id):
    return get_object_or_404(
        Match.objects.filter(Q(player1_id=request.user.pk) | Q(player2_id=request.user.pk)),
        pk=match_id,
    )


def history_for(match, shooter):
    history = []
    shots = (
        match.shots.filter(shooter=shooter)
        .order_by("turn_number", "shot_index")
        .values("row", "col", "result", "sunk_ship_type", "sunk_cells")
    )
    for shot in shots:
        if shot["sunk_cells"] is None:
            del shot["sunk_cells"]
        history.append(shot)
    return history


def player_side(match, user_id):
    return Match.Side.PLAYER_1 if match.player1_id == user_id else Match.Side.PLAYER_2


def other_side(match, side):
    if match.is_vs_ai:
        return Match.Side.PLAYER_1 if side == Match.Side.AI else Match.Side.AI
    return Match.Side.PLAYER_2 if side == Match.Side.PLAYER_1 else Match.Side.PLAYER_1


def fleet_field(side):
    return {
        Match.Side.PLAYER_1: "player_fleet",
        Match.Side.PLAYER_2: "player2_fleet",
        Match.Side.AI: "ai_fleet",
    }[side]


def current_turn(match):
    if match.status != Match.Status.IN_PROGRESS:
        return None
    if match.is_vs_ai or match.turn_number % 2:
        return Match.Side.PLAYER_1
    return Match.Side.PLAYER_2


def ensure_players_connected(match):
    if not match.is_vs_ai and (match.player1_disconnected_at or match.player2_disconnected_at):
        raise HttpError(409, "PLAYER_DISCONNECTED")


def ensure_not_overdue(match):
    if expiry.is_overdue(match):
        raise HttpError(409, "MATCH_EXPIRED")


def save_update(match, *fields):
    match.version += 1
    match.save(update_fields=[*fields, "version"])
    if not match.is_vs_ai:
        notify_match_updated(match.pk, match.version)


def match_metadata(match):
    return {
        "id": match.pk,
        "is_vs_ai": match.is_vs_ai,
        "version": match.version,
        "status": match.status,
        "winner": match.winner or None,
        "finish_reason": match.finish_reason or None,
        "board_size": match.board_size,
        "turn_number": match.turn_number,
        "current_turn": current_turn(match),
    }


def board_view(match, side, *, hide_unsunk):
    fleet = getattr(match, fleet_field(side))
    board = serialize_board_view(
        fleet, history_for(match, other_side(match, side)), hide_unsunk=hide_unsunk
    )
    board["ships_remaining"] = sum(not ship.get("is_sunk", False) for ship in fleet)
    return board


def spectator_snapshot(match):
    hide_unsunk = match.status != Match.Status.FINISHED
    return {
        **match_metadata(match),
        "role": "SPECTATOR",
        "disconnected_players": [
            side
            for side, disconnected_at in (
                (Match.Side.PLAYER_1, match.player1_disconnected_at),
                (Match.Side.PLAYER_2, match.player2_disconnected_at),
            )
            if hide_unsunk and disconnected_at is not None
        ],
        "player1_board": board_view(match, Match.Side.PLAYER_1, hide_unsunk=hide_unsunk),
        "player2_board": board_view(match, Match.Side.PLAYER_2, hide_unsunk=hide_unsunk),
    }


def special_shot_available(match, side, weapon: Literal["line", "cross", "big_boom"]):
    return (
        match.board_size in LINE_SHOT_BOARD_SIZES
        and not match.shots.filter(shooter=side, **{f"is_{weapon}_shot": True}).exists()
    )


def snapshot(match, user_id):
    role = player_side(match, user_id)
    opponent = other_side(match, role)
    own_fleet = getattr(match, fleet_field(role))
    opponent_id = None
    disconnected_at = None
    if not match.is_vs_ai:
        if role == Match.Side.PLAYER_1:
            opponent_id = match.player2_id
            disconnected_at = match.player2_disconnected_at
        else:
            opponent_id = match.player1_id
            disconnected_at = match.player1_disconnected_at
    grace_remaining = None
    if disconnected_at and match.status in (Match.Status.PLACING_SHIPS, Match.Status.IN_PROGRESS):
        elapsed = (timezone.now() - disconnected_at).total_seconds()
        grace_remaining = max(0, RECONNECT_GRACE_SECONDS - elapsed)
    return {
        **match_metadata(match),
        "role": role,
        "line_shot_available": special_shot_available(match, role, "line"),
        "cross_shot_available": special_shot_available(match, role, "cross"),
        "big_boom_available": special_shot_available(match, role, "big_boom"),
        "difficulty": match.difficulty if match.is_vs_ai else None,
        "fleet_spec": match.fleet_spec,
        "fleet_confirmed": bool(own_fleet),
        "opponent_id": opponent_id,
        "opponent_grace_seconds": grace_remaining,
        "my_board": board_view(match, role, hide_unsunk=False),
        "opponent_board": board_view(
            match,
            opponent,
            hide_unsunk=match.status != Match.Status.FINISHED,
        ),
    }


def record_attack(match, shooter, targets, fleet, history, *, weapon=None):
    for index, (row, col) in enumerate(targets):
        outcome = resolve_shot(row, col, fleet, history, match.board_size)
        Shot.objects.create(
            match=match, shooter=shooter, turn_number=match.turn_number,
            shot_index=index, is_line_shot=weapon == "line", is_cross_shot=weapon == "cross",
            is_big_boom_shot=weapon == "big_boom",
            **outcome["shot"],
        )
        history.append(outcome["shot"])
    match.turn_number += 1
    if outcome["all_sunk"]:
        match.status = Match.Status.FINISHED
        match.winner = shooter
        match.finish_reason = "VICTORY"


@router.get("/presets/")
def list_presets(request):
    return private_json({
        "presets": [
            {"id": name, "board_size": size, "ship_count": len(fleet)}
            for name, (size, fleet) in MATCH_PRESETS.items()
        ],
    })


@router.post("/")
@transaction.atomic
def create_match(request, payload: CreateMatchIn):
    board_size, fleet_spec = MATCH_PRESETS[payload.preset]
    match = Match.objects.create(
        player1=request.user,
        difficulty=payload.difficulty,
        board_size=board_size,
        fleet_spec=fleet_spec,
        ai_fleet=generate_random_fleet(board_size, fleet_spec),
    )
    return private_json(snapshot(match, request.user.pk), status=201)


@router.post("/remote/")
@transaction.atomic
def create_remote_match(request):
    preset = "classic"
    if request.content_type == "application/json" and request.body:
        try:
            preset = PresetIn.model_validate_json(request.body).preset
        except ValidationError as exc:
            if exc.errors()[0]["type"] == "json_invalid":
                raise HttpError(400, "Invalid JSON body") from exc
            raise HttpError(422, "Invalid match preset") from exc
    elif request.content_type in ("multipart/form-data", "application/x-www-form-urlencoded"):
        # Older clients post an empty form and expect a Classic room.
        if request.POST or request.FILES:
            raise HttpError(415, "Send the match preset as JSON")
    elif request.body:
        raise HttpError(415, "Send the match preset as JSON")
    board_size, fleet_spec = MATCH_PRESETS[preset]
    match = Match.objects.create(
        player1=request.user,
        status=Match.Status.WAITING_FOR_OPPONENT,
        is_vs_ai=False,
        difficulty="",
        board_size=board_size,
        fleet_spec=fleet_spec,
        ai_fleet=[],
    )
    return private_json(snapshot(match, request.user.pk), status=201)


@router.post("/{int:match_id}/join/")
@transaction.atomic
def join_match(request, match_id: int):
    match = get_object_or_404(Match.objects.select_for_update(), pk=match_id, is_vs_ai=False)
    user_id = request.user.pk
    if user_id in (match.player1_id, match.player2_id):
        return private_json(snapshot(match, user_id))
    if match.status != Match.Status.WAITING_FOR_OPPONENT or match.player2_id is not None:
        raise HttpError(409, "ROOM_UNAVAILABLE")
    match.player2_id = user_id
    match.status = Match.Status.PLACING_SHIPS
    match.started_at = timezone.now()
    save_update(match, "player2", "status", "started_at")
    return private_json(snapshot(match, user_id))


@router.get("/live/")
def live_matches(request):
    user_id = request.user.pk
    matches = (
        Match.objects.filter(is_vs_ai=False, status=Match.Status.IN_PROGRESS)
        .exclude(Q(player1_id=user_id) | Q(player2_id=user_id))
        .exclude(started_at__lte=expiry.cutoff())
        .order_by("-pk")
        .values("id")[:50]
    )
    return private_json({"matches": list(matches)})


@router.get("/solo/open/")
def open_solo_matches(request):
    matches = (
        Match.objects.filter(
            player1_id=request.user.pk,
            is_vs_ai=True,
            status__in=(Match.Status.PLACING_SHIPS, Match.Status.IN_PROGRESS),
        )
        .order_by("-pk")
        .values("id", "difficulty", "board_size", "status")
    )
    return private_json({"matches": list(matches)})


@router.get("/{int:match_id}/")
def get_match(request, match_id: int):
    expiry.expire_if_due(match_id)
    user_id = request.user.pk
    match = get_object_or_404(
        Match.objects.filter(
            Q(player1_id=user_id)
            | Q(player2_id=user_id)
            | Q(is_vs_ai=False, status__in=(Match.Status.IN_PROGRESS, Match.Status.FINISHED))
            | Q(is_vs_ai=False, status=Match.Status.CANCELLED, finish_reason=expiry.EXPIRED)
        ),
        pk=match_id,
    )
    if user_id in (match.player1_id, match.player2_id):
        return private_json(snapshot(match, user_id))
    return private_json(spectator_snapshot(match))


@router.post("/{int:match_id}/auto-place/")
def auto_place(request, match_id: int):
    match = player_match(request, match_id)
    if match.status != Match.Status.PLACING_SHIPS:
        raise HttpError(409, "PLACEMENT_CLOSED")
    if getattr(match, fleet_field(player_side(match, request.user.pk))):
        raise HttpError(409, "FLEET_ALREADY_CONFIRMED")
    return private_json({"placements": generate_random_fleet(match.board_size, match.fleet_spec)})


@router.post("/{int:match_id}/place-ships/")
@transaction.atomic
def place_ships(request, match_id: int, payload: PlaceShipsIn):
    match = locked_match(request, match_id)
    if match.status != Match.Status.PLACING_SHIPS:
        raise HttpError(409, "PLACEMENT_CLOSED")
    ensure_not_overdue(match)
    ensure_players_connected(match)
    field = fleet_field(player_side(match, request.user.pk))
    if getattr(match, field):
        raise HttpError(409, "FLEET_ALREADY_CONFIRMED")
    placements = [ship.model_dump() for ship in payload.placements]
    try:
        validate_fleet_placement(placements, match.board_size, match.fleet_spec)
    except ValueError as exc:
        logger.info("Rejected fleet placement for match %s: %s", match.pk, exc)
        raise HttpError(422, "INVALID_PLACEMENT") from exc
    setattr(match, field, [dict(ship, hits=0, is_sunk=False) for ship in placements])
    if match.player_fleet and (match.is_vs_ai or match.player2_fleet):
        match.status = Match.Status.IN_PROGRESS
    save_update(match, field, "status")
    return private_json(snapshot(match, request.user.pk))


@router.post("/{int:match_id}/fire/")
@transaction.atomic
def fire(request, match_id: int, payload: FireIn):
    match = locked_match(request, match_id)
    if match.status != Match.Status.IN_PROGRESS:
        raise HttpError(409, "MATCH_NOT_IN_PROGRESS")
    ensure_not_overdue(match)
    ensure_players_connected(match)
    if payload.turn_number != match.turn_number:
        raise HttpError(409, "STALE_TURN")
    side = player_side(match, request.user.pk)
    if side != current_turn(match):
        raise HttpError(409, "NOT_YOUR_TURN")
    if not (0 <= payload.row < match.board_size and 0 <= payload.col < match.board_size):
        raise HttpError(422, "SHOT_OUT_OF_BOUNDS")

    player_history = history_for(match, side)
    fired = {(shot["row"], shot["col"]) for shot in player_history}
    targets = [(payload.row, payload.col)]
    weapons = [
        name for name, selected in (
            ("line", payload.line_orientation), ("cross", payload.cross_shot),
            ("big_boom", payload.big_boom),
        ) if selected
    ]
    if len(weapons) > 1:
        raise HttpError(422, "ONE_WEAPON_PER_TURN")
    weapon = weapons[0] if weapons else None
    if weapon:
        if not special_shot_available(match, side, weapon):
            raise HttpError(409, f"{weapon.upper()}_SHOT_UNAVAILABLE")
        if payload.line_orientation:
            footprint = line_footprint(payload.row, payload.col, payload.line_orientation)
        elif payload.cross_shot:
            footprint = cross_footprint(payload.row, payload.col)
        else:
            footprint = big_boom_footprint(payload.row, payload.col)
        if any(not (0 <= row < match.board_size and 0 <= col < match.board_size)
               for row, col in footprint):
            raise HttpError(422, "SHOT_OUT_OF_BOUNDS")
        targets = [cell for cell in footprint if cell not in fired]
    if not targets or targets[0] in fired:
        raise HttpError(409, "ALREADY_SHOT")
    defender_field = fleet_field(other_side(match, side))
    record_attack(
        match, side, targets, getattr(match, defender_field), player_history,
        weapon=weapon,
    )

    if match.is_vs_ai and match.status == Match.Status.IN_PROGRESS:
        ai_history = history_for(match, Match.Side.AI)
        sunk_types = {shot["sunk_ship_type"] for shot in ai_history if shot["result"] == "SUNK"}
        remaining = [
            ship["length"] for ship in match.fleet_spec if ship["ship_type"] not in sunk_types
        ]
        try:
            ai_weapon, special_targets = choose_special_shot(
                ai_history, match.board_size,
                line_available=special_shot_available(match, Match.Side.AI, "line"),
                cross_available=special_shot_available(match, Match.Side.AI, "cross"),
                big_boom_available=special_shot_available(match, Match.Side.AI, "big_boom"),
            )
            ai_targets = special_targets or [
                choose_next_shot(ai_history, remaining, match.board_size, difficulty=match.difficulty)
            ]
            record_attack(
                match, Match.Side.AI, ai_targets, match.player_fleet, ai_history,
                weapon=ai_weapon,
            )
        except ValueError as exc:
            logger.exception("AI turn failed for match %s", match.pk)
            raise HttpError(503, "AI_TURN_FAILED") from exc

    fields = [defender_field, "status", "winner", "turn_number", "finish_reason"]
    if match.is_vs_ai:
        fields.append("player_fleet")
    save_update(match, *fields)
    return private_json(snapshot(match, request.user.pk))


@router.post("/{int:match_id}/forfeit/")
@transaction.atomic
def forfeit(request, match_id: int):
    match = locked_match(request, match_id)
    if match.status not in (Match.Status.PLACING_SHIPS, Match.Status.IN_PROGRESS):
        raise HttpError(409, "MATCH_NOT_ACTIVE")
    ensure_not_overdue(match)
    role = player_side(match, request.user.pk)
    opponent = other_side(match, role)
    match.status = Match.Status.FINISHED
    match.winner = opponent
    match.finish_reason = "FORFEIT"
    save_update(match, "status", "winner", "finish_reason")
    return private_json(snapshot(match, request.user.pk))


@router.post("/{int:match_id}/cancel/")
@transaction.atomic
def cancel(request, match_id: int):
    match = get_object_or_404(
        Match.objects.select_for_update().filter(player1_id=request.user.pk),
        pk=match_id,
    )
    if match.status != Match.Status.WAITING_FOR_OPPONENT:
        raise HttpError(409, "CANNOT_CANCEL")
    match.status = Match.Status.CANCELLED
    match.finish_reason = "CANCELLED"
    save_update(match, "status", "finish_reason")
    return private_json(snapshot(match, request.user.pk))
