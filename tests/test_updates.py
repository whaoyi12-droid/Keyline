"""Public updater and idle timing. No network, system changes or live credentials."""
import hashlib
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch
from zipfile import ZipFile

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
import brand, dashboard, storage, updates
from session import Session


def release(tag="v1.0.0", data=b"test"):
    return dict(tag_name=tag, draft=False, prerelease=False, assets=[
        dict(name=f"Keyline-{tag}-windows-x64.zip", size=len(data),
             digest="sha256:"+hashlib.sha256(data).hexdigest())])


class UpdateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def test_selection(self):
        self.assertIsNone(updates.select(release(),"1.0"))
        self.assertIsNone(updates.select(release(),"1.0.1"))
        self.assertEqual(updates.select(release("v1.10.0"),"1.9.0").tag,"v1.10.0")
        for data in (dict(release(),draft=True),dict(release(),prerelease=True),
                     dict(release(),assets=[]),release("v2.0-rc1"),release("../bad")):
            with self.assertRaises(updates.UpdateError):updates.select(data,"0.15")
        data=release()
        data["assets"][0]["digest"]=None
        with self.assertRaises(updates.UpdateError):updates.select(data,"0.15")

    def test_download_integrity(self):
        http=MagicMock()
        response=http.get.return_value.__enter__.return_value
        response.is_redirect=False
        response.status_code=200
        response.iter_content.return_value=[b"te",b"st"]
        r=updates.select(release(),"0.15")
        buf=io.BytesIO()
        updates.receive(http,r,buf,lambda _:None)
        self.assertEqual(buf.getvalue(),b"test")
        self.assertEqual(http.get.call_args.args[0],
                         updates.REPOSITORY+"/releases/download/v1.0.0/Keyline-v1.0.0-windows-x64.zip")
        for bad in (b"bad!",b"test+",b""):
            response.iter_content.return_value=[bad]
            with self.assertRaises(updates.UpdateError):updates.receive(http,r,io.BytesIO(),lambda _:None)
        response.is_redirect=True
        response.headers={"Location":"https://github.com.evil.invalid/file"}
        with self.assertRaises(updates.UpdateError):updates.receive(http,r,io.BytesIO(),lambda _:None)

    def test_proxy_per_host_without_implicit_login(self):
        cdn="https://release-assets.githubusercontent.com/example.zip"
        proxy={"https":"http://127.0.0.1:9000"}
        with updates.session() as http, patch.object(http,"send") as send, \
             patch("requests.utils.get_environ_proxies",side_effect=[proxy,{}]) as resolve:
            self.assertFalse(http.trust_env)
            for url,settings in [(updates.LATEST,proxy),(cdn,{})]:
                updates._get(http,url,timeout=1)
                resolve.assert_called_with(url)
                request=send.call_args.args[0]
                self.assertNotIn("Authorization",request.headers)
                self.assertEqual(send.call_args.kwargs["proxies"],settings)
                self.assertFalse(send.call_args.kwargs["allow_redirects"])

    def test_archive(self):
        for extra in (None,"Keyline/../a","Keyline/C:/test","Keyline/NUL.txt","Keyline/dir\\bad",
                      "Keyline/test:ad","Keyline/KEYLINE.exe","wrong/file"):
            with ZipFile(io.BytesIO(),"w") as z:
                z.writestr("Keyline/Keyline.exe",b"")
                z.writestr("Keyline/_internal/controls.exe",b"")
                updates.validate(z)
                if extra:
                    z.writestr(extra,b"")
                    with self.assertRaises(updates.UpdateError):updates.validate(z)

    def test_manual_button(self):
        with patch.object(storage,"credential",return_value=(None,"未配置")), \
             patch.object(updates,"check",return_value=updates.select(release(),"0.15")) as check, \
             patch.object(updates,"install") as install:
            d=dashboard.Dashboard(Session(),storage.DEFAULTS.copy(),brand.icon())
            check.assert_not_called()
            d.updateButton.click()
            for _ in range(80):
                QTest.qWait(10)
                if d.updateButton.isEnabled():break
            self.assertIn("v1.0.0",d.updateButton.text())
            check.assert_called_once()
            install.assert_not_called()
            d.deleteLater()

    def test_handoff_only_after_install_and_explicit_folder_button(self):
        exe=Path(sys.executable)
        with patch.object(storage,"credential",return_value=(None,"未配置")), \
             patch.object(sys,"frozen",True,create=True), \
             patch.object(dashboard.QDesktopServices,"openUrl",return_value=True) as opened:
            d=dashboard.Dashboard(Session(),storage.DEFAULTS.copy(),brand.icon())
            launches=[]
            d.launchRequested.connect(launches.append)
            for result in (None,"校验失败",updates.select(release(),"0.15")):
                d.update_result(result)
            self.assertEqual(launches,[])
            d.update_result(exe)
            self.assertEqual(launches,[exe])
            opened.assert_not_called()
            d.folderButton.click()
            opened.assert_called_once()
            self.assertEqual(Path(opened.call_args.args[0].toLocalFile()),exe.resolve().parent)
            d.deleteLater()

    def test_busy_or_failed_launch_preserves_session(self):
        from island import Island
        exe=Path(sys.executable)
        w=MagicMock()
        w.entry.text.return_value=w.keyEntry.text.return_value=w.dashboard.secret.text.return_value=""
        with patch("subprocess.Popen") as spawn,patch("os.startfile") as folder:
            Island.launchUpdate(w,exe)
            w.task=None
            for field in (w.entry,w.keyEntry,w.dashboard.secret):
                field.text.return_value="pending"
                Island.launchUpdate(w,exe)
                field.text.return_value=""
            spawn.assert_not_called()
            spawn.side_effect=OSError
            Island.launchUpdate(w,exe)
            w.quitSession.assert_not_called()
            spawn.side_effect=None
            Island.launchUpdate(w,exe)
            self.assertEqual(spawn.call_args.args[0],[str(exe),"--after-update"])
            w.quitSession.assert_called_once()
            folder.assert_not_called()

    def test_idle_glint_and_hold(self):
        def frame(at):
            im=QImage(144,144,QImage.Format.Format_RGB32)
            im.fill(Qt.GlobalColor.white)
            p=QPainter(im)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.translate(72,72)
            p.scale(3,3)
            brand.waiting(p,at)
            p.end()
            return im
        static=frame(0)
        self.assertEqual(brand.IDLE_PERIOD,18)
        self.assertEqual(frame(5),static)
        self.assertEqual(frame(17.9),static)
        self.assertNotEqual(frame(2),static)
        self.assertNotEqual(frame(20),static)
        shine=frame(4.04)
        self.assertNotEqual(shine,static)
        self.assertEqual(shine.copy(35,10,20,120),static.copy(35,10,20,120))
