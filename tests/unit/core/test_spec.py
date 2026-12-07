"""Code-verification tests for madphy.core.spec."""

from __future__ import annotations

import json
from pathlib import Path
from typing import ClassVar

import pytest
from pydantic import BaseModel, ConfigDict, ValidationError

from madphy.core.errors import SpecError
from madphy.core.spec import SpecBase, load_spec
from madphy.core.units import Q_, Length


class _Inner(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    depth: Length = Q_(1.0, "mm")
    count: int = 4


class _DemoSpec(SpecBase):
    DOMAIN: ClassVar[str] = "demo"
    SCHEMA_VERSION: ClassVar[str] = "1"

    width: Length
    height: Length = Q_(2.0, "m")
    inner: _Inner = _Inner()


REGISTRY = {"demo": _DemoSpec}


def _base(**extra: object) -> dict[str, object]:
    data: dict[str, object] = {
        "schema_version": "1",
        "domain": "demo",
        "name": "case-1",
        "width": "3 m",
    }
    data.update(extra)
    return data


def _write(tmp_path: Path, data: object, name: str = "spec.json") -> Path:
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def test_valid_spec_parses() -> None:
    s = _DemoSpec.model_validate(_base())
    assert s.width.to("m").magnitude == 3.0


def test_extra_field_rejected() -> None:
    with pytest.raises(ValidationError, match="widht"):
        _DemoSpec.model_validate(_base(widht="1 m"))


def test_spec_is_frozen() -> None:
    s = _DemoSpec.model_validate(_base())
    with pytest.raises(ValidationError):
        s.name = "other"  # type: ignore[misc]


def test_name_must_be_a_safe_slug() -> None:
    with pytest.raises(ValidationError, match="name"):
        _DemoSpec.model_validate(_base(name="../evil"))


def test_schema_version_mismatch_rejected() -> None:
    with pytest.raises(ValidationError, match="schema_version"):
        _DemoSpec.model_validate(_base(schema_version="0"))


def test_domain_mismatch_rejected() -> None:
    with pytest.raises(ValidationError, match="domain"):
        _DemoSpec.model_validate(_base(domain="other"))


def test_defaults_used_lists_defaulted_fields_recursively() -> None:
    s = _DemoSpec.model_validate(_base())
    assert s.defaults_used() == ["height", "inner"]
    s2 = _DemoSpec.model_validate(_base(height="1 m", inner={"count": 6}))
    assert s2.defaults_used() == ["inner.depth"]


def test_spec_hash_is_stable_and_sensitive() -> None:
    a = _DemoSpec.model_validate(_base())
    b = _DemoSpec.model_validate(_base(width="300 cm"))
    assert a.spec_hash() == _DemoSpec.model_validate(_base()).spec_hash()
    assert a.spec_hash() != b.spec_hash()
    assert len(a.spec_hash()) == 64


def test_load_spec_dispatches_by_domain(tmp_path: Path) -> None:
    s = load_spec(_write(tmp_path, _base()), spec_models=REGISTRY)
    assert isinstance(s, _DemoSpec)


def test_load_spec_unknown_domain(tmp_path: Path) -> None:
    with pytest.raises(SpecError, match=r"unknown domain 'nope'.*demo"):
        load_spec(_write(tmp_path, _base(domain="nope")), spec_models=REGISTRY)


def test_load_spec_missing_domain(tmp_path: Path) -> None:
    data = _base()
    del data["domain"]
    with pytest.raises(SpecError, match="domain"):
        load_spec(_write(tmp_path, data), spec_models=REGISTRY)


def test_load_spec_names_bad_field(tmp_path: Path) -> None:
    with pytest.raises(SpecError, match=r"width.*unit"):
        load_spec(_write(tmp_path, _base(width=3)), spec_models=REGISTRY)


def test_load_spec_names_nested_bad_field(tmp_path: Path) -> None:
    with pytest.raises(SpecError, match=r"inner\.depth"):
        load_spec(_write(tmp_path, _base(inner={"depth": "1 s"})), spec_models=REGISTRY)


def test_load_spec_rejects_bad_json(tmp_path: Path) -> None:
    p = tmp_path / "spec.json"
    p.write_text("{not json", encoding="utf-8")
    with pytest.raises(SpecError, match="line 1"):
        load_spec(p, spec_models=REGISTRY)


def test_load_spec_rejects_non_object(tmp_path: Path) -> None:
    with pytest.raises(SpecError, match="object"):
        load_spec(_write(tmp_path, [1, 2]), spec_models=REGISTRY)


def test_load_spec_rejects_yaml(tmp_path: Path) -> None:
    p = tmp_path / "spec.yaml"
    p.write_text("domain: demo\n", encoding="utf-8")
    with pytest.raises(SpecError, match="JSON"):
        load_spec(p, spec_models=REGISTRY)


def test_load_spec_missing_file(tmp_path: Path) -> None:
    with pytest.raises(SpecError, match="not found"):
        load_spec(tmp_path / "missing.json", spec_models=REGISTRY)
