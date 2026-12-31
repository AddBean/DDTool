"""Windows BLE HID peripheral via WinRT GATT server."""
from __future__ import annotations

import asyncio
import socket
import threading
import uuid

from ddtool.ble_hid import (
    HID_NAME, INPUT_IDS, REPORT_MAP, HidTarget, pair_hint, neutral_reports,
)


def radio_name():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\BTHUSB\Enum") as key:
            instance = winreg.QueryValueEx(key, "0")[0]
        path = rf"SYSTEM\CurrentControlSet\Enum\{instance}\Device Parameters"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            value = winreg.QueryValueEx(key, "Local Name")[0]
            if isinstance(value, bytes):
                value = value.split(b"\0")[0].decode("utf-8")
            if value:
                return value
    except OSError:
        pass
    return socket.gethostname() or "这台电脑"


def _guid(short):
    return uuid.UUID(f"0000{short}-0000-1000-8000-00805F9B34FB")


def _buffer(data):
    from winrt.windows.storage.streams import Buffer
    buf = Buffer(max(len(data), 1))
    buf.length = len(data)
    if data:
        memoryview(buf)[: len(data)] = data
    return buf


class WinHid(HidTarget):
    def __init__(self, on_state):
        super().__init__(on_state)
        self.loop = self.task = None
        self.stopped = threading.Event()
        self.providers = []
        self.advertiser = None
        self.reports = {}

    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True, name="ddtool-hid")
        self.thread.start()

    def _schedule(self, callback, *args):
        loop = self.loop
        if loop:
            try:
                loop.call_soon_threadsafe(callback, *args)
                return True
            except RuntimeError:  # Loop closed during shutdown.
                pass
        return False

    def stop(self):
        self.stopped.set()
        if self.task:
            self._schedule(self.task.cancel)

    def send(self, report_id, payload):
        if report_id in self.clients:
            self._schedule(self.queue.put_nowait, (self.epoch, report_id, payload))

    def _run(self):
        try:
            asyncio.run(self._main())
        except asyncio.CancelledError:
            pass
        except asyncio.TimeoutError:
            self.on_state(False, "蓝牙反控超时，请重试")
        except Exception as exc:
            self.on_state(False, str(exc) or "无法启动蓝牙反控")

    async def _main(self):
        self.queue = asyncio.Queue()
        self.loop = asyncio.get_running_loop()
        self.task = asyncio.current_task()
        try:
            if self.stopped.is_set():
                return
            await asyncio.wait_for(self._setup(), timeout=10)
            if not self.clients:
                self.on_state(False, pair_hint())
            while not self.stopped.is_set():
                epoch, rid, payload = await self.queue.get()
                client = self.clients.get(rid)
                if epoch != self.epoch or client is None:
                    continue
                try:
                    result = await self.reports[rid].notify_value_for_subscribed_client_async(
                        _buffer(payload), client
                    )
                    if result.status != 0:
                        raise RuntimeError("蓝牙发送失败，请重新连接反控")
                except Exception:
                    if epoch == self.epoch:
                        raise
                else:
                    if epoch == self.epoch:
                        self.cache[rid] = payload
        finally:
            self.loop = None
            self.reset()
            if self.advertiser is not None:
                try:
                    self.advertiser.stop_advertising()
                except OSError:
                    pass
                self.advertiser = None
            self.providers.clear()
            self.reports.clear()

    async def _setup(self):
        from winrt.windows.devices.bluetooth import BluetoothAdapter, BluetoothError
        from winrt.windows.devices.bluetooth.genericattributeprofile import (
            GattCharacteristicProperties,
            GattLocalDescriptorParameters,
            GattProtectionLevel,
            GattServiceProviderAdvertisementStatus as AdStatus,
            GattServiceProviderAdvertisingParameters,
        )

        adapter = await BluetoothAdapter.get_default_async()
        if adapter is None:
            raise RuntimeError("未检测到蓝牙适配器，或蓝牙已关闭")
        if not adapter.is_peripheral_role_supported:
            raise RuntimeError("这台电脑的蓝牙不支持外设模式，无法反控 iPhone")

        battery = await self._service("180F")
        await self._static(battery.service, "2A19", bytes((100,)), notify=True)
        # Windows can reserve Device Information even when HID is available.
        info = await self._service("180A")
        if info is not None:
            await self._static(info.service, "2A29", b"DDTool")
            await self._static(info.service, "2A24", HID_NAME.encode())
            await self._static(info.service, "2A50", bytes((1, 0xFF, 0xFF, 1, 0, 0, 1)))

        hid = await self._service("1812")
        hid_params = dict(encrypted=True)
        await self._char(hid.service, "2A4A", GattCharacteristicProperties.READ, bytes((0x11, 0x01, 0x00, 0x03)), **hid_params)
        await self._char(hid.service, "2A4B", GattCharacteristicProperties.READ, REPORT_MAP, **hid_params)
        await self._char(hid.service, "2A4E", GattCharacteristicProperties.READ | GattCharacteristicProperties.WRITE_WITHOUT_RESPONSE, bytes((1,)), **hid_params)
        control = await self._char(
            hid.service, "2A4C", GattCharacteristicProperties.WRITE_WITHOUT_RESPONSE, None, **hid_params
        )
        control.add_write_requested(self._write)
        for report_id in INPUT_IDS:
            char = await self._char(
                hid.service,
                "2A4D",
                GattCharacteristicProperties.READ | GattCharacteristicProperties.NOTIFY,
                None,
                **hid_params,
            )
            desc = GattLocalDescriptorParameters()
            desc.read_protection_level = GattProtectionLevel.ENCRYPTION_REQUIRED
            desc.static_value = _buffer(bytes((report_id, 1)))
            made = await char.create_descriptor_async(_guid("2908"), desc)
            if made.error != BluetoothError.SUCCESS:
                raise RuntimeError("无法创建 HID 报告描述符")
            char.add_read_requested(lambda sender, args, rid=report_id: self._read(sender, args, rid))
            char.add_subscribed_clients_changed(self._subscribed)
            self.reports[report_id] = char

        adv = GattServiceProviderAdvertisingParameters()
        adv.is_connectable = True
        adv.is_discoverable = True
        hid.start_advertising_with_parameters(adv)
        self.advertiser = hid
        await self._wait_for_advertising(hid, AdStatus)
        self._refresh_clients()

    @staticmethod
    async def _wait_for_advertising(provider, statuses):
        # Some adapters briefly report ABORTED while starting the radio.
        for _ in range(30):
            if provider.advertisement_status in (
                statuses.STARTED, statuses.STARTED_WITHOUT_ALL_ADVERTISEMENT_DATA
            ):
                return
            await asyncio.sleep(0.1)
        raise RuntimeError("蓝牙广播启动失败，请检查电脑蓝牙后重试")

    async def _service(self, short):
        from winrt.windows.devices.bluetooth import BluetoothError
        from winrt.windows.devices.bluetooth.genericattributeprofile import GattServiceProvider
        result = await GattServiceProvider.create_async(_guid(short))
        if result.error in (BluetoothError.RADIO_NOT_AVAILABLE, BluetoothError.DISABLED_BY_USER):
            raise RuntimeError("蓝牙不可用，请打开电脑蓝牙后重新连接反控")
        if short == "180A" and result.error == BluetoothError.DISABLED_BY_POLICY:
            return None
        if result.error != BluetoothError.SUCCESS:
            raise RuntimeError(f"Windows 无法发布蓝牙服务 {short}（{result.error.name}）")
        self.providers.append(result.service_provider)
        return result.service_provider

    async def _static(self, service, short, value, notify=False):
        from winrt.windows.devices.bluetooth.genericattributeprofile import GattCharacteristicProperties
        props = GattCharacteristicProperties.READ
        if notify:
            props |= GattCharacteristicProperties.NOTIFY
        await self._char(service, short, props, value)

    async def _char(self, service, short, properties, value, encrypted=False):
        from winrt.windows.devices.bluetooth import BluetoothError
        from winrt.windows.devices.bluetooth.genericattributeprofile import (
            GattLocalCharacteristicParameters,
            GattProtectionLevel,
        )
        params = GattLocalCharacteristicParameters()
        params.characteristic_properties = properties
        if encrypted:
            params.read_protection_level = GattProtectionLevel.ENCRYPTION_REQUIRED
            params.write_protection_level = GattProtectionLevel.ENCRYPTION_REQUIRED
        if value is not None:
            params.static_value = _buffer(value)
        result = await service.create_characteristic_async(_guid(short), params)
        if result.error != BluetoothError.SUCCESS:
            raise RuntimeError("Windows 无法创建蓝牙特征")
        return result.characteristic

    def _read(self, sender, args, report_id):
        deferral = args.get_deferral()
        if not self._schedule(asyncio.create_task, (answer := self._answer_read(args, deferral, report_id))):
            answer.close()
            deferral.complete()

    async def _answer_read(self, args, deferral, report_id):
        try:
            request = await args.get_request_async()
            if request is not None:
                allowed = args.session.device_id.id == self.target and report_id in self.clients
                request.respond_with_value(_buffer((self.cache if allowed else neutral_reports())[report_id]))
        finally:
            deferral.complete()

    def _write(self, sender, args):
        deferral = args.get_deferral()
        if not self._schedule(asyncio.create_task, (answer := self._answer_write(args, deferral))):
            answer.close()
            deferral.complete()

    async def _answer_write(self, args, deferral):
        try:
            request = await args.get_request_async()
            if request is not None:
                try:
                    request.respond()
                except Exception:
                    pass
        finally:
            deferral.complete()

    def _subscribed(self, sender, args):
        self._schedule(self._refresh_clients)

    def _refresh_clients(self):
        subscriptions = {}
        for rid, report in self.reports.items():
            for client in report.subscribed_clients or ():
                key = client.session.device_id.id
                subscriptions.setdefault(key, {})[rid] = client
        self.update_clients(subscriptions)
