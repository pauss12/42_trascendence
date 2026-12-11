from ninja import Router
from ninja.responses import Status
from ninja.security import django_auth
from redis.exceptions import RedisError

from . import access, presence, timeout
from .schemas import (
    GracePeriodOut,
    PresenceStatusOut,
    RealtimeErrorOut,
    TimeoutClaimOut,
)

router = Router(tags=["realtime"], auth=django_auth)


@router.post(
    "/matches/{match_id}/claim-timeout/",
    response={
        200: TimeoutClaimOut | GracePeriodOut,
        403: RealtimeErrorOut,
        404: RealtimeErrorOut,
        409: GracePeriodOut,
        503: RealtimeErrorOut,
    },
)
def claim_timeout_endpoint(request, match_id: int):
    """Claim victory by timeout if opponent has been offline for the required grace duration."""
    try:
        result = timeout.claim_timeout(match_id=match_id, claimant_id=request.user.id)
        return Status(
            200,
            TimeoutClaimOut(
                match_id=match_id,
                winner=result.winner,
                winner_id=result.winner_id,
                finish_reason=result.finish_reason,
                version=result.version,
            ),
        )
    except timeout.MatchNotFoundError as exc:
        return Status(404, RealtimeErrorOut(message=str(exc), code=exc.code))
    except timeout.ForbiddenError as exc:
        return Status(403, RealtimeErrorOut(message=str(exc), code=exc.code))
    except timeout.MatchNotActiveError as exc:
        return Status(409, GracePeriodOut(message=str(exc), seconds_left=0, code=exc.code))
    except timeout.OpponentOnlineError as exc:
        return Status(200, GracePeriodOut(message=str(exc), seconds_left=0, code=exc.code))
    except timeout.GracePeriodRunningError as exc:
        return Status(
            200, GracePeriodOut(message=str(exc), seconds_left=exc.seconds_left, code=exc.code)
        )
    except timeout.ServiceUnavailableError as exc:
        return Status(503, RealtimeErrorOut(message=str(exc), code=exc.code))


@router.get(
    "/matches/{match_id}/presence/{user_id}/",
    response={
        200: PresenceStatusOut,
        403: RealtimeErrorOut,
        404: RealtimeErrorOut,
        503: RealtimeErrorOut,
    },
)
def get_presence_endpoint(request, match_id: int, user_id: int):
    """Query whether a specific match player is currently online in Redis."""
    caller_info = access.resolve(match_id, request.user.id)
    if caller_info is None:
        return Status(
            404, RealtimeErrorOut(message=f"Match {match_id} not found", code="MATCH_NOT_FOUND")
        )
    if not caller_info.watchable:
        return Status(403, RealtimeErrorOut(message="Forbidden", code="FORBIDDEN"))

    target_info = access.resolve(match_id, user_id)
    if target_info is None or target_info.role not in ("PLAYER_1", "PLAYER_2"):
        return Status(
            404,
            RealtimeErrorOut(
                message=f"User {user_id} is not a player of match {match_id}",
                code="PLAYER_NOT_FOUND",
            ),
        )

    try:
        online = presence.is_online_sync(match_id, user_id)
    except RedisError:
        return Status(
            503,
            RealtimeErrorOut(
                message="Cannot verify presence: Redis unavailable", code="SERVICE_UNAVAILABLE"
            ),
        )

    return Status(
        200,
        PresenceStatusOut(
            match_id=match_id,
            user_id=user_id,
            is_online=online,
        ),
    )
