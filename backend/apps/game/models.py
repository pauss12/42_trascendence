from django.conf import settings
from django.db import models


class Match(models.Model):
    class Status(models.TextChoices):
        WAITING_FOR_OPPONENT = "WAITING_FOR_OPPONENT"
        PLACING_SHIPS = "PLACING_SHIPS"
        IN_PROGRESS = "IN_PROGRESS"
        FINISHED = "FINISHED"
        CANCELLED = "CANCELLED"

    class Side(models.TextChoices):
        PLAYER_1 = "PLAYER_1"
        PLAYER_2 = "PLAYER_2"
        AI = "AI"

    player1 = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    player2 = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, related_name="+"
    )
    is_vs_ai = models.BooleanField(default=True)
    status = models.CharField(max_length=20, choices=Status, default=Status.PLACING_SHIPS)
    winner = models.CharField(max_length=8, choices=Side, blank=True)
    difficulty = models.CharField(max_length=6)
    board_size = models.PositiveSmallIntegerField()
    fleet_spec = models.JSONField()
    player_fleet = models.JSONField(default=list)
    player2_fleet = models.JSONField(default=list)
    ai_fleet = models.JSONField()
    turn_number = models.PositiveIntegerField(default=1)
    version = models.PositiveIntegerField(default=1)
    finish_reason = models.CharField(max_length=16, blank=True)
    started_at = models.DateTimeField(null=True)
    player1_disconnected_at = models.DateTimeField(null=True)
    player2_disconnected_at = models.DateTimeField(null=True)

    def __str__(self):
        return str(self.pk)


class Shot(models.Model):
    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name="shots")
    shooter = models.CharField(max_length=8, choices=Match.Side)
    turn_number = models.PositiveIntegerField()
    shot_index = models.PositiveSmallIntegerField(default=0)
    is_line_shot = models.BooleanField(default=False)
    is_cross_shot = models.BooleanField(default=False)
    is_big_boom_shot = models.BooleanField(default=False)
    row = models.PositiveSmallIntegerField()
    col = models.PositiveSmallIntegerField()
    result = models.CharField(max_length=4)
    sunk_ship_type = models.CharField(max_length=64, blank=True, default="")
    sunk_cells = models.JSONField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["match", "shooter", "row", "col"], name="game_unique_shot_cell"
            ),
            models.UniqueConstraint(
                fields=["match", "turn_number", "shot_index"], name="game_unique_shot_in_turn"
            ),
        ]

    def __str__(self):
        return f"{self.match_id}:{self.turn_number}"
