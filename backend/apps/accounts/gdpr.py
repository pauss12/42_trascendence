"""GDPR: users can see and download their data, and delete their account.

GET  /api/account/data/    every personal datum we keep, as readable JSON
                           (?download=1 also sends a confirmation email)
POST /api/account/delete/  delete the account after password confirmation
"""

from django.contrib.auth import logout
from django.db import transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.utils import timezone
from ninja import Router, Schema
from pydantic import Field

from apps.game.models import Match, Shot

from .emails import ACCOUNT_DELETED, DATA_EXPORTED, send_confirmation
from .schemas import ErrorOut

router = Router()

NOT_EXPORTED = (
    "Your password is stored only as a salted hash and is never exported. "
    "Neither are your two-step verification secret and recovery codes. "
    "Technical logs of your requests (path, status, time) are kept for 7 days "
    "in the log system and then deleted automatically."
)


class DeleteAccountIn(Schema):
    # Empty for accounts that sign in with Google only (no password).
    password: str = Field(default="", max_length=128)
    confirm: bool


def _unauthorized():
    return 401, ErrorOut(message="Unauthorized", code="UNAUTHORIZED")


def _your_side(match, user_id):
    return "PLAYER_1" if match.player1_id == user_id else "PLAYER_2"


def _opponent(match, user_id):
    if match.is_vs_ai:
        return "AI"
    other = match.player2 if match.player1_id == user_id else match.player1
    return other.username if other else None


def _result(match, side):
    if match.status != Match.Status.FINISHED or not match.winner:
        return None
    return "won" if match.winner == side else "lost"


@router.get("/data/", response={200: None, 401: ErrorOut})
def export_my_data(request, download: bool = False):
    if not request.user.is_authenticated:
        return _unauthorized()
    user = request.user
    matches = list(
        Match.objects.filter(Q(player1=user) | Q(player2=user))
        .select_related("player1", "player2")
        .order_by("pk")
    )
    shots = {
        (row["match_id"], row["shooter"]): row["n"]
        for row in Shot.objects.filter(match__in=matches)
        .values("match_id", "shooter")
        .annotate(n=Count("id"))
    }
    data = {
        "exported_at": timezone.now().isoformat(),
        "account": {
            "id": user.pk,
            "username": user.username,
            "email": user.email,
            "date_joined": user.date_joined.isoformat(),
            "last_login": user.last_login.isoformat() if user.last_login else None,
            "has_password": user.has_usable_password(),
            "google_account_id": user.google_sub,
            "two_factor_enabled": user.two_factor_enabled,
        },
        "matches": [
            {
                "id": match.pk,
                "mode": "ai" if match.is_vs_ai else "remote",
                "difficulty": match.difficulty if match.is_vs_ai else None,
                "status": match.status,
                "opponent": _opponent(match, user.pk),
                "result": _result(match, _your_side(match, user.pk)),
                "finish_reason": match.finish_reason or None,
                "shots_fired": shots.get((match.pk, _your_side(match, user.pk)), 0),
            }
            for match in matches
        ],
        "not_included": NOT_EXPORTED,
    }
    response = JsonResponse(data, json_dumps_params={"indent": 2, "ensure_ascii": False})
    response["Content-Disposition"] = 'attachment; filename="battleship-my-data.json"'
    response["Cache-Control"] = "no-store"
    # The account page reads this too: only a real download is confirmed.
    if download:
        send_confirmation(DATA_EXPORTED, user.email, user.username)
    return response


@router.post("/delete/", response={204: None, 400: ErrorOut, 401: ErrorOut, 409: ErrorOut})
@transaction.atomic
def delete_account(request, payload: DeleteAccountIn):
    if not request.user.is_authenticated:
        return _unauthorized()
    user = request.user
    if not payload.confirm:
        return 400, ErrorOut(message="Confirmation required", code="CONFIRMATION_REQUIRED")
    if user.has_usable_password() and not user.check_password(payload.password):
        return 400, ErrorOut(message="Wrong password", code="INVALID_PASSWORD")
    # Deleting the user deletes their matches. A remote match with a second
    # player that is not finished would vanish under the opponent, so it has
    # to end first (win, lose or claim the timeout).
    playing = (
        Match.objects.select_for_update()
        .filter(Q(player1=user) | Q(player2=user), is_vs_ai=False, player2__isnull=False)
        .exclude(status__in=(Match.Status.FINISHED, Match.Status.CANCELLED))
    )
    if playing.exists():
        return 409, ErrorOut(message="Finish your remote match first", code="ACTIVE_REMOTE_MATCH")
    email, username = user.email, user.username
    logout(request)
    user.delete()
    # Only after the deletion is really saved.
    transaction.on_commit(lambda: send_confirmation(ACCOUNT_DELETED, email, username))
    return 204, None
