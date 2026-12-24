"""Structural smoke test for ble_hid without a real D-Bus daemon.

This is not a BlueZ integration test: it only verifies the object tree,
characteristic report references and notification payloads.  The on-device
pairing path still needs real iPhone/iPad testing (see README).
"""

import importlib
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def _install_fake_dbus():
    saved = {}
    names = (
        "dbus", "dbus.service", "dbus.exceptions", "dbus.mainloop",
        "dbus.mainloop.glib", "gi", "gi.repository", "ble_hid",
    )
    for name in names:
        saved[name] = sys.modules.get(name)

    dbus = types.ModuleType("dbus")

    class DBusException(Exception):
        pass

    dbus.exceptions = types.SimpleNamespace(DBusException=DBusException)
    dbus.String = lambda value: str(value)
    dbus.Boolean = bool
    dbus.UInt16 = int
    dbus.UInt32 = int
    dbus.Byte = int
    dbus.ObjectPath = str
    dbus.Array = lambda value, signature=None: list(value)
    svc = types.ModuleType("dbus.service")

    class DObject:
        def __init__(self, bus, path):
            self.connection = bus
            self.path = path

        def remove_from_connection(self):
            pass

    svc.Object = DObject

    def passthrough_decorator(*_args, **_kwargs):
        return lambda fn: fn

    svc.method = passthrough_decorator
    svc.signal = passthrough_decorator
    dbus.service = svc
    mainloop = types.ModuleType("dbus.mainloop")
    glibml = types.ModuleType("dbus.mainloop.glib")
    glibml.DBusGMainLoop = lambda **_kwargs: None
    glibml.threads_init = lambda: None
    mainloop.glib = glibml
    dbus.mainloop = mainloop

    gi = types.ModuleType("gi")
    repo = types.ModuleType("gi.repository")

    class GLib:
        pass

    repo.GLib = GLib
    gi.repository = repo
    sys.modules.update({
        "dbus": dbus, "dbus.service": svc, "dbus.exceptions": dbus.exceptions,
        "dbus.mainloop": mainloop, "dbus.mainloop.glib": glibml,
        "gi": gi, "gi.repository": repo,
    })
    sys.modules.pop("ble_hid", None)
    return saved


def _restore_modules(saved):
    for name, value in saved.items():
        if value is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = value


class BleHidStubTests(unittest.TestCase):
    def test_gatt_tree_and_characteristic_notifications(self):
        saved = _install_fake_dbus()
        try:
            ble_hid = importlib.import_module("ble_hid")
            app = ble_hid._HidApplication(None)
            objects = app.GetManagedObjects()
            chars = [ifaces[ble_hid.GATT_CHAR_IFACE] for ifaces in objects.values()
                     if ble_hid.GATT_CHAR_IFACE in ifaces]
            self.assertEqual(len(chars), 9)
            self.assertEqual(sum(1 for ifaces in objects.values()
                                 if ble_hid.GATT_DESC_IFACE in ifaces), 3)
            self.assertEqual(sum(1 for ifaces in objects.values()
                                 if ble_hid.GATT_SERVICE_IFACE in ifaces), 1)
            uuids = [str(c["UUID"]) for c in chars]
            self.assertEqual(uuids.count("00002a4d-0000-1000-8000-00805f9b34fb"), 3)

            self.assertFalse(app.kbd_in.notifying)
            app.kbd_in.StartNotify()
            self.assertTrue(app.kbd_in.notifying)
            app.kbd_in.send(bytes([0x00, 0x00, 0x11, 0, 0, 0, 0, 0]))
            self.assertEqual(list(app.kbd_in._props["Value"]),
                             [0, 0, 0x11, 0, 0, 0, 0, 0])
            app.consumer_in.StartNotify()
            app.consumer_in.send(ble_hid.HidTap("consumer", 0xCD).consumer_report())
            self.assertEqual(list(app.consumer_in._props["Value"]), [0xCD, 0])
            app.kbd_in.StopNotify()
            self.assertFalse(app.kbd_in.notifying)

            # Report Reference descriptors: keyboard input (1,1), LED output
            # (1,2), consumer input (2,1).
            refs = []
            for ifaces in objects.values():
                desc = ifaces.get(ble_hid.GATT_DESC_IFACE)
                if desc:
                    refs.append(list(desc["Value"]))
            self.assertEqual(sorted(refs), [[1, 1], [1, 2], [2, 1]])

            # HID Service handle is pinned to avoid iOS caching stale handles.
            svc = next(ifaces[ble_hid.GATT_SERVICE_IFACE] for ifaces in objects.values()
                       if ble_hid.GATT_SERVICE_IFACE in ifaces)
            self.assertEqual(int(svc["Handle"]), ble_hid.HID_SERVICE_HANDLE)
            self.assertEqual(str(svc["UUID"]), ble_hid.HID_UUID)

            adv = ble_hid._Advertisement(None, ble_hid.DEVICE_NAME)
            props = adv.GetAll(ble_hid.ADV_IFACE)
            self.assertEqual(str(props["LocalName"]), ble_hid.DEVICE_NAME)
            self.assertEqual(int(props["Appearance"]), ble_hid.APPEARANCE_KEYBOARD)
            self.assertEqual([str(x) for x in props["ServiceUUIDs"]], [ble_hid.HID_UUID])
        finally:
            _restore_modules(saved)

    def test_host_cache_uses_identity_and_ignores_bad_json(self):
        # Keep this pure: instantiate without calling start(), using a
        # temporary host file inside the app directory.
        import uuid
        saved = _install_fake_dbus()
        temp_dir = ROOT / "tests" / ("_tmp_host_" + uuid.uuid4().hex[:8])
        temp_dir.mkdir()
        try:
            ble_hid = importlib.import_module("ble_hid")
            host_file = temp_dir / "hosts.json"
            host_file.write_text("{not-json", encoding="utf-8")
            mgr = ble_hid.BleHidManager(host_store_path=host_file)
            self.assertEqual(mgr._known_hosts, {})
            devices = {
                "/org/bluez/hci0/dev_AA": {"address": "aa:bb:cc:dd:ee:ff", "name": "iPad"},
            }
            mgr._remember_hosts(devices, list(devices))
            self.assertEqual(mgr._known_hosts["AA:BB:CC:DD:EE:FF"], "iPad")
            mgr2 = ble_hid.BleHidManager(host_store_path=host_file)
            self.assertEqual(mgr2._known_hosts["AA:BB:CC:DD:EE:FF"], "iPad")
        finally:
            _restore_modules(saved)
            import shutil
            shutil.rmtree(str(temp_dir), ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

