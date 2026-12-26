"""Manual updates from the public Keyline repository. No Git or product credentials."""
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit
import hashlib
import os
import re
import stat
import sys
import tempfile
import zipfile

import requests

VERSION = "1.0.2"
SLUG = "whaoyi12-droid/Keyline"
REPOSITORY = "https://github.com/" + SLUG
LATEST = "https://api.github.com/repos/" + SLUG + "/releases/latest"
MAX_SIZE = 450 * 1024**2
MAX_EXPANDED = 1200 * 1024**2


class UpdateError(Exception):
    pass


def install_directory():
    # Resolve Windows AppData redirection before passing the path to Explorer.
    entry = sys.executable if getattr(sys, "frozen", False) else __file__
    return Path(entry).resolve(strict=True).parent


def version(tag):
    if not isinstance(tag, str) or not re.fullmatch(r"v?\d{1,5}\.\d{1,5}(?:\.\d{1,5})?", tag, re.ASCII):
        raise UpdateError("版本格式无法识别")
    return tuple(map(int, (tag.removeprefix("v").split(".") + ["0"])[:3]))


@dataclass(frozen=True)
class Release:
    tag: str
    size: int
    digest: str

    @property
    def url(self):
        return f"{REPOSITORY}/releases/download/{self.tag}/Keyline-{self.tag}-windows-x64.zip"


def select(data, current=VERSION):
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        raise UpdateError("未找到稳定版")
    tag = data.get("tag_name")
    if version(tag) <= version(current):
        return None
    assets = data.get("assets") or []
    name = f"Keyline-{tag}-windows-x64.zip"
    found = [a for a in assets if isinstance(a, dict) and a.get("name") == name]
    if len(found) != 1:
        raise UpdateError("新版尚未提供 Windows 包")
    size, digest = found[0].get("size"), found[0].get("digest")
    if type(size) is not int or not 0 < size <= MAX_SIZE or not re.fullmatch("sha256:[0-9a-f]{64}",str(digest)):
        raise UpdateError("缺少可靠的校验信息")
    return Release(tag, size, digest[7:])


def session():
    http = requests.Session()
    # Resolve proxies per destination without importing .netrc credentials.
    http.trust_env = False
    http.headers.update({"User-Agent": "Keyline-Windows/" + VERSION})
    return http


def _get(http, url, **options):
    proxies = requests.utils.get_environ_proxies(url)
    try:
        return http.get(url, proxies=proxies, allow_redirects=False, **options)
    except requests.exceptions.ProxyError as exc:
        raise UpdateError("代理连接失败，请检查代理设置") from exc
    except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
        raise UpdateError("无法连接 GitHub，请检查网络或代理") from exc


def check(current=VERSION):
    with session() as http:
        with _get(http, LATEST, timeout=(5,12)) as response:
            if response.status_code == 404:
                raise UpdateError("暂未找到公开发布版")
            if response.status_code in (403,429):
                raise UpdateError("GitHub 限流，请稍后再试")
            if response.status_code != 200:
                raise UpdateError("GitHub 暂时无法访问")
            return select(response.json(), current)


def receive(http, release, target, progress):
    url = release.url
    for _ in range(4):
        with _get(http, url, timeout=(8,35), stream=True) as response:
            if response.is_redirect:
                url = response.headers["Location"]
                dest = urlsplit(url)
                if (dest.scheme!="https" or dest.netloc not in
                    ("release-assets.githubusercontent.com","objects.githubusercontent.com","github.com")):
                    raise UpdateError("下载地址异常")
                continue
            if response.status_code != 200:
                raise UpdateError("无法下载，请稍后重试")
            fingerprint = hashlib.sha256()
            count = 0
            percent = -1
            for chunk in response.iter_content(256*1024):
                count += len(chunk)
                if count > release.size:
                    raise UpdateError("文件大小异常")
                fingerprint.update(chunk)
                target.write(chunk)
                if count*100//release.size != percent:
                    percent = count*100//release.size
                    progress(percent)
            if count != release.size or fingerprint.hexdigest() != release.digest:
                raise UpdateError("校验未通过，已停止更新")
            return
    raise UpdateError("下载跳转异常")


def validate(archive):
    size = 0
    names = set()
    for f in archive.infolist():
        pieces = f.filename.removesuffix("/").split("/")
        if (pieces[0] != "Keyline" or f.orig_filename != f.filename or
                stat.S_ISLNK(f.external_attr >> 16) or any(
                    not piece or piece.endswith((" ", ".")) or PureWindowsPath(piece).is_reserved() or
                    re.search(r'[\\:*?"<>|\x00-\x1f]',piece) for piece in pieces)):
            raise UpdateError("安装包含异常路径")
        size += f.file_size
        key = f.filename.casefold()
        if key in names or len(names)>=15000 or size>MAX_EXPANDED:
            raise UpdateError("安装包结构异常")
        names.add(key)
    if not {"keyline/keyline.exe","keyline/_internal/controls.exe"}.issubset(names):
        raise UpdateError("安装包不完整")


def install(release, progress):
    if version(release.tag) <= version(VERSION):
        raise UpdateError("无需安装此版本")
    with tempfile.TemporaryFile() as target, session() as http:
        receive(http, release, target, progress)
        with zipfile.ZipFile(target) as archive:
            validate(archive)
            versions = Path(os.environ["LOCALAPPDATA"]) / "Keyline" / "versions"
            versions.mkdir(parents=True, exist_ok=True)
            dest = Path(tempfile.mkdtemp(prefix=release.tag+"-",dir=versions))
            archive.extractall(dest)
            return (dest / "Keyline" / "Keyline.exe").resolve(strict=True)
