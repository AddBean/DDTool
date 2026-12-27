"""macOS BLE HID peripheral. CoreBluetooth rejects short HID UUIDs."""
from __future__ import annotations

from collections import deque

import CoreBluetooth
import objc
from Foundation import NSData, NSObject

from ddtool.ble_hid import (
    HID_NAME, INPUT_IDS, REPORT_MAP, HidTarget, pair_hint, neutral_reports,
)

_READ = CoreBluetooth.CBCharacteristicPropertyRead
_WRITE_NR = CoreBluetooth.CBCharacteristicPropertyWriteWithoutResponse
_NOTIFY = CoreBluetooth.CBCharacteristicPropertyNotify
_NOTIFY_ENC = CoreBluetooth.CBCharacteristicPropertyNotifyEncryptionRequired
_PERM_READ = CoreBluetooth.CBAttributePermissionsReadable
_PERM_READ_ENC = CoreBluetooth.CBAttributePermissionsReadEncryptionRequired
_PERM_WRITE_ENC = CoreBluetooth.CBAttributePermissionsWriteEncryptionRequired
_POWERED_ON = CoreBluetooth.CBManagerStatePoweredOn
_UUID = CoreBluetooth.CBUUID
_Manager = CoreBluetooth.CBPeripheralManager
_Service = CoreBluetooth.CBMutableService
_Char = CoreBluetooth.CBMutableCharacteristic
_Desc = CoreBluetooth.CBMutableDescriptor


def _uuid(short):
    return _UUID.UUIDWithString_(f"0000{short}-0000-1000-8000-00805F9B34FB")


def _data(payload):
    return NSData.dataWithBytes_length_(payload, len(payload))


class MacHid(HidTarget):
    def __init__(self, on_state):
        super().__init__(on_state)
        self.delegate = _Delegate.alloc().initWithOwner_(self)
        self.manager = None
        self.reports = {}
        self.pending = deque()
        self.subscriptions = {}

    def reset(self):
        super().reset()
        self.pending.clear()

    def start(self):
        self.manager = _Manager.alloc().initWithDelegate_queue_options_(
            self.delegate, None, {CoreBluetooth.CBPeripheralManagerOptionShowPowerAlertKey: True}
        )

    def stop(self):
        manager = self.manager
        self.manager = None
        self.reset()
        self.subscriptions.clear()
        if manager:
            manager.setDelegate_(None)
            manager.stopAdvertising()
            manager.removeAllServices()

    def send(self, report_id, payload):
        if report_id not in self.clients:
            return
        # Coalesce adjacent drag coordinates only, preserving button edges.
        if report_id == 2 and self.pending:
            rid, last = self.pending[-1]
            if rid == 2 and last[0] == payload[0] == 1:
                self.pending[-1] = (report_id, payload)
                return
        self.pending.append((report_id, payload))
        if len(self.pending) == 1:
            self.retry()

    def retry(self):
        while self.pending and self.manager:
            rid, payload = self.pending[0]
            client = self.clients.get(rid)
            if client is not None:
                if not self.manager.updateValue_forCharacteristic_onSubscribedCentrals_(
                    _data(payload), self.reports[rid], [client]
                ):
                    return
                self.cache[rid] = payload
            self.pending.popleft()

    def subscribe(self, central, characteristic, enabled):
        rid = next((i for i, char in self.reports.items() if char == characteristic), None)
        if rid is None:
            return
        key = str(central.identifier().UUIDString())
        reports = self.subscriptions.get(key, {}).copy()
        if enabled:
            reports[rid] = central
        else:
            reports.pop(rid, None)
        if reports:
            self.subscriptions[key] = reports
        else:
            self.subscriptions.pop(key, None)
        self.update_clients(self.subscriptions)

    def powered_on(self):
        battery = _Service.alloc().initWithType_primary_(_uuid("180F"), True)
        level = _Char.alloc().initWithType_properties_value_permissions_(
            _uuid("2A19"), _READ | _NOTIFY, None, _PERM_READ
        )
        battery.setCharacteristics_([level])
        self.manager.addService_(battery)

    def add_device_info(self):
        service = _Service.alloc().initWithType_primary_(_uuid("180A"), True)
        service.setCharacteristics_([
            _Char.alloc().initWithType_properties_value_permissions_(_uuid("2A29"), _READ, _data(b"DDTool"), _PERM_READ),
            _Char.alloc().initWithType_properties_value_permissions_(_uuid("2A24"), _READ, _data(HID_NAME.encode()), _PERM_READ),
            _Char.alloc().initWithType_properties_value_permissions_(
                _uuid("2A50"), _READ, _data(bytes((1, 0xFF, 0xFF, 1, 0, 0, 1))), _PERM_READ
            ),
        ])
        self.manager.addService_(service)

    def add_hid(self):
        service = _Service.alloc().initWithType_primary_(_uuid("1812"), True)
        chars = [
            _Char.alloc().initWithType_properties_value_permissions_(
                _uuid("2A4C"), _WRITE_NR, None, _PERM_WRITE_ENC
            ),
            _Char.alloc().initWithType_properties_value_permissions_(
                _uuid("2A4E"), _READ | _WRITE_NR, None, _PERM_READ_ENC | _PERM_WRITE_ENC
            ),
            _Char.alloc().initWithType_properties_value_permissions_(_uuid("2A4A"), _READ, None, _PERM_READ_ENC),
            _Char.alloc().initWithType_properties_value_permissions_(_uuid("2A4B"), _READ, None, _PERM_READ_ENC),
        ]
        for report_id in INPUT_IDS:
            chars.append(self._input(report_id))
        service.setCharacteristics_(chars)
        self.manager.addService_(service)

    def advertise(self):
        self.manager.startAdvertising_({
            CoreBluetooth.CBAdvertisementDataLocalNameKey: HID_NAME,
            CoreBluetooth.CBAdvertisementDataServiceUUIDsKey: [_UUID.UUIDWithString_("1812")],
        })

    def _input(self, report_id):
        char = _Char.alloc().initWithType_properties_value_permissions_(
            _uuid("2A4D"), _READ | _NOTIFY | _NOTIFY_ENC, None, _PERM_READ_ENC
        )
        char.setDescriptors_([
            _Desc.alloc().initWithType_value_(_uuid("2908"), _data(bytes((report_id, 1))))
        ])
        self.reports[report_id] = char
        return char

    def read_value(self, characteristic, central):
        uuid = characteristic.UUID().UUIDString().upper()
        if uuid.endswith("2A19-0000-1000-8000-00805F9B34FB"):
            return bytes((100,))
        if uuid.endswith("2A4A-0000-1000-8000-00805F9B34FB"):
            return bytes((0x11, 0x01, 0x00, 0x03))
        if uuid.endswith("2A4B-0000-1000-8000-00805F9B34FB"):
            return REPORT_MAP
        if uuid.endswith("2A4E-0000-1000-8000-00805F9B34FB"):
            return bytes((1,))
        if uuid.endswith("2A29-0000-1000-8000-00805F9B34FB"):
            return b"DDTool"
        if uuid.endswith("2A24-0000-1000-8000-00805F9B34FB"):
            return HID_NAME.encode()
        if uuid.endswith("2A50-0000-1000-8000-00805F9B34FB"):
            return bytes((1, 0xFF, 0xFF, 1, 0, 0, 1))
        for report_id, char in self.reports.items():
            if char == characteristic:
                if central == self.clients.get(report_id):
                    return self.cache[report_id]
                return neutral_reports()[report_id]
        return b""


class _Delegate(NSObject):
    def initWithOwner_(self, owner):
        self = objc.super(_Delegate, self).init()
        if self is None:
            return None
        self.owner = owner
        return self

    def peripheralManagerDidUpdateState_(self, peripheral):
        state = peripheral.state()
        if state == _POWERED_ON:
            self.owner.powered_on()
        else:
            self.owner.reset()
            self.owner.subscriptions.clear()
            self.owner.reports.clear()
            self.owner.on_state(False, "请打开电脑蓝牙并允许豆荚工具使用蓝牙")

    def peripheralManager_didAddService_error_(self, peripheral, service, error):
        if error:
            self.owner.on_state(False, "蓝牙 HID 服务注册失败")
            return
        uuid = service.UUID().UUIDString().upper()
        if "180F" in uuid:
            self.owner.add_device_info()
        elif "180A" in uuid:
            self.owner.add_hid()
        elif "1812" in uuid:
            self.owner.advertise()

    def peripheralManagerDidStartAdvertising_error_(self, peripheral, error):
        if error:
            self.owner.on_state(False, "蓝牙广播失败，请检查系统蓝牙权限")
        elif not self.owner.clients:
            self.owner.on_state(False, pair_hint())

    def peripheralManager_didReceiveReadRequest_(self, peripheral, request):
        value = self.owner.read_value(request.characteristic(), request.central())
        offset = request.offset()
        if offset > len(value):
            peripheral.respondToRequest_withResult_(request, 7)
            return
        request.setValue_(_data(value[offset:]))
        peripheral.respondToRequest_withResult_(request, 0)

    def peripheralManager_didReceiveWriteRequests_(self, peripheral, requests):
        if requests:
            peripheral.respondToRequest_withResult_(requests[0], 0)

    def peripheralManager_central_didSubscribeToCharacteristic_(self, peripheral, central, characteristic):
        self.owner.subscribe(central, characteristic, True)

    def peripheralManager_central_didUnsubscribeFromCharacteristic_(self, peripheral, central, characteristic):
        self.owner.subscribe(central, characteristic, False)

    def peripheralManagerIsReadyToUpdateSubscribers_(self, peripheral):
        self.owner.retry()
