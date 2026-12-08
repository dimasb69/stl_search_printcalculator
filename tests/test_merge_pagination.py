# tests/test_merge_pagination.py — T9 (M3): fusión + paginación + «sin resultados»
# RF-8 (normalización/modelo único en la fusión), RF-9 (lista ordenada paginada
# en cliente, page_size=24) y RF-11 (mensaje de «sin resultados»).
from stlhub.core.models import Model3D, Page
from stlhub.core.search import (
    NO_RESULTS_MESSAGE,
    merge_items,
    no_results_message,
    paginate,
    unified_page,
)


def model(i: int, platform: str = "Printables", **overrides) -> Model3D:
    payload = {
        "id": f"{platform.lower()}:{i}",
        "title": f"Model {i}",
        "author": "tester",
        "platform": platform,
        "download_url": f"https://cdn.example/{i}.stl",
        "formats": ["stl"],
        "download_count": None,
    }
    payload.update(overrides)
    return Model3D(**payload)


def page(items: list[Model3D], page_no: int = 1) -> Page:
    return Page(
        items=items, page=page_no, page_size=24, total=len(items), has_next=False
    )


# ---------- RF-8: fusión de resultados normalizados ----------


def test_merge_flattens_pages_into_single_model_list():
    """RF-8: la fusión produce una única lista de Model3D."""
    p1 = page([model(1), model(2)], page_no=1)
    p2 = page([model(3)], page_no=1)
    merged = merge_items([p1, p2])
    assert len(merged) == 3
    assert all(isinstance(m, Model3D) for m in merged)
    assert [m.id for m in merged] == ["printables:1", "printables:2", "printables:3"]


def test_merge_is_stable_by_platform_order():
    """RF-9: orden estable — respeta el orden de las plataformas dadas."""
    page_a = page([model(1, "Thingiverse"), model(2, "Thingiverse")])
    page_b = page([model(3, "Printables")])
    page_c = page([model(4, "Thangs")])
    merged = merge_items([page_a, page_b, page_c])
    assert [m.platform for m in merged] == [
        "Thingiverse",
        "Thingiverse",
        "Printables",
        "Thangs",
    ]


def test_merge_keeps_intra_platform_order():
    """RF-9: el orden interno de cada plataforma se conserva."""
    merged = merge_items([page([model(i) for i in range(5)])])
    assert [m.id for m in merged] == [f"printables:{i}" for i in range(5)]


def test_merge_empty_pages_gives_empty_list():
    merged = merge_items([page([]), page([])])
    assert merged == []


# ---------- RF-9: paginación en cliente, page_size=24 ----------


def test_pagination_splits_in_chunks_of_24():
    """RF-9: 50 ítems → 24 en la página 1, total=50, page_size=24."""
    items = [model(i) for i in range(50)]
    p1 = paginate(items, page=1)
    assert p1.page == 1
    assert p1.page_size == 24
    assert len(p1.items) == 24
    assert p1.total == 50
    assert p1.has_next is True
    assert [m.id for m in p1.items] == [f"printables:{i}" for i in range(24)]


def test_pagination_second_page_offset():
    """RF-9: página 2 = ítems 24..47."""
    items = [model(i) for i in range(50)]
    p2 = paginate(items, page=2)
    assert len(p2.items) == 24
    assert p2.items[0].id == "printables:24"
    assert p2.items[-1].id == "printables:47"
    assert p2.has_next is True


def test_pagination_last_partial_page():
    """RF-9: última página parcial → 2 ítems, has_next=False."""
    items = [model(i) for i in range(50)]
    p3 = paginate(items, page=3)
    assert len(p3.items) == 2
    assert p3.has_next is False
    assert p3.total == 50


def test_pagination_beyond_end_is_empty():
    items = [model(i) for i in range(10)]
    p9 = paginate(items, page=9)
    assert p9.items == []
    assert p9.has_next is False
    assert p9.total == 10


def test_pagination_single_full_page_boundary():
    """Límite exacto: 24 ítems → página 1 llena y sin página 2."""
    items = [model(i) for i in range(24)]
    p1 = paginate(items, page=1)
    assert len(p1.items) == 24
    assert p1.has_next is False
    assert paginate(items, page=2).items == []


def test_pagination_empty_input():
    p1 = paginate([], page=1)
    assert p1.items == []
    assert p1.total == 0
    assert p1.has_next is False


# ---------- RF-11: mensaje de «sin resultados» ----------


def test_no_results_message_when_empty():
    """RF-11: sin resultados → mensaje claro para la UI."""
    msg = no_results_message("benchy", item_count=0)
    assert msg is not None
    assert "sin resultados" in msg.lower()
    assert "benchy" in msg  # incluye el término buscado
    assert msg == NO_RESULTS_MESSAGE.format(query="benchy")


def test_no_results_message_absent_when_there_are_results():
    """RF-11: con resultados NO se muestra el mensaje."""
    assert no_results_message("benchy", item_count=1) is None


# ---------- Integración T8+T9: desde páginas hasta la página unificada ----------


def test_unified_page_merges_and_paginates():
    """RF-8/RF-9: unificar varias páginas de plataforma → Page paginada."""
    platform_pages = [
        page([model(i) for i in range(10)]),  # 10 de A
        page([model(i, "Thingiverse") for i in range(10, 30)]),  # 20 de B
    ]
    p1 = unified_page(platform_pages, page=1)
    assert len(p1.items) == 24
    assert p1.total == 30
    assert p1.has_next is True
    assert p1.items[0].platform == "Printables"  # orden estable por plataforma
    assert p1.items[-1].platform == "Thingiverse"

    p2 = unified_page(platform_pages, page=2)
    assert len(p2.items) == 6
    assert p2.has_next is False
    assert p2.total == 30


def test_unified_page_of_empty_outcome_triggers_message():
    """RF-11: página vacía → mensaje de «sin resultados»."""
    p1 = unified_page([page([])], page=1)
    assert p1.items == []
    assert p1.total == 0
    msg = no_results_message("ninguno", item_count=len(p1.items))
    assert msg is not None
