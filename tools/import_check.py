"""开发期自检：用最小桩替身导入整个集成，捕获命名/属性错误。

    python tools/import_check.py
不是运行时依赖，只为在没有 HA 环境时做静态导入验证。
"""
from __future__ import annotations

import importlib
import pathlib
import sys
import types
from typing import Any, Generic, TypeVar

ROOT = pathlib.Path(__file__).resolve().parent.parent
PKG_DIR = ROOT / "custom_components" / "vanke_property"

T = TypeVar("T")


def module(name: str, **attrs: Any) -> types.ModuleType:
    mod = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(mod, key, value)
    sys.modules[name] = mod
    return mod


class _Stub:
    def __init__(self, *args, **kwargs) -> None:
        for key, value in kwargs.items():
            setattr(self, key, value)

    def __getattr__(self, item):  # 缺省属性返回 None，模拟 HA 实体未使用的接口
        return None


class DataUpdateCoordinator(Generic[T]):
    def __init__(self, hass, logger, *, name=None, update_interval=None, **kwargs):
        self.hass = hass
        self.name = name
        self.update_interval = update_interval
        self.data: dict = {}
        self.last_update_success = True
        self.config_entry = None

    async def async_config_entry_first_refresh(self):
        return None

    async def async_request_refresh(self):
        return None

    def async_add_listener(self, update_callback, update_immediately=False):
        return lambda: None


class CoordinatorEntity(Generic[T]):
    def __init__(self, coordinator):
        self.coordinator = coordinator

    def async_write_ha_state(self):
        pass


class _EntityBase:
    _attr_has_entity_name = False
    _attr_unique_id = None
    _attr_name = None

    @property
    def unique_id(self):
        return self._attr_unique_id

    @property
    def name(self):
        return self._attr_name

    @property
    def device_class(self):
        return getattr(self, "_attr_device_class", None)

    @property
    def native_unit_of_measurement(self):
        return getattr(self, "_attr_native_unit_of_measurement", None)

    @property
    def extra_state_attributes(self):
        return {}


def _build() -> None:
    ha = module("homeassistant")
    ha.__path__ = []
    ha.core = module("homeassistant.core", HomeAssistant=_Stub, ServiceCall=_Stub, callback=lambda f: f)
    ha.const = module("homeassistant.const", Platform=_Stub)

    class ConfigEntryState:
        LOADED = "loaded"

    class ConfigEntry(Generic[T]):
        def __init__(self, **kwargs):
            self.data = {}
            self.options = {}
            self.entry_id = "entry"
            self.title = "t"
            self.state = ConfigEntryState.LOADED
            self.runtime_data = None

        def async_on_unload(self, fn):
            pass

        def add_update_listener(self, fn):
            return lambda: None

    class ConfigFlow:
        def __init_subclass__(cls, **kwargs):
            super().__init_subclass__()

        def __init__(self):
            self.hass = _Stub()
            self.context = {"entry_id": "entry"}

        async def async_set_unique_id(self, value):
            pass

        def _abort_if_unique_id_configured(self):
            pass

        def async_show_form(self, **kwargs):
            return {"type": "form", **kwargs}

        def async_create_entry(self, **kwargs):
            return {"type": "create_entry", **kwargs}

        def async_abort(self, **kwargs):
            return {"type": "abort", **kwargs}

    class OptionsFlow:
        def __init__(self):
            self.hass = _Stub()
            self.config_entry = ConfigEntry()

        def async_show_form(self, **kwargs):
            return {"type": "form", **kwargs}

        def async_create_entry(self, **kwargs):
            return {"type": "create_entry", **kwargs}

    class OptionsFlowWithConfigEntry(OptionsFlow):
        def __init__(self, config_entry):
            super().__init__()
            self.config_entry = config_entry

    module(
        "homeassistant.config_entries",
        ConfigEntry=ConfigEntry,
        ConfigEntryState=ConfigEntryState,
        ConfigFlow=ConfigFlow,
        OptionsFlow=OptionsFlow,
        OptionsFlowWithConfigEntry=OptionsFlowWithConfigEntry,
    )
    module("homeassistant.exceptions", ConfigEntryAuthFailed=type("E", (Exception,), {}))
    module("homeassistant.data_entry_flow", FlowResult=dict)
    module("homeassistant.helpers", config_validation=types.SimpleNamespace(string=str, boolean=bool))
    module("homeassistant.helpers.aiohttp_client", async_get_clientsession=lambda hass: None)
    module(
        "homeassistant.helpers.update_coordinator",
        DataUpdateCoordinator=DataUpdateCoordinator,
        CoordinatorEntity=CoordinatorEntity,
        UpdateFailed=type("UF", (Exception,), {}),
    )

    class DeviceEntryType:
        SERVICE = "service"

    module("homeassistant.helpers.device_registry", DeviceInfo=dict, DeviceEntryType=DeviceEntryType)
    module("homeassistant.helpers.entity_platform", AddEntitiesCallback=_Stub)

    class SelectSelectorMode:
        LIST = "list"

    module(
        "homeassistant.helpers.selector",
        SelectSelector=_Stub,
        SelectSelectorConfig=_Stub,
        SelectSelectorMode=SelectSelectorMode,
    )
    module(
        "homeassistant.components.sensor",
        SensorEntity=_EntityBase,
        SensorDeviceClass=types.SimpleNamespace(MONETARY="monetary"),
        SensorStateClass=types.SimpleNamespace(TOTAL="total", MEASUREMENT="measurement"),
    )
    module(
        "homeassistant.components.binary_sensor",
        BinarySensorEntity=_EntityBase,
        BinarySensorDeviceClass=types.SimpleNamespace(PROBLEM="problem"),
    )
    module("homeassistant.util", dt=_Stub)

    # 让 `homeassistant.components` 成为包
    comp = module("homeassistant.components")
    comp.__path__ = []
    helpers = sys.modules["homeassistant.helpers"]
    helpers.__path__ = []


def runtime_checks() -> list[str]:
    """构造假数据，验证实体取值与逐月明细聚合。"""
    from vanke_pkg import billing as bi
    from vanke_pkg import coordinator as co
    from vanke_pkg import sensor as sm

    problems: list[str] = []

    bills = [
        {"acct_item_type_name": "高层物业服务费", "billing_cycle_id": "202611",
         "total_charge": 23481, "charge": 23481, "bill_charge": 23481},
        {"acct_item_type_name": "住宅水费", "billing_cycle_id": "202611",
         "total_charge": 3690, "charge": 3690, "bill_charge": 3690},
        {"acct_item_type_name": "车位管理费", "billing_cycle_id": "202610",
         "total_charge": 8000, "charge": 8000, "bill_charge": 8000},
    ]
    summary = co.summarize_charge_list(bills)
    if summary["total_charge"] != 351.71:
        problems.append(f"total_charge {summary['total_charge']}")
    if set(summary["categories"]) != {"property", "water", "carport"}:
        problems.append(f"categories {list(summary['categories'])}")

    history = {
        "bill_list": [
            {"billing_cycle_id": 202611,
             "bill_pay_item_list": [
                 {"acct_item_type_name": "高层物业服务费", "serv_code": "HO1",
                  "bill_acct_item_id": 111, "bill_charge": 23481, "unpaid_charge": 0, "status_desc": "已缴"},
                 {"acct_item_type_name": "住宅水费", "serv_code": "SC1",
                  "bill_acct_item_id": 222, "bill_charge": 3690, "unpaid_charge": 0, "status_desc": "已缴"},
             ]},
            {"billing_cycle_id": 202602,
             "bill_pay_item_list": [
                 {"acct_item_type_name": "高层物业服务费", "serv_code": "HO1",
                  "bill_acct_item_id": 333, "bill_charge": 23481, "unpaid_charge": 0, "status_desc": "已缴"},
             ]},
        ]
    }
    five_map = {
        bi.five_key("HO1", "202611", 111): [
            {"bill_item_type": "1", "billing_duration": "91.01", "unit_price": "258",
             "adjustment_charge": "", "mpower": ""}
        ],
        bi.five_key("SC1", "202611", 222): [
            {"bill_item_type": "2", "billing_duration": "9.0", "unit_price": "410",
             "adjustment_charge": "", "mpower": "1.0000"}
        ],
        bi.five_key("HO1", "202602", 333): [
            {"bill_item_type": "1", "billing_duration": "91.01", "unit_price": "332",
             "adjustment_charge": "-6734", "mpower": ""}
        ],
    }
    months = bi.build_months(history, five_map, co.categorize)
    if len(months) != 2 or months[0]["cycle"] != "202611":
        problems.append(f"months {[m['cycle'] for m in months]}")
    if months[0]["total"] != 271.71:
        problems.append(f"month total {months[0]['total']}")
    cats = bi.build_categories(months)
    p = cats["property"]
    if (p["amount"], p["quantity"], p["unit_price"]) != (234.81, 91.01, 2.58):
        problems.append(f"property {p['amount']}/{p['quantity']}/{p['unit_price']}")
    w = cats["water"]
    if (w["amount"], w["quantity"], w["unit_price"]) != (36.9, 9.0, 4.1):
        problems.append(f"water {w['amount']}/{w['quantity']}/{w['unit_price']}")
    disc = [m for m in cats["property"]["months"] if m["cycle"] == "202602"]
    if not disc or disc[0]["discount"] != -67.34:
        problems.append(f"discount {disc}")

    class FakeClient:
        mobile = "13800138000"

    class FakeCoord:
        client = FakeClient()
        data = {
            "mobile": "13800138000",
            "houses": [
                {
                    "code": "H1", "project_code": "P1", "project_name": "万科城",
                    "readable_name": "万科城 1栋 101", "total_charge": 351.71,
                    "payable": 351.71, "frozen": 0.0, "balance": 150.0,
                    "unpaid_cycles": 1, "categories": cats, "months": months,
                    "latest": months[0], "cycle_count": len(months),
                    "history": {"charge_year": 306.06, "paid_year": 306.06, "year": "2026", "raw": history},
                    "bill_list": bills, "orders": [],
                }
            ],
            "carports": [
                {"parking_code": "C1", "parking_name": "B1-088", "total_charge": 80.0,
                 "unpaid_cycles": 1, "bill_list": [], "categories": {}, "months": [],
                 "latest": {"cycle": "", "total": 0.0, "unpaid": 0.0}}
            ],
            "total_unpaid": 351.71, "total_payable": 351.71, "total_balance": 150.0,
            "total_carport_unpaid": 80.0, "updated_at": "2026-11-27T12:00:00",
        }

        async def async_config_entry_first_refresh(self):
            return None

        def async_add_listener(self, fn, update_immediately=False):
            return lambda: None

    class FakeEntry:
        entry_id = "e1"
        data = {}
        options = {}
        title = "t"
        runtime_data = None

    fake = FakeCoord()
    house_entities = sm._house_entities(fake, FakeEntry(), fake.data["houses"][0])
    values = {entity.name: entity.native_value for entity in house_entities}
    expectations = {
        "应缴总额": 351.71,
        "物业服务费本期金额": 234.81,
        "物业服务费计费面积": 91.01,
        "物业服务费单价": 2.58,
        "水费本期金额": 36.9,
        "水费用水量": 9.0,
        "水费单价": 4.1,
        "本期账单合计": 271.71,
        "本年已缴": 306.06,
        "历史账单": 2,
    }
    for name, expected in expectations.items():
        if values.get(name) != expected:
            problems.append(f"entity {name}={values.get(name)} 期望 {expected}")
    if "水费" not in {k[:2] for k in values}:
        problems.append("水费未拆成独立实体")

    account = sm._account_entities(fake, FakeEntry())
    acc_values = {entity.name: entity.native_value for entity in account}
    if acc_values.get("全部欠费合计（含车位）") != 431.71:
        problems.append(f"account total {acc_values.get('全部欠费合计（含车位）')}")
    if len(account) != 2:
        problems.append(f"account entity count {len(account)}")
    if "全部可缴合计" in acc_values or "车位欠费合计" in acc_values:
        problems.append("重复的合计实体未移除")

    import vanke_pkg.binary_sensor as bs

    binary = bs.VankeUnpaidBinarySensor(fake, FakeEntry(), fake.data["houses"][0])
    if binary.is_on is not True:
        problems.append("binary_sensor is_on")
    return problems


def main() -> int:
    _build()
    pkg = types.ModuleType("vanke_pkg")
    pkg.__path__ = [str(PKG_DIR)]
    sys.modules["vanke_pkg"] = pkg

    failures = []
    for name in (
        "const",
        "api",
        "coordinator",
        "sensor",
        "binary_sensor",
        "services",
        "config_flow",
        "diagnostics",
    ):
        try:
            importlib.import_module(f"vanke_pkg.{name}")
            print(f"OK   {name}")
        except Exception as err:  # noqa: BLE001
            failures.append((name, err))
            print(f"FAIL {name}: {type(err).__name__}: {err}")

    if not failures:
        problems = runtime_checks()
        for problem in problems:
            print(f"FAIL 运行期: {problem}")
        failures.extend(("runtime", p) for p in problems)

    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
