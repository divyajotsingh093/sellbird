"""Region packs: one company's settings, one file per region, one config per seller."""

from pathlib import Path

import pytest
import yaml

from sellbird import regions
from sellbird.config import load_config

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "region-pack"
SELLER = regions.Seller(name="Sam Example", email="sam@example.com",
                        linkedin="https://linkedin.example/sam", booking_url="https://example.com/sam")


def test_example_pack_loads_and_checks_clean():
    pack = regions.load_pack(EXAMPLE)
    assert set(pack.regions) == {"sg", "uk", "us-east"}
    assert regions.check_pack(pack) == []


def test_region_overrides_company_and_seller_wins():
    pack = regions.load_pack(EXAMPLE)
    data = regions.build_config(pack, regions.get_region(pack, "UK"), SELLER)
    assert data["persona"]["name"] == "Sam Example"
    assert data["persona"]["company"] == "Acme Workflow"
    assert data["persona"]["role"] == "Business Development, United Kingdom"
    assert data["product"]["pricing"].startswith("Annual licence in GBP")
    assert data["product"]["key_benefits"]  # untouched company setting survives
    assert data["product"]["offer"]["booking_url"] == "https://example.com/sam"
    assert data["icp"]["geography"] == ["London, UK", "Manchester, UK", "Edinburgh, UK"]
    assert data["icp"]["industries"] == ["Insurance", "Banking"]
    assert data["usage"]["quiet_hours"]["timezone"] == "Europe/London"
    assert data["usage"]["max_daily_claude_percent"] == 60
    assert data["channels"]["email"]["require_approval"] is True
    assert data["compliance"]["precleared"]["sender_country"] == "GB"
    assert "region" not in data and "pack" not in data


def test_deep_merge_replaces_lists_and_merges_mappings():
    base = {"a": {"x": 1, "y": [1, 2]}, "b": "keep"}
    out = regions.deep_merge(base, {"a": {"y": [3]}})
    assert out == {"a": {"x": 1, "y": [3]}, "b": "keep"}
    assert base["a"]["y"] == [1, 2]


def test_apply_writes_loadable_config_backup_and_skills(tmp_path):
    pack = regions.load_pack(EXAMPLE)
    config = tmp_path / "sellbird.local.yaml"
    config.write_text("old: true\n")
    skills = tmp_path / "skills"
    result = regions.apply_region(pack, pack.regions["uk"], SELLER, config_path=config, skills_dir=skills)
    assert result.backup and result.backup.read_text() == "old: true\n"
    loaded = load_config(str(config))
    assert loaded.persona.email == "sam@example.com"
    assert regions.current_region(config) == "uk"
    knowledge = (skills / "product_knowledge.md").read_text()
    assert "Sam covers United Kingdom" in knowledge
    assert "## Selling in United Kingdom" in knowledge
    assert "British English" in knowledge


def test_bad_seller_and_unknown_region_are_refused():
    pack = regions.load_pack(EXAMPLE)
    with pytest.raises(regions.RegionError, match="email"):
        regions.build_config(pack, pack.regions["sg"], regions.Seller(name="Sam", email="nope"))
    with pytest.raises(regions.RegionError, match="https"):
        regions.build_config(pack, pack.regions["sg"],
                             regions.Seller(name="Sam", email="s@example.com", booking_url="http://x"))
    with pytest.raises(regions.RegionError, match="No region 'mars'"):
        regions.get_region(pack, "mars")


def _mini_pack(root: Path, region_yaml: dict) -> Path:
    (root / "regions").mkdir(parents=True)
    company = yaml.safe_load((EXAMPLE / "pack.yaml").read_text())
    (root / "pack.yaml").write_text(yaml.safe_dump(company))
    (root / "regions" / "xx.yaml").write_text(yaml.safe_dump(region_yaml))
    return root


def test_check_flags_invalid_settings_bad_timezone_and_empty_geography(tmp_path):
    pack = regions.load_pack(_mini_pack(tmp_path / "a", {"region": {"name": "Nowhere"}}))
    assert any("geography" in p for p in regions.check_pack(pack))
    pack = regions.load_pack(_mini_pack(tmp_path / "c", {"icp": {"geography": ["X"]},
                                                         "usage": {"quiet_hours": {"timezone": "Mars/Base"}}}))
    assert any("Mars/Base" in p for p in regions.check_pack(pack))
    pack = regions.load_pack(_mini_pack(tmp_path / "b", {"icp": {"geography": ["X"], "titles": "not a list"}}))
    assert any("aren't valid" in p for p in regions.check_pack(pack))


def test_missing_pack_explains_where_to_put_it(tmp_path):
    with pytest.raises(regions.RegionError, match="SELLBIRD_PACK"):
        regions.load_pack(tmp_path)


def test_default_pack_dir_honours_env(monkeypatch, tmp_path):
    monkeypatch.setenv(regions.PACK_ENV, str(tmp_path))
    assert regions.default_pack_dir(Path("/proj")) == tmp_path
    monkeypatch.delenv(regions.PACK_ENV)
    assert regions.default_pack_dir(Path("/proj")) == Path("/proj/pack")
