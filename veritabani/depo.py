
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence


@dataclass
class Filtre:
    yas_min: float | None = None
    yas_max: float | None = None
    cinsiyet: str | None = None
    bolge: str | None = None
    teshisler: list[str] = field(default_factory=list)
    haric_lezyon: str | None = None
    haric_hasta: str | None = None
    min_benzerlik: float | None = None
    yalniz_bilinen: bool = False


@dataclass
class Sonuc:
    goruntu_id: str
    lezyon_id: str
    benzerlik: float
    teshis: str | None
    kotu_huylu: bool
    yas: float | None = None
    cinsiyet: str | None = None
    bolge: str | None = None
    dosya_yolu: str | None = None


class VakaDeposu(ABC):

    @abstractmethod
    def ara(
        self,
        vektor: Sequence[float],
        model: str,
        k: int,
        filtre: Filtre,
    ) -> list[Sonuc]:
        pass

    @abstractmethod
    def gruplu_ara(
        self,
        vektor: Sequence[float],
        model: str,
        k: int,
        filtre: Filtre,
    ) -> list[Sonuc]:
        pass

    @abstractmethod
    def say(self) -> int:
        pass

    @abstractmethod
    def toplu_yukle(self, kayitlar: Iterable[Any]) -> int:
        pass
