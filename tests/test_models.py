# tests/test_models.py — T3 (M1): contratos Pydantic en core/models.py
# RF-8 (modelo normalizado), RF-9 (paginación); cobertura adicional de los
# contratos PlatformCapability, Credentials y DownloadTask del plan.
from datetime import datetime

import pytest
from pydantic import ValidationError

from stlhub.core.models import (
    Credentials,
    DownloadTask,
    Model3D,
    Page,
    PlatformCapability,
)

# Ejemplo normalizado del plan.md (RF-8)
VALID_MODEL = {
    "id": "printables:3161",
    "title": "3D Benchy",
    "author": "CreativeTools",
    "platform": "Printables",
    "thumbnail": "https://example.org/thumb.png",
    "download_url": "https://example.org/file.stl",
    "license": "CC-BY",
    "formats": ["stl"],
    "published_at": datetime(2024, 5, 31, 10, 0, 0),
    "download_count": 15230,
}


# ---------- RF-8: modelo normalizado único ----------


def test_model3d_accepts_normalized_payload():
    """RF-8: Model3D valida un resultado normalizado completo."""
    m = Model3D(**VALID_MODEL)
    assert m.id == "printables:3161"
    assert m.platform == "Printables"
    assert m.formats == ["stl"]
    assert m.download_count == 15230


def test_model3d_optional_fields_default_none():
    """RF-8: thumbnail, license, published_at y download_count son opcionales."""
    m = Model3D(
        id="thingiverse:1",
        title="Hook",
        author="ana",
        platform="Thingiverse",
        download_url="https://example.org/hook.stl",
        formats=["stl"],
    )
    assert m.thumbnail is None
    assert m.license is None
    assert m.published_at is None
    assert m.download_count is None


def test_model3d_rejects_missing_required_field():
    """RF-8: sin `title` (obligatorio) → ValidationError."""
    payload = {k: v for k, v in VALID_MODEL.items() if k != "title"}
    with pytest.raises(ValidationError):
        Model3D(**payload)


def test_model3d_rejects_empty_formats():
    """RF-8: `formats` no puede estar vacío (debe indicar extensión válida)."""
    payload = {**VALID_MODEL, "formats": []}
    with pytest.raises(ValidationError):
        Model3D(**payload)


# ---------- RF-9: paginación unificada ----------


def test_page_holds_models_and_pagination():
    """RF-9: Page agrupa items con page/page_size/total/has_next."""
    items = [Model3D(**VALID_MODEL), Model3D(**{**VALID_MODEL, "id": "p:2"})]
    p = Page(items=items, page=1, page_size=24, total=50, has_next=True)
    assert len(p.items) == 2
    assert all(isinstance(i, Model3D) for i in p.items)
    assert p.page == 1
    assert p.page_size == 24
    assert p.total == 50
    assert p.has_next is True


def test_page_rejects_non_model_items():
    """RF-9: los items deben ser Model3D (contrato estricto, no dicts sueltos)."""
    with pytest.raises(ValidationError):
        Page(items=[{"id": "x"}], page=1, page_size=24, total=None, has_next=False)


def test_page_allows_null_total():
    """RF-9: `total` puede ser desconocido (None) pero has_next sigue obligatorio."""
    p = Page(items=[], page=2, page_size=24, total=None, has_next=False)
    assert p.total is None
    assert p.has_next is False


# ---------- PlatformCapability (RF-2, contrato del plan) ----------


def test_platform_capability_valid():
    cap = PlatformCapability(
        platform="Printables",
        requires_auth=False,
        allows_guest=True,
        auth_kind="none",
    )
    assert cap.allows_guest is True


def test_platform_capability_rejects_bad_auth_kind():
    """auth_kind restringido a none/api_key/token/password."""
    with pytest.raises(ValidationError):
        PlatformCapability(
            platform="X",
            requires_auth=True,
            allows_guest=False,
            auth_kind="oauth",
        )


# ---------- Credentials (RF-21: nunca en claro en disco; contrato) ----------


def test_credentials_optional_secret_fields():
    c = Credentials(platform="Cults3D", api_key="secret")
    assert c.platform == "Cults3D"
    assert c.token is None
    assert c.password is None


def test_credentials_requires_platform():
    with pytest.raises(ValidationError):
        Credentials(api_key="k")


# ---------- DownloadTask (RF-14/15/18/20: contrato) ----------


def test_download_task_valid():
    t = DownloadTask(
        id="t-1",
        model=Model3D(**VALID_MODEL),
        status="queued",
        progress=0.0,
        path=None,
        error=None,
    )
    assert t.status == "queued"
    assert t.progress == 0.0


def test_download_task_rejects_bad_status():
    with pytest.raises(ValidationError):
        DownloadTask(
            id="t-2",
            model=Model3D(**VALID_MODEL),
            status="downloading",
            progress=0.0,
        )


def test_download_task_rejects_out_of_range_progress():
    """progress acotado a 0.0..1.0."""
    with pytest.raises(ValidationError):
        DownloadTask(
            id="t-3",
            model=Model3D(**VALID_MODEL),
            status="running",
            progress=1.5,
        )


# ---------- T45 (C5): RF-43 — página pública del diseño (enmienda RF-8) ----------


def test_model3d_page_url_defaults_to_none():
    """RF-43: sin `page_url` en el payload → None (aditivo y retrocompatible)."""
    m = Model3D(**VALID_MODEL)
    assert m.page_url is None


def test_model3d_page_url_roundtrips_in_model_dump():
    """RF-43: `page_url` se conserva y sale en `model_dump()` (ancla RF-8)."""
    url = "https://www.printables.com/model/3161-3d-benchy"
    m = Model3D(**{**VALID_MODEL, "page_url": url})
    assert m.page_url == url
    assert m.model_dump()["page_url"] == url
