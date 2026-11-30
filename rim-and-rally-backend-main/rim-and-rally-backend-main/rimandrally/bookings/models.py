import uuid
from django.db import models
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator
from django.core.exceptions import ValidationError
from datetime import timedelta
from zoneinfo import ZoneInfo


class Facility(models.Model):
    id = models.SlugField(primary_key=True)  # URL name, e.g. "rim-and-rally"
    name = models.CharField(max_length=120)
    time_zone = models.CharField(max_length=64, default="Asia/Manila")

    opens_at = models.PositiveSmallIntegerField(
        default=8,
        validators=[MinValueValidator(8), MaxValueValidator(23)],
        help_text="Opening hour on the 24-hour clock (8 to 23). The booking site can't show earlier than 8.",
    )
    closes_at = models.PositiveSmallIntegerField(
        default=24,
        validators=[MinValueValidator(9), MaxValueValidator(24)],
        help_text="Closing hour on the 24-hour clock (9 to 24, where 24 means midnight).",
    )

    def clean(self):
        super().clean()
        if self.opens_at is not None and self.closes_at is not None and self.closes_at <= self.opens_at:
            raise ValidationError("Closing time must be after opening time.")

    def __str__(self):
        return self.name


class Court(models.Model):
    SPORTS = [("pickleball", "Pickleball"), ("basketball", "Basketball")]

    id = models.SlugField(primary_key=True)  # e.g. "pickleball-1"
    facility = models.ForeignKey(Facility, on_delete=models.CASCADE, related_name="courts")
    sport = models.CharField(max_length=20, choices=SPORTS)
    name = models.CharField(max_length=80)   # e.g. "Court 1"
    kind = models.CharField(max_length=40)   # e.g. "Indoor"
    active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.name} ({self.sport})"


class CourtTariff(models.Model):
    BANDS = [("off-peak", "Off-peak"), ("peak", "Peak")]

    court = models.ForeignKey(Court, on_delete=models.CASCADE, related_name="tariffs")
    price_band = models.CharField(max_length=10, choices=BANDS)
    amount = models.PositiveIntegerField(help_text="Price per hour in centavos (40000 = 400 pesos)")
    start_hour = models.PositiveSmallIntegerField(default=8, help_text="First hour this rate covers (0-23)")
    end_hour = models.PositiveSmallIntegerField(default=24, help_text="Hour it stops covering (up to 24)")
    effective_from = models.DateTimeField(default=timezone.now)
    effective_to = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.court_id} {self.price_band} {self.amount}"


class OpenPlaySession(models.Model):
    STATUSES = [("active", "Active"), ("canceled", "Canceled")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    court = models.ForeignKey(Court, on_delete=models.PROTECT, related_name="open_play_sessions")
    name = models.CharField(max_length=100)
    starts = models.DateTimeField()
    ends = models.DateTimeField()
    capacity = models.PositiveIntegerField()
    amount = models.PositiveIntegerField(help_text="Price per player in centavos")
    price_band = models.CharField(max_length=10, choices=CourtTariff.BANDS, default="off-peak")
    status = models.CharField(max_length=10, choices=STATUSES, default="active")
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["starts"]

    def clean(self):
        super().clean()
        if self.starts is None or self.ends is None or self.court_id is None:
            return

        facility = self.court.facility
        tz = ZoneInfo(facility.time_zone)
        start = self.starts.astimezone(tz)
        end = self.ends.astimezone(tz)
        day_start = start.replace(hour=0, minute=0, second=0, microsecond=0)
        opening = day_start + timedelta(hours=facility.opens_at)
        closing = day_start + timedelta(hours=facility.closes_at)

        if end <= start:
            raise ValidationError("The session must end after it starts.")
        if start < opening:
            raise ValidationError(f"Sessions can't start before the facility opens ({facility.opens_at}:00).")
        if end > closing:
            raise ValidationError(f"Sessions must end by closing time ({facility.closes_at}:00).")
        if self.capacity is not None and not 1 <= self.capacity <= 9999:
            raise ValidationError("Capacity must be between 1 and 9999.")

    def __str__(self):
        return self.name

class Hold(models.Model):
    MODES = [("court", "Court hours"), ("open-play", "Open Play seat")]
    STATES = [
        ("active", "Active"),
        ("released", "Released"),
        ("expired", "Expired"),
        ("converted", "Converted to booking"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    facility = models.ForeignKey(Facility, on_delete=models.PROTECT, related_name="holds")
    sport = models.CharField(max_length=20, choices=Court.SPORTS)
    date = models.DateField(help_text="Calendar day in the facility's time zone")
    mode = models.CharField(max_length=10, choices=MODES)
    recovery_hash = models.CharField(
        max_length=64,
        db_index=True,
        help_text="SHA-256 of the guest's X-Guest-Recovery value. The raw value is never stored.",
    )
    expires_at = models.DateTimeField()
    revision = models.PositiveIntegerField(default=1)
    state = models.CharField(max_length=10, choices=STATES, default="active")
    currency = models.CharField(max_length=3, default="PHP")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Hold {self.id} ({self.state})"


class HoldItem(models.Model):
    hold = models.ForeignKey(Hold, on_delete=models.CASCADE, related_name="items")

    # For a court hold: one court for one hour.
    court = models.ForeignKey(
        Court, on_delete=models.PROTECT, null=True, blank=True, related_name="hold_items"
    )
    start_at = models.DateTimeField(null=True, blank=True)

    # For an Open Play hold: one seat in one session.
    session = models.ForeignKey(
        OpenPlaySession, on_delete=models.PROTECT, null=True, blank=True, related_name="hold_items"
    )

    price_band = models.CharField(max_length=10, choices=CourtTariff.BANDS)
    amount = models.PositiveIntegerField(help_text="Agreed price in centavos")
    active = models.BooleanField(
        default=True,
        help_text="False once the hold is released, expired or turned into a booking.",
    )

    class Meta:
        ordering = ["start_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["court", "start_at"],
                condition=models.Q(active=True),
                name="one_active_hold_per_court_hour",
            ),
        ]

class RetryRecord(models.Model):
    """Remembers a request's Idempotency-Key so a retry returns the same hold."""
    owner_hash = models.CharField(max_length=64)
    operation = models.CharField(max_length=30)
    key = models.CharField(max_length=200)
    request_fingerprint = models.CharField(max_length=64)
    hold = models.ForeignKey(Hold, on_delete=models.CASCADE, related_name="retry_records")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["owner_hash", "operation", "key"],
                name="one_retry_record_per_key",
            ),
        ]