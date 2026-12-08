"""Region packs: one company's setup, many sellers each running their own region.

A team that sells in several territories shares one *pack*: a folder with the
company's settings and one file per region. Each seller picks a region, gives
their own name, email and booking link, and Sellbird writes their config from
the pack. Nobody edits YAML, and every seller's emails describe the same
product the same way.

Pack layout::

    pack.yaml                 # the company: persona.company, product, icp, ...
    regions/<code>.yaml       # one region: geography, time zone, compliance, ...
    regions/<code>.md         # optional notes for that region, for every agent
    skills/*.md               # optional skills for everyone (product_knowledge.md, ...)

Both YAML files hold ordinary Sellbird settings. A region's settings are laid
over the company's: mappings merge key by key, anything else (a list, a string)
replaces. Each may carry one extra block that never reaches the config: ``pack:``
(name, version) in pack.yaml and ``region:`` (name, summary) in a region file.

Strings may name the seller: ``{bd_name}``, ``{bd_first_name}``, ``{bd_email}``,
``{bd_linkedin}``, ``{booking_url}``, ``{region_name}`` and ``{region_code}``.

Each seller runs Sellbird on their own computer with their own mailbox, so a
pack is files, not accounts: there is nothing multi-tenant to run.
"""

from __future__ import annotations

import copy
import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

PACK_ENV = "SELLBIRD_PACK"
PACK_FILE = "pack.yaml"
REGIONS_DIR = "regions"
SKILLS_DIR = "skills"
# Region notes are appended to this skill, which every agent already loads.
NOTES_SKILL = "product_knowledge.md"

_CODE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
_PLACEHOLDER_RE = re.compile(r"\{(bd_name|bd_first_name|bd_email|bd_linkedin|booking_url|region_name|region_code)\}")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RegionError(Exception):
    """A pack or region that can't be used, with a message for the seller."""


@dataclass
class Seller:
    name: str
    email: str
    linkedin: str = ""
    booking_url: str = ""

    def validate(self) -> None:
        if not self.name.strip():
            raise RegionError("Your name is needed: it signs every email.")
        if not _EMAIL_RE.match(self.email.strip()):
            raise RegionError(f"'{self.email}' doesn't look like an email address.")
        if self.booking_url and not self.booking_url.startswith("https://"):
            raise RegionError("The booking link should start with https://")


@dataclass
class Region:
    code: str
    name: str
    summary: str
    settings: dict
    notes: str = ""
    path: Path | None = None


@dataclass
class Pack:
    root: Path
    name: str
    version: str
    settings: dict
    regions: dict[str, Region] = field(default_factory=dict)


# --------------------------------------------------------------------- loading

def default_pack_dir(project_root: Path) -> Path:
    """Where to look for a pack: $SELLBIRD_PACK, else ``pack/`` in the project."""
    env = os.environ.get(PACK_ENV, "").strip()
    return Path(env).expanduser() if env else project_root / "pack"


def _read_yaml(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise RegionError(f"{path} isn't valid YAML:\n  {e}") from e
    except OSError as e:
        raise RegionError(f"Couldn't read {path}: {e}") from e
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise RegionError(f"{path} must hold settings (key: value pairs).")
    return data


def load_pack(root: Path) -> Pack:
    root = Path(root)
    pack_file = root / PACK_FILE
    if not pack_file.is_file():
        raise RegionError(
            f"No region pack at {root} (looked for {PACK_FILE}). Clone your team's pack "
            f"into pack/, or point {PACK_ENV} or --pack at it."
        )
    settings = _read_yaml(pack_file)
    meta = settings.pop("pack", None) or {}
    if not isinstance(meta, dict):
        raise RegionError(f"'pack' in {pack_file} must be a mapping (name, version).")
    pack = Pack(root=root, name=str(meta.get("name") or root.name),
                version=str(meta.get("version") or ""), settings=settings)
    regions_dir = root / REGIONS_DIR
    if regions_dir.is_dir():
        for path in sorted(regions_dir.glob("*.yaml")):
            region = _load_region(path)
            pack.regions[region.code] = region
    if not pack.regions:
        raise RegionError(f"The pack at {root} has no regions (add {REGIONS_DIR}/<code>.yaml).")
    return pack


def _load_region(path: Path) -> Region:
    code = path.stem.lower()
    if not _CODE_RE.match(code):
        raise RegionError(
            f"{path.name}: a region file name must be lowercase letters, digits, - or _ "
            "(it's the code sellers type)."
        )
    settings = _read_yaml(path)
    meta = settings.pop("region", None) or {}
    if not isinstance(meta, dict):
        raise RegionError(f"'region' in {path} must be a mapping (name, summary).")
    notes_path = path.with_suffix(".md")
    notes = notes_path.read_text(encoding="utf-8").strip() if notes_path.is_file() else ""
    return Region(code=code, name=str(meta.get("name") or code), summary=str(meta.get("summary") or ""),
                  settings=settings, notes=notes, path=path)


def get_region(pack: Pack, code: str) -> Region:
    key = (code or "").strip().lower()
    if key in pack.regions:
        return pack.regions[key]
    raise RegionError(f"No region '{code}' in {pack.name}. Regions: {', '.join(pack.regions)}.")


# --------------------------------------------------------------------- building

def deep_merge(base: dict, over: dict) -> dict:
    """``over`` laid on ``base``: mappings merge, anything else replaces."""
    out = copy.deepcopy(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _fill(value, values: dict[str, str]):
    if isinstance(value, str):
        return _PLACEHOLDER_RE.sub(lambda m: values[m.group(1)], value)
    if isinstance(value, dict):
        return {k: _fill(v, values) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill(v, values) for v in value]
    return value


def placeholder_values(region: Region, seller: Seller) -> dict[str, str]:
    name = seller.name.strip()
    return {
        "bd_name": name,
        "bd_first_name": name.split()[0] if name else "",
        "bd_email": seller.email.strip(),
        "bd_linkedin": seller.linkedin.strip(),
        "booking_url": seller.booking_url.strip(),
        "region_name": region.name,
        "region_code": region.code,
    }


def build_config(pack: Pack, region: Region, seller: Seller) -> dict:
    """The seller's full settings: company, then region, then the seller."""
    seller.validate()
    data = deep_merge(pack.settings, region.settings)
    # The seller's own details always win over anything in the pack.
    mine: dict = {"persona": {"name": seller.name.strip(), "email": seller.email.strip()}}
    if seller.linkedin:
        mine["persona"]["linkedin"] = seller.linkedin.strip()
    if seller.booking_url:
        mine["product"] = {"offer": {"booking_url": seller.booking_url.strip()}}
    data = deep_merge(data, mine)
    data = _fill(data, placeholder_values(region, seller))
    data.setdefault("persona", {}).setdefault("linkedin", "")
    offer = data.setdefault("product", {}).setdefault("offer", {})
    if not offer.get("meeting_owner"):
        offer["meeting_owner"] = seller.name.strip()
    validate_settings(data, where=f"region '{region.code}'")
    return data


def validate_settings(data: dict, where: str) -> None:
    from pydantic import ValidationError

    from sellbird.config import SellbirdConfig, _format_validation_error

    try:
        SellbirdConfig.model_validate(data)
    except ValidationError as e:
        raise RegionError(f"The pack's settings for {where} aren't valid:\n{_format_validation_error(e)}") from e


def check_pack(pack: Pack) -> list[str]:
    """Problems in every region, built for a sample seller. Empty = ready to share."""
    sample = Seller(name="Sample Seller", email="seller@example.com",
                    booking_url="https://example.com/book")
    problems = []
    for region in pack.regions.values():
        try:
            data = build_config(pack, region, sample)
        except RegionError as e:
            problems.append(str(e))
            continue
        if not (data.get("icp") or {}).get("geography"):
            problems.append(f"region '{region.code}': icp.geography is empty, so discovery has nowhere to look.")
    return problems


# --------------------------------------------------------------------- writing

@dataclass
class Applied:
    config_path: Path
    backup: Path | None
    skills_written: list[Path]


def render_yaml(pack: Pack, region: Region, data: dict) -> str:
    header = (
        f"# Written by 'sellbird region use {region.code}' from {pack.name}"
        + (f" {pack.version}" if pack.version else "")
        + f" ({region.name}), {datetime.now():%Y-%m-%d %H:%M}.\n"
        "# Run it again to pick up a newer pack: it rewrites this file and keeps a backup.\n"
        "# Changes made here by hand are lost then, so ask whoever keeps the pack instead.\n"
    )
    return header + yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100)


def apply_region(pack: Pack, region: Region, seller: Seller, *, config_path: Path,
                 skills_dir: Path) -> Applied:
    """Write the seller's config and the pack's skills. Backs up what it replaces."""
    data = build_config(pack, region, seller)
    config_path = Path(config_path)
    backup = None
    if config_path.exists():
        backup = config_path.with_name(f"{config_path.name}.{datetime.now():%Y%m%d-%H%M%S}.bak")
        shutil.copy2(config_path, backup)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(render_yaml(pack, region, data), encoding="utf-8")
    written = _write_skills(pack, region, seller, Path(skills_dir))
    return Applied(config_path=config_path, backup=backup, skills_written=written)


def _write_skills(pack: Pack, region: Region, seller: Seller, skills_dir: Path) -> list[Path]:
    values = placeholder_values(region, seller)
    texts: dict[str, str] = {}
    src = pack.root / SKILLS_DIR
    if src.is_dir():
        for path in sorted(src.glob("*.md")):
            texts[path.name] = path.read_text(encoding="utf-8")
    if region.notes:
        base = texts.get(NOTES_SKILL, "").rstrip()
        section = f"## Selling in {region.name}\n\n{region.notes}\n"
        texts[NOTES_SKILL] = (base + "\n\n" + section) if base else section
    written = []
    if texts:
        skills_dir.mkdir(parents=True, exist_ok=True)
    for name, text in texts.items():
        target = skills_dir / name
        if target.exists():
            shutil.copy2(target, target.with_name(f"{name}.bak"))
        filled = _PLACEHOLDER_RE.sub(lambda m: values[m.group(1)], text)
        target.write_text(filled if filled.endswith("\n") else filled + "\n", encoding="utf-8")
        written.append(target)
    return written


def current_region(config_path: Path) -> str:
    """The region code a generated config was written for, or '' if none."""
    try:
        first = Path(config_path).read_text(encoding="utf-8").splitlines()[0]
    except (OSError, IndexError):
        return ""
    m = re.match(r"# Written by 'sellbird region use ([a-z0-9_-]+)'", first)
    return m.group(1) if m else ""
