"""Windows mobile hotspot. Only explicit button clicks may change tethering."""
import json
import os
from pathlib import Path

from PySide6.QtCore import QObject, Property, QProcess, QTimer, Signal, Slot, QUrl
from PySide6.QtGui import QDesktopServices

from ddtool.platform import IS_WINDOWS

# Use inbox Windows PowerShell 5.1 for the .NET Framework WinRT projection.
# Keep the script static: network names are output data, never script input.
_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$data = @{state='Unknown'; error=''; source=''; ssid=''; clients=0; limit=0}
try {
    $net = [Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
    $api = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]
    $profile = $net::GetInternetConnectionProfile()
    if (!$profile) { throw 'NoProfile' }
    $data.source = $profile.ProfileName
    $manager = $api::CreateFromConnectionProfile($profile)
    $target = '__TARGET__'
    $state = $manager.TetheringOperationalState.ToString()
    if ($target -and $state -ne $target) {
        if ($state -notin 'On','Off') { throw 'OperationInProgress' }
        Add-Type -AssemblyName System.Runtime.WindowsRuntime
        $resultType = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]
        $method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
            $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and
            $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
        } | Select-Object -First 1
        $await = $method.MakeGenericMethod($resultType)
        if ($target -eq 'On') { $op = $manager.StartTetheringAsync() }
        else { $op = $manager.StopTetheringAsync() }
        $task = $await.Invoke($null, @($op))
        if (!$task.Wait(15000)) { throw 'Timeout' }
        $result = $task.Result
        if ($result.Status.ToString() -ne 'Success') {
            $data.error = $result.Status.ToString()
            $data.detail = $result.AdditionalErrorMessage
        } else {
            for ($i=0; $i -lt 10 -and $manager.TetheringOperationalState.ToString() -ne $target; $i++) {
                Start-Sleep -Milliseconds 200
            }
        }
    }
    $data.state = $manager.TetheringOperationalState.ToString()
    $data.clients = $manager.ClientCount
    $data.limit = $manager.MaxClientCount
    try { $data.ssid = $manager.GetCurrentAccessPointConfiguration().Ssid } catch {}
} catch { $data.error = $_.Exception.GetBaseException().Message }
$data | ConvertTo-Json -Compress
"""

_ERRORS = {
    "NoProfile": "未找到可共享的网络，请先让电脑连接网络。",
    "WiFiDeviceOff": "请先打开电脑的 Wi-Fi，再启动热点。",
    "BluetoothDeviceOff": "请先打开蓝牙，或在系统中改用 Wi-Fi 共享。",
    "OperationInProgress": "Windows 正在切换热点，请稍后刷新。",
    "NetworkLimitedConnectivity": "当前网络连接受限，请检查电脑能否上网。",
    "Timeout": "Windows 响应超时，请刷新状态或打开系统设置检查。",
}


def interpret(data, target):
    state = data.get("state", "Unknown")
    error = data.get("error")
    if error:
        message = _ERRORS.get(error) or "Windows 返回错误：" + str(error)
        if data.get("detail"):
            message += " · " + str(data["detail"])
    elif target and state != target:
        message = "Windows 未切换到目标状态，请刷新或检查系统热点设置。"
    elif state not in ("On", "Off", "InTransition"):
        message = "无法确定热点状态，请在系统设置中检查。"
    else:
        message = ""
    return dict(state=state, error=message, source=data.get("source") or "",
                ssid=data.get("ssid") or "", clients=data.get("clients") or 0,
                limit=data.get("limit") or 0)


class Hotspot(QObject):
    changed = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.info = interpret({}, "")
        self.info["error"] = ""
        self.target = ""
        self.running = False
        self.process = QProcess(self)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._failed)
        self.timeout = QTimer(self, singleShot=True, interval=24000)
        self.timeout.timeout.connect(self.process.kill)

    @Property(bool, constant=True)
    def supported(self):
        return IS_WINDOWS

    @Property("QVariantMap", notify=changed)
    def status(self):
        return dict(self.info, busy=self.running, target=self.target)

    @Slot(str)
    def request(self, target):
        if not IS_WINDOWS or self.running or target not in ("", "On", "Off"):
            return
        self.running = True
        self.target = target
        self.changed.emit()
        exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        self.timeout.start()
        self.process.start(str(exe), ["-NoLogo", "-NonInteractive", "-NoProfile", "-Command",
                                      _SCRIPT.replace("__TARGET__", target)])

    def _failed(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._complete({"error": "未能启动 Windows PowerShell，请检查系统限制。"})

    def _finished(self, code, status):
        output = bytes(self.process.readAllStandardOutput())
        stderr = bytes(self.process.readAllStandardError())
        try:
            data = json.loads(output.decode("utf-8-sig"))
            if code or not isinstance(data, dict):
                raise ValueError
        except ValueError:
            detail = stderr.decode("utf-8", errors="replace").strip()[:240]
            data = {"error": "Timeout" if not self.timeout.isActive() else detail or "系统未返回热点状态"}
        self._complete(data)

    def _complete(self, data):
        self.timeout.stop()
        self.running = False
        result = interpret(data, self.target)
        if self.target:
            message = result["error"] or ("移动热点已开启" if self.target == "On" else "移动热点已关闭")
            self.parent()._record("error" if result["error"] else "info", message)
        self.info = result
        self.target = ""
        self.changed.emit()

    @Slot()
    def settings(self):
        if IS_WINDOWS and not QDesktopServices.openUrl(QUrl("ms-settings:network-mobilehotspot")):
            self.info["error"] = "请手动打开 Windows 设置 → 网络和 Internet → 移动热点。"
            self.changed.emit()
