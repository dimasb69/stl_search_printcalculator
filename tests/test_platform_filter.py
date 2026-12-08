# tests/test_platform_filter.py — T10 (M3): filtro por plataforma activa
# RF-10: EL SISTEMA permite filtrar los resultados por plataforma activa.
from stlhub.core.models import Model3D, Page
from stlhub.core.search import filter_by_platform, paginate, unified_page


def model(i: int, platform: str) -> Model3D:
    return Model3D(
        id=f"{platform.lower()}:{i}",
        title=f"Model {i}",
        author="tester",
        platform=platform,
        download_url=f"https://cdn.example/{i}.stl",
        formats=["stl"],
    )


MIXED = [
    model(1, "Printables"),
    model(2, "Thingiverse"),
    model(3, "Printables"),
    model(4, "Thangs"),
]


def test_filters_out_inactive_platforms():
    """RF-10: solo quedan los ítems de las plataformas activas."""
    filtered = filter_by_platform(MIXED, {"Printables"})
    assert [m.platform for m in filtered] == ["Printables", "Printables"]
    assert [m.id for m in filtered] == ["printables:1", "printables:3"]


def test_multiple_active_platforms_kept():
    filtered = filter_by_platform(MIXED, {"Thingiverse", "Thangs"})
    assert [m.platform for m in filtered] == ["Thingiverse", "Thangs"]


def test_all_platforms_active_keeps_everything():
    filtered = filter_by_platform(
        MIXED, {"Printables", "Thingiverse", "Thangs"}
    )
    assert filtered == MIXED


def test_unknown_platform_name_yields_empty():
    """Plataforma activa sin resultados en la lista → lista vacía."""
    assert filter_by_platform(MIXED, {"NoExiste"}) == []


def test_none_means_no_filtering():
    """active=None → sin filtro (todas las plataformas pasan)."""
    assert filter_by_platform(MIXED, None) == MIXED


def test_empty_active_set_yields_empty():
    """Sin ninguna plataforma activa → sin resultados (RF-11 aplicaría)."""
    assert filter_by_platform(MIXED, set()) == []


def test_filter_does_not_mutate_input():
    filtered = filter_by_platform(MIXED, {"Printables"})
    assert len(MIXED) == 4
    assert len(filtered) == 2


def test_filter_applies_before_pagination():
    """RF-9+RF-10: paginar sobre la lista YA filtrada (total coherente)."""
    filtered = filter_by_platform(MIXED, {"Printables"})
    page = paginate(filtered, page=1)
    assert page.total == 2
    assert len(page.items) == 2
    assert page.has_next is False


def test_unified_page_filters_by_active_platform():
    """RF-10: la página unificada acepta el filtro de plataforma activa."""

    def build(platform: str, ids: range, total: int) -> Page:
        return Page(
            items=[model(i, platform) for i in ids],
            page=1,
            page_size=24,
            total=total,
            has_next=False,
        )

    platform_pages = [
        build("Printables", range(10), 10),
        build("Thingiverse", range(10, 30), 20),
    ]
    p1 = unified_page(platform_pages, page=1, active={"Printables"})
    assert p1.total == 10
    assert len(p1.items) == 10
    assert all(m.platform == "Printables" for m in p1.items)
    assert p1.has_next is False  # 10 < 24 tras filtrar


def test_unified_page_without_filter_is_unfiltered():
    platform_pages = [
        Page(items=[model(1, "Printables")], page=1, page_size=24, total=1, has_next=False),
        Page(items=[model(2, "Thingiverse")], page=1, page_size=24, total=1, has_next=False),
    ]
    p1 = unified_page(platform_pages, page=1)
    assert p1.total == 2
    assert [m.platform for m in p1.items] == ["Printables", "Thingiverse"]


def test_filter_of_empty_results():
    assert filter_by_platform([], {"Printables"}) == []
