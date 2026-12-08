# src/stlhub/core/adapters/__init__.py — adaptadores por plataforma (spec 001)
# RF-1: un adaptador por cada uno de los 8 repositorios de la spec.
from stlhub.core.adapters.base import BaseRepositoryAdapter
from stlhub.core.adapters.crealitycloud import CrealityCloudAdapter
from stlhub.core.adapters.cults3d import Cults3DAdapter
from stlhub.core.adapters.makeronline import MakerOnlineAdapter
from stlhub.core.adapters.makerworld import MakerWorldAdapter
from stlhub.core.adapters.mymimifactory import MyMiniFactoryAdapter
from stlhub.core.adapters.printables import PrintablesAdapter
from stlhub.core.adapters.thangs import ThangsAdapter
from stlhub.core.adapters.thingiverse import ThingiverseAdapter
from stlhub.core.models import Credentials

# Orden de la spec: influye en el orden estable de fusión (RF-9).
ADAPTER_CLASSES: tuple[type[BaseRepositoryAdapter], ...] = (
    ThingiverseAdapter,
    PrintablesAdapter,
    Cults3DAdapter,
    MyMiniFactoryAdapter,
    CrealityCloudAdapter,
    MakerWorldAdapter,
    ThangsAdapter,
    MakerOnlineAdapter,
)


def default_adapters(
    credentials: dict[str, Credentials] | None = None,
) -> list[BaseRepositoryAdapter]:
    """Las 8 plataformas de la spec, con credenciales aplicadas por plataforma.

    Cada clase expone `platform_name` (= `capability.platform`), la clave del
    mapa `credentials`; sin credenciales quedan en modo invitado/auto-omisión
    (RF-4/RF-5). Se crean instancias NUEVAS en cada llamada (estado sin
    compartir entre búsquedas).
    """
    credentials = credentials or {}
    return [
        cls(credentials=credentials.get(cls.platform_name)) for cls in ADAPTER_CLASSES
    ]
