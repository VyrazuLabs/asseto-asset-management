import uuid
from django.db import models
from django.contrib.auth import get_user_model
from dashboard.models import Organization, SoftDeleteModel, TimeStampModel
from iot.models.device_models import DeviceTelemetryKeys

User = get_user_model()

class IotDashboard(TimeStampModel, SoftDeleteModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    created_by = models.ForeignKey(User, on_delete=models.DO_NOTHING)
    # Drafts (never saved with widgets) stay hidden from the sidebar and are
    # purged when the user creates a new dashboard. Flipped on first save_layout.
    is_published = models.BooleanField(default=False)

    class Meta:
        db_table = "iot_dashboard"

    def __str__(self):
        return self.name


class IotWidget(TimeStampModel):
    class WidgetTypeChoice(models.TextChoices):
        LINE_CHART = "line_chart", "Line Chart"
        BAR_CHART = "bar_chart", "Bar Chart"
        GAUGE = "gauge", "Gauge"
        KPI_CARD = "kpi_card", "KPI Card"
        TABLE = "table", "Table"
        ALERT_LIST = "alert_list", "Alert List"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    dashboard = models.ForeignKey(IotDashboard, on_delete=models.CASCADE, related_name="widgets")
    widget_type = models.CharField(max_length=50, choices=WidgetTypeChoice.choices)
    title = models.CharField(max_length=150)
    telemetry_key = models.ForeignKey(
        DeviceTelemetryKeys,
        on_delete=models.CASCADE,
        related_name="widgets",
        null=True,
        blank=True,
    )
    
    # GridStack positions
    grid_x = models.SmallIntegerField(default=0)
    grid_y = models.SmallIntegerField(default=0)
    grid_w = models.SmallIntegerField(default=4)
    grid_h = models.SmallIntegerField(default=4)
    
    config = models.JSONField(default=dict)

    class Meta:
        db_table = "iot_widget"

    def __str__(self):
        return f"{self.title} ({self.widget_type})"

    @property
    def col_md(self):
        return min(self.grid_w, 12)

    @property
    def col_sm(self):
        if self.grid_w >= 8:
            return 12
        if self.grid_w >= 4:
            return 6
        return 4
