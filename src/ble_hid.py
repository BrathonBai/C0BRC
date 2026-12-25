"""BlueZ BLE HOGP peripheral for C0BRC.

The remote is a single HID service (0x1812) with keyboard and Consumer Control
input reports.  It registers itself on the system bus as the ordinary desktop
user, advertises as a HID keyboard, and uses a DisplayYesNo agent so an
iPhone/iPad can show and confirm the LE Secure Connections passkey.

The GATT/D-Bus plumbing follows patterns proven by the CardputerZero project
CPZ Cat (MIT, DD-HIBIKI), with the keyboard/consumer report map from Pocket
Keyboard (Apache-2.0, CharlexH).  No root, daemon or system file is installed
by this module.
"""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
import time
from typing import Callable, Dict, List, Optional

import dbus
import dbus.exceptions
import dbus.mainloop.glib
import dbus.service
from gi.repository import GLib

from hid import (
    BLE_REPORT_MAP,
    EMPTY_CONSUMER_REPORT,
    EMPTY_KEYBOARD_REPORT,
    HidTap,
)
from model import DEFAULT_CONFIG_DIR, LinkSnapshot

LOG = logging.getLogger("c0-video-remote.ble")

BLUEZ = "org.bluez"
DBUS_OM_IFACE = "org.freedesktop.DBus.ObjectManager"
DBUS_PROP_IFACE = "org.freedesktop.DBus.Properties"

ADAPTER_IFACE = "org.bluez.Adapter1"
DEVICE_IFACE = "org.bluez.Device1"
GATT_MANAGER_IFACE = "org.bluez.GattManager1"
ADV_MANAGER_IFACE = "org.bluez.LEAdvertisingManager1"
AGENT_MANAGER_IFACE = "org.bluez.AgentManager1"
GATT_SERVICE_IFACE = "org.bluez.GattService1"
GATT_CHAR_IFACE = "org.bluez.GattCharacteristic1"
GATT_DESC_IFACE = "org.bluez.GattDescriptor1"
AGENT_IFACE = "org.bluez.Agent1"
ADV_IFACE = "org.bluez.LEAdvertisement1"

APP_PATH = "/org/c0videoremote/ble"
AGENT_PATH = APP_PATH + "/agent"
ADV_PATH = APP_PATH + "/advertisement"
HID_UUID = "00001812-0000-1000-8000-00805f9b34fb"
APPEARANCE_KEYBOARD = 0x03C1

DEVICE_NAME = "C0 Video Remote"
PAIRING_TIMEOUT_S = 180
PASSKEY_VISIBLE_S = 20.0
HID_SERVICE_HANDLE = 0x0500

# Same fast advertising interval used by CPZ Cat on the shared 2.4 GHz radio.
ADV_INTERVAL_MIN_MS = 20
ADV_INTERVAL_MAX_MS = 40

# CPZ Cat's verified HOGP pacing for a 15 ms connection interval: press hold
# slightly longer than one interval so press/release are distinct events.
KEY_HOLD_S = 0.022
KEY_GAP_S = 0.018


def _dbytes(value: bytes):
    return dbus.Array([dbus.Byte(b) for b in bytes(value)], signature="y")


def _call_and_wait(starter: Callable, timeout: float = 6.0) -> None:
    """Run an asynchronous D-Bus request in a nested GLib loop.

    dbus-python needs a running GLib context to serve BlueZ's callbacks, so a
    blocking method call would deadlock during GATT/advertisement registration.
    This helper is only used outside the main loop (start/stop).
    """

    loop = GLib.MainLoop()
    result: Dict[str, object] = {}
    timer_holder: List[Optional[int]] = [None]

    def finish() -> None:
        if timer_holder[0] is not None:
            try:
                GLib.source_remove(timer_holder[0])
            except Exception:
                pass
            timer_holder[0] = None
        if loop.is_running():
            loop.quit()

    def on_ok(*_args) -> None:
        result["ok"] = True
        finish()

    def on_error(error) -> None:
        result["error"] = error
        finish()

    timer_holder[0] = GLib.timeout_add(int(timeout * 1000), finish)
    try:
        starter(on_ok, on_error)
    except Exception:
        finish()
        raise
    if "ok" not in result and "error" not in result:
        loop.run()
    if result.get("ok"):
        return
    if "error" in result:
        raise RuntimeError(str(result["error"]))
    raise TimeoutError("BlueZ D-Bus 请求超时")


class _GattObject(dbus.service.Object):
    """A D-Bus object exposing org.bluez properties plus its own interface."""

    def __init__(self, bus, path: str, iface: str, props):
        dbus.service.Object.__init__(self, bus, path)
        self.path = path
        self.iface = iface
        self._props = props

    @dbus.service.signal(DBUS_PROP_IFACE, signature="sa{sv}as")
    def PropertiesChanged(self, interface, changed, invalidated):
        pass

    @dbus.service.method(DBUS_PROP_IFACE, in_signature="ss", out_signature="v")
    def Get(self, iface, name):
        if name in self._props:
            return self._props[name]
        raise dbus.exceptions.DBusException(
            "org.freedesktop.DBus.Error.InvalidArgs", "no property " + name
        )

    @dbus.service.method(DBUS_PROP_IFACE, in_signature="s", out_signature="a{sv}")
    def GetAll(self, iface):
        return self._props if iface == self.iface else {}

    @dbus.service.method(DBUS_PROP_IFACE, in_signature="ssv", out_signature="")
    def Set(self, iface, name, value):
        self._props[name] = value


class _Descriptor(_GattObject):
    IFACE = GATT_DESC_IFACE

    def __init__(self, bus, index: int, uuid: str, char_path: str,
                 value: bytes, parent=None):
        path = f"{char_path}/desc{index}"
        super().__init__(bus, path, self.IFACE, {
            "UUID": dbus.String(uuid),
            "Characteristic": dbus.ObjectPath(char_path),
            "Value": _dbytes(value),
            "Flags": dbus.Array(["read"], signature="s"),
        })
        self.parent = parent

    @dbus.service.method(IFACE, in_signature="a{sv}", out_signature="ay")
    def ReadValue(self, options):
        return self._props["Value"]

    @dbus.service.method(IFACE, in_signature="aya{sv}", out_signature="")
    def WriteValue(self, value, options):
        raise dbus.exceptions.DBusException(
            "org.bluez.Error.NotSupported", "descriptor is read-only"
        )


class _Characteristic(_GattObject):
    IFACE = GATT_CHAR_IFACE

    def __init__(self, bus, index: int, uuid: str, flags: List[str],
                 service_path: str, value: bytes = b"", descriptors=(),
                 on_write: Optional[Callable[[bytes], None]] = None):
        path = f"{service_path}/char{index}"
        super().__init__(bus, path, self.IFACE, {
            "UUID": dbus.String(uuid),
            "Service": dbus.ObjectPath(service_path),
            "Value": _dbytes(value),
            "Flags": dbus.Array(flags, signature="s"),
            "Notifying": dbus.Boolean(False),
            "Descriptors": dbus.Array([], signature="o"),
        })
        self._on_write = on_write
        self.desc_objs: List[_Descriptor] = []
        for i, (duuid, dval) in enumerate(descriptors):
            self.desc_objs.append(_Descriptor(bus, i, duuid, path, dval, self))
        self._props["Descriptors"] = dbus.Array(
            [dbus.ObjectPath(d.path) for d in self.desc_objs], signature="o"
        )

    @property
    def notifying(self) -> bool:
        return bool(self._props["Notifying"])

    @dbus.service.method(IFACE, in_signature="a{sv}", out_signature="ay")
    def ReadValue(self, options):
        return self._props["Value"]

    @dbus.service.method(IFACE, in_signature="aya{sv}", out_signature="")
    def WriteValue(self, value, options):
        raw = bytes(value)
        self._props["Value"] = _dbytes(raw)
        if self._on_write:
            self._on_write(raw)

    @dbus.service.method(IFACE, in_signature="", out_signature="")
    def StartNotify(self):
        if not self.notifying:
            self._props["Notifying"] = dbus.Boolean(True)
            self.PropertiesChanged(self.IFACE, {"Notifying": dbus.Boolean(True)}, [])
            LOG.info("HID notify start: %s", self.path)

    @dbus.service.method(IFACE, in_signature="", out_signature="")
    def StopNotify(self):
        if self.notifying:
            self._props["Notifying"] = dbus.Boolean(False)
            self.PropertiesChanged(self.IFACE, {"Notifying": dbus.Boolean(False)}, [])
            LOG.info("HID notify stop: %s", self.path)

    def send(self, data: bytes) -> None:
        raw = _dbytes(data)
        self._props["Value"] = raw
        self.PropertiesChanged(self.IFACE, {"Value": raw}, [])


class _Service(_GattObject):
    IFACE = GATT_SERVICE_IFACE

    def __init__(self, bus, path: str, uuid: str, handle: Optional[int] = None):
        props = {
            "UUID": dbus.String(uuid),
            "Primary": dbus.Boolean(True),
            "Characteristics": dbus.Array([], signature="o"),
        }
        if handle is not None:
            props["Handle"] = dbus.UInt16(handle)
        super().__init__(bus, path, self.IFACE, props)
        self.chars: List[_Characteristic] = []

    def add(self, char: _Characteristic) -> None:
        self.chars.append(char)
        self._props["Characteristics"] = dbus.Array(
            [dbus.ObjectPath(c.path) for c in self.chars], signature="o"
        )

    def drop_handle(self) -> bool:
        if "Handle" in self._props:
            del self._props["Handle"]
            return True
        return False


class _Application(dbus.service.Object):
    IFACE = DBUS_OM_IFACE

    def __init__(self, bus):
        dbus.service.Object.__init__(self, bus, APP_PATH)
        self._objects: Dict[str, Tuple[str, dbus.service.Object]] = {}

    def add_object(self, obj: _GattObject) -> None:
        self._objects[obj.path] = (obj.iface, obj)

    @dbus.service.method(IFACE, in_signature="", out_signature="a{oa{sa{sv}}}")
    def GetManagedObjects(self):
        out = {}
        for path, (iface, obj) in self._objects.items():
            out[dbus.ObjectPath(path)] = {iface: obj._props}
        return out

    def remove_objects(self) -> None:
        for _iface, obj in reversed(list(self._objects.values())):
            try:
                obj.remove_from_connection()
            except Exception:
                pass
        try:
            self.remove_from_connection()
        except Exception:
            pass


class _HidApplication(_Application):
    """HID over GATT application (keyboard + Consumer Control)."""

    def __init__(self, bus):
        super().__init__(bus)
        svc_path = APP_PATH + "/service0"
        self.hid_service = _Service(bus, svc_path, HID_UUID, HID_SERVICE_HANDLE)
        self.add_object(self.hid_service)

        def add(index: int, uuid: str, flags: List[str], value: bytes = b"",
                descriptors=(), on_write=None) -> _Characteristic:
            char = _Characteristic(
                bus, index, uuid, flags, svc_path, value=value,
                descriptors=descriptors, on_write=on_write,
            )
            self.hid_service.add(char)
            self.add_object(char)
            for desc in char.desc_objs:
                self.add_object(desc)
            return char

        # HID Information: version 1.11, country 0, RemoteWake + NormallyConnectable.
        add(0, "00002a4a-0000-1000-8000-00805f9b34fb",
            ["read", "encrypt-read"], bytes([0x11, 0x01, 0x00, 0x03]))
        # Report Map (encryption forces a bonded read during discovery).
        add(1, "00002a4b-0000-1000-8000-00805f9b34fb",
            ["read", "encrypt-read"], BLE_REPORT_MAP)
        # HID Control Point (Suspend / Exit Suspend).
        add(2, "00002a4c-0000-1000-8000-00805f9b34fb",
            ["write-without-response", "encrypt-write"], b"",
            on_write=lambda raw: LOG.info("HID control point: %s", raw.hex()))
        # Keyboard input report, Report ID 1.
        self.kbd_in = add(
            3, "00002a4d-0000-1000-8000-00805f9b34fb",
            ["read", "notify", "encrypt-read", "encrypt-notify"],
            EMPTY_KEYBOARD_REPORT,
            descriptors=(("00002908-0000-1000-8000-00805f9b34fb", bytes([1, 1])),),
        )
        # Keyboard LED output report, Report ID 1, type Output (2).
        self.kbd_out = add(
            4, "00002a4d-0000-1000-8000-00805f9b34fb",
            ["read", "write", "write-without-response", "encrypt-read", "encrypt-write"],
            bytes([0]),
            descriptors=(("00002908-0000-1000-8000-00805f9b34fb", bytes([1, 2])),),
            on_write=lambda raw: LOG.info("HID keyboard LEDs: %s", raw.hex()),
        )
        # Consumer Control input report, Report ID 2.
        self.consumer_in = add(
            5, "00002a4d-0000-1000-8000-00805f9b34fb",
            ["read", "notify", "encrypt-read", "encrypt-notify"],
            EMPTY_CONSUMER_REPORT,
            descriptors=(("00002908-0000-1000-8000-00805f9b34fb", bytes([2, 1])),),
        )
        # Protocol Mode: Report (1) by default.  Boot (0) is accepted for hosts
        # that switch modes during HID initialization.
        add(6, "00002a4e-0000-1000-8000-00805f9b34fb",
            ["read", "write-without-response", "encrypt-read", "encrypt-write"],
            bytes([1]))
        self.boot_in = add(
            7, "00002a22-0000-1000-8000-00805f9b34fb",
            ["read", "notify", "encrypt-read", "encrypt-notify"], EMPTY_KEYBOARD_REPORT,
        )
        self.boot_out = add(
            8, "00002a32-0000-1000-8000-00805f9b34fb",
            ["read", "write", "write-without-response", "encrypt-read", "encrypt-write"],
            bytes([0]),
            on_write=lambda raw: LOG.info("HID boot LEDs: %s", raw.hex()),
        )


class _Advertisement(dbus.service.Object):
    IFACE = ADV_IFACE

    def __init__(self, bus, name: str):
        dbus.service.Object.__init__(self, bus, ADV_PATH)
        self._props = {
            "Type": dbus.String("peripheral"),
            "ServiceUUIDs": dbus.Array([HID_UUID], signature="s"),
            "LocalName": dbus.String(name),
            "Appearance": dbus.UInt16(APPEARANCE_KEYBOARD),
            "Includes": dbus.Array(["tx-power"], signature="s"),
            "MinInterval": dbus.UInt32(ADV_INTERVAL_MIN_MS),
            "MaxInterval": dbus.UInt32(ADV_INTERVAL_MAX_MS),
            "Discoverable": dbus.Boolean(True),
            "DiscoverableTimeout": dbus.UInt16(0),
        }

    def drop_intervals(self) -> bool:
        changed = False
        for key in ("MinInterval", "MaxInterval"):
            if key in self._props:
                del self._props[key]
                changed = True
        return changed

    def drop_discoverable(self) -> bool:
        changed = False
        for key in ("Discoverable", "DiscoverableTimeout"):
            if key in self._props:
                del self._props[key]
                changed = True
        return changed

    @dbus.service.method(IFACE, in_signature="", out_signature="")
    def Release(self):
        LOG.info("LE advertisement released by BlueZ")

    @dbus.service.method(DBUS_PROP_IFACE, in_signature="ss", out_signature="v")
    def Get(self, iface, name):
        return self._props[name]

    @dbus.service.method(DBUS_PROP_IFACE, in_signature="s", out_signature="a{sv}")
    def GetAll(self, iface):
        return self._props


class _PairingAgent(dbus.service.Object):
    IFACE = AGENT_IFACE

    def __init__(self, bus, manager: "BleHidManager"):
        super().__init__(bus, AGENT_PATH)
        self.manager = manager

    def _check(self, device, confirmation: bool = False) -> None:
        if not self.manager.allow_agent_request(str(device), confirmation=confirmation):
            raise dbus.exceptions.DBusException(
                "org.bluez.Error.Rejected", "配对窗口已关闭"
            )

    @dbus.service.method(IFACE, in_signature="", out_signature="")
    def Release(self):
        LOG.info("pairing agent released")

    @dbus.service.method(IFACE, in_signature="o", out_signature="s")
    def RequestPinCode(self, device):
        self._check(device, confirmation=True)
        return "000000"

    @dbus.service.method(IFACE, in_signature="os", out_signature="")
    def DisplayPinCode(self, device, pincode):
        self._check(device, confirmation=True)
        LOG.info("display pin code for %s", device)

    @dbus.service.method(IFACE, in_signature="o", out_signature="u")
    def RequestPasskey(self, device):
        self._check(device, confirmation=True)
        return dbus.UInt32(0)

    @dbus.service.method(IFACE, in_signature="ouq", out_signature="")
    def DisplayPasskey(self, device, passkey, entered):
        try:
            self._check(device, confirmation=True)
        except dbus.exceptions.DBusException:
            return
        self.manager.note_passkey(int(passkey))

    @dbus.service.method(IFACE, in_signature="ou", out_signature="")
    def RequestConfirmation(self, device, passkey):
        self._check(device, confirmation=True)
        LOG.info("auto-confirming pairing passkey %06d for %s", int(passkey), device)
        self.manager.note_passkey(int(passkey))

    @dbus.service.method(IFACE, in_signature="o", out_signature="")
    def RequestAuthorization(self, device):
        self._check(device, confirmation=False)
        LOG.info("authorised device %s", device)

    @dbus.service.method(IFACE, in_signature="os", out_signature="")
    def AuthorizeService(self, device, uuid):
        self._check(device, confirmation=False)
        LOG.info("authorised service %s on %s", uuid, device)

    @dbus.service.method(IFACE, in_signature="", out_signature="")
    def Cancel(self):
        LOG.info("pairing cancelled on the phone")


class BleHidManager:
    """Single-host BLE HID keyboard/consumer peripheral."""

    def __init__(self, name: str = DEVICE_NAME,
                 host_store_path: Optional[Path] = None):
        self.name = name
        self._hosts_path = (Path(host_store_path) if host_store_path is not None else
                            DEFAULT_CONFIG_DIR / "hosts.json")
        self._known_hosts: Dict[str, str] = self._load_hosts()
        self._paired_paths: set[str] = set()
        self.enabled = False
        self.pairing = False
        self.pairing_deadline = 0.0
        self.passkey: Optional[int] = None
        self.passkey_until = 0.0
        self.paired_count = 0
        self.connected = False
        self.device_name = ""
        self.keyboard_ready = False
        self.consumer_ready = False
        self.last_error = ""

        self.bus = None
        self._om = None
        self._adapter_path = ""
        self._props = None
        self._adapter = None
        self._gatt_mgr = None
        self._adv_mgr = None
        self._agent_mgr = None
        self.app: Optional[_HidApplication] = None
        self.agent: Optional[_PairingAgent] = None
        self.adv: Optional[_Advertisement] = None

        self._adv_registered = False
        self._baseline: set[str] = set()
        self._our_paths: set[str] = set()
        self._orig_alias: Optional[str] = None
        self._orig_powered = True
        self._orig_pairable = False
        self._orig_owned = False

    # ------------------------------------------------------------------ setup
    def _load_hosts(self) -> Dict[str, str]:
        try:
            raw = json.loads(self._hosts_path.read_text(encoding="utf-8"))
            hosts = raw.get("hosts", {}) if isinstance(raw, dict) else {}
            if isinstance(hosts, dict):
                return {str(addr).upper(): str(name) for addr, name in hosts.items()}
        except (OSError, json.JSONDecodeError):
            pass
        return {}

    def _remember_hosts(self, devices: Dict[str, Dict], active_paths) -> None:
        changed = False
        for path in active_paths:
            info = devices.get(path)
            if not info or not info.get("address"):
                continue
            address = info["address"].upper()
            name = info.get("name") or address
            if self._known_hosts.get(address) != name:
                self._known_hosts[address] = name
                changed = True
        if not changed:
            return
        try:
            self._hosts_path.parent.mkdir(parents=True, exist_ok=True)
            self._hosts_path.write_text(
                json.dumps({"hosts": self._known_hosts}, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError as exc:
            LOG.info("remember HID host: %s", exc)

    def _find_adapter_path(self) -> str:
        objects = self._om.GetManagedObjects()
        for path, ifaces in objects.items():
            if ADAPTER_IFACE in ifaces:
                return str(path)
        raise RuntimeError("没有找到 BlueZ 蓝牙适配器")

    def _get_adapter_prop(self, name: str):
        return self._props.Get(ADAPTER_IFACE, name)

    def _set_adapter(self, name: str, value, required: bool = False) -> bool:
        try:
            self._props.Set(ADAPTER_IFACE, name, value)
            return True
        except Exception as exc:
            LOG.warning("adapter %s set failed: %s", name, exc)
            if required:
                try:
                    current = self._get_adapter_prop(name)
                    if bool(current) == bool(value):
                        return True
                except Exception:
                    pass
                raise RuntimeError(f"无法设置蓝牙适配器 {name}：{exc}") from exc
            return False

    def _query_devices(self) -> Dict[str, Dict]:
        objects = self._om.GetManagedObjects()
        devices: Dict[str, Dict] = {}
        for path, ifaces in objects.items():
            dev = ifaces.get(DEVICE_IFACE)
            if not dev:
                continue
            p = str(path)
            devices[p] = {
                "name": str(dev.get("Alias") or dev.get("Name") or dev.get("Address") or "设备"),
                "address": str(dev.get("Address") or ""),
                "paired": bool(dev.get("Paired", False)),
                "connected": bool(dev.get("Connected", False)),
                "uuids": [str(u).lower() for u in dev.get("UUIDs", [])],
            }
        return devices

    def _register_agent(self) -> None:
        self.agent = _PairingAgent(self.bus, self)
        mgr = self._agent_mgr
        mgr.RegisterAgent(dbus.ObjectPath(AGENT_PATH), "DisplayYesNo")
        try:
            mgr.RequestDefaultAgent(dbus.ObjectPath(AGENT_PATH))
        except Exception as exc:
            # Not fatal when another agent was already the default; BlueZ may
            # still route pairing requests to the most recently registered one.
            LOG.warning("RequestDefaultAgent: %s", exc)
        LOG.info("DisplayYesNo pairing agent registered")

    def _register_application(self) -> None:
        self.app = _HidApplication(self.bus)
        path = dbus.ObjectPath(APP_PATH)
        for attempt in range(2):
            try:
                _call_and_wait(lambda ok, err: self._gatt_mgr.RegisterApplication(
                    path, {}, reply_handler=ok, error_handler=err))
                LOG.info("HID GATT application registered")
                return
            except Exception as exc:
                if attempt == 0 and self.app.hid_service.drop_handle():
                    LOG.warning("fixed GATT handle rejected (%s); retrying auto handle", exc)
                    continue
                raise

    def _register_advertisement(self) -> None:
        if self._adv_registered or self.adv is None:
            return
        path = dbus.ObjectPath(ADV_PATH)
        for _attempt in range(4):
            try:
                _call_and_wait(lambda ok, err: self._adv_mgr.RegisterAdvertisement(
                    path, {}, reply_handler=ok, error_handler=err))
                self._adv_registered = True
                LOG.info("LE advertisement registered as %s", self.name)
                return
            except Exception as exc:
                message = str(exc)
                if "AlreadyExists" in message:
                    self._adv_registered = True
                    return
                if self.adv.drop_intervals():
                    LOG.warning("advertisement intervals rejected (%s); retrying defaults", message)
                    continue
                if self.adv.drop_discoverable():
                    LOG.warning("advertisement Discoverable rejected (%s); retrying without", message)
                    continue
                raise

    # ------------------------------------------------------------------ start
    def start(self) -> bool:
        if self.enabled:
            return True
        self.last_error = ""
        try:
            dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
            dbus.mainloop.glib.threads_init()
            self.bus = dbus.SystemBus()
            self._om = dbus.Interface(self.bus.get_object(BLUEZ, "/"), DBUS_OM_IFACE)
            self._adapter_path = self._find_adapter_path()
            adapter_obj = self.bus.get_object(BLUEZ, self._adapter_path)
            self._props = dbus.Interface(adapter_obj, DBUS_PROP_IFACE)
            self._adapter = dbus.Interface(adapter_obj, ADAPTER_IFACE)
            self._gatt_mgr = dbus.Interface(adapter_obj, GATT_MANAGER_IFACE)
            self._adv_mgr = dbus.Interface(adapter_obj, ADV_MANAGER_IFACE)
            self._agent_mgr = dbus.Interface(
                self.bus.get_object(BLUEZ, "/org/bluez"), AGENT_MANAGER_IFACE
            )

            self._orig_alias = str(self._get_adapter_prop("Alias"))
            self._orig_powered = bool(self._get_adapter_prop("Powered"))
            self._orig_pairable = bool(self._get_adapter_prop("Pairable"))
            self._orig_owned = True

            # Use D-Bus (not raw MGMT sockets) so the app needs no capabilities
            # or root.  BlueZ permits these calls to the local desktop user.
            self._set_adapter("Powered", dbus.Boolean(True), required=True)
            self._set_adapter("Alias", dbus.String(self.name))
            self._set_adapter("Pairable", dbus.Boolean(True))
            self._set_adapter("PairableTimeout", dbus.UInt32(0))

            self.enabled = True
            self._baseline = {p for p, d in self._query_devices().items() if d["connected"]}
            self._our_paths.clear()
            self._register_agent()
            self._register_application()
            self.adv = _Advertisement(self.bus, self.name)
            self._register_advertisement()
            self.poll()
            LOG.info("BLE HOGP ready (adapter=%s, baselined=%d)",
                     self._adapter_path, len(self._baseline))
            return True
        except Exception as exc:
            self.last_error = f"蓝牙初始化失败：{exc}"
            LOG.exception("BLE start failed")
            self.stop()
            return False

    # ------------------------------------------------------------------ pair
    def is_pairing(self, now: Optional[float] = None) -> bool:
        if not self.pairing:
            return False
        now = time.monotonic() if now is None else now
        if self.keyboard_ready or now >= self.pairing_deadline:
            self.pairing = False
            self.passkey = None
            return False
        return True

    def can_pair(self, now: Optional[float] = None) -> bool:
        return self.is_pairing(now)

    def allow_agent_request(self, device_path: str, confirmation: bool = False) -> bool:
        if self.is_pairing():
            return True
        # Use the last poll's cache rather than making a synchronous D-Bus
        # call back into BlueZ while it is waiting for this agent method.
        return (not confirmation) and device_path in self._paired_paths

    def note_passkey(self, passkey: int, now: Optional[float] = None) -> None:
        self.passkey = int(passkey)
        self.passkey_until = (time.monotonic() if now is None else now) + PASSKEY_VISIBLE_S

    def start_pairing(self, timeout: float = PAIRING_TIMEOUT_S) -> bool:
        if not self.enabled:
            return False
        self.poll()
        if self.keyboard_ready:
            return False
        now = time.monotonic()
        self.pairing = True
        self.pairing_deadline = now + max(10.0, float(timeout))
        self.passkey = None
        self.passkey_until = 0.0
        self._set_adapter("Pairable", dbus.Boolean(True))
        if not self._adv_registered:
            try:
                self._register_advertisement()
            except Exception as exc:
                self.last_error = f"无法开始广播：{exc}"
                LOG.exception("advertisement start failed")
                self.pairing = False
                return False
        LOG.info("pairing window open for %.0fs", timeout)
        return True

    # ------------------------------------------------------------------ poll
    def poll(self) -> LinkSnapshot:
        if not self.enabled:
            return self.snapshot()
        now = time.monotonic()
        try:
            devices = self._query_devices()
        except Exception as exc:
            self.last_error = f"BlueZ 状态读取失败：{exc}"
            LOG.exception("poll failed")
            return self.snapshot(now)
        self.last_error = ""
        connected_now = {p for p, d in devices.items() if d["connected"]}
        self._paired_paths = {p for p, d in devices.items() if d["paired"]}
        our_paired = [
            p for p in self._paired_paths
            if devices[p]["address"].upper() in self._known_hosts
            or any("00001812-0000-1000-8000-00805f9b34fb" in u
                   for u in devices[p]["uuids"])
        ]
        self._our_paths |= (connected_now - self._baseline)
        hid_paths = {
            p for p, d in devices.items()
            if any("00001812-0000-1000-8000-00805f9b34fb" in u for u in d["uuids"])
        }
        active = (connected_now & (self._our_paths | hid_paths))
        if not active and self.keyboard_ready:
            # Already-connected host that was present before we started.
            active = connected_now

        self.keyboard_ready = bool(
            self.app is not None
            and (self.app.kbd_in.notifying or self.app.boot_in.notifying)
        )
        self.consumer_ready = bool(self.app is not None and self.app.consumer_in.notifying)
        self.connected = bool(active) or self.keyboard_ready
        if self.keyboard_ready and active:
            self._remember_hosts(devices, active)
        self.device_name = ""
        for path in sorted(active):
            info = devices.get(path)
            if info and info.get("paired"):
                self.device_name = info["name"]
                break
        if not self.device_name:
            for path in sorted(active):
                info = devices.get(path)
                if info:
                    self.device_name = info["name"]
                    break
        self.paired_count = len(our_paired) or (1 if self.keyboard_ready else 0)
        if self.pairing and (self.keyboard_ready or now >= self.pairing_deadline):
            self.pairing = False
            self.passkey = None
        if self.passkey is not None and now >= self.passkey_until:
            self.passkey = None
        return self.snapshot(now)

    def snapshot(self, now: Optional[float] = None) -> LinkSnapshot:
        now = time.monotonic() if now is None else now
        pairing = self.is_pairing(now) if self.enabled else False
        remaining = 0
        if pairing:
            remaining = max(0, int(math.ceil(self.pairing_deadline - now)))
        passkey = self.passkey if self.passkey is not None and now < self.passkey_until else None
        return LinkSnapshot(
            connected=bool(self.connected) if self.enabled else False,
            ready=bool(self.keyboard_ready) if self.enabled else False,
            consumer_ready=bool(self.consumer_ready) if self.enabled else False,
            device_name=self.device_name,
            paired_count=self.paired_count,
            pairing=pairing,
            pairing_remaining=remaining,
            passkey=passkey,
            error=self.last_error,
        )

    # ------------------------------------------------------------------ send
    def send_tap(self, tap: HidTap) -> bool:
        if not self.enabled or self.app is None:
            return False
        app = self.app
        try:
            if tap.kind == "key":
                use_kbd = app.kbd_in.notifying
                use_boot = app.boot_in.notifying
                if not (use_kbd or use_boot):
                    return False
                if use_kbd:
                    app.kbd_in.send(tap.keyboard_report())
                if use_boot:
                    app.boot_in.send(tap.keyboard_report())
                time.sleep(KEY_HOLD_S)
                if use_kbd:
                    app.kbd_in.send(EMPTY_KEYBOARD_REPORT)
                if use_boot:
                    app.boot_in.send(EMPTY_KEYBOARD_REPORT)
                time.sleep(KEY_GAP_S)
                return True
            if not app.consumer_in.notifying:
                return False
            app.consumer_in.send(tap.consumer_report())
            time.sleep(KEY_HOLD_S)
            app.consumer_in.send(EMPTY_CONSUMER_REPORT)
            time.sleep(KEY_GAP_S)
            return True
        except Exception as exc:
            LOG.exception("send HID report failed")
            self.last_error = f"HID 发送失败：{exc}"
            try:
                self._release_reports()
            except Exception:
                pass
            return False

    def _release_reports(self) -> None:
        if self.app is None:
            return
        if self.app.kbd_in.notifying:
            self.app.kbd_in.send(EMPTY_KEYBOARD_REPORT)
        if self.app.boot_in.notifying:
            self.app.boot_in.send(EMPTY_KEYBOARD_REPORT)
        if self.app.consumer_in.notifying:
            self.app.consumer_in.send(EMPTY_CONSUMER_REPORT)

    # ------------------------------------------------------------------ stop
    def stop(self) -> None:
        """Release reports, cleanly unregister our HID app and restore adapter state."""

        try:
            if self.app is not None:
                self._release_reports()
        except Exception:
            pass

        # Only disconnect links that appeared while our HID service was active;
        # pre-existing headphones or other BLE devices must stay connected.
        disconnected_any = False
        try:
            if self.enabled and self._our_paths:
                devices = self._query_devices()
                for path in list(self._our_paths):
                    if devices.get(path, {}).get("connected"):
                        try:
                            dbus.Interface(
                                self.bus.get_object(BLUEZ, path), DEVICE_IFACE
                            ).Disconnect()
                            disconnected_any = True
                        except Exception as exc:
                            LOG.info("disconnect %s: %s", path, exc)
        except Exception:
            pass
        if disconnected_any:
            time.sleep(0.15)

        try:
            if self._adv_registered and self._adv_mgr is not None:
                self._adv_mgr.UnregisterAdvertisement(dbus.ObjectPath(ADV_PATH))
        except Exception as exc:
            LOG.info("UnregisterAdvertisement: %s", exc)
        self._adv_registered = False

        try:
            if self._gatt_mgr is not None and self.app is not None:
                self._gatt_mgr.UnregisterApplication(dbus.ObjectPath(APP_PATH))
        except Exception as exc:
            LOG.info("UnregisterApplication: %s", exc)

        if self.agent is not None:
            try:
                self._agent_mgr.UnregisterAgent(dbus.ObjectPath(AGENT_PATH))
            except Exception as exc:
                LOG.info("UnregisterAgent: %s", exc)
        if self._orig_owned and self._props is not None:
            try:
                if self._orig_alias is not None:
                    self._props.Set(ADAPTER_IFACE, "Alias", dbus.String(self._orig_alias))
                self._props.Set(ADAPTER_IFACE, "Pairable", dbus.Boolean(self._orig_pairable))
                if not self._orig_powered:
                    self._props.Set(ADAPTER_IFACE, "Powered", dbus.Boolean(False))
            except Exception as exc:
                LOG.info("restore adapter properties: %s", exc)

        if self.app is not None:
            self.app.remove_objects()
        if self.agent is not None:
            try:
                self.agent.remove_from_connection()
            except Exception:
                pass
        if self.adv is not None:
            try:
                self.adv.remove_from_connection()
            except Exception:
                pass

        self.agent = None
        self.adv = None
        self.app = None
        self.enabled = False
        self._orig_owned = False
        self.keyboard_ready = False
        self.consumer_ready = False
        self.connected = False
        self.pairing = False
        self.passkey = None
        self.device_name = ""
        self._our_paths.clear()
        LOG.info("BLE HID stopped")
