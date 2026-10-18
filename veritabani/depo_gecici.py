# GECICI KOPYA - ortak arayuz Nehir ile yazilinca bu dosya degisecek
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

@dataclass
class Filtre:
    yas_min: int | None = None
    yas_max: int | None = None
    cinsiyet: str | None = None
    bolge: str | None = None
    teshisler: list[str] = field(default_factory=list)
    haric_lezyon: str | None = None   # FR-06
    haric_hasta: str | None = None
    min_benzerlik: float | None = None  # FR-26

@dataclass
class Sonuc:
    goruntu_id: str
    lezyon_id: str
    benzerlik: float
    teshis: str
    kotu_huylu: bool
    yas: int | None
    cinsiyet: str
    bolge: str
    dosya_yolu: str | None = None
class VakaDeposu(ABC):
    @abstractmethod
    def ara(self, vektor, model: str, k: int, filtre: Filtre) -> list[Sonuc]: ...
    @abstractmethod
    def gruplu_ara(self, vektor, model: str, k: int, filtre: Filtre) -> list[Sonuc]: ...
    @abstractmethod
    def toplu_yukle(self, kayitlar) -> int: ...
    @abstractmethod
    def say(self) -> int: ...