"""Preveri, da predloga nastavitev pozna vse, kar bere koda.

Zagon iz mape voice-agent:
    python test_predloga.py

Zakaj obstaja: nova stranka začne s predlogo. Do 24. 12. 2026 je vračala že
odpravljene napake: `OBRATI_BREZ_ORODJA=10` je 11. 10. 2026 odložil zdrav klic,
`CRKE_MALE` in `ODSTRANI_SUM` pa v njej sploh ni bilo. Teče brez livekit-agents in
ne odpre nobene prave datoteke .env.
"""

import ast
import re
from pathlib import Path

MAPA = Path(__file__).parent
KODA = ("agent.py", "restavracija.py", "miza_pravila.py", "eposta.py", "izgovorjava.py")
# Samo za delo na razvojnem računalniku, v agenta v oblaku ne gredo.
SAMO_LOKALNO = {"DEMO_PODJETJE", "DEMO_POSNETEK", "MIZA_ENV"}
# Te berejo knjižnice in ne naša koda.
BEREJO_KNJIZNICE = {
    "LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET", "OPENAI_API_KEY", "AZURE_SPEECH_REGION",
}


# OpenAI jih ugasne: glas 6. 1. 2027, modele 14. 1. 2027, prepis 26. 2. 2027.
# Vir: https://developers.openai.com/api/docs/deprecations, prebrano 25. 12. 2026.
UGASNEJO = {
    "tts-1", "tts-1-hd", "gpt-4o-mini-tts",
    "gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini",
    "whisper-1", "gpt-4o-transcribe", "gpt-4o-mini-transcribe",
}


def privzeti_modeli() -> dict[str, str]:
    """Modeli, s katerimi začne nova namestitev: privzetki v kodi in predlogah."""
    vzorci = (
        (("agent.py", "restavracija.py"), r'getenv\("(\w*MODEL)", "([^"]+)"\)'),
        ((".env.example", "miza.env.example"), r"^(\w*MODEL)=(\S+)"),
        (("../config.example.php", "../setup.php"), r"^define\('(\w*MODEL)', *'([^']+)'\)"),
    )
    return {
        f"{datoteka}: {ime}": model
        for datoteke, vzorec in vzorci
        for datoteka in datoteke
        for ime, model in re.findall(vzorec, (MAPA / datoteka).read_text(encoding="utf-8"), re.M)
    }


def spremenljivke_v_kodi() -> set[str]:
    najdene = set()
    for ime in KODA:
        for del_kode in ast.walk(ast.parse((MAPA / ime).read_text(encoding="utf-8"))):
            # Del imen je v seznamih ("min_endpointing_delay", "KONEC_MIN"), zato
            # ne iščemo samo klicev getenv, ampak vsako besedilo s tako obliko.
            if isinstance(del_kode, ast.Constant) and isinstance(del_kode.value, str):
                if re.fullmatch(r"[A-Z][A-Z0-9]*(_[A-Z0-9]+)+", del_kode.value):
                    najdene.add(del_kode.value)
            if isinstance(del_kode, ast.Call) and ast.unparse(del_kode.func) in ("os.getenv", "os.environ.get"):
                if isinstance(del_kode.args[0], ast.Constant):
                    najdene.add(del_kode.args[0].value)
    return najdene


def predloga(datoteka: str) -> tuple[dict[str, str], set[str]]:
    """Vklopljene nastavitve z vrednostmi in vse omenjene, tudi zakomentirane."""
    vklopljene, omenjene = {}, set()
    for vrstica in (MAPA / datoteka).read_text(encoding="utf-8").splitlines():
        ujeto = re.match(r"(#?)\s?([A-Z][A-Z0-9_]+)=(.*)$", vrstica)
        if ujeto:
            omenjene.add(ujeto.group(2))
            if not ujeto.group(1):
                vklopljene[ujeto.group(2)] = ujeto.group(3).strip()
    return vklopljene, omenjene


if __name__ == "__main__":
    koda = spremenljivke_v_kodi()
    assert {"KONEC_MIN", "PREDCASNO", "TOOL_SECRET"} <= koda, koda  # iskanje samo deluje
    vklopljene, omenjene = predloga(".env.example")
    _, miza = predloga("miza.env.example")

    manjka = koda - SAMO_LOKALNO - omenjene - miza
    assert not manjka, f"v predlogi manjka: {sorted(manjka)}"
    # Kar bere samo restavracija, sodi v njeno predlogo; vse drugo rabi tudi Tatjana.
    tuje = {i for i in koda - SAMO_LOKALNO - omenjene if not i.startswith("MIZA_")}
    assert not tuje, f"v .env.example manjka: {sorted(tuje)}"
    odvec = (omenjene | miza) - koda - BEREJO_KNJIZNICE
    assert not odvec, f"tega koda ne bere več: {sorted(odvec)}"

    agent = (MAPA / "agent.py").read_text(encoding="utf-8")
    privzeto = re.search(r"^OBRATI_BREZ_ORODJA_PRIVZETO = (\d+)$", agent, re.M).group(1)
    assert vklopljene["OBRATI_BREZ_ORODJA"] == privzeto, vklopljene["OBRATI_BREZ_ORODJA"]
    # Pot brez /api gostitelj od 24. 11. 2026 zavrača s 403.
    assert vklopljene["TOOLS_BASE_URL"].endswith("/api"), vklopljene["TOOLS_BASE_URL"]
    # Vrednosti, ki so v rabi na delujočih številkah (PROJEKT.md, "Stikala za glas").
    for ime, vrednost in (("VAD_TISINA", "0.4"), ("CRKE_MALE", "1"), ("ODSTRANI_SUM", "1"), ("OGREJ_PROMPT", "1")):
        assert vklopljene.get(ime) == vrednost, (ime, vklopljene.get(ime))

    modeli = privzeti_modeli()
    assert len(modeli) >= 8, modeli  # iskanje samo deluje
    ugasnejo = {kje: model for kje, model in modeli.items() if model in UGASNEJO}
    assert not ugasnejo, f"model ugasne: {ugasnejo}"
    print("vse v redu")
