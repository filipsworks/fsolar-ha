"""Sensors for Felicity Solar devices."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import FelicitySolarConfigEntry, FelicitySolarCoordinator
from .const import DOMAIN, MANUFACTURER

_MEAS = SensorStateClass.MEASUREMENT
_TOTAL = SensorStateClass.TOTAL_INCREASING
_DIAG = EntityCategory.DIAGNOSTIC


def _power(key: str, name: str) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key,
        name=name,
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=_MEAS,
    )


def _energy(key: str, name: str, total: bool = True) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key,
        name=name,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=_TOTAL if total else _MEAS,
    )


# Only the keys that actually carry a value for a given device become entities,
# so the same table serves battery packs, hybrid inverters and meters.
SENSORS: tuple[SensorEntityDescription, ...] = (
    SensorEntityDescription(
        key="battSoc",
        name="Battery",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.BATTERY,
        state_class=_MEAS,
    ),
    SensorEntityDescription(
        key="battSoh",
        name="Battery health",
        native_unit_of_measurement=PERCENTAGE,
        state_class=_MEAS,
        entity_category=_DIAG,
    ),
    _power("bmsPower", "Battery power"),
    SensorEntityDescription(
        key="battVolt",
        name="Battery voltage",
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=_MEAS,
    ),
    SensorEntityDescription(
        key="battCurr",
        name="Battery current",
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        device_class=SensorDeviceClass.CURRENT,
        state_class=_MEAS,
    ),
    SensorEntityDescription(
        key="remainingBatteryEnergy1",
        name="Battery stored energy",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY_STORAGE,
        state_class=_MEAS,
    ),
    SensorEntityDescription(
        key="battCapacity",
        name="Battery capacity",
        native_unit_of_measurement="Ah",
        state_class=_MEAS,
        entity_category=_DIAG,
    ),
    SensorEntityDescription(
        key="tempMax",
        name="Cell temperature max",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=_MEAS,
    ),
    SensorEntityDescription(
        key="tempMin",
        name="Cell temperature min",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=_MEAS,
    ),
    SensorEntityDescription(
        key="maxVoltage2bms",
        name="Cell voltage max",
        native_unit_of_measurement=UnitOfElectricPotential.MILLIVOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=_MEAS,
        entity_category=_DIAG,
    ),
    SensorEntityDescription(
        key="minVoltage2bms",
        name="Cell voltage min",
        native_unit_of_measurement=UnitOfElectricPotential.MILLIVOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=_MEAS,
        entity_category=_DIAG,
    ),
    # PV / inverter side.
    _power("pvTotalPower", "PV power"),
    _power("pvPower", "PV1 power"),
    _power("pv2Power", "PV2 power"),
    _power("pv3Power", "PV3 power"),
    _power("pv4Power", "PV4 power"),
    _power("acTotalOutActPower", "Output power"),
    _power("loadPower", "Load power"),
    _power("totalConsumPower", "Consumption power"),
    _power("gridInputPower", "Grid input power"),
    _power("meterPower", "Meter power"),
    _power("genTotalPower", "Generator power"),
    SensorEntityDescription(
        key="acROutVolt",
        name="Output voltage",
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=_MEAS,
    ),
    SensorEntityDescription(
        key="acROutFreq",
        name="Output frequency",
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        device_class=SensorDeviceClass.FREQUENCY,
        state_class=_MEAS,
    ),
    SensorEntityDescription(
        key="loadPercent",
        name="Load",
        native_unit_of_measurement=PERCENTAGE,
        state_class=_MEAS,
    ),
    # Energy counters.
    _energy("ePvToday", "PV energy today"),
    _energy("eBatCharToday", "Battery charged today"),
    _energy("eBatDisCharToday", "Battery discharged today"),
    _energy("eLoadToday", "Load energy today"),
    _energy("eGridFeedToday", "Grid feed-in today"),
    _energy("eInvToday", "Inverter energy today"),
    _energy("ePvTotal", "PV energy total"),
    _energy("eBatCharTotal", "Battery charged total"),
    _energy("eBatDisCharTotal", "Battery discharged total"),
    _energy("eLoadTotal", "Load energy total"),
    _energy("eGridFeedTotal", "Grid feed-in total"),
    _energy("eTotal", "Energy total"),
    _energy("totalEnergy", "Device energy total"),
    # Diagnostics.
    SensorEntityDescription(
        key="wifiSignal",
        name="WiFi signal",
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        state_class=_MEAS,
        entity_category=_DIAG,
    ),
    SensorEntityDescription(key="status", name="Status", entity_category=_DIAG),
    SensorEntityDescription(
        key="heatStatusStr", name="Heater status", entity_category=_DIAG
    ),
    SensorEntityDescription(
        key="dataTimeStr", name="Last sample", entity_category=_DIAG
    ),
    # Per-cell values. The snapshot carries a flat key per cell; cells the pack
    # does not have stay null and therefore never become entities.
    *(
        SensorEntityDescription(
            key=f"cellVolt{cell}",
            name=f"Cell {cell} voltage",
            native_unit_of_measurement=UnitOfElectricPotential.MILLIVOLT,
            device_class=SensorDeviceClass.VOLTAGE,
            state_class=_MEAS,
            entity_category=_DIAG,
        )
        for cell in range(1, 17)
    ),
    *(
        SensorEntityDescription(
            key=f"cellTemp{sensor}",
            name=f"Cell temperature {sensor}",
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=_MEAS,
            entity_category=_DIAG,
        )
        for sensor in range(1, 9)
    ),
)

# Battery packs report a constant 0 on the inverter's PV channels; skip those
# rather than creating four sensors that never move.
IGNORED_KEYS: dict[str, frozenset[str]] = {
    "BP": frozenset({"pvTotalPower", "pvPower", "pv2Power", "pv3Power", "pv4Power"})
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FelicitySolarConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create sensors for every value the devices actually report."""
    coordinator = entry.runtime_data
    known: set[tuple[str, str]] = set()

    @callback
    def _add_new_entities() -> None:
        new = []
        for serial, device in (coordinator.data or {}).items():
            snapshot = device["snapshot"]
            ignored = IGNORED_KEYS.get(device["info"].get("deviceType"), frozenset())
            for description in SENSORS:
                if (serial, description.key) in known or description.key in ignored:
                    continue
                if snapshot.get(description.key) is None:
                    continue
                known.add((serial, description.key))
                new.append(FelicitySolarSensor(coordinator, serial, description))
        if new:
            async_add_entities(new)

    # Fields are null until the device reports them (a PV string at night, a
    # meter that gets wired up later), so keep watching for new ones.
    entry.async_on_unload(coordinator.async_add_listener(_add_new_entities))
    _add_new_entities()


class FelicitySolarSensor(CoordinatorEntity[FelicitySolarCoordinator], SensorEntity):
    """A single value out of a device snapshot."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: FelicitySolarCoordinator,
        serial: str,
        description: SensorEntityDescription,
    ) -> None:
        """Bind the sensor to one device and one snapshot key."""
        super().__init__(coordinator)
        self.entity_description = description
        self._serial = serial
        self._attr_unique_id = f"{serial}_{description.key}"

        info = coordinator.data[serial]["info"]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, serial)},
            manufacturer=MANUFACTURER,
            name=info.get("alias") or info.get("deviceModel") or serial,
            model=info.get("deviceModel"),
            serial_number=serial,
            sw_version=info.get("moduleVersion"),
        )

    @property
    def available(self) -> bool:
        """Only report a value while the device is still in the account."""
        return super().available and self._serial in (self.coordinator.data or {})

    @property
    def native_value(self) -> Any:
        """Return the raw value, as a number when it looks like one."""
        device = (self.coordinator.data or {}).get(self._serial)
        if device is None:
            return None
        value = device["snapshot"].get(self.entity_description.key)
        if value is None or value == "":
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return value
        # 3276.7 is what an unused BMS temperature channel reports.
        if number == 3276.7 and self.entity_description.key.startswith("cellTemp"):
            return None
        return number
