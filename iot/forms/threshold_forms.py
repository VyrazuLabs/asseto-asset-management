from django import forms

from iot.models.device_models import Device, DeviceTelemetryKeys
from iot.models.sensor_models import SensorThreshold


class SensorThresholdForm(forms.ModelForm):
    # Non-model field: used to cascade Device → Telemetry Key in the UI
    device = forms.ModelChoiceField(
        queryset=Device.undeleted_objects.none(),
        required=False,
        empty_label="-- Select Device --",
        widget=forms.Select(
            attrs={
                "class": "form-select",
                "id": "id_threshold_device",
            }
        ),
    )
    telemetry_key = forms.ModelChoiceField(
        queryset=DeviceTelemetryKeys.objects.none(),
        required=True,
        empty_label="-- Select Telemetry Key --",
        widget=forms.Select(
            attrs={
                "class": "form-select",
                "id": "id_threshold_telemetry_key",
            }
        ),
    )
    alert_type = forms.CharField(
        required=True,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "e.g. Overheating Detected",
                "autocomplete": "off",
            }
        ),
    )
    operator = forms.ChoiceField(
        required=True,
        choices=SensorThreshold.OPERATOR_CHOICES,
        widget=forms.Select(
            attrs={
                "class": "form-select",
            }
        ),
    )
    value = forms.FloatField(
        required=True,
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "placeholder": "Enter Threshold Value",
                "step": "any",
            }
        ),
    )
    severity = forms.ChoiceField(
        required=True,
        choices=SensorThreshold.SEVERITY_CHOICES,
        widget=forms.Select(
            attrs={
                "class": "form-select",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        self._organization = kwargs.pop("organization", None)
        super().__init__(*args, **kwargs)

        # Build device queryset
        if self._organization:
            device_qs = Device.undeleted_objects.filter(organization=self._organization)
        else:
            device_qs = Device.undeleted_objects.all()
        self.fields["device"].queryset = device_qs

        # Determine selected device from POST data or instance
        selected_device_id = None
        if self.data.get("device"):
            selected_device_id = self.data.get("device")
        elif self.instance and self.instance.pk:
            selected_device_id = (
                self.instance.telemetry_key.device_id
                if self.instance.telemetry_key_id
                else None
            )

        # Telemetry key can only be selected after a device is chosen
        if not selected_device_id:
            self.fields["telemetry_key"].widget.attrs["disabled"] = True

        # Build telemetry key queryset filtered by device
        if selected_device_id:
            telemetry_key_qs = DeviceTelemetryKeys.objects.filter(
                device_id=selected_device_id
            )
            if self._organization:
                telemetry_key_qs = telemetry_key_qs.filter(
                    organization=self._organization
                )
        elif self._organization:
            telemetry_key_qs = DeviceTelemetryKeys.objects.filter(
                organization=self._organization
            )
        else:
            telemetry_key_qs = DeviceTelemetryKeys.objects.all()
        self.fields["telemetry_key"].queryset = telemetry_key_qs.order_by("key_name")

        # Pre-select device when editing an existing threshold
        if self.instance and self.instance.pk and self.instance.telemetry_key_id:
            self.fields["device"].initial = self.instance.telemetry_key.device_id

    class Meta:
        model = SensorThreshold
        fields = [
            "telemetry_key",
            "alert_type",
            "operator",
            "value",
            "severity",
        ]
