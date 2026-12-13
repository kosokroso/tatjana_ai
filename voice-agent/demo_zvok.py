"""Zvok demo klica: kaj se s posnetkom sme zgoditi po pogovoru in kaj ne.

Tatjana ostane, kakršna je bila. Njenih besed, mašil, premorov in časa, ki ga
potrebuje za odgovor, se ta modul ne dotakne: kdor posnetek sliši, sliši njeno
pravo hitrost.

Stranka je igralec, zato se jo sme urediti. AI stranka pred vsakim stavkom
molči okrog 3 s (čaka konec govora, sestavi odgovor, naredi glas), človek pa
0,3 do 0,9 s. Prav ti premori, digitalna ničla med stavki in studijsko čist glas
so posnetek Gostilne Pri Hrastu (12. 12. 2026) delali robotski: 40 % ga je bila
tišina. Zato se skrajša samo premor med Tatjaninim koncem in strankinim začetkom.

Uporablja ga samo demo_klic.py. Telefonski agent ga ne uvozi.
"""

from __future__ import annotations

import random
from collections.abc import Callable

import numpy as np

# Tatjana premor nad VAD_TISINA (0,55 s) razume kot konec govora in skoči v besedo.
NAJVEC_PREMOR = 0.42

# Koliko človek po telefonu počaka, preden odgovori.
ODZIV_OD, ODZIV_DO = 0.3, 0.9

GLASNOST_DB = -20.0
SUM_DB = -58.0


def _ravni(x: np.ndarray, sr: int) -> np.ndarray:
    """Glasnost v dBFS za vsakih 10 ms."""
    okno = sr // 100
    n = len(x) // okno
    if not n:
        return np.empty(0)
    return 10 * np.log10((x[: n * okno].reshape(n, okno) ** 2).mean(axis=1) + 1e-10)


def _glasnost_govora(x: np.ndarray, sr: int) -> float | None:
    ravni = _ravni(x, sr)
    govor = ravni[ravni > -50]
    return float(10 * np.log10((10 ** (govor / 10)).mean())) if len(govor) else None


def odseki(x: np.ndarray, sr: int, najmanj_premor: float = 0.2) -> list[tuple[int, int]]:
    """Kje je govor, v vzorcih. Premor, krajši od najmanj_premor, ne loči odsekov."""
    glasnost = _glasnost_govora(x, sr)
    if glasnost is None:
        return []
    okno = sr // 100
    izid: list[list[int]] = []
    for i in np.nonzero(_ravni(x, sr) > glasnost - 27)[0]:
        od, do = int(i) * okno, (int(i) + 1) * okno
        if izid and od - izid[-1][1] < najmanj_premor * sr:
            izid[-1][1] = do
        else:
            izid.append([od, do])
    # Posamezen pok ali vdih ni govor.
    return [(od, do) for od, do in izid if do - od >= 0.04 * sr]


def strni_premore(x: np.ndarray, sr: int) -> np.ndarray:
    """Strankin odgovor brez tišine na robovih in brez premorov, ki bi jih Tatjana
    razumela kot konec govora. Daljši premor ostane daljši, samo vsi so krajši."""
    govor = odseki(x, sr)
    if not govor:
        return x
    rob, preliv = int(0.06 * sr), int(0.01 * sr)
    izid = x[max(0, govor[0][0] - rob) : govor[0][1]]
    for (_, konec), (zacetek, konec_naslednjega) in zip(govor, govor[1:]):
        premor = zacetek - konec
        polovica = int(min(premor, min(NAJVEC_PREMOR, 0.2 + 0.25 * premor / sr) * sr)) // 2
        prej, potem = x[konec : konec + polovica], x[zacetek - polovica : konec_naslednjega]
        # Preliv namesto reza, da se vdih sredi premora ne sliši kot pok.
        rampa = np.linspace(0, 1, preliv, dtype=x.dtype)
        spoj = prej[-preliv:] * (1 - rampa) + potem[:preliv] * rampa
        izid = np.concatenate([izid, prej[:-preliv], spoj, potem[preliv:]])
    return np.concatenate([izid, x[govor[-1][1] : govor[-1][1] + rob]])


def _filter(x: np.ndarray, sr: int, odziv: Callable[[np.ndarray], np.ndarray]) -> np.ndarray:
    # Dolžina na potenco števila 2: pri poljubni je FFT treh minut trajal 18 s.
    n = 1 << len(x).bit_length()
    return np.fft.irfft(np.fft.rfft(x, n) * odziv(np.fft.rfftfreq(n, 1 / sr)), n)[: len(x)]


def _po_telefonu(x: np.ndarray, sr: int) -> np.ndarray:
    """Pas mobilnega klica. Glasova se tako ločita, visoki sikajoči zvoki
    umetnega glasu pa odpadejo."""
    return _filter(x, sr, lambda f: 1 / np.sqrt(1 + (150 / np.maximum(f, 1)) ** 6)
                   / np.sqrt(1 + (f / 6500) ** 12))


def _sum_prostora(n: int, sr: int) -> np.ndarray:
    """Tih šum sobe. Brez njega je med stavki popolna tišina, ki je v klicu ni."""
    nakljucje = np.random.default_rng(11)
    sum_ = _filter(nakljucje.standard_normal(n), sr, lambda f: (f > 70) / np.sqrt(1 + (f / 300) ** 2))
    sum_ *= 10 ** (SUM_DB / 20) / (np.sqrt((sum_**2).mean()) + 1e-12)
    tocke = np.arange(0, n + 2 * sr, 2 * sr)
    return sum_ * np.interp(np.arange(n), tocke, nakljucje.uniform(0.75, 1.25, len(tocke)))


def _zvonjenje(sr: int) -> np.ndarray:
    """En slovenski klicni ton (425 Hz, 1 s) in trenutek, da kdo dvigne."""
    t = np.arange(sr) / sr
    rampa = np.clip(np.minimum(t, 1 - t) / 0.02, 0, 1)
    ton = 10 ** (-27 / 20) * np.sqrt(2) * np.sin(2 * np.pi * 425 * t) * rampa
    return np.concatenate([np.zeros(sr // 3), ton, np.zeros(int(0.7 * sr))])


def uredi(
    sledi: dict[str, np.ndarray], stranka: str, sr: int
) -> tuple[np.ndarray, Callable[[float], float]]:
    """Posnete sledi (vsak govorec svojo, enako dolge, -1..1) zmeša v posnetek.

    Vrne še preslikavo časa pogovora (s) v čas posnetka (s), za podnapise.
    """
    govor = sorted(
        (od, do, ime == stranka) for ime, x in sledi.items() for od, do in odseki(x, sr)
    )
    if not govor:
        raise ValueError("na posnetku ni govora")
    dolzina = max(len(x) for x in sledi.values())

    # Rezi: (začetek, dolžina). Prvi odstrani tišino pred prvo besedo.
    nakljucje = random.Random(7)
    rezi = [(0, max(0, govor[0][0] - sr // 10))]
    konec, zadnja_tatjana = govor[0][1], not govor[0][2]
    for od, do, je_stranka in govor[1:]:
        if je_stranka and zadnja_tatjana and od > konec:
            odvec = od - konec - int(nakljucje.uniform(ODZIV_OD, ODZIV_DO) * sr)
            if odvec > 0:
                rezi.append((konec + (od - konec - odvec) // 2, odvec))
        if do > konec:
            konec, zadnja_tatjana = do, not je_stranka
    rep = min(dolzina, konec + int(0.9 * sr))

    obdrzi = np.ones(dolzina, dtype=bool)
    obdrzi[rep:] = False
    for od, koliko in rezi:
        obdrzi[od : od + koliko] = False

    zacetek = _zvonjenje(sr)
    mes = np.zeros(int(obdrzi.sum()))
    for ime, x in sledi.items():
        x = np.pad(x.astype(np.float64), (0, dolzina - len(x)))
        if ime == stranka:
            x = _po_telefonu(x, sr)
        glasnost = _glasnost_govora(x, sr)
        if glasnost is not None:
            mes += (x * 10 ** ((GLASNOST_DB - glasnost) / 20))[obdrzi]
    mes = np.concatenate([zacetek, mes])
    mes += _sum_prostora(len(mes), sr)
    izteg = sr // 2
    mes[-izteg:] *= np.linspace(1, 0, izteg)

    # Vrhove zaobli, namesto da bi jih odrezal.
    vrh = np.abs(mes)
    mes = np.where(vrh > 0.8, np.sign(mes) * (0.8 + 0.19 * np.tanh((vrh - 0.8) / 0.19)), mes)

    def cas(t: float) -> float:
        v = t * sr
        return (len(zacetek) + v - sum(min(koliko, max(0.0, v - od)) for od, koliko in rezi)) / sr

    return (mes * 32767).astype(np.int16), cas
