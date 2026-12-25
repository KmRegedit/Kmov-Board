"""Editable board documents and atomic .kmov persistence."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import math
import os
from pathlib import Path
import shutil
import tempfile
import uuid
import zipfile

PAGE_SIZES = {"A4 dọc": (595.28, 841.89), "A4 ngang": (841.89, 595.28), "16:9": (960.0, 540.0)}
BACKGROUNDS = ("Trắng", "Kẻ ngang", "Ô ly", "Chấm", "Bảng đen", "Bảng xanh")
BRUSHES = ("Bút bi", "Bút máy", "Bút chì", "Bút lông", "Dạ quang")


def uid() -> str:
    return uuid.uuid4().hex


@dataclass(frozen=True, slots=True)
class Sample:
    x: float
    y: float
    t: float
    pressure: float = 0.5
    tilt_x: float = 0.0
    tilt_y: float = 0.0


@dataclass(frozen=True, slots=True)
class Stroke:
    id: str
    brush: str
    color: str
    width: float
    smooth: float
    samples: tuple[Sample, ...]
    capture_scale: float = 1.0
    contours: tuple[tuple[tuple[float, float], ...], ...] = ()
    shape_kind: str = ""


@dataclass(frozen=True, slots=True)
class BoardItem:
    id: str
    kind: str
    x: float
    y: float
    width: float
    height: float
    asset: str = ""
    text: str = ""
    color: str = "#222222"
    font_size: float = 18
    rotation: float = 0
    locked: bool = False
    crop: tuple[float, float, float, float] | None = None
    base_width: float = 0
    base_height: float = 0


@dataclass(slots=True)
class Page:
    width: float = 595.28
    height: float = 841.89
    background: str = "Trắng"
    strokes: list[Stroke] = field(default_factory=list)
    items: list[BoardItem] = field(default_factory=list)
    pdf_asset: str = ""
    pdf_page: int = 0
    pdf_clip: tuple[float, float, float, float] | None = None
    rotation: int = 0
    pdf_stamped: bool = False


@dataclass(slots=True)
class BoardDocument:
    infinite: bool = False
    pages: list[Page] = field(default_factory=lambda: [Page()])
    id: str = field(default_factory=uid)
    view: dict | None = None
    assets: dict[str, bytes] = field(default_factory=dict)
    stamp: dict = field(default_factory=lambda: {"enabled": True, "code": "KMOV-001", "watermark": 0.08})

    def snapshot(self) -> BoardDocument:
        # Strokes and samples are immutable. Only page containers need copying.
        return BoardDocument(self.infinite, [
            Page(p.width, p.height, p.background, list(p.strokes), list(p.items),
                 p.pdf_asset, p.pdf_page, p.pdf_clip, p.rotation, p.pdf_stamped) for p in self.pages
        ], self.id, dict(self.view) if self.view else None, dict(self.assets), dict(self.stamp))


def new_document(mode: str, background: str = "Trắng") -> BoardDocument:
    if mode == "Bảng vô hạn":
        return BoardDocument(True, [Page(background=background)])
    w, h = PAGE_SIZES[mode]
    return BoardDocument(False, [Page(w, h, background)])


def save_document(doc: BoardDocument, path: str | Path, keep_backup: bool = False) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "format": "KMOV", "version": 1, "id": doc.id, "infinite": doc.infinite, "view": doc.view,
        "pages": [
            {"width": p.width, "height": p.height, "background": p.background,
             "strokes": [asdict(s) for s in p.strokes], "items": [asdict(i) for i in p.items],
             "pdf_asset": p.pdf_asset, "pdf_page": p.pdf_page, "pdf_clip": p.pdf_clip,
             "rotation": p.rotation, "pdf_stamped": p.pdf_stamped} for p in doc.pages
        ],
        "stamp": doc.stamp,
    }
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    fd, tmp = tempfile.mkstemp(prefix=".kmov-", suffix=".tmp", dir=path.parent)
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=4) as archive:
            archive.writestr("board.json", payload)
            for key, value in doc.assets.items():
                archive.writestr("assets/" + key, value, compress_type=zipfile.ZIP_STORED)
        if keep_backup and path.exists():
            backup = Path(str(path) + ".bak")
            fd_bak, tmp_bak = tempfile.mkstemp(prefix=".kmov-bak-", dir=path.parent)
            os.close(fd_bak)
            try:
                shutil.copyfile(path, tmp_bak)
                os.replace(tmp_bak, backup)
            finally:
                if os.path.exists(tmp_bak):
                    os.unlink(tmp_bak)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def load_document(path: str | Path) -> BoardDocument:
    try:
        return _load_document(path)
    except zipfile.BadZipFile as exc:
        raise ValueError("Tệp KMOV bị hỏng hoặc không đúng định dạng.") from exc
    except FileNotFoundError as exc:
        raise ValueError("Không tìm thấy tệp KMOV.") from exc
    except (KeyError, TypeError, UnicodeError, json.JSONDecodeError, OverflowError) as exc:
        raise ValueError("Dữ liệu trong tệp KMOV bị thiếu hoặc không hợp lệ.") from exc


def _load_document(path: str | Path) -> BoardDocument:
    with zipfile.ZipFile(path) as archive:
        info = archive.getinfo("board.json")
        if info.file_size > 512 * 1024 * 1024:
            raise ValueError("Tệp bảng vượt giới hạn 512 MB dữ liệu giải nén.")
        data = json.loads(archive.read(info).decode("utf-8"))
        assets = {entry.filename[7:]: archive.read(entry) for entry in archive.infolist()
                  if entry.filename.startswith("assets/") and not entry.is_dir()}
    if data.get("format") != "KMOV" or data.get("version") != 1:
        raise ValueError("Định dạng hoặc phiên bản tệp KMOV không được hỗ trợ.")
    def number(value: object, low: float, high: float) -> float:
        n = float(value)
        if not math.isfinite(n) or not low <= n <= high:
            raise ValueError("Tọa độ hoặc thông số nét không hợp lệ.")
        return n
    pages = []
    for p in data["pages"]:
        bg = p["background"]
        if bg not in BACKGROUNDS:
            raise ValueError("Nền trang không được hỗ trợ.")
        page = Page(number(p["width"], 1, 1e6), number(p["height"], 1, 1e6), bg)
        page.pdf_asset = str(p.get("pdf_asset", ""))
        page.pdf_page = int(p.get("pdf_page", 0))
        page.pdf_clip = tuple(p["pdf_clip"]) if p.get("pdf_clip") else None
        page.rotation = int(p.get("rotation", 0)) % 360
        page.pdf_stamped = bool(p.get("pdf_stamped", False))
        for item in p.get("items", []):
            if item.get("crop"):
                item["crop"] = tuple(item["crop"])
            page.items.append(BoardItem(**item))
        for s in p["strokes"]:
            if s["brush"] not in BRUSHES:
                raise ValueError("Loại bút không được hỗ trợ.")
            color = str(s["color"])
            if len(color) != 7 or color[0] != "#":
                raise ValueError("Màu nét không hợp lệ.")
            int(color[1:], 16)
            samples = tuple(Sample(
                number(v["x"], -1e9, 1e9), number(v["y"], -1e9, 1e9),
                number(v["t"], 0, 1e9), number(v["pressure"], 0, 1),
                number(v["tilt_x"], -90, 90), number(v["tilt_y"], -90, 90)
            ) for v in s["samples"])
            if samples:
                contours = tuple(tuple((number(v[0], -1e9, 1e9), number(v[1], -1e9, 1e9))
                                       for v in poly) for poly in s.get("contours", []))
                page.strokes.append(Stroke(str(s["id"]), s["brush"], color,
                                           number(s["width"], .1, 200),
                                           number(s["smooth"], 0, 100), samples,
                                           number(s.get("capture_scale", 1.0), .05, 64), contours,
                                           str(s.get("shape_kind", ""))))
        pages.append(page)
    if not pages:
        raise ValueError("Tệp bảng không có trang.")
    view = None
    raw_view = data.get("view")
    if isinstance(raw_view, dict):
        try:
            view = {"page": int(number(raw_view["page"], 0, len(pages)-1)),
                    "zoom": number(raw_view["zoom"], .1, 8),
                    "pan_x": number(raw_view["pan_x"], -1e9, 1e9),
                    "pan_y": number(raw_view["pan_y"], -1e9, 1e9)}
        except (KeyError, TypeError, ValueError, OverflowError):
            pass
    return BoardDocument(bool(data["infinite"]), pages, str(data.get("id", uid())), view,
                         assets, dict(data.get("stamp", {"enabled": True, "code": "KMOV-001", "watermark": .08})))
