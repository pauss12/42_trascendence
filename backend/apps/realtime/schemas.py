from ninja import Schema


class TimeoutClaimOut(Schema):
    match_id: int
    winner: str
    winner_id: int | None = None
    finish_reason: str
    version: int


class GracePeriodOut(Schema):
    message: str
    seconds_left: int = 0
    code: str = "GRACE_PERIOD_RUNNING"


class PresenceStatusOut(Schema):
    match_id: int
    user_id: int
    is_online: bool


class RealtimeErrorOut(Schema):
    message: str
    code: str | None = None
