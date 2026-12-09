"""File extension → category → save folder."""

from __future__ import annotations

from pathlib import Path

from tdm.storage.settings import Settings
from tdm.util import extension_of

GENERAL = "General"


class Categories:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def all(self) -> list[dict]:
        return list(self.settings.get("categories"))

    def names(self) -> list[str]:
        return [c["name"] for c in self.all()]

    def get(self, name: str) -> dict | None:
        for c in self.all():
            if c["name"] == name:
                return c
        return None

    def category_for(self, filename: str) -> str:
        ext = extension_of(filename)
        if ext:
            for c in self.all():
                if ext in c["extensions"].lower().split():
                    return c["name"]
        return GENERAL

    def folder_for(self, name: str | None) -> Path:
        base = Path(self.settings.get("download_dir"))
        if not name or name == GENERAL:
            return base
        cat = self.get(name)
        if cat and cat.get("folder"):
            return Path(cat["folder"])
        return base / name

    def save(self, categories: list[dict]) -> None:
        self.settings.set("categories", categories)

    def upsert(self, name: str, extensions: str, folder: str = "", old_name: str | None = None) -> None:
        cats = self.all()
        target = old_name or name
        for c in cats:
            if c["name"] == target:
                c.update(name=name, extensions=extensions, folder=folder)
                break
        else:
            cats.append({"name": name, "extensions": extensions, "folder": folder})
        self.save(cats)

    def remember_folder(self, name: str, folder: str) -> None:
        cat = self.get(name)
        if cat is not None:
            self.upsert(name, cat["extensions"], folder)

    def remove(self, name: str) -> None:
        self.save([c for c in self.all() if c["name"] != name])
