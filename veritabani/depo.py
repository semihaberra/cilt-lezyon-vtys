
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
    def say(self, kopyalar_dahil: bool = False) -> int:
        pass

    @abstractmethod
    def toplu_yukle(self, kayitlar: Iterable[Any]) -> int:
        pass

    @abstractmethod
    def guncelle(
        self,
        goruntu_id: str,
        payload: dict | None = None,
        vektorler: dict | None = None
    ) -> bool:
        pass

    @abstractmethod
    def sil(self, goruntu_id: str) -> bool:
        pass

    @abstractmethod
    def kimlikler(
        self,
        *,
        kopyalar_dahil: bool = True
    ) -> set[str]:
        pass

    @abstractmethod
    def olasi_kopyalar(
        self,
        model: str = "clip",
        esik: float = 0.99,
        *,
        komsu_sayisi: int = 10
    ) -> list[dict]:
        pass
