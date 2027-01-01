"""Per-user Windows 11 Explorer extension, alongside the classic shell verbs."""

import base64
import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path

KEY = r"Software\AddBean\DDTool\Explorer"
PACKAGE = "DDToolMenu.msix"
# Pass paths through the environment so quotes and PowerShell metacharacters stay data.
_DEPLOY = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
try {
    $installed = Get-AppxPackage -Name AddBean.DDTool.Menu
    if ($installed -and $installed.Publisher -ne $env:DDTOOL_PUBLISHER) {
        throw 'A package with a different publisher already exists.'
    }
    if ($installed -and $env:DDTOOL_REMOVE -eq '1') {
        Remove-AppxPackage -Package $installed.PackageFullName
        $installed = $null
    }
    if (!$installed -and $env:DDTOOL_INSTALL -eq '1') {
        if ($env:DDTOOL_MSIX.EndsWith('.xml')) {
            Add-AppxPackage -Register -Path $env:DDTOOL_MSIX -ExternalLocation $env:DDTOOL_ROOT
        } else {
            Add-AppxPackage -Path $env:DDTOOL_MSIX -ExternalLocation $env:DDTOOL_ROOT
        }
        if (!(Get-AppxPackage -Name AddBean.DDTool.Menu)) { throw 'Package registration failed' }
    }
} catch {
    Write-Output $_.Exception.Message
    exit 1
}
"""


def supported() -> bool:
    return sys.platform == "win32" and sys.getwindowsversion().build >= 22000


def package_path(executable: Path) -> Path | None:
    if not supported() or not executable.with_name("DDToolMenu.dll").is_file():
        return None
    package = executable.with_name(PACKAGE)
    if package.is_file():
        return package
    manifest = executable.parent / "MenuDev" / "AppxManifest.xml"
    if manifest.is_file():
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SOFTWARE\Microsoft\Windows\CurrentVersion\AppModelUnlock") as key:
                if winreg.QueryValueEx(key, "AllowDevelopmentWithoutDevLicense")[0] == 1:
                    return manifest
        except OSError:
            pass
    return None


CERTIFICATE = "DDTool-Windows-x64-Menu.cer"
CERT_SHA256 = "864F1E55B884F51E5DDAF5516811987037878568DBB94680FB0628762FD7725A"


def _certificate(executable: Path) -> bytes:
    data = executable.with_name(CERTIFICATE).read_bytes()
    if hashlib.sha256(data).hexdigest().upper() != CERT_SHA256:
        raise ValueError("菜单证书校验失败，请重新下载安装包。")
    return data


def needs_trust(executable: Path) -> bool:
    if package_path(executable) != executable.with_name(PACKAGE) or not executable.with_name(CERTIFICATE).is_file():
        return False
    import winreg

    # Windows indexes certificates by SHA-1 thumbprint. The pin above uses SHA-256.
    thumbprint = hashlib.sha1(_certificate(executable), usedforsecurity=False).hexdigest().upper()
    store = r"SOFTWARE\Microsoft\SystemCertificates\TrustedPeople\Certificates"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, store + "\\" + thumbprint):
            return False
    except FileNotFoundError:
        return True


def trust_certificate(executable: Path) -> None:
    if not needs_trust(executable):
        return
    # Pass only the pinned DER bytes. The elevated process never reads a user-writable path.
    der = base64.b64encode(_certificate(executable)).decode("ascii")
    script = f"""
$ErrorActionPreference = 'Stop'
$bytes = [Convert]::FromBase64String('{der}')
$cert = [System.Security.Cryptography.X509Certificates.X509Certificate2]::new($bytes)
$store = [System.Security.Cryptography.X509Certificates.X509Store]::new('TrustedPeople', 'LocalMachine')
$store.Open('ReadWrite')
try {{ $store.Add($cert) }} finally {{ $store.Close() }}
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    elevate = rf"""
$ErrorActionPreference = 'Stop'
$p = Start-Process -FilePath "$PSHOME\powershell.exe" -Verb RunAs -WindowStyle Hidden -Wait -PassThru -ArgumentList '-NoProfile -NonInteractive -EncodedCommand {encoded}'
exit $p.ExitCode
"""
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        result = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", elevate],
                                capture_output=True, timeout=150, creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("等待管理员授权超时，仍可使用经典菜单。") from exc
    if result.returncode or needs_trust(executable):
        raise ValueError("授权已取消或证书未导入，仍可使用经典菜单。")


def _package_stamp(package: Path) -> str:
    return hashlib.sha256(package.read_bytes()).hexdigest()


def _explorer_running() -> bool:
    result = subprocess.run(["tasklist", "/FI", "IMAGENAME eq explorer.exe", "/NH"],
                            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    return b"explorer.exe" in (result.stdout or b"").lower()


def restart_explorer() -> None:
    if sys.platform != "win32":
        return
    flags = subprocess.CREATE_NO_WINDOW
    subprocess.run(["taskkill", "/F", "/IM", "explorer.exe"], capture_output=True, creationflags=flags)
    for _ in range(25):
        if _explorer_running():
            return
        time.sleep(0.1)
    explorer = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "explorer.exe"
    subprocess.Popen([str(explorer)])


def synchronize(executable: Path, label: str, *, only_matching: bool) -> None:
    import winreg

    root = winreg.HKEY_CURRENT_USER
    previous_stamp = ""
    try:
        with winreg.OpenKey(root, KEY) as key:
            previous = Path(winreg.QueryValueEx(key, "Executable")[0])
            publisher = winreg.QueryValueEx(key, "Publisher")[0]
            source = winreg.QueryValueEx(key, "Source")[0]
            try:
                previous_stamp = winreg.QueryValueEx(key, "Stamp")[0]
            except FileNotFoundError:
                previous_stamp = ""
    except FileNotFoundError:
        previous = None
        publisher = source = ""
    package = package_path(executable) if label else None
    install = package is not None
    if (only_matching and previous != executable) or (not install and not previous):
        return
    stamp = _package_stamp(package) if install else ""
    if install:
        if needs_trust(executable):
            raise ValueError("请在系统右键设置中确认信任 AddBean 菜单证书。")
        declared = executable.with_name("DDToolMenu.publisher").read_text(encoding="utf-8-sig").strip()
        if publisher and publisher != declared:
            raise ValueError("菜单签名发布者已变更，请先用旧版关闭入口。")
        publisher = declared
    remove = not install or previous != executable or source != str(package) or previous_stamp != stamp
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    env = dict(os.environ, DDTOOL_ROOT=str(executable.parent), DDTOOL_MSIX=str(package),
               DDTOOL_INSTALL=str(int(install)), DDTOOL_REMOVE=str(int(remove and bool(previous))),
               DDTOOL_PUBLISHER=publisher)
    try:
        result = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", _DEPLOY],
                                env=env, capture_output=True, timeout=45, creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Windows 11 右键菜单注册超时，请重试。") from exc
    if result.returncode:
        detail = (result.stdout or result.stderr).decode("utf-8", "replace").strip()
        raise ValueError(f"Windows 11 右键菜单注册失败：{detail[:400]}")
    if install:
        with winreg.CreateKey(root, KEY) as key:
            for name, value in (("Publisher", publisher), ("Source", str(package)), ("Executable", str(executable)),
                                ("Label", label), ("Stamp", stamp)):
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
    elif previous:
        winreg.DeleteKey(root, KEY)
