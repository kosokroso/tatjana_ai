"""Demo za drugo podjetje: Tatjana odgovarja iz podatkov z njegove spletne strani.

Uporablja ga samo demo_klic.py. Ta lokalnemu agentu nastavi DEMO_PODJETJE na pot
do scenarija (JSON s ključem "podjetje"), agent.py pa takrat:
- sestavi nastavitve tu, namesto da jih prenese z našega strežnika,
- klice orodij preusmeri v funkcijo orodje() spodaj.

Tako demo ne bere našega kataloga in ne piše v našo bazo: povpraševanje ali
termin iz demo klica ne pride nikamor. Oblačni agent DEMO_PODJETJE nima, zato
ga ta modul ne zadeva.

Iskanje posnema PHP (DirectMySQLAdapter): katalog po petčrkovnih korenih z AND,
nato OR po številu zadetih besed; baza znanja z mašili in pragom dveh zadetih
besed. Če bi demo iskal bolje od produkcije, bi obljubljal več, kot agent zmore.

Od produkcije se razlikuje v dveh stvareh, obe sta v promptu: naslov in delovni
čas sta zapisana (_na_pamet), razdelek SLOG pa Tatjani pove, naj besedilo s strani
pove po domače. Ko prideta v ai/agent-config.php, velja isto tudi za pravi klic.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import unicodedata
from pathlib import Path

TU = Path(__file__).resolve().parent
PROMPT = TU.parent / "ai" / "system-prompt.txt"

_MESECI = ["januarja", "februarja", "marca", "aprila", "maja", "junija", "julija",
           "avgusta", "septembra", "oktobra", "novembra", "decembra"]
_DNEVI = ["ponedeljek", "torek", "sreda", "četrtek", "petek", "sobota", "nedelja"]

# Iz ai/agent-config.php; mora ostati enako, da se demo vede kot pravi klic.
TELEFONSKI_DODATEK = (
    "\n\n## Posebnosti telefonskega pogovora\n"
    "- Stranka tvojih odgovorov ne vidi zapisanih, zato govori kratko: en do dva stavka naenkrat.\n"
    "- Ko ti stranka pove telefonsko številko ali e-pošto, ju ponovi nazaj po delih in počakaj na potrditev. "
    "Napačno slišan naslov pomeni izgubljeno ponudbo.\n"
    "- Če česa ne slišiš dobro, prosi, naj ponovi, namesto da ugibaš.\n"
    "- Ne naštevaj več kot dveh storitev naenkrat. Po telefonu si tretje nihče ne zapomni.\n"
)

# Podatki demo podjetja so prepisani s spletne strani, zato je Tatjana govorila
# kot reklama: "darilni boni za kulinarično razvajanje, primerni za različne
# priložnosti" (demo Gostilna Pri Hrastu, 12. 12. 2026).
SLOG = (
    "\n## Kako zveniš v tem klicu\n"
    "Kdor pokliče, hoče odgovor človeka, ne opisa s spletne strani. Podatki iz orodij so "
    "prepisani s strani in so pisani, ne govorjeni.\n"
    "- Isto povej po domače, kot bi povedala nekomu, ki stoji pred tabo. Reklamnih besed "
    "(\"razvajanje\", \"celovita ponudba\", \"za različne priložnosti\") ne izgovori.\n"
    "- Najprej kratek odgovor (\"Ja, imamo.\"), nato ena ali dve konkretni podrobnosti, ki "
    "mu prideta prav.\n"
    "- Naenkrat naštej največ tri stvari, brez prilog in dodatkov. Po telefonu si več nihče ne "
    "zapomni. Ostalo povej, če vpraša.\n"
    "- Upoštevaj, kar je povedal o sebi: koliko jih bo, kdo pride, za kdaj gre.\n"
    "- Kadar je naravno, vprašaj nazaj eno kratko stvar, ne pa na koncu vsakega odgovora.\n"
    "- O podjetju govori z \"mi\" in \"pri nas\". Njegovega imena po pozdravu ne ponavljaj.\n"
    "- Uro povej z besedo in samo za dan, po katerem sprašuje: \"do desetih zvečer\", "
    "\"od dvanajstih naprej\".\n"
    "- Česar nimaš potrjenega, povej na kratko, enkrat in brez opravičevanja.\n"
)

MASILA = {
    "ali", "kaj", "kako", "kje", "kdaj", "kdo", "zakaj", "koliko", "tudi", "samo", "lahko",
    "sem", "ste", "sta", "smo", "mi", "vi", "vas", "nas", "vam", "nam", "moj", "vaš", "pri",
    "zelo", "bi", "je", "so", "in", "za", "na", "se", "pa", "ki", "to", "ta", "me", "mu", "ga",
    "jo", "jih", "bil", "bilo", "bila", "bom", "bo",
}

# Samo pri katalogu; oba seznama sta enaka kot v DirectMySQLAdapter.
MASILA_KATALOGA = {
    "cena", "cene", "ceno", "cenik", "stane", "stanejo", "imate", "imam", "imamo", "ima",
    "kakšen", "kakšna", "kakšno", "kakšne", "rad", "rada", "radi", "želim", "želimo", "zanima",
    "prosim", "kot", "ter", "od", "do", "po", "iz", "ob", "en", "ena", "eno", "ne", "ni", "da",
    "če", "še", "že", "ko", "si", "ker", "kar", "vse",
}
SPLOSNI_KORENI = {
    "izdel", "podje", "potre", "stori", "ponud", "nov", "nova", "novo", "nove", "novi", "majhn",
    "manjš",
}

ENOTE = {"paket": "paket", "mesec": "mesec", "projekt": "projekt", "ura": "uro",
         "kos": "kos", "storitev": "storitev", "oseba": "osebo", "noč": "noč", "dan": "dan"}

_podatki: dict | None = None


def podatki() -> dict:
    global _podatki
    if _podatki is None:
        pot = Path(os.environ["DEMO_PODJETJE"])
        _podatki = json.loads(pot.read_text(encoding="utf-8"))["podjetje"]
    return _podatki


def _odgovor(data) -> dict:
    return {"success": True, "data": data, "error": None}


def _ni(sporocilo: str) -> dict:
    return {"success": False, "data": None, "error": sporocilo, "error_code": "not_found"}


# ---------- nastavitve (namesto ai/agent-config.php) ----------

def _podrocja(p: dict) -> str:
    """Razdelek "Področja dela" za to podjetje, namesto našega seznama."""
    imena = [s["name"] for s in p.get("storitve", []) if s.get("name")]
    vrstice = "\n".join(f"{i}. {ime}" for i, ime in enumerate(imena[:8], 1))
    return (
        "## Področja dela\n"
        f"{p['ime']} ponuja:\n{vrstice or '- (seznam storitev poišči z orodjem)'}\n\n"
        "Ko kdo vpraša, kaj ponujamo, naštej največ dve področji in vprašaj, kaj ga zanima. "
        "Podrobnosti, cene in roke vedno preveri z orodjem.\n\n"
    )


def _na_pamet(p: dict) -> str:
    """Naslov in delovni čas, ki ju sodelavka pove brez iskanja.

    Vsak klic orodja prinese mašilo in premor. Na "kje pa ste?" nihče v gostilni
    ne reče "trenutek, preverim". Prompt nastane ob vsakem klicu iz istega vira
    kot orodje, zato podatek ne more zastarati.
    """
    vrstice = [f"- {ime}: {p[kljuc]}" for ime, kljuc in
               (("Naslov", "naslov"), ("Delovni čas", "delovni_cas")) if p.get(kljuc)]
    if not vrstice:
        return ""
    return (
        "\n## Kar veš na pamet\n" + "\n".join(vrstice) + "\n"
        "Na vprašanje o tem odgovori takoj, brez orodja.\n"
    )


def nastavitve() -> dict:
    p = podatki()
    ime, rodilnik, mestnik = p["ime"], p.get("ime_rodilnik") or p["ime"], p.get("ime_mestnik") or p["ime"]
    asistentka = os.getenv("IME_ASISTENTKE") or "Tatjana"

    prompt = PROMPT.read_text(encoding="utf-8")
    for kljuc, vrednost in {
        "{BUSINESS_PHONE}": p.get("telefon", ""),
        "{BUSINESS_EMAIL}": p.get("eposta", ""),
        "{BUSINESS_NAME_RODILNIK}": rodilnik,
        "{BUSINESS_NAME_MESTNIK}": mestnik,
        "{BUSINESS_NAME}": ime,
        "{BUSINESS_DESCRIPTION}": p.get("opis", ""),
        "{ASSISTANT_NAME}": asistentka,
    }.items():
        prompt = prompt.replace(kljuc, vrednost)

    # Naš prompt ima seznam naših področij in en stavek z našim imenom.
    prompt = re.sub(r"## Področja dela\n.*?(?=\n## )", _podrocja(p), prompt, flags=re.S)
    prompt = prompt.replace("Kreativnega spleta", rodilnik).replace("Kreativni Splet", ime)

    if _na_pamet(p):
        prompt = prompt.replace("Delovni čas preveri z orodjem — ne navajaj ga po spominu.",
                                "Delovni čas je v razdelku \"Kar veš na pamet\".")

    prompt += TELEFONSKI_DODATEK
    prompt += (
        "\n## Za katero podjetje delaš\n"
        f"Delaš za podjetje {ime} in govoriš samo o njegovi ponudbi. "
        "Primeri v teh navodilih govorijo o spletnih straneh in AI optimizaciji; to so samo "
        "primeri sloga in vedenja, ne naša ponudba. Kar stranka vpraša o ponudbi, cenah "
        "ali poteku, preveri z orodjem. Česar orodje ne vrne, ne veš.\n"
        "Kadar orodje vrne \"cena ni navedena\", cene ne omenjaj sama. Če stranka po njej "
        "vpraša, povej, da je nimaš pri roki in da jo potrdimo ob rezervaciji ali povpraševanju.\n"
    )
    prompt += _na_pamet(p) + SLOG
    zdaj = dt.datetime.now()
    prompt += (
        f"\n## Trenutni čas\nDanes je {_DNEVI[zdaj.weekday()]}, {zdaj.day}. "
        f"{_MESECI[zdaj.month - 1]} {zdaj.year}, ura je {zdaj:%H:%M}.\n"
    )

    kljucne = [ime] + [s["name"] for s in p.get("storitve", []) if s.get("name")]
    kljucne += ["gmail.com", "siol.net", "afna", "podcrtaj"]
    return {
        "transfer_phone": "",
        "assistant_name": asistentka,
        "stt_keywords": list(dict.fromkeys(kljucne))[:60],
        "business_name": ime,
        "business_phone": p.get("telefon", ""),
        "business_email": p.get("eposta", ""),
        "system_prompt": prompt,
        "greeting": f"Pozdravljeni, tukaj {asistentka} iz {rodilnik}. Kako vam lahko pomagam?",
    }


# ---------- orodja (namesto tools/*.php) ----------

def _koreni(niz: str) -> list[str]:
    deli = [d for d in re.split(r"[^\w]+", niz.lower()) if len(d) >= 2]
    bistveni = [d for d in deli if d not in MASILA and d not in MASILA_KATALOGA]
    return list(dict.fromkeys(d[:5] for d in (bistveni or deli)[:6]))


def _brez_stresic(niz: str) -> str:
    """MySQL (utf8mb4_unicode_ci) ne loči "š" od "s"."""
    return "".join(z for z in unicodedata.normalize("NFD", niz.lower()) if not unicodedata.combining(z))


def cena_za_govor(s: dict) -> str:
    """Kot ProductTool::priceDisplay: brez ",00", "na mesec", "od" pri izhodiščni."""
    cena = s.get("price")
    if cena is None:
        # Ne "cena po dogovoru": pri gostilni ali darilnem bonu zveni čudno,
        # prompt pa jo je Tatjani velel povedati pri vsakem zadetku.
        return "cena ni navedena"
    cena = float(cena)
    if cena.is_integer():
        znesek = f"{int(cena):,}".replace(",", ".")
    else:
        znesek = f"{cena:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    enota = s.get("unit") or "storitev"
    besede = ("na " if enota == "mesec" else "za ") + ENOTE.get(enota, enota)
    return ("od " if s.get("price_from") else "") + f"{znesek} € {besede}"


def _storitve(vsebina: dict) -> dict:
    poizvedba = str(vsebina.get("query", ""))
    koreni = _koreni(poizvedba)
    storitve = [s for s in podatki().get("storitve", []) if s.get("name")]

    def tocke(s: dict, koren: str) -> int:
        koren = _brez_stresic(koren)
        if koren in _brez_stresic(s["name"]):
            return 3
        return int(koren in _brez_stresic(f"{s.get('description') or ''} {s.get('category') or ''}"))

    zadetki = [s for s in storitve if koreni and all(tocke(s, k) for k in koreni)]
    if not zadetki and len(koreni) > 1:
        bistveni = [k for k in koreni if k not in SPLOSNI_KORENI] or koreni
        zadetki = [s for s in storitve if any(tocke(s, k) for k in bistveni)]
        zadetki.sort(key=lambda s: -sum(tocke(s, k) for k in koreni))
    meja = 5 if vsebina.get("action", "search") == "search" else 3
    if not zadetki:
        return _ni(f'Za "{poizvedba}" ni zadetkov v katalogu.')
    return _odgovor([
        {
            "name": s["name"],
            "category": s.get("category", ""),
            "unit": s.get("unit", ""),
            "price": s.get("price"),
            "price_display": cena_za_govor(s),
            "available": True,
            **({"description": s["description"]} if s.get("description") else {}),
        }
        for s in zadetki[:meja]
    ])


def _znanje(vsebina: dict) -> dict:
    besede = [b for b in re.split(r"[^\w]+", str(vsebina.get("query", "")).lower())
              if len(b) >= 4 and b not in MASILA]
    besede = list(dict.fromkeys(besede))[:6]
    najmanj = 2 if len(besede) > 1 else 1
    ocenjeni = []
    for z in podatki().get("znanje", []):
        kljucne = str(z.get("keywords", "")).lower()
        seno = f"{z.get('question', '')} {z.get('answer', '')}".lower() + " " + kljucne
        tocke = sum((2 if b in kljucne else 1) for b in besede if b in seno)
        if besede and tocke >= najmanj:
            ocenjeni.append((tocke, z))
    ocenjeni.sort(key=lambda x: -x[0])
    if not ocenjeni:
        return _odgovor({
            "matches": [],
            "note": "NA TO VPRAŠANJE NIMAMO ZAPISANEGA ODGOVORA. Ne odgovori niti z \"da\" niti z "
                    "\"ne\" in ne sklepaj iz česa drugega. Povej, da tega nimaš potrjenega in da bo "
                    "odgovor potrdil sodelavec.",
        })
    return _odgovor({
        "matches": [{"question": z["question"], "answer": z["answer"]} for _, z in ocenjeni[:3]],
        "note": "Uporabi samo zadetek, katerega vprašanje pomeni isto kot vprašanje stranke. "
                "Če noben zadetek ne odgovarja na to, kar je stranka res vprašala, povej, da tega "
                "nimaš potrjenega.",
    })


def _poslovanje(vsebina: dict) -> dict:
    vrsta = str(vsebina.get("info_type", ""))
    p = podatki()
    vir = {
        "hours": p.get("delovni_cas"),
        "contact": {"telefon": p.get("telefon"), "eposta": p.get("eposta"), "naslov": p.get("naslov")},
        "address": p.get("naslov"),
        "location": p.get("naslov"),
    }.get(vrsta) or p.get("poslovanje", {}).get(vrsta)
    if not vir or (isinstance(vir, dict) and not any(vir.values())):
        return _ni("Tega podatka o poslovanju nimam.")
    return _odgovor(vir)


async def orodje(pot: str, vsebina: dict) -> dict:
    if pot == "product-lookup":
        return _storitve(vsebina)
    if pot == "knowledge-lookup":
        return _znanje(vsebina)
    if pot == "business-info":
        return _poslovanje(vsebina)
    if pot == "submit-inquiry":
        # Demo ne piše nikamor: ne v našo bazo ne podjetju.
        return _odgovor({"id": 0, "message": "Povpraševanje je zabeleženo. Podjetje se vam oglasi."})
    if pot == "appointment":
        return _ni("Prostih terminov ni mogoče preveriti; termin potrdi podjetje.")
    return _ni("Tega podatka nimam.")
