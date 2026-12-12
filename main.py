import configparser
import ctypes
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

import wx
import wx.adv

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent
BIN_DIR = BASE_DIR / "bin"
BASS64_DIR = BIN_DIR / "bass64"
BASS_DLL_PATH = BASS64_DIR / "bass.dll"
PLAYLIST_PATH = BIN_DIR / "playlist.m3u"
PROFILES_DIR = BIN_DIR / "profiles"
SETTINGS_PATH = PROFILES_DIR / "settings.ini"
HELP_PATH = BIN_DIR / "help" / "help.htm"

APP_NAME = "Basit Radyo"
# Yeni sürüm yayınlarken yalnızca bu APP_VERSION satırını güncelleyin.
APP_VERSION = "V1.3"

GITHUB_REPO = "mehmet55md21/Mehmet_Demir55"
GITHUB_REPO_URL = f"https://github.com/{GITHUB_REPO}"
SHARED_PLAYLIST_URL = (
    f"https://raw.githubusercontent.com/{GITHUB_REPO}/main/bin/playlist.m3u"
)


def parse_version(text):
    parts = []
    for part in str(text).strip().lstrip("Vv").split("."):
        digits = ""
        for char in part:
            if char.isdigit():
                digits += char
            else:
                break
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


def is_newer_version(remote_version, current_version=APP_VERSION):
    remote = parse_version(remote_version)
    current = parse_version(current_version)
    length = max(len(remote), len(current))
    remote += (0,) * (length - len(remote))
    current += (0,) * (length - len(current))
    return remote > current


def _display_version(version):
    text = str(version).strip()
    prefix = text[:1] if text[:1] in ("V", "v") else "V"
    number = text[1:] if text[:1] in ("V", "v") else text
    parts = number.split(".")
    # Son bileşen sıfırsa herkese açık gösterimde gizle: V1.3.0 -> V1.3
    if len(parts) == 3 and parts[-1].isdigit() and int(parts[-1]) == 0:
        parts = parts[:-1]
    return prefix + ".".join(parts)


APP_PUBLIC_VERSION = _display_version(APP_VERSION)


def check_for_updates():
    headers = {
        "User-Agent": "BasitRadyo/1.0",
        "Accept": "application/vnd.github+json",
    }
    try:
        # "latest" yerine yayın listesini tarıyoruz; paketi olmayan yeni bir
        # Release, uygulamanın bozuk bir indirme bağlantısı açmasına neden olmasın.
        release_url = (
            f"https://api.github.com/repos/{GITHUB_REPO}/releases?per_page=100"
        )
        request = urllib.request.Request(release_url, headers=headers)
        with urllib.request.urlopen(request, timeout=15) as response:
            releases = json.loads(response.read().decode("utf-8", errors="replace"))

        if not isinstance(releases, list):
            raise ValueError("GitHub Release yanıtı beklenen biçimde değil.")

        candidates = []
        for release in releases:
            if release.get("draft") or release.get("prerelease"):
                continue

            tag = str(release.get("tag_name", "")).strip()
            if not tag:
                continue

            download_url = None
            for asset in release.get("assets", []):
                if asset.get("name") == "BasitRadyo-win64.zip":
                    download_url = asset.get("browser_download_url")
                    break

            # Yalnızca gerçek kurulum paketi bulunan yayınlar kullanılabilir.
            if not download_url:
                continue

            version_key = parse_version(tag)
            version_key += (0,) * max(0, 3 - len(version_key))
            published_at = str(
                release.get("published_at") or release.get("created_at") or ""
            )
            candidates.append((version_key, published_at, release, download_url))

        if not candidates:
            return {
                "status": "error",
                "message": (
                    "GitHub'da indirilebilir BasitRadyo-win64.zip paketi "
                    "bulunamadı. Yeni sürüm henüz hazır olmayabilir."
                ),
            }

        _, _, release, download_url = max(
            candidates, key=lambda item: (item[0], item[1])
        )
        latest = _display_version(release.get("tag_name", ""))
        page_url = release.get("html_url") or GITHUB_REPO_URL

        result = {
            "latest_version": latest,
            "url": page_url,
            "download_url": download_url,
            "source": "release",
        }
        if is_newer_version(latest):
            return {"status": "update", **result}

        return {"status": "current", **result}

    except urllib.error.HTTPError as error:
        return {
            "status": "error",
            "message": f"GitHub Release bilgileri alınamadı (HTTP {error.code}).",
        }
    except Exception as error:
        return {
            "status": "error",
            "message": f"Güncelleme denetimi başarısız: {error}",
        }


def download_update_package(url, dest_zip, progress_callback=None, cancel_event=None):
    dest_zip = Path(dest_zip)
    staging_dir = None

    def notify(downloaded, total):
        if progress_callback is None:
            return
        try:
            progress_callback(downloaded, total)
        except Exception:
            pass

    try:
        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError("cancelled")

        request = urllib.request.Request(
            url, headers={"User-Agent": "BasitRadyo/1.0"}
        )
        downloaded = 0
        with urllib.request.urlopen(request, timeout=60) as response:
            total_header = response.headers.get("Content-Length")
            total = int(total_header) if total_header else -1
            with dest_zip.open("wb") as output:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        raise InterruptedError("cancelled")
                    chunk = response.read(128 * 1024)
                    if not chunk:
                        break
                    output.write(chunk)
                    downloaded += len(chunk)
                    notify(downloaded, total)

        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError("cancelled")

        if not zipfile.is_zipfile(dest_zip):
            raise ValueError("İndirilen dosya geçerli bir ZIP paketi değil")

        staging_dir = Path(tempfile.mkdtemp(prefix="BasitRadyo-update-"))
        staging_base = staging_dir.resolve()
        with zipfile.ZipFile(dest_zip) as archive:
            for member in archive.infolist():
                target = (staging_dir / member.filename).resolve()
                if target != staging_base and staging_base not in target.parents:
                    raise ValueError("Paket içinde geçersiz dosya yolu var")
                archive.extract(member, staging_dir)

        required_items = (
            ("Basit_Radyo.exe", staging_dir / "Basit_Radyo.exe", "file"),
            ("bin/bass64", staging_dir / "bin" / "bass64", "directory"),
            ("bin/help", staging_dir / "bin" / "help", "directory"),
        )
        missing_items = []
        for name, path, item_type in required_items:
            valid = path.is_file() if item_type == "file" else path.is_dir()
            if not valid:
                missing_items.append(name)
        if missing_items:
            raise ValueError(
                "Güncelleme paketinde gerekli dosya/klasörler eksik: "
                + ", ".join(missing_items)
            )

        return staging_dir
    except Exception:
        try:
            dest_zip.unlink(missing_ok=True)
        except Exception:
            pass
        if staging_dir is not None:
            shutil.rmtree(staging_dir, ignore_errors=True)
        raise


SORT_CRITERIA = ("name_asc", "name_desc", "url_asc", "url_desc", "custom")
DEFAULT_SORT_CRITERION = "name_asc"

KEYBOARD_SHORTCUTS = [
    ("Ctrl+N", "Yeni radyo ekle"),
    ("Ctrl+F", "Kayıtlı radyolarda ara"),
    ("F4", "Web'de ara (fmstream.org)"),
    ("Boşluk", "Seçili radyoyu oynat / duraklat"),
    ("F2", "Seçili radyoyu düzenle"),
    ("Ctrl+M", "Seçili radyoyu taşı"),
    ("Delete", "Seçili radyoyu sil"),
    ("Shift+Delete", "Tüm radyoları sil"),
    ("Sağ Ok", "Sesi aç (+2)"),
    ("Sol Ok", "Sesi kıs (-2)"),
    ("Enter (Arama)", "İlk eşleşen radyoyu seç"),
    ("Enter (Web sonuçları)", "Akış listesini aç (tek akışsa doğrudan ekle)"),
    ("Enter (Akış listesi)", "Seçili akışla radyoyu ekle"),
    ("F1", "Hakkında"),
    ("Shift+F1", "Klavye kısayolları"),
    ("Ctrl+Shift+F1", "Kullanım kılavuzunu varsayılan tarayıcıda aç"),
    ("ESC", "Pencereyi kapat / işlemi iptal et"),
]

BASS_ATTRIB_VOL = 2
BASS_TAG_META = 5
BASS_SYNC_META = 4
BASS_CONFIG_NET_META = 71
SYNCPROC = ctypes.CFUNCTYPE(
    None, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p
)
VOLUME_STEP = 2

TURKISH_ALPHABET = "abcçdefgğhıijklmnoöprsştuüvyz"
_TURKISH_ORDER = {char: index for index, char in enumerate(TURKISH_ALPHABET)}


def radio_name_sort_key(name):
    normalized = (
        str(name)
        .strip()
        .replace("I", "ı")
        .replace("İ", "i")
        .casefold()
        .replace("\u0307", "")
    )
    return tuple(
        (0, _TURKISH_ORDER[char]) if char in _TURKISH_ORDER else (1, ord(char))
        for char in normalized
    )


def normalize_stream_url(url):
    text = str(url).strip()
    parsed = urllib.parse.urlparse(text)

    if not parsed.netloc:
        return text.casefold().rstrip("/")

    host = (parsed.hostname or "").casefold()
    netloc = host
    if parsed.port and parsed.port not in (80, 443):
        netloc = f"{host}:{parsed.port}"

    path = urllib.parse.unquote(parsed.path or "")
    if len(path) > 1:
        path = path.rstrip("/")

    normalized = f"{netloc}{path}"
    if parsed.query:
        normalized += f"?{parsed.query}"
    return normalized


FMSTREAM_SEARCH_URL = "https://fmstream.org/index.php"
FMSTREAM_STATIONS_URL = "https://fmstream.org/stations2.php"
FMSTREAM_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) BasitRadyo/1.0"


def _fmstream_full_url(raw_url):
    if raw_url.startswith(("https://", "http://")):
        return raw_url
    return "http://" + raw_url


def _fmstream_streams(urls):
    codec_order = {"aac": 0, "aacp": 0, "opus": 1, "opu": 1, "vor": 2, "ogg": 2, "mp3": 3}
    candidates = []

    for stream in urls or []:
        if not isinstance(stream, (list, tuple)) or len(stream) < 2 or not stream[0]:
            continue

        codec = (str(stream[1]).lower() if stream[1] else "web").strip()
        if codec == "web":
            continue

        bitrate = stream[2] if len(stream) > 2 and isinstance(stream[2], (int, float)) else 0
        active = stream[8] if len(stream) > 8 else 1
        hide = stream[9] if len(stream) > 9 else 0
        full_url = _fmstream_full_url(str(stream[0]).strip())

        sort_key = (
            0 if full_url.startswith("https://") else 1,
            0 if active != 0 else 1,
            0 if hide == 1 else 0,
            codec_order.get(codec, 4),
            bitrate if bitrate > 0 else 999999999,
        )
        candidates.append(
            (
                sort_key,
                {
                    "url": full_url,
                    "codec": codec,
                    "bitrate": int(bitrate) if bitrate else 0,
                },
            )
        )

    candidates.sort(key=lambda item: item[0])
    return [item[1] for item in candidates]


def _fmstream_best_stream(urls):
    streams = _fmstream_streams(urls)
    return streams[0] if streams else None


def search_fmstream(query):
    headers = {
        "User-Agent": FMSTREAM_USER_AGENT,
        "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
    }

    search_url = FMSTREAM_SEARCH_URL + "?" + urllib.parse.urlencode({"s": query})
    request = urllib.request.Request(search_url, headers=headers)
    with urllib.request.urlopen(request, timeout=20) as response:
        html = response.read().decode("utf-8", errors="replace")

    match = re.search(r"""fetchIds\s*=\s*["']([^"']*)["']""", html)
    if not match or not match.group(1).strip():
        return []

    data = urllib.parse.urlencode(
        {"ids": match.group(1).strip(), "app": "fmstream"}
    ).encode("utf-8")
    request = urllib.request.Request(
        FMSTREAM_STATIONS_URL,
        data=data,
        headers={
            **headers,
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        rows = json.loads(response.read().decode("utf-8", errors="replace"))

    if not isinstance(rows, list):
        return []

    results = []
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) < 3:
            continue

        urls = row[2]
        if isinstance(urls, str):
            try:
                urls = json.loads(urls)
            except (TypeError, ValueError):
                continue

        streams = _fmstream_streams(urls)
        if not streams:
            continue
        best_stream = streams[0]

        name = str(row[1]).strip() if len(row) > 1 and row[1] else ""
        if not name or name.lower() == "null":
            name = urllib.parse.urlparse(best_stream["url"]).netloc or "Bilinmeyen Radyo"

        location_parts = [
            str(row[index]).strip()
            for index in (3, 14)
            if len(row) > index and row[index] and str(row[index]).strip() not in ("-", "None")
        ]

        results.append(
            {
                "name": name,
                "url": best_stream["url"],
                "location": ", ".join(location_parts),
                "codec": best_stream["codec"],
                "bitrate": best_stream["bitrate"],
                "streams": streams,
            }
        )

    return results


class YeniRadyoEkleDialog(wx.Dialog):
    def __init__(self, parent, title="Yeni Radyo Ekle", radio_name="", stream_url=""):
        super().__init__(parent, title=title, size=(440, 180))

        form_sizer = wx.FlexGridSizer(2, 2, 8, 10)
        form_sizer.AddGrowableCol(1, 1)

        form_sizer.Add(
            wx.StaticText(self, label="Radyo Adı:"),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.name_ctrl = wx.TextCtrl(self, value=radio_name)
        form_sizer.Add(self.name_ctrl, 1, wx.EXPAND)

        form_sizer.Add(
            wx.StaticText(self, label="Akış URL:"),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.url_ctrl = wx.TextCtrl(self, value=stream_url, style=wx.TE_PROCESS_ENTER)
        form_sizer.Add(self.url_ctrl, 1, wx.EXPAND)

        self.save_id = wx.NewIdRef()
        self.cancel_id = wx.NewIdRef()
        self.save_button = wx.Button(self, self.save_id, "Kaydet")
        self.cancel_button = wx.Button(self, self.cancel_id, "İptal")
        self.save_button.SetDefault()

        button_sizer = wx.BoxSizer(wx.HORIZONTAL)
        button_sizer.Add(self.save_button, 0, wx.RIGHT, 8)
        button_sizer.Add(self.cancel_button, 0)

        main_sizer = wx.BoxSizer(wx.VERTICAL)
        main_sizer.Add(form_sizer, 0, wx.EXPAND | wx.ALL, 12)
        main_sizer.Add(
            button_sizer,
            0,
            wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            12,
        )
        self.SetSizer(main_sizer)
        self.SetSizeHints(360, 160, -1, -1)
        self.Fit()

        self.Bind(wx.EVT_BUTTON, self.on_save, id=self.save_id)
        self.Bind(wx.EVT_BUTTON, self.on_cancel, id=self.cancel_id)
        self.Bind(wx.EVT_TEXT_ENTER, self.on_save, id=self.url_ctrl.GetId())
        self.SetEscapeId(self.cancel_button.GetId())

        self.name_ctrl.SetFocus()

    def is_valid(self):
        return bool(self.name_ctrl.GetValue().strip()) and bool(
            self.url_ctrl.GetValue().strip()
        )

    def get_radio_name(self):
        return self.name_ctrl.GetValue().strip()

    def get_stream_url(self):
        return self.url_ctrl.GetValue().strip()

    def on_save(self, event):
        if not self.is_valid():
            wx.MessageBox(
                "Radyo adı ve akış URL alanları boş bırakılamaz.",
                "Eksik Bilgi",
                wx.OK | wx.ICON_WARNING,
                self,
            )
            return
        self.EndModal(wx.ID_OK)

    def on_cancel(self, event):
        self.EndModal(wx.ID_CANCEL)


class UykuZamanlayiciDialog(wx.Dialog):
    def __init__(self, parent, current_target=None):
        super().__init__(parent, title="Uyku Zamanlayıcısı", size=(460, 200))

        self.current_target = current_target
        self.target_time = None
        self.action = None

        if current_target is not None:
            remaining = current_target - datetime.now()
            seconds = max(0, int(remaining.total_seconds()))
            remaining_text = (
                f"{seconds // 3600:02d}:{(seconds // 60) % 60:02d}:{seconds % 60:02d}"
            )
            status_text = (
                f"Aktif zamanlayıcı: {current_target:%H:%M} "
                f"(kalan süre: {remaining_text})"
            )
            initial_value = current_target.strftime("%H:%M")
        else:
            status_text = "Aktif zamanlayıcı yok."
            initial_value = ""

        self.status_label = wx.StaticText(self, label=status_text)
        self.status_label.Wrap(410)

        form_sizer = wx.FlexGridSizer(1, 2, 8, 10)
        form_sizer.AddGrowableCol(1, 1)
        form_sizer.Add(
            wx.StaticText(self, label="Kapanış Saati (SS:DD):"),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.time_ctrl = wx.TextCtrl(
            self, value=initial_value, style=wx.TE_PROCESS_ENTER
        )
        form_sizer.Add(self.time_ctrl, 1, wx.EXPAND)

        self.start_id = wx.NewIdRef()
        self.cancel_timer_id = wx.NewIdRef()
        self.close_id = wx.NewIdRef()
        self.start_button = wx.Button(self, self.start_id, "Zamanlayıcıyı Başlat")
        self.cancel_timer_button = wx.Button(
            self, self.cancel_timer_id, "Zamanlamayı İptal Et"
        )
        self.close_button = wx.Button(self, self.close_id, "Kapat")
        self.start_button.SetDefault()

        button_sizer = wx.BoxSizer(wx.HORIZONTAL)
        button_sizer.Add(self.start_button, 0, wx.RIGHT, 8)
        button_sizer.Add(self.cancel_timer_button, 0, wx.RIGHT, 8)
        button_sizer.Add(self.close_button, 0)

        main_sizer = wx.BoxSizer(wx.VERTICAL)
        main_sizer.Add(self.status_label, 0, wx.EXPAND | wx.ALL, 12)
        main_sizer.Add(form_sizer, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)
        main_sizer.Add(
            button_sizer,
            0,
            wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            12,
        )
        self.SetSizer(main_sizer)
        self.SetSizeHints(420, 180, -1, -1)
        self.Fit()

        self.Bind(wx.EVT_BUTTON, self.on_start, id=self.start_id)
        self.Bind(wx.EVT_BUTTON, self.on_cancel_timer, id=self.cancel_timer_id)
        self.Bind(wx.EVT_BUTTON, self.on_close, id=self.close_id)
        self.Bind(wx.EVT_TEXT_ENTER, self.on_start, id=self.time_ctrl.GetId())
        self.SetEscapeId(self.close_button.GetId())

        self.time_ctrl.SetFocus()
        self.time_ctrl.SetSelection(-1, -1)

    @staticmethod
    def parse_time(text, now=None):
        now = now or datetime.now()
        parts = text.strip().split(":")
        if len(parts) != 2:
            return None

        hour_text, minute_text = parts
        if not hour_text.isdigit() or not minute_text.isdigit():
            return None
        if len(hour_text) > 2 or len(minute_text) != 2:
            return None

        hour = int(hour_text)
        minute = int(minute_text)
        if hour > 23 or minute > 59:
            return None

        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        return target

    def on_start(self, event):
        target = self.parse_time(self.time_ctrl.GetValue())
        if target is None:
            wx.MessageBox(
                "Geçerli bir saat girin (örnek: 23:30).",
                "Geçersiz Saat",
                wx.OK | wx.ICON_WARNING,
                self,
            )
            return

        self.target_time = target
        self.action = "start"
        self.EndModal(wx.ID_OK)

    def on_cancel_timer(self, event):
        if self.current_target is None:
            wx.MessageBox(
                "Aktif zamanlayıcı yok.",
                "Uyku Zamanlayıcısı",
                wx.OK | wx.ICON_INFORMATION,
                self,
            )
            return

        self.action = "cancel"
        self.EndModal(wx.ID_OK)

    def on_close(self, event):
        self.EndModal(wx.ID_CANCEL)


class SistemTepsisiSimgesi(wx.adv.TaskBarIcon):
    def __init__(self, frame):
        super().__init__()
        self.frame = frame

        self.restore_id = wx.NewIdRef()
        self.exit_id = wx.NewIdRef()
        self.Bind(wx.EVT_MENU, self.on_restore, id=self.restore_id)
        self.Bind(wx.EVT_MENU, self.on_exit, id=self.exit_id)

    def CreatePopupMenu(self):
        menu = wx.Menu()
        menu.Append(self.restore_id, "Pencereyi Geri Yükle")
        menu.Append(self.exit_id, "Çıkış")
        return menu

    def on_restore(self, event):
        self.frame.restore_from_tray()

    def on_exit(self, event):
        self.frame.Close()


class AyarlarDialog(wx.Dialog):
    def __init__(self, parent):
        super().__init__(parent, title="Ayarlar", size=(640, 360))

        self.category_list = wx.ListCtrl(
            self,
            style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.LC_HRULES | wx.LC_VRULES,
        )
        self.category_list.InsertColumn(0, "Kategori", width=165)
        self.category_list.InsertItem(0, "Genel")
        self.category_list.InsertItem(1, "Güncellemeler")

        self.general_panel = wx.Panel(self)
        general_sizer = wx.BoxSizer(wx.VERTICAL)
        self.play_last_checkbox = wx.CheckBox(
            self.general_panel,
            label="Açılışta son çalınan radyoyu çal",
        )
        self.play_last_checkbox.SetValue(
            bool(getattr(parent, "play_last_on_startup", True))
        )
        general_sizer.Add(self.play_last_checkbox, 0, wx.ALL, 12)

        self.show_metadata_checkbox = wx.CheckBox(
            self.general_panel,
            label="Meta bilgisini başlıkta ve tepside göster",
        )
        self.show_metadata_checkbox.SetValue(
            bool(getattr(parent, "show_now_playing_metadata", True))
        )
        general_sizer.Add(
            self.show_metadata_checkbox, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 12
        )

        self.sync_playlist_checkbox = wx.CheckBox(
            self.general_panel,
            label="Playlist'i otomatik senkronize et",
        )
        self.sync_playlist_checkbox.SetValue(
            bool(getattr(parent, "sync_playlist", True))
        )
        general_sizer.Add(
            self.sync_playlist_checkbox, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 12
        )
        self.general_panel.SetSizer(general_sizer)

        self.updates_panel = wx.Panel(self)
        updates_sizer = wx.BoxSizer(wx.VERTICAL)
        self.check_updates_checkbox = wx.CheckBox(
            self.updates_panel,
            label="Açılışta güncellemeleri otomatik olarak denetle",
        )
        self.check_updates_checkbox.SetValue(
            bool(getattr(parent, "check_updates_on_startup", True))
        )
        updates_sizer.Add(self.check_updates_checkbox, 0, wx.ALL, 12)
        self.updates_panel.SetSizer(updates_sizer)

        self._category_panels = {
            "Genel": self.general_panel,
            "Güncellemeler": self.updates_panel,
        }

        self.right_sizer = wx.BoxSizer(wx.VERTICAL)
        for panel in self._category_panels.values():
            self.right_sizer.Add(panel, 1, wx.EXPAND)

        left_sizer = wx.BoxSizer(wx.VERTICAL)
        left_sizer.Add(wx.StaticText(self, label="Kategoriler:"), 0, wx.BOTTOM, 8)
        left_sizer.Add(self.category_list, 1, wx.EXPAND)

        content_sizer = wx.BoxSizer(wx.HORIZONTAL)
        content_sizer.Add(left_sizer, 0, wx.EXPAND | wx.RIGHT, 12)
        content_sizer.Add(self.right_sizer, 1, wx.EXPAND)

        self.close_id = wx.NewIdRef()
        self.close_button = wx.Button(self, self.close_id, "Kapat")
        self.close_button.SetDefault()

        button_sizer = wx.BoxSizer(wx.HORIZONTAL)
        button_sizer.Add(self.close_button, 0)

        main_sizer = wx.BoxSizer(wx.VERTICAL)
        main_sizer.Add(content_sizer, 1, wx.EXPAND | wx.ALL, 12)
        main_sizer.Add(
            button_sizer,
            0,
            wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            12,
        )
        self.SetSizer(main_sizer)
        self.SetSizeHints(560, 300, -1, -1)
        self.Fit()

        self.Bind(
            wx.EVT_LIST_ITEM_SELECTED,
            self.on_category_selected,
            id=self.category_list.GetId(),
        )
        self.Bind(
            wx.EVT_CHECKBOX,
            self.on_check_updates_toggled,
            id=self.check_updates_checkbox.GetId(),
        )
        self.Bind(
            wx.EVT_CHECKBOX,
            self.on_play_last_toggled,
            id=self.play_last_checkbox.GetId(),
        )
        self.Bind(
            wx.EVT_CHECKBOX,
            self.on_show_metadata_toggled,
            id=self.show_metadata_checkbox.GetId(),
        )
        self.Bind(
            wx.EVT_CHECKBOX,
            self.on_sync_playlist_toggled,
            id=self.sync_playlist_checkbox.GetId(),
        )
        self.Bind(wx.EVT_BUTTON, self.on_close, id=self.close_id)
        self.SetEscapeId(self.close_button.GetId())

        self.category_list.SetItemState(
            0,
            wx.LIST_STATE_SELECTED | wx.LIST_STATE_FOCUSED,
            wx.LIST_STATE_SELECTED | wx.LIST_STATE_FOCUSED,
        )
        self._show_category_panel("Genel")
        self.category_list.SetFocus()

    def _selected_category_name(self):
        row = self.category_list.GetNextItem(
            -1, wx.LIST_NEXT_ALL, wx.LIST_STATE_SELECTED
        )
        if row < 0:
            return None
        return self.category_list.GetItemText(row, 0)

    def _show_category_panel(self, category_name):
        for name, panel in self._category_panels.items():
            panel.Show(name == category_name)
        self.right_sizer.Layout()

    def on_category_selected(self, event):
        self._show_category_panel(self._selected_category_name())

    def on_check_updates_toggled(self, event):
        parent = self.GetParent()
        if parent is not None and hasattr(parent, "save_settings"):
            parent.check_updates_on_startup = (
                self.check_updates_checkbox.GetValue()
            )
            parent.save_settings()

    def on_play_last_toggled(self, event):
        parent = self.GetParent()
        if parent is not None and hasattr(parent, "save_settings"):
            parent.play_last_on_startup = self.play_last_checkbox.GetValue()
            parent.save_settings()

    def on_show_metadata_toggled(self, event):
        parent = self.GetParent()
        if parent is not None and hasattr(parent, "save_settings"):
            parent.show_now_playing_metadata = (
                self.show_metadata_checkbox.GetValue()
            )
            parent.save_settings()
            parent._update_now_playing_display()

    def on_sync_playlist_toggled(self, event):
        parent = self.GetParent()
        if parent is not None and hasattr(parent, "save_settings"):
            parent.sync_playlist = self.sync_playlist_checkbox.GetValue()
            parent.save_settings()

    def on_close(self, event):
        self.EndModal(wx.ID_CANCEL)


class AramaDialog(wx.Dialog):
    def __init__(self, parent, initial_text="", on_text=None):
        super().__init__(parent, title="Ara", size=(440, 170))

        self.on_text = on_text

        form_sizer = wx.BoxSizer(wx.VERTICAL)
        self.search_label = wx.StaticText(
            self, label="Aramak istediğiniz radyo adını girin"
        )
        form_sizer.Add(self.search_label, 0, wx.BOTTOM, 8)
        self.search_ctrl = wx.TextCtrl(
            self, value=initial_text, style=wx.TE_PROCESS_ENTER
        )
        form_sizer.Add(self.search_ctrl, 1, wx.EXPAND)

        self.clear_id = wx.NewIdRef()
        self.close_id = wx.NewIdRef()
        self.clear_button = wx.Button(self, self.clear_id, "Temizle")
        self.close_button = wx.Button(self, self.close_id, "Kapat")

        button_sizer = wx.BoxSizer(wx.HORIZONTAL)
        button_sizer.Add(self.clear_button, 0, wx.RIGHT, 8)
        button_sizer.Add(self.close_button, 0)

        main_sizer = wx.BoxSizer(wx.VERTICAL)
        main_sizer.Add(form_sizer, 0, wx.EXPAND | wx.ALL, 12)
        main_sizer.Add(
            button_sizer,
            0,
            wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            12,
        )
        self.SetSizer(main_sizer)
        self.SetSizeHints(400, 140, -1, -1)
        self.Fit()

        self.Bind(wx.EVT_TEXT, self.on_text_changed, id=self.search_ctrl.GetId())
        self.Bind(wx.EVT_TEXT_ENTER, self.on_enter, id=self.search_ctrl.GetId())
        self.Bind(wx.EVT_BUTTON, self.on_clear, id=self.clear_id)
        self.Bind(wx.EVT_BUTTON, self.on_close, id=self.close_id)
        self.SetEscapeId(self.close_button.GetId())

        self.search_ctrl.SetFocus()
        self.search_ctrl.SetSelection(-1, -1)

    def on_text_changed(self, event):
        if self.on_text is not None:
            self.on_text(self.search_ctrl.GetValue())

    def on_clear(self, event):
        self.search_ctrl.SetValue("")
        if self.on_text is not None:
            self.on_text("")
        self.search_ctrl.SetFocus()

    def on_enter(self, event):
        self.EndModal(wx.ID_OK)

    def on_close(self, event):
        self.EndModal(wx.ID_CANCEL)


class WebdeAraDialog(wx.Dialog):
    def __init__(self, parent):
        super().__init__(parent, title="Web'de Ara", size=(680, 440))

        self.results = []
        self._closed = False
        self._searching = False
        self.column_names = ["Radyo Adı", "Konum", "Yayın", "URL"]
        default_widths = [190, 140, 110, 200]
        saved_widths = getattr(parent, "web_column_widths", [])
        self.column_widths = [
            int(saved_widths[i])
            if i < len(saved_widths) and saved_widths[i] > 0
            else default_widths[i]
            for i in range(len(default_widths))
        ]
        saved_visible = getattr(parent, "web_column_visible", [])
        self.visible_columns = [
            bool(saved_visible[i]) if i < len(saved_visible) else True
            for i in range(len(default_widths))
        ]
        self._column_toggle_ids = {}

        self.search_label = wx.StaticText(
            self, label="Aramak istediğiniz radyo adını girin"
        )
        self.search_ctrl = wx.TextCtrl(self, style=wx.TE_PROCESS_ENTER)

        self.search_id = wx.NewIdRef()
        self.search_button = wx.Button(self, self.search_id, "Ara")
        self.search_button.SetDefault()

        search_sizer = wx.BoxSizer(wx.HORIZONTAL)
        search_sizer.Add(self.search_ctrl, 1, wx.EXPAND | wx.RIGHT, 8)
        search_sizer.Add(self.search_button, 0)

        self.results_list = wx.ListCtrl(
            self,
            style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.LC_HRULES | wx.LC_VRULES,
        )
        for index, (name, width) in enumerate(
            zip(self.column_names, self.column_widths)
        ):
            self.results_list.InsertColumn(index, name, width=width)
        for index, visible in enumerate(self.visible_columns):
            if not visible:
                self.results_list.SetColumnWidth(index, 0)

        self.status_label = wx.StaticText(self, label="")

        self.close_id = wx.NewIdRef()
        self.close_button = wx.Button(self, self.close_id, "Kapat")
        button_sizer = wx.BoxSizer(wx.HORIZONTAL)
        button_sizer.Add(self.close_button, 0)

        main_sizer = wx.BoxSizer(wx.VERTICAL)
        main_sizer.Add(self.search_label, 0, wx.ALL, 12)
        main_sizer.Add(
            search_sizer,
            0,
            wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            12,
        )
        main_sizer.Add(
            self.results_list,
            1,
            wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            12,
        )
        main_sizer.Add(
            self.status_label,
            0,
            wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            12,
        )
        main_sizer.Add(
            button_sizer,
            0,
            wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            12,
        )
        self.SetSizer(main_sizer)
        self.SetSizeHints(560, 320, -1, -1)
        self.Fit()

        self.Bind(wx.EVT_BUTTON, self.on_search, id=self.search_id)
        self.Bind(wx.EVT_TEXT_ENTER, self.on_search, id=self.search_ctrl.GetId())
        self.Bind(
            wx.EVT_LIST_ITEM_ACTIVATED,
            self.on_result_activated,
            id=self.results_list.GetId(),
        )
        self.results_list.Bind(wx.EVT_CONTEXT_MENU, self.on_results_context_menu)
        self.Bind(wx.EVT_BUTTON, self.on_close, id=self.close_id)
        self.Bind(wx.EVT_CLOSE, self.on_window_close)
        self.SetEscapeId(self.close_button.GetId())

        self.search_ctrl.SetFocus()

    def on_search(self, event):
        if self._searching:
            return

        query = self.search_ctrl.GetValue().strip()
        if not query:
            wx.MessageBox(
                "Aramak istediğiniz radyo adını girin.",
                "Web'de Ara",
                wx.OK | wx.ICON_WARNING,
                self,
            )
            return

        self.results = []
        self.results_list.DeleteAllItems()
        self.status_label.SetLabel("Aranıyor...")
        self._searching = True
        self.search_button.Enable(False)

        threading.Thread(
            target=self._search_worker, args=(query,), daemon=True
        ).start()

    def _search_worker(self, query):
        try:
            results = search_fmstream(query)
        except Exception as error:
            wx.CallAfter(self._on_search_error, str(error))
            return
        wx.CallAfter(self._show_results, results)

    def _show_results(self, results):
        if self._closed:
            return

        self._searching = False
        self.search_button.Enable(True)
        self.results = results
        self.results_list.DeleteAllItems()

        for index, result in enumerate(results):
            self.results_list.InsertItem(index, result["name"])
            self.results_list.SetItem(index, 1, result["location"])
            format_text = result["codec"].upper()
            if result["bitrate"]:
                format_text += f" {round(result['bitrate'] / 1000)} kbps"
            self.results_list.SetItem(index, 2, format_text)
            self.results_list.SetItem(index, 3, result["url"])

        if results:
            self.results_list.SetItemState(
                0,
                wx.LIST_STATE_SELECTED | wx.LIST_STATE_FOCUSED,
                wx.LIST_STATE_SELECTED | wx.LIST_STATE_FOCUSED,
            )
            self.status_label.SetLabel(f"{len(results)} sonuç bulundu.")
            self.results_list.SetFocus()
        else:
            self.status_label.SetLabel("Sonuç bulunamadı.")

    def create_results_context_menu(self):
        menu = wx.Menu()
        submenu = wx.Menu()

        for column, name in enumerate(self.column_names):
            item = submenu.AppendCheckItem(wx.NewIdRef(), name)
            item.Check(self.visible_columns[column])
            self._column_toggle_ids[item.GetId()] = column
            self.Bind(wx.EVT_MENU, self.on_toggle_column, id=item.GetId())

        menu.AppendSubMenu(submenu, "Sütunlar")
        return menu

    def on_results_context_menu(self, event):
        menu = self.create_results_context_menu()
        position = event.GetPosition()
        if position.x >= 0 and position.y >= 0:
            menu_pos = self.results_list.ScreenToClient(position)
        else:
            menu_pos = wx.DefaultPosition
        self.results_list.PopupMenu(menu, menu_pos)
        menu.Destroy()

    def on_toggle_column(self, event):
        column = self._column_toggle_ids.get(event.GetId())
        if column is None:
            return
        self.set_column_visible(column, not self.visible_columns[column])

    def set_column_visible(self, column, visible):
        if column < 0 or column >= len(self.column_names):
            return
        if self.visible_columns[column] == visible:
            return

        if visible:
            self.results_list.SetColumnWidth(column, self.column_widths[column])
        else:
            width = self.results_list.GetColumnWidth(column)
            if width > 0:
                self.column_widths[column] = width
            self.results_list.SetColumnWidth(column, 0)

        self.visible_columns[column] = visible
        self._save_column_settings()

    def _save_column_settings(self):
        for column, visible in enumerate(self.visible_columns):
            if visible:
                width = self.results_list.GetColumnWidth(column)
                if width > 0:
                    self.column_widths[column] = width

        parent = self.GetParent()
        if parent is not None and hasattr(parent, "save_settings"):
            parent.web_column_widths = list(self.column_widths)
            parent.web_column_visible = list(self.visible_columns)
            parent.save_settings()

    def on_result_activated(self, event):
        index = event.GetIndex()
        if index < 0 or index >= len(self.results):
            return

        result = self.results[index]
        streams = [
            stream for stream in result.get("streams", []) if stream.get("url")
        ]
        if not streams and result.get("url"):
            streams = [
                {
                    "url": result["url"],
                    "codec": result.get("codec", ""),
                    "bitrate": result.get("bitrate", 0),
                }
            ]
        if not streams:
            return

        if len(streams) == 1:
            self.add_result_to_radios(result, streams[0])
            return

        picker = AkisListesiDialog(self, result)
        selected_stream = None
        try:
            if picker.ShowModal() == wx.ID_OK:
                selected_stream = picker.selected_stream
        finally:
            picker.Destroy()

        if selected_stream is not None:
            self.add_result_to_radios(result, selected_stream)

    def add_result_to_radios(self, result, stream):
        parent = self.GetParent()
        added = True
        if parent is not None and hasattr(parent, "add_radio"):
            added = (
                parent.add_radio(
                    result["name"], stream["url"], warning_parent=self
                )
                >= 0
            )
        if added:
            self.status_label.SetLabel(f"Eklendi: {result['name']}")
        else:
            self.status_label.SetLabel("Eklenmedi: bu akış adresi zaten kayıtlı.")

        if self.IsShown():
            self.results_list.SetFocus()

    def _on_search_error(self, message):
        if self._closed:
            return

        self._searching = False
        self.search_button.Enable(True)
        self.status_label.SetLabel("Arama başarısız oldu.")
        wx.MessageBox(
            f"fmstream.org'da arama yapılamadı:\n{message}",
            "Hata",
            wx.OK | wx.ICON_ERROR,
            self,
        )

    def on_window_close(self, event):
        self._closed = True
        event.Skip()

    def on_close(self, event):
        self._closed = True
        self.EndModal(wx.ID_CANCEL)


class AkisListesiDialog(wx.Dialog):
    def __init__(self, parent, result):
        super().__init__(parent, title="Akış Listesi", size=(640, 340))

        self.result = result
        self.selected_stream = None
        self.streams = [
            stream
            for stream in result.get("streams", [])
            if stream.get("url")
        ]
        if not self.streams and result.get("url"):
            self.streams = [
                {
                    "url": result["url"],
                    "codec": result.get("codec", ""),
                    "bitrate": result.get("bitrate", 0),
                }
            ]

        self.station_label = wx.StaticText(
            self, label=result.get("name", "")
        )

        self.streams_list = wx.ListCtrl(
            self,
            style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.LC_HRULES | wx.LC_VRULES,
        )
        self.streams_list.InsertColumn(0, "URL", width=430)
        self.streams_list.InsertColumn(1, "Yayın", width=140)

        for index, stream in enumerate(self.streams):
            self.streams_list.InsertItem(index, stream["url"])
            format_text = str(stream.get("codec", "")).upper()
            if stream.get("bitrate"):
                format_text += f" {round(stream['bitrate'] / 1000)} kbps"
            self.streams_list.SetItem(index, 1, format_text)

        if self.streams:
            self.streams_list.SetItemState(
                0,
                wx.LIST_STATE_SELECTED | wx.LIST_STATE_FOCUSED,
                wx.LIST_STATE_SELECTED | wx.LIST_STATE_FOCUSED,
            )

        self.add_id = wx.NewIdRef()
        self.cancel_id = wx.NewIdRef()
        self.add_button = wx.Button(self, self.add_id, "Ekle")
        self.cancel_button = wx.Button(self, self.cancel_id, "İptal")
        self.add_button.SetDefault()

        button_sizer = wx.BoxSizer(wx.HORIZONTAL)
        button_sizer.Add(self.add_button, 0, wx.RIGHT, 8)
        button_sizer.Add(self.cancel_button, 0)

        main_sizer = wx.BoxSizer(wx.VERTICAL)
        main_sizer.Add(self.station_label, 0, wx.ALL, 12)
        main_sizer.Add(
            self.streams_list,
            1,
            wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            12,
        )
        main_sizer.Add(
            button_sizer,
            0,
            wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            12,
        )
        self.SetSizer(main_sizer)
        self.SetSizeHints(520, 260, -1, -1)
        self.Fit()

        self.Bind(wx.EVT_BUTTON, self.on_add, id=self.add_id)
        self.Bind(wx.EVT_BUTTON, self.on_cancel, id=self.cancel_id)
        self.Bind(wx.EVT_LIST_ITEM_ACTIVATED, self.on_add, id=self.streams_list.GetId())
        self.SetEscapeId(self.cancel_button.GetId())

        self.streams_list.SetFocus()

    def get_selected_stream(self, event=None):
        row = None
        if event is not None:
            try:
                row = event.GetIndex()
            except Exception:
                row = None
        if row is None or row < 0:
            row = self.streams_list.GetNextItem(
                -1, wx.LIST_NEXT_ALL, wx.LIST_STATE_SELECTED
            )
        if 0 <= row < len(self.streams):
            return self.streams[row]
        return None

    def on_add(self, event=None):
        self.selected_stream = self.get_selected_stream(event)
        if self.selected_stream is None:
            wx.MessageBox(
                "Eklenecek akışı seçin.",
                "Akış Listesi",
                wx.OK | wx.ICON_WARNING,
                self,
            )
            return
        self.EndModal(wx.ID_OK)

    def on_cancel(self, event):
        self.EndModal(wx.ID_CANCEL)


class RadyoyuTasiDialog(wx.Dialog):
    def __init__(self, parent, radio_name, radio_index, radio_count):
        super().__init__(parent, title="Radyoyu Taşı", size=(340, 200))

        self.radio_count = radio_count
        self.target_index = None
        self.radio_label = wx.StaticText(self, label=f"Radyo: {radio_name}")

        form_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self.position_label = wx.StaticText(
            self, label=f"Taşınacak sıra ({radio_index + 1}/{radio_count}):"
        )
        form_sizer.Add(
            self.position_label,
            0,
            wx.ALIGN_CENTER_VERTICAL | wx.RIGHT,
            8,
        )
        self.position_ctrl = wx.TextCtrl(self, style=wx.TE_PROCESS_ENTER)
        form_sizer.Add(self.position_ctrl, 1, wx.EXPAND)

        self.move_id = wx.NewIdRef()
        self.cancel_id = wx.NewIdRef()
        self.move_button = wx.Button(self, self.move_id, "Taşı")
        self.cancel_button = wx.Button(self, self.cancel_id, "İptal")
        self.move_button.SetDefault()

        button_sizer = wx.BoxSizer(wx.HORIZONTAL)
        button_sizer.Add(self.move_button, 0, wx.RIGHT, 8)
        button_sizer.Add(self.cancel_button, 0)

        main_sizer = wx.BoxSizer(wx.VERTICAL)
        main_sizer.Add(self.radio_label, 0, wx.ALL, 12)
        main_sizer.Add(
            form_sizer,
            0,
            wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            12,
        )
        main_sizer.Add(
            button_sizer,
            0,
            wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            12,
        )
        self.SetSizer(main_sizer)
        self.SetSizeHints(300, 170, -1, -1)
        self.Fit()

        self.Bind(wx.EVT_BUTTON, self.on_move, id=self.move_id)
        self.Bind(wx.EVT_TEXT_ENTER, self.on_move, id=self.position_ctrl.GetId())
        self.Bind(wx.EVT_BUTTON, self.on_cancel, id=self.cancel_id)
        self.SetEscapeId(self.cancel_button.GetId())

        self.position_ctrl.SetFocus()

    def get_target_index(self):
        text = self.position_ctrl.GetValue().strip()
        if not text.isdigit():
            return None

        position = int(text)
        if position < 1 or position > self.radio_count:
            return None
        return position - 1

    def on_move(self, event=None):
        target = self.get_target_index()
        if target is None:
            wx.MessageBox(
                f"1 ile {self.radio_count} arasında bir sıra numarası girin.",
                "Geçersiz Sıra",
                wx.OK | wx.ICON_WARNING,
                self,
            )
            return

        self.target_index = target
        self.EndModal(wx.ID_OK)

    def on_cancel(self, event):
        self.EndModal(wx.ID_CANCEL)


class HakkindaDialog(wx.Dialog):
    def __init__(self, parent):
        super().__init__(parent, title=f"{APP_NAME} Hakkında", size=(500, 360))

        icon = wx.StaticBitmap(
            self,
            bitmap=wx.ArtProvider.GetBitmap(
                wx.ART_INFORMATION, wx.ART_OTHER, wx.Size(48, 48)
            ),
        )

        self.app_name_label = wx.StaticText(self, label=APP_NAME)
        app_font = self.app_name_label.GetFont()
        app_font.SetPointSize(16)
        app_font.SetWeight(wx.FONTWEIGHT_BOLD)
        self.app_name_label.SetFont(app_font)

        self.version_label = wx.StaticText(self, label=f"Sürüm: {APP_PUBLIC_VERSION}")

        title_sizer = wx.BoxSizer(wx.VERTICAL)
        title_sizer.Add(self.app_name_label, 0, wx.BOTTOM, 6)
        title_sizer.Add(self.version_label, 0)

        header_sizer = wx.BoxSizer(wx.HORIZONTAL)
        header_sizer.Add(icon, 0, wx.RIGHT | wx.ALIGN_TOP, 16)
        header_sizer.Add(title_sizer, 1, wx.EXPAND)

        description = (
            "Basit Radyo, sevdiğiniz radyo istasyonlarını dinlemenizi "
            "sağlayan sade bir internet radyosu uygulamasıdır.\n\n"
            "İyi dinlemeler!"
        )
        self.description_label = wx.StaticText(self, label=description)
        self.description_label.Wrap(430)

        self.close_id = wx.NewIdRef()
        self.close_button = wx.Button(self, self.close_id, "Kapat")
        self.close_button.SetDefault()

        button_sizer = wx.BoxSizer(wx.HORIZONTAL)
        button_sizer.Add(self.close_button, 0)

        main_sizer = wx.BoxSizer(wx.VERTICAL)
        main_sizer.Add(header_sizer, 0, wx.EXPAND | wx.ALL, 16)
        main_sizer.Add(
            self.description_label,
            0,
            wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            16,
        )
        main_sizer.Add(
            button_sizer,
            0,
            wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            16,
        )
        self.SetSizer(main_sizer)
        self.SetSizeHints(460, 300, -1, -1)
        self.Fit()

        self.Bind(wx.EVT_BUTTON, self.on_close, id=self.close_id)
        self.SetEscapeId(self.close_button.GetId())
        self.close_button.SetFocus()

    def on_close(self, event):
        self.EndModal(wx.ID_CANCEL)


class KlavyeKisayollariDialog(wx.Dialog):
    def __init__(self, parent):
        super().__init__(parent, title="Klavye Kısayolları", size=(620, 440))

        self.shortcuts_list = wx.ListCtrl(
            self,
            style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.LC_HRULES | wx.LC_VRULES,
        )
        self.shortcuts_list.InsertColumn(0, "Kısayol", width=200)
        self.shortcuts_list.InsertColumn(1, "İşlev", width=380)

        for index, (shortcut, description) in enumerate(KEYBOARD_SHORTCUTS):
            self.shortcuts_list.InsertItem(index, shortcut)
            self.shortcuts_list.SetItem(index, 1, description)

        self.close_id = wx.NewIdRef()
        self.close_button = wx.Button(self, self.close_id, "Kapat")
        self.close_button.SetDefault()

        button_sizer = wx.BoxSizer(wx.HORIZONTAL)
        button_sizer.Add(self.close_button, 0)

        main_sizer = wx.BoxSizer(wx.VERTICAL)
        main_sizer.Add(self.shortcuts_list, 1, wx.EXPAND | wx.ALL, 12)
        main_sizer.Add(
            button_sizer,
            0,
            wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            12,
        )
        self.SetSizer(main_sizer)
        self.SetSizeHints(520, 320, -1, -1)
        self.Fit()

        self.Bind(wx.EVT_BUTTON, self.on_close, id=self.close_id)
        self.SetEscapeId(self.close_button.GetId())
        self.shortcuts_list.SetFocus()

    def on_close(self, event):
        self.EndModal(wx.ID_CANCEL)


class MainFrame(wx.Frame):
    def __init__(self):
        super().__init__(None, title="Basit Radyo", size=(520, 350))

        self.radios = []
        self.playlist_path = PLAYLIST_PATH
        self.bass = None
        self.current_stream = 0
        self.current_index = -1
        self._edit_dialog_open = False
        self._delete_dialog_open = False
        self._search_dialog_open = False
        self._web_search_dialog_open = False
        self._move_dialog_open = False
        self._about_dialog_open = False
        self._shortcuts_dialog_open = False
        self._last_help_opened = 0.0
        self._update_checking = False
        self._update_automatic = False
        self._update_downloading = False
        self._update_download_cancel = None
        self._update_progress_dialog = None
        self._update_gauge = None
        self._pending_install = None
        self._update_zip_path = None
        self._update_dialog = None
        self._update_status_label = None
        self._pending_update_result = None
        self._update_cancelled = False
        self.volume = 100
        self.web_column_visible = [True, True, True, True]
        self.web_column_widths = [190, 140, 110, 200]
        self.settings_path = SETTINGS_PATH
        self.manual_order = False
        self.check_updates_on_startup = True
        self.play_last_on_startup = True
        self.show_now_playing_metadata = True
        self.sync_playlist = True
        self._sync_in_progress = False
        self.last_sync_hash = ""
        self.last_played_name = ""
        self.last_played_url = ""
        self.sort_criterion = DEFAULT_SORT_CRITERION
        self.sleep_timer_target = None
        self._sleep_timer_id = wx.NewIdRef()
        self.sleep_timer = wx.Timer(self, self._sleep_timer_id)
        self.Bind(wx.EVT_TIMER, self.on_sleep_timer, id=self._sleep_timer_id)
        self._metadata_timer_id = wx.NewIdRef()
        self.metadata_timer = wx.Timer(self, self._metadata_timer_id)
        self.Bind(
            wx.EVT_TIMER, self._on_metadata_timer, id=self._metadata_timer_id
        )
        self._meta_sync_callback = None
        self.tray_icon = None
        self._tray_icon_image = None
        self.visible_radio_indices = []
        self.search_query = ""
        self.search_shortcut_id = wx.NewIdRef()
        self.web_search_shortcut_id = wx.NewIdRef()
        self.move_shortcut_id = wx.NewIdRef()
        self.about_shortcut_id = wx.NewIdRef()
        self.shortcuts_shortcut_id = wx.NewIdRef()
        self.help_guide_shortcut_id = wx.NewIdRef()

        panel = wx.Panel(self)

        self.list_ctrl = wx.ListCtrl(
            panel,
            style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.LC_HRULES | wx.LC_VRULES,
        )

        self.list_ctrl.InsertColumn(0, "Radyo Adı", width=300)
        self.list_ctrl.InsertColumn(1, "Durum", width=140)
        self.list_ctrl.Bind(wx.EVT_KEY_DOWN, self.on_list_key_down)
        self.list_ctrl.Bind(wx.EVT_CONTEXT_MENU, self.on_list_context_menu)

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.list_ctrl, 1, wx.EXPAND | wx.ALL, 10)
        panel.SetSizer(sizer)

        self.create_menu()
        self.SetAcceleratorTable(
            wx.AcceleratorTable(
                [
                    wx.AcceleratorEntry(
                        wx.ACCEL_CTRL, ord("F"), self.search_shortcut_id
                    ),
                    wx.AcceleratorEntry(
                        wx.ACCEL_NORMAL, wx.WXK_F4, self.web_search_shortcut_id
                    ),
                    wx.AcceleratorEntry(
                        wx.ACCEL_CTRL, ord("M"), self.move_shortcut_id
                    ),
                    wx.AcceleratorEntry(
                        wx.ACCEL_NORMAL, wx.WXK_F1, self.about_shortcut_id
                    ),
                    wx.AcceleratorEntry(
                        wx.ACCEL_SHIFT, wx.WXK_F1, self.shortcuts_shortcut_id
                    ),
                    wx.AcceleratorEntry(
                        wx.ACCEL_CTRL | wx.ACCEL_SHIFT,
                        wx.WXK_F1,
                        self.help_guide_shortcut_id,
                    ),
                ]
            )
        )
        self.Bind(wx.EVT_MENU, self.on_search_shortcut, id=self.search_shortcut_id)
        self.Bind(
            wx.EVT_MENU, self.on_web_search_shortcut, id=self.web_search_shortcut_id
        )
        self.Bind(wx.EVT_MENU, self.on_move_radio_shortcut, id=self.move_shortcut_id)
        self.Bind(wx.EVT_MENU, self.on_about, id=self.about_shortcut_id)
        self.Bind(wx.EVT_MENU, self.on_shortcuts, id=self.shortcuts_shortcut_id)
        self.Bind(wx.EVT_MENU, self.on_help_guide, id=self.help_guide_shortcut_id)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.load_settings()
        self.load_playlist()
        self.Centre()

    def create_menu(self):
        menu_bar = wx.MenuBar()
        file_menu = wx.Menu()

        self.new_radio_id = wx.NewIdRef()
        file_menu.Append(self.new_radio_id, "Yeni Radyo Ekle...\tCtrl+N")

        self.sleep_timer_menu_id = wx.NewIdRef()
        file_menu.Append(self.sleep_timer_menu_id, "Uyku Zamanlayıcısı...")

        self.settings_menu_id = wx.NewIdRef()
        file_menu.Append(self.settings_menu_id, "Ayarlar...")

        self.tray_menu_id = wx.NewIdRef()
        file_menu.Append(self.tray_menu_id, "Sistem Tepsisine Küçült")

        self.exit_id = wx.NewIdRef()
        file_menu.AppendSeparator()
        file_menu.Append(self.exit_id, "Çıkış\tCtrl+Q")

        radio_menu = wx.Menu()

        self.search_menu_id = wx.NewIdRef()
        radio_menu.Append(self.search_menu_id, "Radyo Ara...\tCtrl+F")

        self.web_search_menu_id = wx.NewIdRef()
        radio_menu.Append(self.web_search_menu_id, "Web'de Ara...\tF4")

        radio_menu.AppendSeparator()

        self.edit_radio_id = wx.NewIdRef()
        radio_menu.Append(self.edit_radio_id, "Radyoyu Düzenle...\tF2")

        self.move_radio_menu_id = wx.NewIdRef()
        radio_menu.Append(self.move_radio_menu_id, "Radyoyu Taşı...\tCtrl+M")

        radio_menu.AppendSeparator()

        self.delete_radio_id = wx.NewIdRef()
        radio_menu.Append(self.delete_radio_id, "Radyoyu Sil\tDel")

        self.delete_all_id = wx.NewIdRef()
        radio_menu.Append(self.delete_all_id, "Tüm Radyoları Sil\tShift+Del")

        help_menu = wx.Menu()

        self.shortcuts_menu_id = wx.NewIdRef()
        help_menu.Append(
            self.shortcuts_menu_id, "Klavye Kısayolları...\tShift+F1"
        )

        self.help_guide_menu_id = wx.NewIdRef()
        help_menu.Append(
            self.help_guide_menu_id, "Kullanım Kılavuzu...\tCtrl+Shift+F1"
        )

        self.update_menu_id = wx.NewIdRef()
        help_menu.Append(self.update_menu_id, "Güncellemeleri Denetle...")

        self.about_menu_id = wx.NewIdRef()
        help_menu.Append(self.about_menu_id, "Hakkında...\tF1")

        menu_bar.Append(file_menu, "Dosya")
        menu_bar.Append(radio_menu, "Radyo İşlemleri")
        menu_bar.Append(help_menu, "Yardım")
        self.SetMenuBar(menu_bar)

        self.Bind(wx.EVT_MENU, self.on_new_radio, id=self.new_radio_id)
        self.Bind(wx.EVT_MENU, self.on_sleep_timer_menu, id=self.sleep_timer_menu_id)
        self.Bind(wx.EVT_MENU, self.on_minimize_to_tray, id=self.tray_menu_id)
        self.Bind(wx.EVT_MENU, self.on_settings, id=self.settings_menu_id)
        self.Bind(wx.EVT_MENU, self.on_exit, id=self.exit_id)
        self.Bind(wx.EVT_MENU, self.on_search_shortcut, id=self.search_menu_id)
        self.Bind(wx.EVT_MENU, self.on_web_search_shortcut, id=self.web_search_menu_id)
        self.Bind(wx.EVT_MENU, self.on_edit_radio, id=self.edit_radio_id)
        self.Bind(wx.EVT_MENU, self.on_move_radio_shortcut, id=self.move_radio_menu_id)
        self.Bind(wx.EVT_MENU, self.on_delete_radio, id=self.delete_radio_id)
        self.Bind(wx.EVT_MENU, self.on_delete_all_radios, id=self.delete_all_id)
        self.Bind(wx.EVT_MENU, self.on_about, id=self.about_menu_id)
        self.Bind(wx.EVT_MENU, self.on_shortcuts, id=self.shortcuts_menu_id)
        self.Bind(wx.EVT_MENU, self.on_help_guide, id=self.help_guide_menu_id)
        self.Bind(wx.EVT_MENU, self.on_check_updates, id=self.update_menu_id)

    def on_check_updates(self, event=None, automatic=False):
        if self._update_checking:
            return

        self._update_checking = True
        self._update_automatic = automatic
        self._pending_update_result = None
        self._update_cancelled = False

        if automatic:
            threading.Thread(target=self._update_worker, daemon=True).start()
            return

        dialog = wx.Dialog(
            self, title="Güncelleme Denetleyicisi", size=(380, 150)
        )
        self._update_status_label = wx.StaticText(
            dialog, label="Güncellemeler denetleniyor lütfen bekleyin..."
        )
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self._update_status_label, 1, wx.ALL | wx.ALIGN_CENTER, 20)
        dialog.SetSizer(sizer)
        self.Bind(wx.EVT_CLOSE, self._on_update_dialog_close, id=dialog.GetId())
        self._update_dialog = dialog

        threading.Thread(target=self._update_worker, daemon=True).start()

        try:
            dialog.ShowModal()
        finally:
            self._update_dialog = None
            self._update_checking = False
            try:
                dialog.Destroy()
            except Exception:
                pass

        if self._pending_update_result is not None and not self._update_cancelled:
            self._show_update_result(self._pending_update_result)

    def _on_update_dialog_close(self, event):
        self._update_cancelled = True
        event.Skip()

    def _update_worker(self):
        try:
            result = check_for_updates()
        except Exception as error:
            result = {"status": "error", "message": str(error)}
        wx.CallAfter(self._finish_update_check, result)

    def _finish_update_check(self, result):
        if self._update_cancelled:
            self._update_checking = False
            self._update_automatic = False
            return

        if self._update_automatic:
            self._update_checking = False
            self._update_automatic = False
            if result.get("status") == "update":
                self._show_update_result(result)
            return

        self._pending_update_result = result
        if self._update_dialog is not None:
            self._update_dialog.EndModal(wx.ID_OK)

    def _show_update_result(self, result):
        if result.get("status") == "error":
            wx.MessageBox(
                f"Güncelleme denetlenemedi:\n{result.get('message', '')}",
                "Güncelleme Denetleyicisi",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return

        latest = result.get("latest_version", "")
        if result.get("status") == "update":
            page_url = result.get("url") or GITHUB_REPO_URL
            download_url = result.get("download_url")

            if download_url:
                answer = wx.MessageBox(
                    f"Basit Radyo {latest} sürümü mevcut.\n\n"
                    f"Kullandığınız sürüm: {APP_PUBLIC_VERSION}\n\n"
                    "Yeni sürüm şimdi indirilip üzerine kurulsun mu?\n"
                    "Uygulama güncelleme sonrası yeniden başlayacak.",
                    "Güncelleme Denetleyicisi",
                    wx.YES_NO | wx.ICON_INFORMATION,
                    self,
                )
                if answer in (wx.YES, wx.ID_YES):
                    self.start_update_download(download_url, page_url)
            else:
                answer = wx.MessageBox(
                    f"Basit Radyo {latest} sürümü mevcut.\n\n"
                    f"Kullandığınız sürüm: {APP_PUBLIC_VERSION}\n\n"
                    "Güncelleme sayfası açılsın mı?",
                    "Güncelleme Denetleyicisi",
                    wx.YES_NO | wx.ICON_INFORMATION,
                    self,
                )
                if answer in (wx.YES, wx.ID_YES):
                    wx.LaunchDefaultBrowser(page_url)
            return

        wx.MessageBox(
            f"Basit Radyo zaten güncel. Sürüm: {APP_PUBLIC_VERSION}",
            "Güncelleme Denetleyicisi",
            wx.OK | wx.ICON_INFORMATION,
            self,
        )

    def start_update_download(self, url, release_url=None):
        if self._update_downloading:
            return

        self._update_downloading = True
        cancel_event = threading.Event()
        self._update_download_cancel = cancel_event
        self._pending_install = None

        fd, dest_zip_name = tempfile.mkstemp(
            prefix="BasitRadyo-update-", suffix=".zip"
        )
        os.close(fd)
        self._update_zip_path = Path(dest_zip_name)

        dialog = wx.Dialog(
            self, title="Güncelleme İndiriliyor", size=(420, 180)
        )
        label = wx.StaticText(
            dialog,
            label=(
                "Yeni sürüm indiriliyor...\n"
                f"Geçici dosya: {self._update_zip_path}"
            ),
        )
        label.Wrap(380)
        self._update_gauge = wx.Gauge(dialog, range=1000)

        self._update_download_cancel_button = wx.Button(dialog, label="İptal")
        self.Bind(
            wx.EVT_BUTTON,
            self._cancel_update_download,
            id=self._update_download_cancel_button.GetId(),
        )
        self.Bind(wx.EVT_CLOSE, self._on_update_download_close, id=dialog.GetId())

        button_sizer = wx.BoxSizer(wx.HORIZONTAL)
        button_sizer.Add(self._update_download_cancel_button, 0)

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(label, 0, wx.ALL, 16)
        sizer.Add(self._update_gauge, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 16)
        sizer.Add(
            button_sizer,
            0,
            wx.ALIGN_RIGHT | wx.ALL,
            16,
        )
        dialog.SetSizer(sizer)
        self._update_progress_dialog = dialog

        threading.Thread(
            target=self._update_download_worker,
            args=(url, self._update_zip_path, cancel_event),
            daemon=True,
        ).start()

        try:
            dialog.ShowModal()
        finally:
            self._update_progress_dialog = None
            self._update_gauge = None
            self._update_downloading = False
            try:
                dialog.Destroy()
            except Exception:
                pass

        if self._pending_install is not None:
            kind, value = self._pending_install
            self._pending_install = None
            if kind == "success":
                self._install_update_and_restart(value, release_url)
            elif kind == "error":
                wx.MessageBox(
                    f"Güncelleme indirilemedi:\n{value}",
                    "Güncelleme Denetleyicisi",
                    wx.OK | wx.ICON_ERROR,
                    self,
                )

    def _cancel_update_download(self, event=None):
        if self._update_download_cancel is not None:
            self._update_download_cancel.set()

    def _on_update_download_close(self, event):
        self._cancel_update_download()
        event.Skip()

    def _update_download_worker(self, url, dest_zip, cancel_event):
        try:
            staging = download_update_package(
                url,
                dest_zip,
                progress_callback=lambda downloaded, total: wx.CallAfter(
                    self._on_update_download_progress, downloaded, total
                ),
                cancel_event=cancel_event,
            )
            result = ("success", staging)
        except InterruptedError:
            result = ("cancelled", None)
        except Exception as error:
            result = ("error", str(error))

        wx.CallAfter(self._finish_update_download, result)

    def _on_update_download_progress(self, downloaded, total):
        if self._update_gauge is None:
            return
        if total and total > 0:
            value = int(downloaded * 1000 / total)
            self._update_gauge.SetValue(max(0, min(1000, value)))
        else:
            self._update_gauge.Pulse()

    def _finish_update_download(self, result):
        if self._update_progress_dialog is None:
            return

        self._pending_install = result
        try:
            self._update_progress_dialog.EndModal(
                wx.ID_OK if result[0] == "success" else wx.ID_CANCEL
            )
        except Exception:
            pass

    def _install_update_and_restart(self, staging_path, release_url=None):
        staging = Path(staging_path)

        if not getattr(sys, "frozen", False):
            wx.MessageBox(
                "Otomatik güncelleme yalnızca derlenmiş sürümde çalışır.\n"
                "Güncelleme sayfası açılacak.",
                "Güncelleme Denetleyicisi",
                wx.OK | wx.ICON_INFORMATION,
                self,
            )
            if release_url:
                wx.LaunchDefaultBrowser(release_url)
            shutil.rmtree(staging, ignore_errors=True)
            return False

        install_dir = Path(sys.executable).resolve().parent
        required_items = (
            ("Basit_Radyo.exe", staging / "Basit_Radyo.exe", "file"),
            ("bin/bass64", staging / "bin" / "bass64", "directory"),
            ("bin/help", staging / "bin" / "help", "directory"),
        )
        missing_items = []
        for name, path, item_type in required_items:
            valid = path.is_file() if item_type == "file" else path.is_dir()
            if not valid:
                missing_items.append(name)

        if missing_items:
            wx.MessageBox(
                "Güncelleme paketi eksik veya hatalı.\n"
                "Bulunamayan öğeler: " + ", ".join(missing_items),
                "Güncelleme Denetleyicisi",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            shutil.rmtree(staging, ignore_errors=True)
            return False

        log_path = Path(tempfile.gettempdir()) / "BasitRadyo-guncelleme.log"
        script_path = (
            Path(tempfile.gettempdir()) / f"BasitRadyoUpdater-{os.getpid()}.ps1"
        )

        script = r"""$ErrorActionPreference = 'Stop'
$processId = __PID__
$staging = '__STAGING__'
$installDir = '__INSTALL__'
$zipPath = '__ZIP__'
$logPath = '__LOG__'
$backupDir = Join-Path ([System.IO.Path]::GetTempPath()) ('BasitRadyo-backup-' + [guid]::NewGuid().ToString('N'))
$targets = @('Basit_Radyo.exe', 'bin\bass64', 'bin\help')
$entries = @()
$installStarted = $false
$rollbackOk = $true

function Write-UpdateLog {
    param([string]$Message)
    try {
        $line = '[{0}] {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message
        Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
    } catch {}
}

function Show-UpdateMessage {
    param(
        [string]$Message,
        [bool]$IsError = $false
    )
    try {
        Add-Type -AssemblyName System.Windows.Forms
        $icon = [System.Windows.Forms.MessageBoxIcon]::Information
        if ($IsError) {
            $icon = [System.Windows.Forms.MessageBoxIcon]::Error
        }
        [System.Windows.Forms.MessageBox]::Show(
            $Message,
            'Basit Radyo - Güncelleme',
            [System.Windows.Forms.MessageBoxButtons]::OK,
            $icon
        ) | Out-Null
    } catch {
        Write-UpdateLog ('Bildirim penceresi açılamadı: ' + $_.Exception.Message)
    }
}

function Copy-DirectoryContents {
    param(
        [string]$Source,
        [string]$Destination
    )
    if (-not (Test-Path -LiteralPath $Source -PathType Container)) {
        throw ('Kaynak klasör bulunamadı: ' + $Source)
    }
    New-Item -ItemType Directory -Force -Path $Destination | Out-Null
    Get-ChildItem -LiteralPath $Source -Force | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination $Destination -Recurse -Force -ErrorAction Stop
    }
}

try {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $logPath) | Out-Null
    Write-UpdateLog ('Güncelleme başladı. Kurulum klasörü: ' + $installDir)
    Write-UpdateLog ('Paket klasörü: ' + $staging)

    $deadline = (Get-Date).AddSeconds(120)
    $runningProcess = Get-Process -Id $processId -ErrorAction SilentlyContinue
    while ($runningProcess -and (Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 500
        $runningProcess = Get-Process -Id $processId -ErrorAction SilentlyContinue
    }
    if ($runningProcess) {
        throw 'Basit Radyo işlemi kapanmadı. Programı tamamen kapatıp yeniden deneyin.'
    }

    $sourceExe = Join-Path $staging 'Basit_Radyo.exe'
    $sourceBass = Join-Path $staging 'bin\bass64'
    $sourceHelp = Join-Path $staging 'bin\help'

    if (-not (Test-Path -LiteralPath $sourceExe -PathType Leaf)) {
        throw ('Yeni EXE bulunamadı: ' + $sourceExe)
    }
    if (-not (Test-Path -LiteralPath $sourceBass -PathType Container)) {
        throw ('Yeni BASS klasörü bulunamadı: ' + $sourceBass)
    }
    if (-not (Test-Path -LiteralPath $sourceHelp -PathType Container)) {
        throw ('Yeni yardım klasörü bulunamadı: ' + $sourceHelp)
    }

    New-Item -ItemType Directory -Force -Path $backupDir | Out-Null

    foreach ($relative in $targets) {
        $destination = Join-Path $installDir $relative
        $backup = Join-Path $backupDir $relative
        $hadOriginal = Test-Path -LiteralPath $destination
        $entries += [pscustomobject]@{
            Relative = $relative
            HadOriginal = $hadOriginal
        }

        if ($hadOriginal) {
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $backup) | Out-Null
            if (Test-Path -LiteralPath $destination -PathType Container) {
                Copy-DirectoryContents -Source $destination -Destination $backup
            } else {
                Copy-Item -LiteralPath $destination -Destination $backup -Force -ErrorAction Stop
            }
        }
    }

    $installStarted = $true
    Write-UpdateLog 'Eski dosyaların yedeği alındı; yeni dosyalar kopyalanıyor.'

    $destinationExe = Join-Path $installDir 'Basit_Radyo.exe'
    Copy-Item -LiteralPath $sourceExe -Destination $destinationExe -Force -ErrorAction Stop

    $destinationBass = Join-Path $installDir 'bin\bass64'
    if (Test-Path -LiteralPath $destinationBass) {
        Remove-Item -LiteralPath $destinationBass -Recurse -Force -ErrorAction Stop
    }
    Copy-DirectoryContents -Source $sourceBass -Destination $destinationBass

    $destinationHelp = Join-Path $installDir 'bin\help'
    if (Test-Path -LiteralPath $destinationHelp) {
        Remove-Item -LiteralPath $destinationHelp -Recurse -Force -ErrorAction Stop
    }
    Copy-DirectoryContents -Source $sourceHelp -Destination $destinationHelp

    if (-not (Test-Path -LiteralPath $destinationExe -PathType Leaf)) {
        throw 'Yeni EXE kurulum klasöründe bulunamadı.'
    }

    Write-UpdateLog 'Dosyalar başarıyla kopyalandı.'
    Start-Process -FilePath $destinationExe -WorkingDirectory $installDir -ErrorAction Stop
    Write-UpdateLog 'Yeni sürüm başlatıldı.'

    try {
        Remove-Item -LiteralPath $backupDir -Recurse -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
        if ($zipPath -and (Test-Path -LiteralPath $zipPath)) {
            Remove-Item -LiteralPath $zipPath -Force -ErrorAction SilentlyContinue
        }
    } catch {
        Write-UpdateLog ('Geçici dosyalar temizlenemedi: ' + $_.Exception.Message)
    }

    Show-UpdateMessage ('Güncelleme başarıyla kuruldu ve yeni sürüm başlatıldı.' + [Environment]::NewLine + 'Günlük dosyası: ' + $logPath)
} catch {
    $failureMessage = $_.Exception.Message
    Write-UpdateLog ('GÜNCELLEME HATASI: ' + $failureMessage)

    if ($installStarted) {
        Write-UpdateLog 'Önceki dosyalar geri yükleniyor.'
        foreach ($entry in $entries) {
            $destination = Join-Path $installDir $entry.Relative
            $backup = Join-Path $backupDir $entry.Relative
            try {
                if (Test-Path -LiteralPath $destination) {
                    Remove-Item -LiteralPath $destination -Recurse -Force -ErrorAction Stop
                }
                if ($entry.HadOriginal) {
                    if (-not (Test-Path -LiteralPath $backup)) {
                        throw ('Yedek dosya bulunamadı: ' + $backup)
                    }
                    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $destination) | Out-Null
                    if (Test-Path -LiteralPath $backup -PathType Container) {
                        Copy-DirectoryContents -Source $backup -Destination $destination
                    } else {
                        Copy-Item -LiteralPath $backup -Destination $destination -Force -ErrorAction Stop
                    }
                }
            } catch {
                $rollbackOk = $false
                Write-UpdateLog ('GERİ YÜKLEME HATASI (' + $entry.Relative + '): ' + $_.Exception.Message)
            }
        }
    }

    if ($rollbackOk) {
        $message = 'Güncelleme kurulamadı: ' + $failureMessage + [Environment]::NewLine +
                   'Önceki dosyalar korundu veya geri yüklendi.'
        if ($installStarted) {
            try {
                Remove-Item -LiteralPath $backupDir -Recurse -Force -ErrorAction SilentlyContinue
            } catch {}
        }
    } else {
        $message = 'Güncelleme kurulamadı ve eski dosyaların tümü geri yüklenemedi.' + [Environment]::NewLine +
                   'Yedek klasör: ' + $backupDir + [Environment]::NewLine +
                   'Hata: ' + $failureMessage
    }
    $message += [Environment]::NewLine + 'Ayrıntılar: ' + $logPath
    Show-UpdateMessage -Message $message -IsError $true
}

try {
    Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
} catch {}
"""

        def ps_quote(value):
            return str(value).replace("'", "''")

        script = (
            script.replace("__PID__", str(os.getpid()))
            .replace("__STAGING__", ps_quote(staging))
            .replace("__INSTALL__", ps_quote(install_dir))
            .replace(
                "__ZIP__",
                ps_quote(self._update_zip_path) if self._update_zip_path else "",
            )
            .replace("__LOG__", ps_quote(log_path))
        )

        try:
            script_path.write_text(script, encoding="utf-8-sig")
            subprocess.Popen(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script_path),
                ],
                creationflags=subprocess.DETACHED_PROCESS
                | subprocess.CREATE_NO_WINDOW,
                close_fds=True,
            )
        except Exception as error:
            wx.MessageBox(
                f"Güncelleme işlemi başlatılamadı:\n{error}\n\n"
                f"Günlük dosyası: {log_path}",
                "Güncelleme Denetleyicisi",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return False

        self.Close()
        return True

    def on_help_guide(self, event=None):
        now = time.monotonic()
        if now - self._last_help_opened < 1:
            return
        self._last_help_opened = now

        if not HELP_PATH.exists():
            wx.MessageBox(
                f"Kullanım kılavuzu bulunamadı:\n{HELP_PATH}",
                "Yardım",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return

        if not wx.LaunchDefaultBrowser(HELP_PATH.as_uri()):
            wx.MessageBox(
                f"Kullanım kılavuzu açılamadı:\n{HELP_PATH}",
                "Yardım",
                wx.OK | wx.ICON_ERROR,
                self,
            )

    def on_shortcuts(self, event=None):
        if self._shortcuts_dialog_open:
            return
        self._shortcuts_dialog_open = True
        try:
            dialog = KlavyeKisayollariDialog(self)
            try:
                dialog.ShowModal()
            finally:
                dialog.Destroy()
        finally:
            self._shortcuts_dialog_open = False

    def on_about(self, event=None):
        if self._about_dialog_open:
            return
        self._about_dialog_open = True
        try:
            dialog = HakkindaDialog(self)
            try:
                dialog.ShowModal()
            finally:
                dialog.Destroy()
        finally:
            self._about_dialog_open = False

    def on_exit(self, event):
        self.Close()

    def on_minimize_to_tray(self, event):
        self.minimize_to_tray()

    def minimize_to_tray(self):
        if self.tray_icon is None:
            self.tray_icon = SistemTepsisiSimgesi(self)

        icon = wx.ArtProvider.GetIcon(
            wx.ART_INFORMATION, wx.ART_OTHER, wx.Size(16, 16)
        )
        if icon.IsOk():
            self._tray_icon_image = icon
            self.tray_icon.SetIcon(icon, self._get_now_playing_title())

        self.Hide()

    def restore_from_tray(self):
        if self.tray_icon is not None:
            self.tray_icon.RemoveIcon()
            self.tray_icon.Destroy()
            self.tray_icon = None
            self._tray_icon_image = None

        self.Show(True)
        self.Raise()

    def on_close(self, event):
        self.save_settings()
        self.shutdown_bass()
        if self.tray_icon is not None:
            self.tray_icon.RemoveIcon()
            self.tray_icon.Destroy()
            self.tray_icon = None
        event.Skip()

    def on_settings(self, event):
        dialog = AyarlarDialog(self)
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()

    def on_new_radio(self, event):
        dialog = YeniRadyoEkleDialog(self)
        radio_name = None
        stream_url = None
        try:
            if dialog.ShowModal() == wx.ID_OK:
                radio_name = dialog.get_radio_name()
                stream_url = dialog.get_stream_url()
        finally:
            dialog.Destroy()

        if radio_name is not None:
            self.add_radio(radio_name, stream_url)

        if self.IsShown() and not self.IsIconized():
            self.list_ctrl.SetFocus()

    def on_sleep_timer_menu(self, event):
        dialog = UykuZamanlayiciDialog(self, self.sleep_timer_target)
        try:
            if dialog.ShowModal() == wx.ID_OK:
                if dialog.action == "start" and dialog.target_time is not None:
                    self.set_sleep_timer(dialog.target_time)
                elif dialog.action == "cancel":
                    self.cancel_sleep_timer()
        finally:
            dialog.Destroy()

    def set_sleep_timer(self, target):
        delay_ms = max(1, int((target - datetime.now()).total_seconds() * 1000))
        self.sleep_timer_target = target
        self.sleep_timer.Start(delay_ms, True)
        return target

    def cancel_sleep_timer(self):
        if self.sleep_timer.IsRunning():
            self.sleep_timer.Stop()
        self.sleep_timer_target = None

    def on_sleep_timer(self, event):
        self.sleep_timer_target = None
        self.Close()

    def on_edit_radio(self, event=None):
        if self._edit_dialog_open:
            return

        index = self.get_selected_index()
        self._edit_dialog_open = True
        try:
            if index < 0 or index >= len(self.radios):
                wx.MessageBox(
                    "Önce düzenlemek istediğiniz radyoyu seçin.",
                    "Radyo Seçilmedi",
                    wx.OK | wx.ICON_WARNING,
                    self,
                )
                return

            radio = self.radios[index]
            dialog = YeniRadyoEkleDialog(
                self,
                title="Radyoyu Düzenle",
                radio_name=radio["name"],
                stream_url=radio["url"],
            )
            try:
                if dialog.ShowModal() == wx.ID_OK:
                    self.edit_radio_at(
                        index,
                        dialog.get_radio_name(),
                        dialog.get_stream_url(),
                    )
            finally:
                dialog.Destroy()
        finally:
            self._edit_dialog_open = False

    def edit_radio_at(self, index, radio_name, stream_url):
        radio = self.radios[index]
        was_last_played = self._is_last_played(radio)
        radio["name"] = radio_name
        radio["url"] = stream_url
        if was_last_played:
            self.last_played_name = radio_name
            self.last_played_url = stream_url

        if index == self.current_index and self.current_stream and self.bass:
            self.bass.BASS_StreamFree(self.current_stream)
            self.current_stream = 0
            self.current_index = -1

        if self.sort_criterion != "custom":
            self.sort_radios_by(self.sort_criterion)
        self.refresh_list()
        self.save_playlist()
        if was_last_played:
            self.save_settings()
        self._update_now_playing_display()
        return next(i for i, item in enumerate(self.radios) if item is radio)

    def on_delete_radio(self, event=None):
        if self._delete_dialog_open:
            return

        index = self.get_selected_index()
        self._delete_dialog_open = True
        try:
            if index < 0 or index >= len(self.radios):
                wx.MessageBox(
                    "Önce silmek istediğiniz radyoyu seçin.",
                    "Radyo Seçilmedi",
                    wx.OK | wx.ICON_WARNING,
                    self,
                )
                return

            result = wx.MessageBox(
                f'"{self.radios[index]["name"]}" radyosu silinsin mi?',
                "Radyoyu Sil",
                wx.YES_NO | wx.ICON_WARNING,
                self,
            )
            if result in (wx.YES, wx.ID_YES):
                self.delete_radio_at(index)
        finally:
            self._delete_dialog_open = False

    def delete_radio_at(self, index):
        was_last_played = self._is_last_played(self.radios[index])

        if index == self.current_index:
            if self.current_stream and self.bass:
                self.bass.BASS_StreamFree(self.current_stream)
            self.current_stream = 0
            self.current_index = -1
        elif index < self.current_index:
            self.current_index -= 1

        del self.radios[index]
        self.refresh_list()
        self.save_playlist()
        if was_last_played:
            self.last_played_name = ""
            self.last_played_url = ""
            self.save_settings()
        self._update_now_playing_display()
        return index

    def on_delete_all_radios(self, event=None):
        if self._delete_dialog_open:
            return

        self._delete_dialog_open = True
        try:
            if not self.radios:
                wx.MessageBox(
                    "Silinecek radyo bulunmuyor.",
                    "Radyo Yok",
                    wx.OK | wx.ICON_WARNING,
                    self,
                )
                return

            result = wx.MessageBox(
                f"Tüm radyolar ({len(self.radios)}) silinsin mi?\n"
                "Bu işlem geri alınamaz.",
                "Tüm Radyoları Sil",
                wx.YES_NO | wx.ICON_WARNING,
                self,
            )
            if result in (wx.YES, wx.ID_YES):
                self.delete_all_radios()
        finally:
            self._delete_dialog_open = False

    def delete_all_radios(self):
        if self.current_stream and self.bass:
            self.bass.BASS_StreamFree(self.current_stream)
        self.current_stream = 0
        self.current_index = -1

        self.radios.clear()
        self.last_played_name = ""
        self.last_played_url = ""
        self.refresh_list()
        self.save_playlist()
        self.save_settings()
        self._update_now_playing_display()

    def _radio_sort_key(self, radio):
        if self.sort_criterion.startswith("url"):
            return (radio["url"].casefold(), radio_name_sort_key(radio["name"]))
        return (radio_name_sort_key(radio["name"]), radio["url"].casefold())

    def _find_radio_index(self, radio_object):
        for index, radio in enumerate(self.radios):
            if radio is radio_object:
                return index
        return -1

    def _finish_reorder(self, current_radio, selected_radio):
        if current_radio is not None:
            self.current_index = self._find_radio_index(current_radio)

        self.refresh_list()

        if selected_radio is not None:
            selected_index = self._find_radio_index(selected_radio)
            if selected_index >= 0:
                self.select_radio(selected_index)

        self.save_playlist()
        self.save_settings()

    def _capture_current_and_selected(self):
        current_radio = None
        if 0 <= self.current_index < len(self.radios):
            current_radio = self.radios[self.current_index]

        selected_radio = None
        selected_index = self.get_selected_index()
        if 0 <= selected_index < len(self.radios):
            selected_radio = self.radios[selected_index]

        return current_radio, selected_radio

    def sort_radios_by(self, criterion):
        if criterion not in SORT_CRITERIA or criterion == "custom":
            return False

        current_radio, selected_radio = self._capture_current_and_selected()
        self.sort_criterion = criterion
        self.radios.sort(
            key=self._radio_sort_key,
            reverse=criterion.endswith("_desc"),
        )
        self.manual_order = criterion != DEFAULT_SORT_CRITERION
        self._finish_reorder(current_radio, selected_radio)
        return True

    def sort_radios(self):
        return self.sort_radios_by(DEFAULT_SORT_CRITERION)

    def reverse_radios(self):
        if len(self.radios) < 2:
            return False

        current_radio, selected_radio = self._capture_current_and_selected()
        self.radios.reverse()
        self.sort_criterion = "custom"
        self.manual_order = True
        self._finish_reorder(current_radio, selected_radio)
        return True

    def shuffle_radios(self):
        if len(self.radios) < 2:
            return False

        current_radio, selected_radio = self._capture_current_and_selected()
        random.shuffle(self.radios)
        self.sort_criterion = "custom"
        self.manual_order = True
        self._finish_reorder(current_radio, selected_radio)
        return True

    def find_radio_by_url(self, stream_url):
        normalized = normalize_stream_url(stream_url)
        for radio in self.radios:
            if normalize_stream_url(radio["url"]) == normalized:
                return radio
        return None

    def add_radio(
        self,
        radio_name,
        stream_url,
        save=True,
        insert_sorted=True,
        warn_duplicate=True,
        warning_parent=None,
    ):
        if warn_duplicate:
            existing = self.find_radio_by_url(stream_url)
            if existing is not None:
                result = wx.MessageBox(
                    "Bu akış adresi zaten kayıtlı:\n\n"
                    f'"{existing["name"]}" adıyla kayıtlı.\n\n'
                    f'"{radio_name}" adıyla yine de eklensin mi?',
                    "Kayıtlı Akış",
                    wx.YES_NO | wx.ICON_WARNING,
                    warning_parent or self,
                )
                if result not in (wx.YES, wx.ID_YES):
                    return -1

        radio = {"name": radio_name, "url": stream_url}

        current_radio = None
        if 0 <= self.current_index < len(self.radios):
            current_radio = self.radios[self.current_index]

        selected_radio = None
        selected_index = self.get_selected_index()
        if 0 <= selected_index < len(self.radios):
            selected_radio = self.radios[selected_index]

        if insert_sorted and self.sort_criterion != "custom":
            new_key = self._radio_sort_key(radio)
            if self.sort_criterion.endswith("_desc"):
                index = sum(
                    1
                    for item in self.radios
                    if self._radio_sort_key(item) >= new_key
                )
            else:
                index = sum(
                    1
                    for item in self.radios
                    if self._radio_sort_key(item) <= new_key
                )
            self.radios.insert(index, radio)
        else:
            self.radios.append(radio)
            index = len(self.radios) - 1

        if current_radio is not None:
            for new_index, item in enumerate(self.radios):
                if item is current_radio:
                    self.current_index = new_index
                    break

        self.refresh_list()
        if selected_radio is not None:
            for new_index, item in enumerate(self.radios):
                if item is selected_radio:
                    self.select_radio(new_index)
                    break
        if save:
            self.save_playlist()
        return index

    @staticmethod
    def parse_m3u_text(text):
        radios = []
        pending_name = None
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("#EXTINF"):
                if "," in line:
                    pending_name = line.split(",", 1)[1].strip()
                continue
            if line.startswith("#"):
                continue

            radios.append({"name": pending_name or line, "url": line})
            pending_name = None
        return radios

    def load_playlist(self):
        if not self.playlist_path.exists():
            return

        try:
            text = self.playlist_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return

        for radio_data in self.parse_m3u_text(text):
            self.add_radio(
                radio_data["name"],
                radio_data["url"],
                save=False,
                insert_sorted=not self.manual_order,
                warn_duplicate=False,
            )

    def save_playlist(self):
        lines = ["#EXTM3U"]
        for radio in self.radios:
            lines.append(f"#EXTINF:-1,{radio['name']}")
            lines.append(radio["url"])

        try:
            self.playlist_path.parent.mkdir(parents=True, exist_ok=True)
            self.playlist_path.write_text(
                "\n".join(lines) + "\n", encoding="utf-8"
            )
        except OSError as error:
            wx.MessageBox(
                f"Playlist kaydedilemedi:\n{error}",
                "Hata",
                wx.OK | wx.ICON_ERROR,
                self,
            )

    def _find_new_shared_radios(self, shared_radios):
        existing_keys = {
            normalize_stream_url(radio["url"]) for radio in self.radios
        }
        added = []
        for radio in shared_radios:
            if not radio.get("url"):
                continue
            key = normalize_stream_url(radio["url"])
            if key in existing_keys:
                continue
            existing_keys.add(key)
            added.append({"name": radio["name"], "url": radio["url"]})
        return added

    def merge_shared_playlist(self, shared_radios):
        added = self._find_new_shared_radios(shared_radios)

        if not added:
            return 0

        current_radio, selected_radio = self._capture_current_and_selected()
        self.radios.extend(added)

        if self.sort_criterion != "custom":
            self.radios.sort(
                key=self._radio_sort_key,
                reverse=self.sort_criterion.endswith("_desc"),
            )

        if current_radio is not None:
            self.current_index = self._find_radio_index(current_radio)

        self.refresh_list()
        if selected_radio is not None:
            selected_index = self._find_radio_index(selected_radio)
            if selected_index >= 0:
                self.select_radio(selected_index)

        self.save_playlist()
        return len(added)

    def sync_shared_playlist(self):
        if not self.sync_playlist or self._sync_in_progress:
            return

        self._sync_in_progress = True
        threading.Thread(target=self._sync_playlist_worker, daemon=True).start()

    def _sync_playlist_worker(self):
        try:
            request = urllib.request.Request(
                SHARED_PLAYLIST_URL,
                headers={"User-Agent": "BasitRadyo/1.0"},
            )
            with urllib.request.urlopen(request, timeout=15) as response:
                text = response.read().decode("utf-8", errors="replace")
        except Exception:
            text = None

        wx.CallAfter(self._finish_sync_shared_playlist, text)

    def _finish_sync_shared_playlist(self, text):
        self._sync_in_progress = False
        if not self.sync_playlist or text is None:
            return

        central_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        shared_radios = self.parse_m3u_text(text)
        new_radios = self._find_new_shared_radios(shared_radios)

        if not new_radios:
            if central_hash != self.last_sync_hash:
                self.last_sync_hash = central_hash
                self.save_settings()
            return

        if central_hash == self.last_sync_hash:
            return

        preview_names = [radio["name"] for radio in new_radios[:10]]
        preview_text = "\n".join(f"- {name}" for name in preview_names)
        if len(new_radios) > 10:
            preview_text += f"\n... ve {len(new_radios) - 10} radyo daha"

        answer = wx.MessageBox(
            f"Güncel merkezi playlistte {len(new_radios)} yeni radyo bulundu:\n\n"
            f"{preview_text}\n\n"
            "Yalnızca yeni radyolar eklenecek; listenizdeki mevcut "
            "radyolar silinmeyecek ve değişmeyecektir.\n\n"
            "Yeni radyolar eklensin mi?",
            "Playlist Senkronu",
            wx.YES_NO | wx.ICON_INFORMATION,
            self,
        )

        self.last_sync_hash = central_hash
        if answer in (wx.YES, wx.ID_YES):
            self.merge_shared_playlist(shared_radios)
        self.save_settings()

    def load_settings(self):
        if not self.settings_path.exists():
            return

        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read(self.settings_path, encoding="utf-8")
        except (OSError, configparser.Error):
            return

        try:
            volume = parser.getint("Genel", "volume", fallback=self.volume)
            self.volume = max(0, min(100, volume))
        except (TypeError, ValueError):
            pass

        try:
            self.manual_order = parser.getboolean(
                "Genel", "manual_order", fallback=False
            )
        except (TypeError, ValueError):
            pass

        try:
            self.check_updates_on_startup = parser.getboolean(
                "Genel",
                "check_updates_on_startup",
                fallback=self.check_updates_on_startup,
            )
        except (TypeError, ValueError):
            pass

        try:
            self.play_last_on_startup = parser.getboolean(
                "Genel",
                "play_last_on_startup",
                fallback=self.play_last_on_startup,
            )
        except (TypeError, ValueError):
            pass

        try:
            self.show_now_playing_metadata = parser.getboolean(
                "Genel",
                "show_now_playing_metadata",
                fallback=self.show_now_playing_metadata,
            )
        except (TypeError, ValueError):
            pass

        try:
            self.sync_playlist = parser.getboolean(
                "Genel",
                "sync_playlist",
                fallback=self.sync_playlist,
            )
        except (TypeError, ValueError):
            pass

        self.last_sync_hash = parser.get(
            "Genel", "last_sync_hash", fallback=""
        )

        self.last_played_name = parser.get(
            "Genel", "last_played_name", fallback=""
        )
        self.last_played_url = parser.get(
            "Genel", "last_played_url", fallback=""
        )

        saved_criterion = parser.get(
            "Genel", "sort_criterion", fallback=None
        )
        if saved_criterion in SORT_CRITERIA:
            self.sort_criterion = saved_criterion
        elif self.manual_order:
            self.sort_criterion = "custom"

        visible_text = parser.get("WebAra", "columns_visible", fallback="").strip()
        if len(visible_text) == 4 and all(char in "01" for char in visible_text):
            self.web_column_visible = [char == "1" for char in visible_text]

        widths_text = parser.get("WebAra", "column_widths", fallback="").strip()
        if widths_text:
            try:
                widths = [int(part.strip()) for part in widths_text.split(",")]
                if len(widths) == 4:
                    self.web_column_widths = [
                        width if width > 0 else default
                        for width, default in zip(widths, self.web_column_widths)
                    ]
            except ValueError:
                pass

    def save_settings(self):
        parser = configparser.ConfigParser(interpolation=None)
        parser["Genel"] = {
            "volume": str(self.volume),
            "manual_order": str(self.manual_order).lower(),
            "check_updates_on_startup": str(
                self.check_updates_on_startup
            ).lower(),
            "play_last_on_startup": str(self.play_last_on_startup).lower(),
            "show_now_playing_metadata": str(
                self.show_now_playing_metadata
            ).lower(),
            "sync_playlist": str(self.sync_playlist).lower(),
            "last_sync_hash": self.last_sync_hash,
            "last_played_name": self.last_played_name,
            "last_played_url": self.last_played_url,
            "sort_criterion": self.sort_criterion,
        }
        parser["WebAra"] = {
            "columns_visible": "".join(
                "1" if visible else "0" for visible in self.web_column_visible
            ),
            "column_widths": ",".join(
                str(int(width)) for width in self.web_column_widths
            ),
        }

        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            with self.settings_path.open("w", encoding="utf-8") as settings_file:
                parser.write(settings_file)
        except OSError as error:
            wx.MessageBox(
                f"Ayarlar kaydedilemedi:\n{error}",
                "Hata",
                wx.OK | wx.ICON_ERROR,
                self,
            )

    def on_list_key_down(self, event):
        key_code = event.GetKeyCode()
        if event.ControlDown() and key_code == ord("F"):
            self.open_search_dialog()
        elif event.ControlDown() and key_code == ord("M"):
            self.open_move_radio_dialog()
        elif key_code == wx.WXK_F4:
            self.open_web_search_dialog()
        elif key_code == wx.WXK_F1:
            if event.ControlDown() and event.ShiftDown():
                self.on_help_guide(event)
            elif event.ShiftDown():
                self.on_shortcuts(event)
            else:
                self.on_about(event)
        elif key_code == wx.WXK_SPACE:
            self.toggle_play_pause()
        elif key_code == wx.WXK_F2:
            self.on_edit_radio(event)
        elif key_code == wx.WXK_DELETE:
            if event.ShiftDown():
                self.on_delete_all_radios(event)
            else:
                self.on_delete_radio(event)
        elif key_code == wx.WXK_RIGHT:
            self.adjust_volume(VOLUME_STEP)
        elif key_code == wx.WXK_LEFT:
            self.adjust_volume(-VOLUME_STEP)
        else:
            event.Skip()

    def on_search_shortcut(self, event):
        self.open_search_dialog()

    def open_search_dialog(self):
        if self._search_dialog_open:
            return
        self._search_dialog_open = True
        try:
            dialog = AramaDialog(self, self.search_query, self.apply_search_query)
            try:
                if dialog.ShowModal() == wx.ID_OK and self.visible_radio_indices:
                    self.select_radio(self.visible_radio_indices[0])
                    self.list_ctrl.SetFocus()
            finally:
                dialog.Destroy()
        finally:
            self._search_dialog_open = False

    def on_web_search_shortcut(self, event):
        self.open_web_search_dialog()

    def open_web_search_dialog(self):
        if self._web_search_dialog_open:
            return
        self._web_search_dialog_open = True
        try:
            dialog = WebdeAraDialog(self)
            try:
                dialog.ShowModal()
            finally:
                dialog.Destroy()
        finally:
            self._web_search_dialog_open = False

    def on_move_radio_shortcut(self, event):
        self.open_move_radio_dialog()

    def open_move_radio_dialog(self):
        if self._move_dialog_open:
            return

        index = self.get_selected_index()
        self._move_dialog_open = True
        try:
            if index < 0 or index >= len(self.radios):
                wx.MessageBox(
                    "Önce taşımak istediğiniz radyoyu seçin.",
                    "Radyo Seçilmedi",
                    wx.OK | wx.ICON_WARNING,
                    self,
                )
                return

            dialog = RadyoyuTasiDialog(
                self,
                self.radios[index]["name"],
                index,
                len(self.radios),
            )
            try:
                if dialog.ShowModal() == wx.ID_OK and dialog.target_index is not None:
                    self.move_radio_to(index, dialog.target_index)
            finally:
                dialog.Destroy()
        finally:
            self._move_dialog_open = False

    def move_radio_to(self, index, target_index):
        if index < 0 or index >= len(self.radios) or len(self.radios) < 2:
            return index

        target = max(0, min(len(self.radios) - 1, target_index))
        if target == index:
            return index

        current_radio = None
        if 0 <= self.current_index < len(self.radios):
            current_radio = self.radios[self.current_index]

        radio = self.radios.pop(index)
        self.radios.insert(target, radio)

        if current_radio is not None:
            for new_index, item in enumerate(self.radios):
                if item is current_radio:
                    self.current_index = new_index
                    break

        self.manual_order = True
        self.sort_criterion = "custom"
        self.refresh_list()
        self.select_radio(target)
        self.save_playlist()
        self.save_settings()
        return target

    def apply_search_query(self, text):
        self.search_query = text
        self.refresh_list()

    def get_search_query(self):
        return self.search_query.strip().casefold()

    def refresh_list(self):
        selected_radio = self.get_selected_index()
        query = self.get_search_query()

        self.visible_radio_indices = [
            index
            for index, radio in enumerate(self.radios)
            if not query or query in radio["name"].casefold()
        ]

        self.list_ctrl.DeleteAllItems()
        for row, radio_index in enumerate(self.visible_radio_indices):
            self.list_ctrl.InsertItem(row, self._get_display_radio_name(radio_index))
            self.list_ctrl.SetItem(row, 1, self.get_radio_status_text(radio_index))

        if selected_radio in self.visible_radio_indices:
            self.select_visible_row(self.visible_radio_indices.index(selected_radio))

    def get_radio_status_text(self, radio_index):
        if (
            radio_index != self.current_index
            or not self.current_stream
            or self.bass is None
        ):
            return ""

        active = self.bass.BASS_ChannelIsActive(self.current_stream)
        if active in (1, 2):
            return "Çalıyor"
        if active == 3:
            return "Duraklatıldı"
        return ""

    def get_visible_row(self, radio_index):
        try:
            return self.visible_radio_indices.index(radio_index)
        except ValueError:
            return -1

    def get_radio_index_from_row(self, row):
        if 0 <= row < len(self.visible_radio_indices):
            return self.visible_radio_indices[row]
        return -1

    def select_visible_row(self, row):
        mask = wx.LIST_STATE_SELECTED | wx.LIST_STATE_FOCUSED
        for item in range(self.list_ctrl.GetItemCount()):
            self.list_ctrl.SetItemState(item, 0, mask)
        self.list_ctrl.SetItemState(row, mask, mask)

    def select_radio(self, radio_index):
        row = self.get_visible_row(radio_index)
        if row < 0:
            return False
        self.select_visible_row(row)
        return True

    def is_playing(self, index):
        return (
            self.bass is not None
            and bool(self.current_stream)
            and index == self.current_index
            and self.bass.BASS_ChannelIsActive(self.current_stream) in (1, 2)
        )

    def get_play_pause_label(self, index):
        return "Duraklat" if self.is_playing(index) else "Oynat"

    def create_list_context_menu(self, selected):
        menu = wx.Menu()

        self._context_play_id = wx.NewIdRef()
        menu.Append(self._context_play_id, self.get_play_pause_label(selected))
        self.Bind(wx.EVT_MENU, self.on_context_play_pause, id=self._context_play_id)

        menu.AppendSeparator()

        self._context_move_up_id = wx.NewIdRef()
        move_up_item = menu.Append(self._context_move_up_id, "Yukarı Taşı")
        self.Bind(wx.EVT_MENU, self.on_context_move_up, id=self._context_move_up_id)
        if selected <= 0:
            menu.Enable(move_up_item.GetId(), False)

        self._context_move_down_id = wx.NewIdRef()
        move_down_item = menu.Append(self._context_move_down_id, "Aşağı Taşı")
        self.Bind(
            wx.EVT_MENU, self.on_context_move_down, id=self._context_move_down_id
        )
        if selected >= len(self.radios) - 1:
            menu.Enable(move_down_item.GetId(), False)

        menu.AppendSeparator()

        submenu = wx.Menu()
        self._sort_criterion_ids = {}
        sort_options = [
            ("name_asc", "Ada Göre (A-Z)"),
            ("name_desc", "Ada Göre (Z-A)"),
            ("url_asc", "URL'ye Göre (A-Z)"),
            ("url_desc", "URL'ye Göre (Z-A)"),
        ]
        for criterion, label in sort_options:
            item = submenu.AppendRadioItem(wx.NewIdRef(), label)
            item.Check(self.sort_criterion == criterion)
            self._sort_criterion_ids[item.GetId()] = criterion
            self.Bind(wx.EVT_MENU, self.on_sort_criterion, id=item.GetId())

        submenu.AppendSeparator()

        self._context_reverse_id = wx.NewIdRef()
        submenu.Append(self._context_reverse_id, "Listeyi Ters Çevir")
        self.Bind(wx.EVT_MENU, self.on_reverse_list, id=self._context_reverse_id)

        self._context_shuffle_id = wx.NewIdRef()
        submenu.Append(self._context_shuffle_id, "Karıştır")
        self.Bind(wx.EVT_MENU, self.on_shuffle_radios, id=self._context_shuffle_id)

        menu.AppendSubMenu(submenu, "Sıralama Ölçütü")

        return menu

    def on_list_context_menu(self, event):
        position = event.GetPosition()
        menu_pos = wx.DefaultPosition

        if position.x >= 0 and position.y >= 0:
            menu_pos = self.list_ctrl.ScreenToClient(position)
            index = self.list_ctrl.HitTest(menu_pos)[0]
            if index != wx.NOT_FOUND:
                self.select_visible_row(index)

        selected = self.get_selected_index()
        if selected < 0:
            return

        menu = self.create_list_context_menu(selected)
        self.list_ctrl.PopupMenu(menu, menu_pos)
        menu.Destroy()

    def on_context_play_pause(self, event):
        self.toggle_play_pause()

    def on_context_move_up(self, event):
        index = self.get_selected_index()
        if index > 0:
            self.move_radio_to(index, index - 1)

    def on_context_move_down(self, event):
        index = self.get_selected_index()
        if 0 <= index < len(self.radios) - 1:
            self.move_radio_to(index, index + 1)

    def on_sort_criterion(self, event):
        criterion = self._sort_criterion_ids.get(event.GetId())
        if criterion:
            self.sort_radios_by(criterion)

    def on_reverse_list(self, event):
        self.reverse_radios()

    def on_shuffle_radios(self, event):
        self.shuffle_radios()

    def get_selected_index(self):
        row = self.list_ctrl.GetNextItem(
            -1, wx.LIST_NEXT_ALL, wx.LIST_STATE_SELECTED
        )
        return self.get_radio_index_from_row(row)

    def set_status(self, radio_index, text):
        row = self.get_visible_row(radio_index)
        if row >= 0:
            self.list_ctrl.SetItem(row, 1, text)

    def clear_statuses(self):
        for index in range(self.list_ctrl.GetItemCount()):
            self.list_ctrl.SetItem(index, 1, "")

    def adjust_volume(self, delta):
        self.volume = max(0, min(100, self.volume + delta))
        if self.bass is not None and self.current_stream:
            self.bass.BASS_ChannelSetAttribute(
                self.current_stream,
                BASS_ATTRIB_VOL,
                self.volume / 100.0,
            )
        self.save_settings()
        return self.volume

    def ensure_bass(self):
        if self.bass is not None:
            return True

        if not BASS_DLL_PATH.exists():
            wx.MessageBox(
                f"BASS DLL bulunamadı:\n{BASS_DLL_PATH}",
                "Hata",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return False

        try:
            bass = ctypes.WinDLL(str(BASS_DLL_PATH))
        except OSError as error:
            wx.MessageBox(
                f"BASS DLL yüklenemedi:\n{error}",
                "Hata",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return False

        bass.BASS_Init.argtypes = [
            ctypes.c_int,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        bass.BASS_Init.restype = ctypes.c_int
        bass.BASS_Free.argtypes = []
        bass.BASS_Free.restype = ctypes.c_int
        bass.BASS_ErrorGetCode.argtypes = []
        bass.BASS_ErrorGetCode.restype = ctypes.c_uint32
        bass.BASS_PluginLoad.argtypes = [ctypes.c_char_p, ctypes.c_uint32]
        bass.BASS_PluginLoad.restype = ctypes.c_uint32
        bass.BASS_StreamCreateURL.argtypes = [
            ctypes.c_char_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        bass.BASS_StreamCreateURL.restype = ctypes.c_uint32
        bass.BASS_StreamFree.argtypes = [ctypes.c_uint32]
        bass.BASS_StreamFree.restype = ctypes.c_int
        bass.BASS_ChannelPlay.argtypes = [ctypes.c_uint32, ctypes.c_int]
        bass.BASS_ChannelPlay.restype = ctypes.c_int
        bass.BASS_ChannelPause.argtypes = [ctypes.c_uint32]
        bass.BASS_ChannelPause.restype = ctypes.c_int
        bass.BASS_ChannelIsActive.argtypes = [ctypes.c_uint32]
        bass.BASS_ChannelIsActive.restype = ctypes.c_uint32
        bass.BASS_ChannelSetAttribute.argtypes = [
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_float,
        ]
        bass.BASS_ChannelSetAttribute.restype = ctypes.c_int
        bass.BASS_ChannelGetAttribute.argtypes = [
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_float),
        ]
        bass.BASS_ChannelGetAttribute.restype = ctypes.c_int
        bass.BASS_ChannelGetTags.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        bass.BASS_ChannelGetTags.restype = ctypes.c_char_p
        bass.BASS_ChannelSetSync.argtypes = [
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_uint64,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        bass.BASS_ChannelSetSync.restype = ctypes.c_uint32
        bass.BASS_SetConfig.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        bass.BASS_SetConfig.restype = ctypes.c_uint32

        if not bass.BASS_Init(-1, 44100, 0, None, None):
            wx.MessageBox(
                "Ses aygıtı başlatılamadı.\n"
                f"Hata kodu: {bass.BASS_ErrorGetCode()}",
                "Hata",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return False

        self.bass = bass
        self.bass.BASS_SetConfig(BASS_CONFIG_NET_META, 1)

        for dll_path in sorted(BASS64_DIR.glob("*.dll")):
            if dll_path.name.lower() != "bass.dll":
                self.bass.BASS_PluginLoad(str(dll_path).encode("utf-8"), 0)

        return True

    def toggle_play_pause(self):
        index = self.get_selected_index()
        if index < 0 or index >= len(self.radios):
            return

        if not self.ensure_bass():
            return

        if index == self.current_index and self.current_stream:
            active = self.bass.BASS_ChannelIsActive(self.current_stream)
            if active == 3:  # BASS_ACTIVE_PAUSED: devam et
                if self.bass.BASS_ChannelPlay(self.current_stream, False):
                    self.set_status(index, "Çalıyor")
                    self._update_now_playing_display()
                return
            if active in (1, 2):  # BASS_ACTIVE_PLAYING / BASS_ACTIVE_STALLED
                if self.bass.BASS_ChannelPause(self.current_stream):
                    self.set_status(index, "Duraklatıldı")
                    self._update_now_playing_display()
                return

        self.play_index(index)

    def _is_last_played(self, radio):
        return (
            bool(self.last_played_url)
            and radio["name"] == self.last_played_name
            and radio["url"] == self.last_played_url
        )

    def _record_last_played(self, index):
        radio = self.radios[index]
        self.last_played_name = radio["name"]
        self.last_played_url = radio["url"]
        self.save_settings()

    def _get_stream_metadata(self, stream=None):
        if stream is None:
            stream = self.current_stream
        if self.bass is None or not stream:
            return ""

        try:
            raw = self.bass.BASS_ChannelGetTags(stream, BASS_TAG_META)
        except Exception:
            return ""
        if not raw:
            return ""

        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("cp1254", errors="replace")

        match = re.search(
            r"StreamTitle='((?:[^']|'')*)'", text, flags=re.IGNORECASE
        )
        if not match:
            return ""
        return match.group(1).replace("''", "'").strip()

    def _setup_metadata_sync(self, stream):
        if self.bass is None or not stream:
            return
        try:
            callback = SYNCPROC(self._on_meta_sync)
            self._meta_sync_callback = callback
            self.bass.BASS_ChannelSetSync(
                stream, BASS_SYNC_META, 0, callback, None
            )
        except Exception:
            pass

    def _on_meta_sync(self, handle, channel, data, user):
        wx.CallAfter(self._update_now_playing_display)

    def _get_now_playing_text(self):
        if (
            not self.show_now_playing_metadata
            or self.bass is None
            or not self.current_stream
            or not (0 <= self.current_index < len(self.radios))
        ):
            return ""

        active = self.bass.BASS_ChannelIsActive(self.current_stream)
        if active == 0:
            return ""

        text = self._get_stream_metadata(self.current_stream) or self.radios[
            self.current_index
        ]["name"]
        if text and active == 3:
            text = f"{text} (Duraklatıldı)"
        return text

    def _get_display_radio_name(self, radio_index):
        radio = self.radios[radio_index]
        if (
            not self.show_now_playing_metadata
            or self.bass is None
            or not self.current_stream
            or radio_index != self.current_index
        ):
            return radio["name"]

        active = self.bass.BASS_ChannelIsActive(self.current_stream)
        if active == 0:
            return radio["name"]

        metadata = self._get_stream_metadata(self.current_stream)
        if not metadata:
            return radio["name"]

        if active == 3:
            return f"{metadata} (Duraklatıldı)"
        return metadata

    def _get_now_playing_title(self):
        text = self._get_now_playing_text()
        return f"{APP_NAME} - {text}" if text else APP_NAME

    def _update_now_playing_display(self):
        title = self._get_now_playing_title()
        if self.GetTitle() != title:
            self.SetTitle(title)

        if self.tray_icon is not None and self._tray_icon_image is not None:
            try:
                self.tray_icon.SetIcon(self._tray_icon_image, title)
            except Exception:
                pass

        for row, radio_index in enumerate(list(self.visible_radio_indices)):
            display_name = self._get_display_radio_name(radio_index)
            if self.list_ctrl.GetItemText(row, 0) != display_name:
                self.list_ctrl.SetItem(row, 0, display_name)

        try:
            if (
                self.show_now_playing_metadata
                and self.current_stream
                and self.bass is not None
            ):
                if not self.metadata_timer.IsRunning():
                    self.metadata_timer.Start(5000)
            elif self.metadata_timer.IsRunning():
                self.metadata_timer.Stop()
        except Exception:
            pass

    def _on_metadata_timer(self, event):
        if (
            self.bass is None
            or not self.current_stream
            or self.current_index < 0
            or self.bass.BASS_ChannelIsActive(self.current_stream) == 0
        ):
            self.metadata_timer.Stop()

        self._update_now_playing_display()

    def play_index(self, index):
        if self.bass is None and not self.ensure_bass():
            return

        if self.current_stream:
            self.bass.BASS_StreamFree(self.current_stream)
            self.current_stream = 0
            self.current_index = -1

        self.clear_statuses()
        stream_url = self.radios[index]["url"]
        stream = self.bass.BASS_StreamCreateURL(
            stream_url.encode("utf-8"), 0, 0, None, None
        )
        if not stream:
            wx.MessageBox(
                "Radyo akışı açılamadı.\n"
                f"URL: {stream_url}\n"
                f"Hata kodu: {self.bass.BASS_ErrorGetCode()}",
                "Hata",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return

        self.current_stream = stream
        self.current_index = index
        self.bass.BASS_ChannelSetAttribute(
            stream, BASS_ATTRIB_VOL, self.volume / 100.0
        )
        self._setup_metadata_sync(stream)

        if not self.bass.BASS_ChannelPlay(stream, True):
            wx.MessageBox(
                "Radyo akışı oynatılamadı.\n"
                f"Hata kodu: {self.bass.BASS_ErrorGetCode()}",
                "Hata",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            self.bass.BASS_StreamFree(stream)
            self.current_stream = 0
            self.current_index = -1
            return

        self._record_last_played(index)
        self.set_status(index, "Çalıyor")
        self.select_radio(index)
        self._update_now_playing_display()

    def play_last_radio_on_startup(self):
        if not self.last_played_url:
            return False

        index = -1
        for candidate, radio in enumerate(self.radios):
            if (
                radio["name"] == self.last_played_name
                and radio["url"] == self.last_played_url
            ):
                index = candidate
                break

        if index < 0:
            for candidate, radio in enumerate(self.radios):
                if radio["url"] == self.last_played_url:
                    index = candidate
                    break

        if index < 0:
            return False

        self.play_index(index)
        return True

    def shutdown_bass(self):
        try:
            if self.metadata_timer.IsRunning():
                self.metadata_timer.Stop()
        except Exception:
            pass
        if self.bass is None:
            return
        if self.current_stream:
            self.bass.BASS_StreamFree(self.current_stream)
            self.current_stream = 0
            self.current_index = -1
        self.bass.BASS_Free()
        self.bass = None


if __name__ == "__main__":
    app = wx.App(False)
    frame = MainFrame()
    frame.Show()
    if frame.sync_playlist:
        wx.CallLater(500, frame.sync_shared_playlist)
    if frame.check_updates_on_startup:
        wx.CallLater(800, lambda: frame.on_check_updates(automatic=True))
    if frame.play_last_on_startup:
        wx.CallLater(1500, frame.play_last_radio_on_startup)
    app.MainLoop()
