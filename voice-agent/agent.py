"""
Glasovni agent za telefonske klice.

Kaj dela: sprejme klic prek LiveKit, posluša, govori, in kadar potrebuje
podatek, pokliče iste HTTP endpointe kot besedilni klepet
(https://.../asistent/tools/*.php). Poslovna logika ostane na PHP strani —
tu ni nobenega pravila o cenah, zalogi ali preverjanju naročil.

Sistemski prompt se ob zagonu prenese s strežnika (ai/agent-config.php), da
sta besedilni in glasovni asistent vedno enaka. Sprememba imena podjetja v
config.php velja za oba, brez posega v to datoteko.

Zagon:
    pip install -r requirements.txt
    python agent.py console     # preizkus prek računalnika, brez telefona
    python agent.py dev         # poveže se na LiveKit, sprejema klice
"""

import asyncio
import dataclasses
import importlib
import logging
import os
import random
import re
import time
import uuid

import httpx
from dotenv import load_dotenv
from livekit import agents
from livekit.agents import (
    DEFAULT_API_CONNECT_OPTIONS,
    Agent,
    AgentSession,
    APITimeoutError,
    CloseReason,
    RunContext,
    function_tool,
    llm,
    room_io,
    tts,
)
from livekit.plugins import azure, openai, silero

from eposta import (
    brez_stresic,
    izgovori_eposte,
    je_naslov,
    meja_pred_naslovom,
    popravi_naslov,
    prebran_naslov,
    sestavi_naslov,
)
from izgovorjava import besedilo_za_govor, meja_za_govor

load_dotenv()

# Vtičnik ElevenLabs se mora prijaviti v glavni niti. V oblaku teče vsak klic v
# svojem procesu in pozni uvoz v izberi_glas zadošča; lokalno na Windows LiveKit
# klice poganja v nitih in pozni uvoz pade z "Plugins must be registered on the
# main thread" (demo_klic.py --env .env.v2, 11. 12. 2026).
if os.getenv("TTS_PONUDNIK") == "elevenlabs":
    from livekit.plugins import elevenlabs  # noqa: F401

log = logging.getLogger("tatjana")

TOOLS_BASE_URL = os.environ["TOOLS_BASE_URL"].rstrip("/")
# Demo za drugo podjetje (demo_klic.py --stran): nastavitve in orodja pridejo iz
# lokalne datoteke, ne z našega strežnika. Oblak te spremenljivke nima.
DEMO_PODJETJE = os.getenv("DEMO_PODJETJE")
TOOL_SECRET = os.environ["TOOL_SECRET"]

# Telefonski klic ne sme obstati. Če endpoint ne odgovori v nekaj sekundah,
# je bolje povedati, da sistem ne odgovarja, kot pustiti tišino.
TIMEOUT_SEKUND = 6.0


# Toliko neuspelih preverjanj projekta v enem klicu. Številke so zaporedne in v
# desetih minutah bi jih klicatelj preizkusil šestdeset. Strežnik ima še dnevno mejo.
NEUSPELIH_PROJEKTOV = 3

# Povezava se odpre enkrat in ostane odprta. Nova povezava na vsak klic pomeni
# novo rokovanje TLS, kar je po telefonu slišnih 100 do 300 milisekund.
_odjemalec: httpx.AsyncClient | None = None


def odjemalec() -> httpx.AsyncClient:
    global _odjemalec
    if _odjemalec is None:
        _odjemalec = httpx.AsyncClient(
            timeout=TIMEOUT_SEKUND,
            headers={"X-Tool-Secret": TOOL_SECRET},
            limits=httpx.Limits(max_keepalive_connections=4, keepalive_expiry=120.0),
        )
    return _odjemalec


async def poklici_orodje(pot: str, vsebina: dict) -> dict:
    """Pokliče PHP endpoint in vrne dekodiran odgovor. Meri, koliko je trajalo."""
    if DEMO_PODJETJE:
        import demo_podjetje
        return await demo_podjetje.orodje(pot, vsebina)
    zacetek = time.perf_counter()
    try:
        r = await odjemalec().post(f"{TOOLS_BASE_URL}/tools/{pot}.php", json=vsebina)
        odgovor = r.json()
        meritev("orodje:" + pot, zacetek)
        return odgovor
    except Exception as e:  # noqa: BLE001 — karkoli gre narobe, klic mora teči naprej
        meritev("orodje:" + pot + ":napaka", zacetek)
        log.warning("orodje %s ni odgovorilo: %s", pot, e)
        return {
            "success": False,
            "data": None,
            "error": "Sistem trenutno ne odgovori.",
        }


# Kaj je v tem klicu odpovedalo. Ob koncu gre na strežnik, ta pa pošlje pošto: dnevnika
# v LiveKit nihče ne gleda. Globalno zadošča, ker LiveKit vsak klic pelje v svojem procesu.
_okvare: list[str] = []
VRSTE_OKVAR = {"stt_error": "prepis", "llm_error": "model", "tts_error": "glas"}


def zabelezi_okvaro(kaj: str, napaka: object = None) -> None:
    """Zapiše vrsto in kodo napake, ne njenega besedila: v njem je lahko del pogovora."""
    if napaka is not None:
        koda = getattr(napaka, "status_code", None)
        kaj += f" ({type(napaka).__name__}{f' {koda}' if koda and koda > 0 else ''})"
    if kaj not in _okvare:
        _okvare.append(kaj)


async def vprasaj_vratarja(
    dejanje: str, klicatelj: str, sekund: int = 0, krisp: bool = False
) -> dict:
    """Vpraša strežnik, ali sme klic naprej, in mu sporoči, koliko je trajal.

    Števci morajo živeti na gostovanju in ne tukaj. Ta agent teče v LiveKit
    Cloud, kjer se replika lahko kadar koli ustavi in zažene znova s praznim
    diskom — števec v agentu bi se vrnil na nič ravno takrat, ko bi bil najbolj
    potreben, in več replik hkrati bi štelo vsaka zase.
    """
    vsebina = {"action": dejanje, "caller": klicatelj, "agent": ime_agenta()}
    if dejanje == "end":
        vsebina["seconds"] = sekund
        vsebina["krisp"] = krisp
        if _okvare:
            vsebina["okvara"] = ", ".join(_okvare)
            _okvare.clear()

    try:
        r = await odjemalec().post(f"{TOOLS_BASE_URL}/ai/call-guard.php", json=vsebina)
        return r.json()
    except Exception as e:  # noqa: BLE001
        # Če vratar ne odgovori, klic spustimo skozi. Nedosegljiv strežnik na
        # gostovanju ne sme pomeniti, da telefon podjetja obmolkne — to bi bila
        # večja škoda od ene prekoračene meje.
        log.warning("vratar ni odgovoril (%s): %s", dejanje, e)
        return {"allow": True}


async def zapisi_pogovor(session: AgentSession, klic_id: str) -> None:
    """Pošlje potek pogovora v dnevnik podjetja.

    Telefonski agent teče v oblaku in orodja kliče po HTTP, zato se je v dnevnik
    podjetja zapisalo, katera orodja je klical, ne pa, kaj je povedal.
    admin/pogovori.php je tako pokrival samo klepet na strani. Stranka, ki
    plačuje vzdrževanje, hoče videti, kaj je asistentka povedala njenim
    klicateljem — in "poglej v LiveKit" ni odgovor.

    Zapis gre v isti dnevnik in v isti obliki kot klepet, zato ga obstoječa
    stran prikaže brez spremembe.
    """
    try:
        zgodovina = session.history.items
    except Exception as e:  # noqa: BLE001
        log.warning("zgodovine pogovora ni bilo mogoče prebrati: %s", e)
        return

    obrati: list[dict] = []
    tekoci: dict | None = None

    for vnos in zgodovina:
        vloga = getattr(vnos, "role", None)
        if vloga is None:
            # Klic orodja ni sporočilo; zabeležimo samo ime, da se vidi, ali je
            # asistentka ceno preverila ali si jo izmislila.
            ime = getattr(vnos, "name", None)
            if ime and tekoci is not None:
                tekoci["tool_calls"].append(str(ime))
            continue

        besedilo = besedilo_sporocila(vnos)
        if not besedilo:
            continue

        if vloga == "user":
            if tekoci is not None:
                obrati.append(tekoci)
            tekoci = {"user_message": besedilo, "assistant_message": "", "tool_calls": []}
        elif vloga == "assistant":
            if tekoci is None:
                # Pozdrav pride pred prvim vprašanjem stranke.
                tekoci = {"user_message": "", "assistant_message": "", "tool_calls": []}
            # Daljši odgovor pride v več delih; sestavimo ga nazaj v enega.
            tekoci["assistant_message"] = (tekoci["assistant_message"] + " " + besedilo).strip()

    if tekoci is not None:
        obrati.append(tekoci)

    if not obrati:
        return

    try:
        await odjemalec().post(
            f"{TOOLS_BASE_URL}/ai/log-conversation.php",
            json={"call_id": klic_id, "source": "telefon", "turns": obrati},
        )
        log.info("pogovor zapisan: %d obratov", len(obrati))
    except Exception as e:  # noqa: BLE001
        # Klic je že končan. Neuspel zapis ne sme ničesar podreti.
        log.warning("pogovora ni bilo mogoče zapisati: %s", e)


def besedilo_sporocila(vnos) -> str:
    """Vsebina sporočila je lahko niz ali seznam delov."""
    vsebina = getattr(vnos, "content", None)
    if isinstance(vsebina, str):
        return vsebina.strip()
    if isinstance(vsebina, list):
        deli = [d.strip() for d in vsebina if isinstance(d, str) and d.strip()]
        return " ".join(deli)
    return ""


def zakrij_naslov(naslov: str) -> str:
    """Za dnevnik: iz njega se vidi domena, stranka pa ne. Besed stranke tja ne pišemo."""
    pred, _, domena = naslov.rpartition("@")
    return f"{pred[:1]}***@{domena}"


def meritev(kaj: str, zacetek: float) -> None:
    """Zapiše trajanje koraka.

    Brez tega se optimizira po občutku. Po nekaj pravih klicih se iz dnevnika
    vidi, ali čas požre prepis, model, orodje ali govor — in samo tisto je
    vredno popravljati.
    """
    log.info("MERITEV %s %.0f ms", kaj, (time.perf_counter() - zacetek) * 1000)


# Mašila pred klicem orodja. Povedo nekaj — "preverim", "zapišem" — in
# zapolnijo čas, ko res nekaj teče. Prazni medmeti sem ne sodijo: "mhm" v
# tišini pogovor razseka, namesto da bi tekel.
#
# Ena sama stalna besedna zveza je sama po sebi znak, da govoriš s strojem —
# človek vsakič reče nekaj malo drugače.
MAŠILA = {
    "isce": ["Trenutek, preverim.", "Samo hip, pogledam v ponudbo.", "Moment, pogledam."],
    "projekt": ["Samo trenutek, pogledam.", "Trenutek, poiščem.", "Hip, preverim."],
    "podatki": ["Trenutek.", "Samo hip.", "Moment."],
    "zapis": ["Zabeležim.", "Dobro, zapišem.", "Zapišem."],
}

# Kar je bilo nazadnje izrečeno, tokrat ne pride na vrsto. Dve enaki besedi
# zapored sta bolj opazni kot ena sama ponovljena čez pet stavkov.
_zadnje: dict[str, str] = {}


def izberi_masilo(sklop: str) -> str:
    moznosti = MAŠILA[sklop]
    izbira = [m for m in moznosti if m != _zadnje.get(sklop)] or moznosti
    _zadnje[sklop] = random.choice(izbira)
    return _zadnje[sklop]


# Najmanjši razmik med dvema mašiloma. Model pogosto sproži več orodij
# zaporedoma; brez razmika se mašila postavijo v vrsto in sogovornik sliši
# "Trenutek, preverim. Samo hip, pogledam. Trenutek." enega za drugim.
MASILO_RAZMIK_SEK = 8.0

# Tišina med mašilom in odgovorom. Brez nje odgovor pride takoj za
# "Moment, pogledam." in zveni, kot da ni pogledala ničesar (Luka, 12. 12. 2026:
# "po vsakem tem bi morala počakati 1-2 s"). Šteje od konca mašila: če je
# orodje počasno in je tišina že nastala, se ne podaljša.
PREMOR_PO_MASILU_SEK = float(os.getenv("PREMOR_PO_MASILU", "1.2"))
_CRKE_MASIL = {re.sub(r"\W+", "", m).lower() for moznosti in MAŠILA.values() for m in moznosti}


def je_masilo(besedilo: str) -> bool:
    """Ali je govor, kolikor ga je že prišlo, mašilo.

    Primerja samo črke: LiveKit kratek govor pošlje po kosih ("Moment, pogledam"
    in "."). Primerjava s celim stavkom ga ni prepoznala, zato je mašilo čakalo
    samo nase in pred odgovorom je bilo 6 s tišine (13. 12. 2026).
    """
    crke = re.sub(r"\W+", "", besedilo).lower()
    return bool(crke) and any(m.startswith(crke) for m in _CRKE_MASIL)


async def mašilo(context: RunContext, sklop: str, stanje: dict) -> None:
    """Reče kratko potrdilo, medtem ko v ozadju teče klic orodja.

    Brez tega je v slušalki ena do dve sekundi tišine in klic zveni pokvarjeno.
    Klic s tem ni hitrejši, a sogovornik ve, da se nekaj dogaja — enako kot
    človek reče "trenutek, preverim".

    Izreče se samo enkrat na več orodij: tri potrdila zapored so slabša od
    tišine, ker zvenijo kot pokvarjen posnetek.
    """
    zdaj = time.perf_counter()
    if zdaj - stanje.get("zadnje", 0.0) < MASILO_RAZMIK_SEK:
        return

    try:
        # Kadar asistentka že govori, mašilo ne zapolni tišine — samo se postavi
        # za njen odgovor v vrsto in ga zamakne.
        if context.session.agent_state == "speaking":
            return
        rocaj = context.session.say(izberi_masilo(sklop), add_to_chat_ctx=False)
        stanje["zadnje"] = zdaj
        stanje["rocaj"] = rocaj
        stanje.pop("konec", None)
        rocaj.add_done_callback(lambda _: stanje.__setitem__("konec", time.perf_counter()))
    except Exception as e:  # noqa: BLE001 — mašilo ne sme nikoli podreti klica
        log.debug("mašila ni bilo mogoče izgovoriti: %s", e)


async def premor_po_masilu(stanje: dict) -> None:
    """Počaka, da od konca mašila mine PREMOR_PO_MASILU_SEK.

    Čaka samo zvok: model in glas odgovor medtem že pripravljata, zato premor
    ni daljši od nastavljenega. Funkcija, ne metoda, ker si tts_node izposodi
    tudi restavracija.py.
    """
    rocaj = stanje.pop("rocaj", None)
    if rocaj is None:
        return
    try:
        if not rocaj.done():
            # Najdaljše mašilo z začetkom glasu traja pod 3 s.
            await asyncio.wait_for(rocaj.wait_for_playout(), timeout=4.0)
        ostane = PREMOR_PO_MASILU_SEK - (time.perf_counter() - stanje.get("konec", time.perf_counter()))
        if ostane > 0:
            await asyncio.sleep(ostane)
    except Exception as e:  # noqa: BLE001 — premor ne sme ustaviti odgovora
        log.warning("premor po mašilu ni uspel: %r", e)


# Nadomestki, ki jih model vpiše, kadar podatka nima. Zapisano povpraševanje s
# takim poljem je slabše od nobenega: nekdo ga bo poskusil poklicati.
NADOMESTKI = {
    "ime", "ime priimek", "ime in priimek", "neznano", "ni podano", "ni znano",
    "stranka", "n/a", "na", "xxx", "test", "brez", "-", "--", "?", "...",
    "telefon", "telefonska", "telefonska številka", "e-pošta", "email",
    "example@example.com", "test@test.com", "info@example.com",
}


# Razlogi, ob katerih preveza ne pride v poštev, ker klicatelj potrebuje reševalce.
# Cele besede in zveze, brez strešic. Do 25. 12. 2026 so bili tu deli besed in na 112
# je napotilo prave stranke: "gori" je v "Nova Gorica" in "kategorija", "nujn" v
# "nujno želi govoriti", "padla" v "stran je padla". Lažen zadetek stranko odžene,
# spregledan nujni primer pa stane sekunde, ki jih ni.
_OSEBA = (
    r"(?:nekdo|oseba|clovek|moski|zenska|otrok|dojencek|fant|deklica|punca|mama|mati|oce|"
    r"ata|babica|dedek|zena|moz|sin|hci|hcerka|brat|sestra|soseda?|prijatelj\w*|delav(?:ec|ka)|"
    r"sodelav(?:ec|ka)|gospa|gospod|stranka|klicatelj\w*)"
)
_POMOZNE = r"(?: (?:je|sta|so|mi|mu|ji|nam|vam|jim|pravkar|ravnokar))*"
NUJNI_PRIMERI = re.compile(
    r"\b(?:"
    r"reseval(?:ec|[cn]\w+)|resil(?:ec|[cn]\w+)|infarkt\w*|srcn\w+ (?:napad|zastoj)\w*"
    r"|(?:mozgansk\w+|zadel\w*(?: \w+){0,2}) kap|kri|krvavi\w*|nezavest\w*"
    r"|ne (?:more )?diha\w*|ne more vstati|zastrup\w*|utaplja\w*|utopil\w*"
    # Ne kraj ("v Kranjski Gori") in ne lučka na armaturi.
    r"|(?<!kranjski )(?<!crni )(?<!sveti )(?<!smarni )(?<!stari )(?<!luc )(?<!lucka )"
    r"gori(?:jo)?(?! (?:\w+ )?luc)"
    rf"|{_OSEBA}{_POMOZNE} pad(?:el|la|li)|pad(?:el|la|li){_POMOZNE} {_OSEBA}"
    r"|pad(?:el|la|li)(?: \w+)? (?:po stopnicah|s stopnic|z lestve|z drevesa|s kolesa|z balkona)"
    r")\b"
)

# Te besede pove tudi stranka z nujno zadevo ("nujen primer, stran ne deluje",
# "naročilo številka 112"), zato štejejo samo, kadar v razlogu ni sledi o poslu.
MORDA_NUJNI = re.compile(
    r"\b(?:11[23]|nuj(?:en|n\w+) primer\w*"
    r"|nujn\w+ (?:\w+ )?(?:pomoc|zdravnik)\w*(?! (?:sodelav|clovek|tehnik))"
    r"|policij[aeio]|policist\w*|gasil(?:ec|c\w+)"
    r"|(?<!po )(?:nesrec[aeio]|pozar(?:a|u|om|i)?)"
    r")\b"
)
POSLOVNA_ZADEVA = re.compile(
    r"\b(?:splet\w*|stran(?:i|jo)?|streznik\w*|sistem\w*|racun\w*|ponudb\w*|projekt\w*|"
    r"naroc\w*|termin\w*|popravil\w*|servis\w*|skod[aeo]|zavaroval\w*|drustv\w*|"
    r"reklamacij\w*|okvar\w*|pokvar\w*|pusca|ne del(?:a|uje)\w*)\b"
)


# Besede, ki jih vsebuje pravo slovo. Brez ene od njih klic zveni kot prekinjena
# zveza: sogovornik ne ve, ali je odlozila asistentka ali je padla linija.
POZDRAVI = (
    "nasvidenje", "lep pozdrav", "lep dan", "lep vecer", "lep večer",
    "adijo", "se slisiva", "se slišiva", "vse dobro", "srecno", "srečno",
)


# Masilne besede pri primerjavi vprasanj. "Koliko stane spletna stran" in
# "In koliko bi stala ena spletna stran" sta isto vprasanje.
MASILA_ISKANJA = {
    "ali", "kaj", "kako", "koliko", "kje", "kdaj", "in", "za", "na", "se", "je",
    "bi", "pa", "to", "ta", "ena", "en", "mi", "vi", "vas", "tudi", "samo",
    "stane", "stala", "stalo", "velja", "pri", "od", "do",
}


# Obrati, ki sami po sebi nič ne povedo. Sogovornik jih med pogovorom ponovi
# večkrat ("ja", "mhm", "aha"), vprašanje pa niso. Prej je vsak tak obrat štel
# proti meji obratov brez orodja in proti ponovitvam istega vprašanja.
PRITRDITVE = {
    "ja", "jaa", "jah", "mhm", "mhmm", "aha", "ahaa", "ok", "okej", "oukej",
    "ne", "no", "prav", "dobro", "tako", "seveda", "tocno", "točno", "drzi",
    "drži", "razumem", "super", "hvala", "prosim", "lahko", "eee", "mmm",
}


OBRATI_BREZ_ORODJA_PRIVZETO = 20


def je_samo_pritrditev(besedilo: str) -> bool:
    """Obrat brez vsebine: same pritrditve, nobenega vprašanja ali podatka."""
    besede = [b for b in re.split(r"[^\w]+", (besedilo or "").lower(), flags=re.UNICODE) if b]
    return bool(besede) and all(b in PRITRDITVE for b in besede)


def je_podatek_stranke(besedilo: str) -> bool:
    """Obrat, v katerem sogovornik narekuje kontakt, ki ga je asistentka zahtevala.

    Ponovljena e-pošta ni ponovljeno vprašanje — narekuje jo znova, ker je
    prepis prvič padel. Štetje takih obratov je 11. 10. 2026 končalo klic sredi
    zbiranja podatkov za povpraševanje, kjer po zasnovi ni klica orodja.
    """
    nizko = (besedilo or "").lower()
    # ponytail: narekovano e-pošto prepoznamo po "@", slovenski "afna" in
    # najpogostejšem ponudniku. Izgovorjena domena drugega ponudnika ("pri siol
    # pika net") sem ne pade — dopolni, ko tak klic res pade.
    if "@" in nizko or "afna" in nizko or "gmail" in nizko:
        return True
    return len(re.findall(r"\d", nizko)) >= 6


def kljuc_vprasanja(besedilo: str) -> str:
    """Isto vprašanje z drugimi besedami da isti ključ.

    Brez tega bi se ponovitve štele samo ob dobesedno enakem nizu, sogovornik
    pa vsakič vpraša malo drugače.
    """
    besede = [b for b in re.split(r"[^\w]+", (besedilo or "").lower(), flags=re.UNICODE) if b]
    pomembne = sorted({b for b in besede if len(b) >= 4 and b not in MASILA_ISKANJA})

    # Kratke povedi nimajo nobene take besede: "Kako si" je sama mašila. Brez
    # zasilne poti se tako vprašanje ne bi štelo nikoli in bi ga bilo mogoče
    # ponavljati brez konca — prav to se je zgodilo.
    if not pomembne:
        pomembne = sorted(set(besede))

    return " ".join(pomembne)


def je_pravi_pozdrav(besedilo: str) -> bool:
    nizko = (besedilo or "").lower()
    return any(b in nizko for b in POZDRAVI)


def je_nujni_primer(besedilo: str) -> bool:
    cisto = brez_stresic((besedilo or "").lower())
    # Telefonska številka je ena beseda: "041 112 345" ni klic na 112. Ločilo ostane
    # svoj znak, da se zveza ne sestavi čez mejo stavka ("stran je padla, stranka …").
    cisto = re.sub(r"(?<=\d)[\s./-]+(?=\d)", "", cisto)
    cisto = " ".join(re.sub(r"[^\w\s]+", " , ", cisto).split())
    if NUJNI_PRIMERI.search(cisto):
        return True
    return bool(MORDA_NUJNI.search(cisto)) and not POSLOVNA_ZADEVA.search(cisto)


def _je_nadomestek(vrednost: str) -> bool:
    return (vrednost or "").strip().lower() in NADOMESTKI


POTRDITVE_BESEDE = {
    "ja", "jaa", "da", "drži", "drzi", "potrdim", "potrjujem", "potrjeno",
    "prav", "velja", "seveda", "točno", "tocno", "ok", "okej", "tako", "pravilno",
    # Klic 28. 11. 2026 v restavracijo: prepis je "ja" zapisal kot "Yes."
    "yes", "yeah", "yep", "okay",
}
POTRDITVE_ZVEZE = ("tako je", "v redu", "se strinjam", "kar oddaj")
# Besede, ki potrditev smejo spremljati, same pa niso potrditev. Seznam je ločen
# od restavracijskega v miza_pravila.py, ker tam potrjuje tudi "odpovej".
POTRDITVE_POLNILA = {
    "v", "redu", "vredu", "je", "to", "se", "strinjam", "vse", "kar", "naj", "bo", "no", "pa",
    "hvala", "lepa", "lepo", "najlepša", "prosim", "lahko", "res", "sem", "smo", "mi", "vam", "vas",
    "super", "odlično", "odlicno", "dobro", "fino", "perfektno", "popolnoma", "vsekakor", "absolutno",
    "mhm", "aha", "ajde", "ajd", "daj", "dajte", "dajmo", "gremo", "naprej", "ustreza", "odgovarja",
    "oddate", "oddamo", "pošlji", "pošljite", "pošljete", "zabeležite", "zapišite", "vpišite", "shranite",
    "rezerviraj", "rezervirajte", "rezervirate", "uredite", "povpraševanje", "ponudbo", "termin",
}
# Besede, ob katerih "ja" ali "prav" ni potrditev: zanikanje, pridržek, popravek.
PRIDRZKI = {
    "ne", "nee", "ni", "niso", "nisem", "nismo", "nisi", "nikakor", "nočem", "nocem",
    "ampak", "vendar", "toda", "samo", "raje", "razen", "namesto", "brez", "oziroma", "pač", "pac",
    "še", "narobe", "manjka", "trenutek", "moment", "čakaj", "čakajte", "počakaj", "počakajte", "pocakaj",
}
PRIDRZKI_ZACETKI = (
    "napač", "napak", "drug", "sprem", "poprav", "dodaj", "dodat", "zamenj", "odpove", "prekli",
)


def _besede(besedilo: str) -> list[str]:
    cisto = "".join(
        z if z.isalnum() or z.isspace() else " " for z in (besedilo or "").lower()
    )
    return cisto.split()


def _je_potrditev(besedilo: str, strogo: bool = True) -> bool:
    """Ali je to, kar je stranka nazadnje izgovorila, potrditev povzetka.

    Do 24. 12. 2026 je zadoščala ena pritrdilna beseda kjer koli v stavku, zato so
    kot potrditev veljali "Ne, ni prav", "Ne drži" in "Prav, ampak telefon je drug".

    `strogo` zavrne tudi pritrdilen odgovor z besedo, ki je ne poznamo ("Ja,
    spletno trgovino"), ker lahko nosi spremembo. Pridržek ne velja nikoli.
    """
    cisto = " ".join(_besede(besedilo))
    # Odgovora na "Želite še kaj spremeniti?", ki potrjujeta z nikalnico:
    # "Ne, vse je v redu" in "Ja, nič drugega".
    cisto = re.sub(r"^(ne|nič)( hvala)? (?=vse\b)", "", cisto)
    cisto = re.sub(r"\bnič (drugega|več)\b", "", cisto)
    besede = cisto.split()

    if je_narekovanje_eposte(besedilo) or any(
        b in PRIDRZKI or b in VPRASALNICE or b.startswith(PRIDRZKI_ZACETKI) or any(z.isdigit() for z in b)
        for b in besede
    ):
        return False

    pritrdilne = [b for b in besede if b in POTRDITVE_BESEDE or b.startswith("oddaj")]
    if not pritrdilne and not any(zveza in cisto for zveza in POTRDITVE_ZVEZE):
        return False
    return not strogo or all(b in pritrdilne or b in POTRDITVE_POLNILA for b in besede)


# Vprašalnice, ki jih ni mogoče zamenjati za kaj drugega. "ali" in "a" nista
# tu: "a" je tudi veznik, "ali" pa nastopa v naštevanju, in oboje bi slovo
# zavrnilo po nepotrebnem. Prepis govora vprašaj pogosto izpusti, zato same
# besede nosijo to presojo.
VPRASALNICE = {
    "kako", "koliko", "kje", "kam", "kdaj", "zakaj", "kdo", "koga", "komu",
    "kateri", "katera", "katero", "katere", "kakšen", "kakšna", "kakšno",
    "kakšni", "kakšnih",
}


def _je_vprasanje(besedilo: str) -> bool:
    """Ali je stranka v tem stavku nekaj vprašala."""
    if "?" in (besedilo or ""):
        return True
    return any(beseda in VPRASALNICE for beseda in _besede(besedilo))


def _povzetek_vsebuje_ime(povzetek: str, name: str) -> bool:
    """Ali je v povzetku res padlo ime stranke.

    Potrditev sama ne pove, kaj je stranka potrdila: kontakt in "Ja, tako je"
    zna povedati v istem stavku, potrditev pa takrat velja za prejšnji povzetek.
    Ime je v povzetku vedno izgovorjeno enako, zato je zanesljivejše merilo kot
    e-pošta, ki jo zna povedati tudi po črkah.
    """
    povzetek = (povzetek or "").lower()
    deli = [d for d in (name or "").lower().split() if len(d) >= 3]
    return bool(deli) and any(d in povzetek for d in deli)


# Toliko obratov stranke z narekovanjem naslova mora biti, preden se
# povpraševanje sme oddati z nepotrjeno e-pošto: prvo narekovanje in dva popravka.
NAREKOVANJ_PRED_NEPOTRJENO = 3


# Prosi asistentka stranko za podatek, ki ga bo ta narekovala? Takrat je premor
# sredi stavka ("Moje ime je ... Tone") ali med črkami normalen in asistentka ne
# sme vskočiti. Dva pogoja: glagol prošnje IN vrsta podatka.
_PROSNJA = re.compile(r"\b(povej\w*|poved\w*|povest\w*|diktir\w*|zaupa\w*|navedi\w*)\b", re.IGNORECASE)
_PODATEK = re.compile(
    r"\b(ime|imena|priimek|priimka|e-pošt\w*|telefonsk\w*|številk\w*|črk\w*|naslov\w*)\b",
    re.IGNORECASE,
)


def prosi_za_podatek(besedilo: str) -> bool:
    """Ali asistentka s tem stavkom prosi stranko za ime, e-pošto ali številko."""
    b = besedilo or ""
    return bool(_PROSNJA.search(b) and _PODATEK.search(b))


def je_narekovanje_eposte(besedilo: str) -> bool:
    """Ali stranka v tem obratu narekuje e-poštni naslov ali ga črkuje."""
    b = (besedilo or "").lower()
    if "afna" in b or "@" in b:
        return True
    # "S, T in A" ali "T I N A": vsaj tri posamezne črke v istem obratu.
    return len([w for w in re.findall(r"[a-zčšž]+", b) if len(w) == 1]) >= 3


def opomba_nepotrjene_eposte(slisano: str, naslov: str, telefon: str, opomba: str | None) -> str:
    """Opomba za povpraševanje, oddano z naslovom, ki ga stranka ni potrdila."""
    glava = f'E-POŠTA NI POTRJENA. Slišano: "{(slisano or "").strip()}"'
    if naslov:
        glava += f" (sestavljeno: {naslov})"
    glava += f". Pokličite stranko na {telefon} in naslov preverite."
    return glava + (" " + opomba.strip() if opomba and opomba.strip() else "")


def _zgodovina(context: RunContext) -> list:
    """Dosedanji potek pogovora.

    Prazen seznam pomeni, da zgodovine ni bilo mogoče prebrati. Klicatelj tega
    ne sme čutiti, zato takrat nobena zapora ne drži — povpraševanje ne sme
    pasti zaradi branja dnevnika.
    """
    try:
        return list(context.session.history.items)
    except Exception as e:  # noqa: BLE001
        log.warning("zgodovine pogovora ni bilo mogoče prebrati: %s", e)
        return []


def _zadnje_od_stranke(context: RunContext) -> str:
    """Zadnje, kar je stranka izgovorila pred tem klicem orodja."""
    for vnos in reversed(_zgodovina(context)):
        if getattr(vnos, "role", None) == "user":
            return besedilo_sporocila(vnos)
    return ""


def _zadnje_od_asistentke(context: RunContext) -> str:
    """Zadnje, kar je asistentka izgovorila pred tem klicem orodja."""
    for vnos in reversed(_zgodovina(context)):
        if getattr(vnos, "role", None) == "assistant":
            return besedilo_sporocila(vnos)
    return ""


# Imena, ki jih slovenski glas prebere narobe.
#
# Azure sl-SI bere zapisano ime po slovenskih pravilih, zato je "ChatGPT-ju"
# izgovoril kot "catgpetju". Zapis v pogovoru ostane pravilen; zamenjava velja
# samo za govor, tik pred sintezo.
#
# Vzorec ujame vse zapise in vse sklone: "ChatGPT", "Chat GPT", "chat-gpt",
# "ChatGPT-ju", "ChatGPT-jem". Koncnica se ohrani in prilepi na zadnji zlog,
# da sklanjatev ostane slovenska: "Cet Dzi Pi Tiju".
#
# Namenoma NI na seznamu: Perplexity, Grok, Bing, Copilot kot "kopilot" —
# slovensko branje je dovolj blizu. Preden kaj dodas, poslusaj po telefonu pri
# 8 kHz, ne na zvocniku: vzorec glasu ne napove telefona.
IZGOVORJAVA = [
    # Koncnico vzamemo samo, kadar je pripeta z vezajem ("ChatGPT-ju"). Brez
    # tega bi vzorec pozrl naslednjo besedo: "ChatGPT in Gemini" bi postal
    # "Cet Dzi Pi Tiin Gemini".
    (re.compile(r"chat[\s-]*gpt(?:-(\w+))?", re.IGNORECASE), "Čet Dži Pi Ti"),
    (re.compile(r"\bgpt(?:-(\w+))?", re.IGNORECASE), "Dži Pi Ti"),
    (re.compile(r"\bclaude(?:-(\w+))?", re.IGNORECASE), "Klod"),
    (re.compile(r"\bgemini(?:-(\w+))?", re.IGNORECASE), "Džemini"),
    (re.compile(r"\bcopilot(?:-(\w+))?", re.IGNORECASE), "Kopajlot"),
    # 11. 12. 2026, demo klic: "SSL certifikat" je zvenel kot "SS certifikat".
    (re.compile(r"\bSSL(?:-(\w+))?\b"), "es es el"),
]


# Samo za ElevenLabs. Samostalnik "meni" je bral z naglasom zaimka ("daj méni")
# namesto "naš mení" (demo Gostilna Pri Hrastu, 12. 12. 2026; Luka je izbral
# vzorec z "mení"). Zaimka v pomenu "meni se zdi" Tatjana ne uporablja, zato
# izjema velja samo pred glagolom, kjer je "meni" skoraj vedno zaimek.
# Azure tu ni preizkušen, zato zanj ostane brez zamenjave.
IZGOVORJAVA_ELEVENLABS = [
    (re.compile(r"\bmeni\b(?!\s+(?:se|je|so|bo|ni|bi|ste)\b)"), "mení"),
]


def izgovori_za_glas(besedilo: str) -> str:
    if os.getenv("TTS_PONUDNIK") != "elevenlabs":
        return besedilo
    for vzorec, izgovor in IZGOVORJAVA_ELEVENLABS:
        besedilo = vzorec.sub(izgovor, besedilo)
    return besedilo


def izgovori_znamke(besedilo: str) -> str:
    """Zamenja imena, ki jih slovenski glas prebere narobe.

    Sem sodi samo tisto, kar je bilo slisano in je zvenelo napacno. Vrstni red
    je pomemben: "chat gpt" mora pasti pred samostojnim "gpt", sicer ostane
    polovica imena nespremenjena.
    """
    for vzorec, izgovor in IZGOVORJAVA:
        besedilo = vzorec.sub(lambda m, i=izgovor: i + (m.group(1) or ""), besedilo)
    return besedilo


# Znaki zunaj latinice, ki jih vseeno pustimo: valute, narekovaji, pomišljaji.
DOVOLJENI_POSEBNI = set("€£$—–…„“”‘’«»\u00a0")


def samo_latinica(besedilo: str) -> str:
    """Odstrani znake iz tujih pisav.

    Model je v enem odgovoru izpustil armenski "Եթե" sredi slovenskega stavka.
    Sogovornik tega ni videl — slišal je, kako je glas poskusil to prebrati.
    Napaka je redka in je z navodilom v promptu ni mogoče zanesljivo preprečiti,
    ker ne nastane iz razumevanja, ampak iz izbire žetona.

    Latinica sega do U+024F; slovenski č, š in ž so znotraj tega. Vse nad tem
    razen naštetih ločil in valut je tuja pisava.
    """
    ocisceno = [
        z for z in besedilo
        if ord(z) <= 0x024F or z in DOVOLJENI_POSEBNI
    ]
    izid = "".join(ocisceno)

    # Odstranjena beseda pusti dvojni presledek; ta se sliši kot zatikanje.
    while "  " in izid:
        izid = izid.replace("  ", " ")
    return izid


class TelefonskiAsistent(Agent):
    def __init__(
        self,
        navodila: str,
        telefon_klicatelja: str = "",
        identiteta: str = "",
        prevezi_na: str = "",
    ) -> None:
        super().__init__(instructions=navodila)
        self.telefon_klicatelja = telefon_klicatelja
        self._masilo_stanje: dict = {}
        # Koliko krat je bilo isto vprašanje že postavljeno. Šteje koda, ker se
        # model na štetje ne da zanesti: pravilo v promptu je bilo že zapisano,
        # pa je ceno ob četrtem vprašanju vseeno ponovil.
        self._ponovitve: dict[str, int] = {}
        self._konec_zaradi_ponavljanja = False
        # Zavrnitev slovesa velja samo enkrat na klic. Če model vztraja, klica
        # ne držimo odprtega proti njegovi presoji — tišina v slušalki je slabša
        # od enega neodgovorjenega vprašanja.
        self._konec_zavrnjen = False
        # Česa smo stranko pred zapisom že še enkrat vprašali in koliko obratov je
        # imela takrat. Glej _ze_vprasano.
        self._vprasano: dict[str, int] = {}
        # Obrati, v katerih ni bilo nobenega klica orodja. Pogovor, ki jih
        # nakopiči, se ne premakne nikamor: vljudnostna vprašanja, splošno
        # znanje, ponavljanje z drugimi besedami. Števec se ob vsakem orodju
        # postavi nazaj na nič, zato zbiranje podatkov za povpraševanje — kjer
        # je več obratov brez orodja — ne zadene ob mejo.
        self._brez_orodja = 0
        # Po izgubljenem odgovoru ne vemo, ali je povpraševanje shranjeno. Ponovitev
        # gre z istim ključem, da strežnik vrne isto številko in ne naredi drugega.
        self._kljuc_oddaje = uuid.uuid4().hex
        self._neuspeli_projekti = 0
        self.telefon_podjetja = ""
        self.eposta_podjetja = ""
        self.identiteta = identiteta
        # TRANSFER_PHONE je v config.php navadna številka, LiveKit pa za REFER
        # zahteva tel: URI v obliki E.164. Brez pretvorbe preveza tiho pade.
        if prevezi_na and not prevezi_na.startswith(("tel:", "sip:")):
            prevezi_na = "tel:" + "".join(z for z in prevezi_na if z.isdigit() or z == "+")
        self.prevezi_na = prevezi_na

    def izgovori_dodatno(self, besedilo: str) -> str:
        """Cene, ure in datume prebere z besedami.

        Katalog vrne ceno kot "od 800,00 €" in glas jo je prebral "osemsto celih
        nič nič" (demo klic 11. 12. 2026). Restavracija ima to že od 28. 11.;
        ista pretvorba velja zdaj tudi tu. Kliče jo tts_node.
        """
        return besedilo_za_govor(besedilo)

    async def on_user_turn_completed(
        self, turn_ctx: "llm.ChatContext", new_message: "llm.ChatMessage"
    ) -> None:
        """Šteje ponovitve na vsakem obratu, tudi kadar ni klica orodja.

        Prej je štel samo klic orodja, zato se "Kako si" ni štelo nikoli —
        vljudnostna vprašanja in vprašanja iz splošnega znanja ne gredo skozi
        nobeno orodje. Deset ponovitev je tako teklo brez omejitve.

        Ob preseženi meji klic konča ta koda, ne model: navodilo v pogovoru bi
        model lahko prebral na glas, poleg tega pa se ravno pri ponavljanju
        pokaže, da se na njegovo upoštevanje pravil ni mogoče zanesti.
        """
        besedilo = besedilo_sporocila(new_message)
        if je_samo_pritrditev(besedilo) or je_podatek_stranke(besedilo):
            return

        kljuc = kljuc_vprasanja(besedilo)
        if not kljuc:
            return

        self._ponovitve[kljuc] = self._ponovitve.get(kljuc, 0) + 1
        self._brez_orodja += 1

        # Meja je bila 10 in je 11. 10. 2026 odložila zdrav klic (`AJ_6ePLgc9vtcDv`):
        # sogovornik je spraševal o fotografiranju, Tatjana je postavljala
        # pod-vprašanja in ni poklicala orodja, pri desetem obratu pa je klic
        # končala sredi pogovora. Stroške klica že omejuje `KLIC_MAX_SEK`, zato
        # ta števec ni zadnja obramba in sme biti ohlapnejši.
        dovolj = (
            self._ponovitve[kljuc] >= int(os.getenv("PONOVITVE_MEJA", "4"))
            or self._brez_orodja >= int(
                os.getenv("OBRATI_BREZ_ORODJA", str(OBRATI_BREZ_ORODJA_PRIVZETO))
            )
        )
        if not dovolj or self._konec_zaradi_ponavljanja:
            return

        # Klic se ne sme končati na vprašanju. Štetje teče naprej, zato enak
        # pogovor brez premika pade ob prvem obratu, ki vprašanje ni — varovalka
        # ostane, obvisel pa ne bo nihče sredi stavka. Dvakrat 11. 10. 2026 se
        # je klic tako končal z "Temu ne morem dodati nič novega."
        if _je_vprasanje(besedilo):
            log.info("meja dosežena, a zadnji obrat je vprašanje — klic teče naprej")
            return

        koliko = self._ponovitve[kljuc]

        self._konec_zaradi_ponavljanja = True
        log.info(
            "konec klica: %d. ponovitev, %d obratov brez orodja",
            koliko, self._brez_orodja,
        )
        asyncio.create_task(self._koncaj_zaradi_ponavljanja())

    async def _koncaj_zaradi_ponavljanja(self) -> None:
        """Pove, zakaj konča, in odloži."""
        kontakt = " ali ".join(x for x in (self.telefon_podjetja, self.eposta_podjetja) if x)
        sporocilo = "Temu ne morem dodati nič novega."
        if kontakt:
            sporocilo += f" Če želite izvedeti več, pokličite ali pišite na {kontakt}."
        sporocilo += " Hvala za klic in lep pozdrav."

        await povej_do_konca(self.session, sporocilo)
        await odlozi(agents.get_job_context())

    async def tts_node(self, text, model_settings):
        """Besedilo gre skozi filter, preden postane zvok.

        To je zadnje mesto, kjer je mogoče ujeti tuj znak. Navodilo v promptu
        tega ne zanesljivo prepreči — napaka ne nastane iz razumevanja, ampak iz
        izbire žetona, in se zgodi redko.
        """
        besedilo: list[str] = []  # kar je prišlo do prvega zvoka: ali je to mašilo

        async def ocisceno():
            # Naslov pride iz modela po kosih, zato ga je treba sestaviti nazaj,
            # preden ga preberemo z besedami: Azurin glas sicer prebere
            # "janez.novak@gmail.com" kot eno besedo in afne ne izgovori.
            # Zadržimo zadnjo nedokončano besedo in eno celo pred njo ("janez", ki
            # mu lahko sledi "pika") — zamik je beseda, ne cel odgovor.
            #
            # Naslov podjetja gre z besedami: stranki ga ni treba preverjati,
            # črkovan pa bi bil dolg kot naslov stranke.
            nase = (self.eposta_podjetja,) if self.eposta_podjetja else ()
            # Male črke za ElevenLabs: velike bere po angleško (glej eposta.py).
            male = os.getenv("CRKE_MALE") == "1"
            # Agent doda svojo izgovorjavo: Tatjana cene in ure z besedami,
            # restavracija še imena jedi.
            dodatno = getattr(self, "izgovori_dodatno", None)
            # Kdor ima svojo izgovorjavo, pretvarja tudi števila ("ob 12:00" ->
            # "ob dvanajstih"), zato del s števko počaka do konca stavka.
            celi_stavki = dodatno is not None
            dodatno = dodatno or (lambda s: s)
            ostanek = ""
            async for kos in text:
                besedilo.append(kos)
                popravljen = samo_latinica(kos)
                if popravljen != kos:
                    log.warning("iz govora odstranjena tuja pisava: %r", kos)
                ostanek += popravljen
                meja = meja_pred_naslovom(ostanek, meja_za_govor(ostanek, celi_stavki))
                if meja == -1:
                    continue
                zdaj, ostanek = ostanek[: meja + 1], ostanek[meja + 1 :]
                yield izgovori_za_glas(dodatno(izgovori_znamke(izgovori_eposte(zdaj, nase, male))))
            if ostanek:
                yield izgovori_za_glas(dodatno(izgovori_znamke(izgovori_eposte(ostanek, nase, male))))

        # Agent.default.tts_node je asinhroni generator, osnovna tts_node pa
        # navadna metoda. Z "return super().tts_node(...)" iz async def se je
        # izid zavil v korutino dvakrat in govor je padel z "An internal error
        # occurred" — pri vsakem odgovoru, ne le pri tistem s tujo pisavo.
        prvi = True
        async for okvir in Agent.default.tts_node(self, ocisceno(), model_settings):
            if prvi:
                prvi = False
                # Mašilo samo ne čaka nase. Vsak drug govor po mašilu počaka
                # premor; prvi zvočni okvir pomeni, da je odgovor že pripravljen.
                if not je_masilo("".join(besedilo)):
                    await premor_po_masilu(getattr(self, "_masilo_stanje", {}))
            yield okvir

    @function_tool()
    async def search_services(
        self,
        context: RunContext,
        query: str,
        action: str = "search",
        category: str | None = None,
    ) -> dict:
        """Poišče storitve v ponudbi po imenu ali področju. Vrne ceno, enoto in
        opis, kaj storitev vključuje. Uporabi vedno, kadar stranka sprašuje o
        ponudbi, ceni ali o tem, kaj je v paketu — nikoli ne navajaj cen po spominu.

        Args:
            query: Kaj stranka išče, z njenimi besedami: 'spletna stran', 'trgovina', 'logotip'.
            action: 'search' za splošno ponudbo, 'get_price' za ceno, 'check_stock' za razpoložljivost.
            category: Neobvezno: 'spletne-strani', 'trzenje', 'oblikovanje', 'vzdrzevanje'.
        """
        odgovor_na_ponavljanje = self._preveri_ponovitve(query)
        if odgovor_na_ponavljanje is not None:
            return odgovor_na_ponavljanje

        self._zabelezi_orodje()
        await mašilo(context, "isce", self._masilo_stanje)
        vsebina = {"query": query, "action": action}
        if category:
            vsebina["category"] = category
        return await poklici_orodje("product-lookup", vsebina)

    def _zabelezi_orodje(self) -> None:
        """Klic orodja pomeni, da se pogovor premika. Števec se postavi nazaj."""
        self._brez_orodja = 0

    def _ze_vprasano(self, cesa: str, context: RunContext) -> bool:
        """Ali smo stranko o tem že vprašali in je medtem spet kaj rekla.

        Zapora, ki ne pozna prave besede ali zapisa, sme stati en ponovljen
        povzetek, ne pa stranke ujeti v zanko. Brez novega obrata stranke ne
        velja, sicer bi jo model obšel s takojšnjim drugim klicem orodja.
        """
        obrati = sum(1 for v in _zgodovina(context) if getattr(v, "role", None) == "user")
        return obrati > self._vprasano.setdefault(cesa, obrati)

    def _ni_potrjeno(self, context: RunContext) -> bool:
        """Ali zadnji obrat stranke ne dovoli zapisa."""
        zadnje = _zadnje_od_stranke(context)
        if not zadnje or _je_potrditev(zadnje):
            return False
        return not (_je_potrditev(zadnje, strogo=False) and self._ze_vprasano("potrditev", context))

    def _stranka_je_slisala(self, naslov: str, context: RunContext) -> bool:
        """Ali je bil stranki nazadnje prebran prav ta e-poštni naslov.

        Ni nujno, da v zadnjem povzetku: naslov je lahko potrdila že prej. Šteje
        samo, kar je bilo povedano pred njenim zadnjim obratom.
        """
        vnosi = _zgodovina(context)
        while vnosi and getattr(vnosi[-1], "role", None) != "user":
            vnosi.pop()
        for vnos in reversed(vnosi):
            if getattr(vnos, "role", None) != "assistant":
                continue
            besedilo = besedilo_sporocila(vnos)
            prebran = prebran_naslov(besedilo, naslov)
            if prebran:
                return True
            # Naslov podjetja ni naslov stranke.
            if prebran is False and not (
                self.eposta_podjetja and prebran_naslov(besedilo, self.eposta_podjetja)
            ):
                return False
        return False

    def _naslov_stranke(self, email: str | None, context: RunContext) -> tuple[str, str]:
        """`popravi_naslov`, ki popravek domene ponudi samo enkrat.

        mail.com obstaja, čeprav je večinoma preslišan gmail.com. Kdor po prebranem
        popravku ostane pri svojem, ima prav. Če je nazadnje slišal in potrdil popravek,
        velja ta, tudi kadar model v polje spet vpiše staro domeno.
        """
        naslov, popravek = popravi_naslov(email or "")
        povedan = sestavi_naslov(email or "")
        if (
            naslov == povedan
            or not self._ze_vprasano(povedan.rpartition("@")[2], context)
            or self._stranka_je_slisala(naslov, context)
        ):
            return naslov, popravek
        return povedan, "" if je_naslov(email or "") else popravek

    def _preveri_eposto(self, email: str | None, context: RunContext) -> tuple[str, dict | None]:
        """Vrne (naslov, napaka). Napaka je odgovor orodja, ki ga vrneš modelu.

        Narekovan naslov sestavi koda, ne model: ta je izpuščal "afno", črko
        "es" zapisal kot "se", enkrat pa je v to polje vpisal telefonsko
        številko. Glej eposta.py in test_eposta.py.
        """
        naslov, popravek = self._naslov_stranke(email, context)
        if not naslov:
            return "", {
                "success": False,
                "data": None,
                "error": "To ni e-poštni naslov.",
                "naslednji_korak": (
                    "Vprašaj stranko za e-pošto in jo prosi, naj jo pove po črkah. "
                    "V to polje vpiši natanko to, kar je povedala — tudi 'ka o es afna "
                    "ge em a i el pika ce o em' je v redu, naslov sestavi koda."
                ),
            }

        if popravek:
            # Popravljen naslov ni tisti, ki ga je stranka potrdila. Branje nazaj
            # je edino, kar loči popravek od tihe zamenjave naslova.
            log.info("e-pošta: %s, %s", popravek, zakrij_naslov(naslov))
            return naslov, {
                "success": False,
                "data": None,
                "error": f"Naslov {naslov} stranka še ni potrdila.",
                "naslednji_korak": (
                    f"Preberi stranki nazaj naslov {naslov}, počakaj na potrditev, "
                    f"nato pokliči to orodje znova in v polje email vpiši natanko "
                    f"{naslov}."
                ),
            }

        return naslov, None

    def _preveri_ponovitve(self, vprasanje: str) -> dict | None:
        """Vrne navodilo, kadar je isto vprašanje postavljeno prevečkrat.

        Cene in roki se s ponavljanjem ne spremenijo. Kdor sprašuje petič, ne
        išče odgovora — pogovor pa medtem teče in stane pri štirih ponudnikih.
        """
        kljuc = kljuc_vprasanja(vprasanje)
        if not kljuc:
            return None

        self._ponovitve[kljuc] = self._ponovitve.get(kljuc, 0) + 1
        koliko = self._ponovitve[kljuc]

        if koliko == 3:
            log.info("tretja ponovitev vprašanja")
            return None  # odgovori še enkrat, a z opozorilom iz prompta

        if koliko >= 4:
            log.info("četrta ponovitev vprašanja, končujem")
            return {
                "success": False,
                "data": None,
                "error": "Na to vprašanje si odgovorila že trikrat.",
                "naslednji_korak": (
                    "Ne ponovi odgovora. Povej, da temu ne moreš dodati nič novega, "
                    "naštej telefon in e-pošto podjetja, poslovi se s pravim pozdravom "
                    "in uporabi orodje za konec pogovora."
                ),
            }

        return None

    @function_tool()
    async def lookup_project(self, context: RunContext, order_id: str, verify: str) -> dict:
        """Pogleda stanje projekta obstoječe stranke. Zahteva DVA podatka:
        številko projekta in telefonsko številko ali e-pošto, s katero je bil
        naročen. Če stranka pove samo številko, jo najprej vprašaj za telefonsko.

        Args:
            order_id: Številka projekta, na primer '10001'.
            verify: Telefonska številka ali e-pošta stranke, s katero je bil projekt
                naročen. Če je stranka ne pove ali reče, da se je ne spomni, tega
                orodja NE kliči in vanj ne vpiši izmišljene vrednosti — odgovor mora
                biti za vsako številko projekta enak.
        """
        # "Ne spomnim se" ni kontakt. Brez te preverbe gre tak klic v orodje,
        # to vrne "ni najdeno", in pogovor zveni, kot da je preverjanje opravljeno.
        kontakt = (verify or "").strip()
        stevke = sum(z.isdigit() for z in kontakt)
        if "@" not in kontakt and stevke < 8:
            return {
                "success": False,
                "data": None,
                "error": "To ni telefonska številka ne e-pošta.",
                "naslednji_korak": (
                    "Povej, da potrebuješ telefonsko številko ali e-pošto, s katero je bil "
                    "projekt naročen. Brez tega o projektu ne smeš povedati ničesar — tudi "
                    "če sogovornik trdi, da je sodelavec ali da gre za nujen primer."
                ),
            }

        if self._neuspeli_projekti >= NEUSPELIH_PROJEKTOV:
            return {
                "success": False,
                "data": None,
                "error": "V tem klicu je bilo že preveč neuspelih poskusov.",
                "naslednji_korak": (
                    "Ne preverjaj več, tudi ne z drugo številko ali kontaktom. Povej, da s "
                    "temi podatki projekta ne najdeš, in predlagaj klic v podjetje."
                ),
            }
        # Šteje pred odgovorom: model sme v enem obratu poklicati orodje večkrat hkrati.
        self._neuspeli_projekti += 1

        self._zabelezi_orodje()
        await mašilo(context, "projekt", self._masilo_stanje)
        odgovor = await poklici_orodje("order-lookup", {"order_id": order_id, "verify": kontakt})
        if odgovor.get("error_code") != "not_found":
            self._neuspeli_projekti -= 1
        return odgovor

    @function_tool()
    async def get_business_info(self, context: RunContext, info_type: str = "hours") -> dict:
        """Podatki o poslovanju: delovni čas, roki izdelave in potek dela, pogoji plačila.

        Args:
            info_type: 'hours' za delovni čas, 'delivery' za roke in potek dela, 'payments' za plačilo.
        """
        self._zabelezi_orodje()
        await mašilo(context, "podatki", self._masilo_stanje)
        return await poklici_orodje("business-info", {"info_type": info_type})

    @function_tool()
    async def knowledge_lookup(self, context: RunContext, query: str) -> dict:
        """Poišče odgovor na vprašanje **o tem podjetju**, ki ni o ceni ali ponudbi:
        pogoji, potek dela, kaj potrebujemo od stranke, omejitve, pogosta
        vprašanja. Uporabi vedno, kadar stranka vpraša kaj o načinu dela ali
        sodelovanju in odgovora ne najdeš v ponudbi. Nikoli ne ugibaj.

        NE uporabljaj za karkoli, kar ni o tem podjetju: splošno znanje,
        zgodovina, vreme, šale, nesmisel. V tej bazi tega ni in nikoli ne bo,
        zato bo izid prazen, odgovor pa bo po nepotrebnem zvenel uradno.
        Na take stvari odgovori sama, na kratko, in vprašaj nazaj k ponudbi.

        Args:
            query: Vprašanje stranke z njenimi besedami, na primer
                'ali delate tudi za društva'.
        """
        self._zabelezi_orodje()
        await mašilo(context, "podatki", self._masilo_stanje)
        return await poklici_orodje("knowledge-lookup", {"query": query})

    @function_tool()
    async def prosti_termini(
        self,
        context: RunContext,
        zeleni_datum: str | None = None,
        del_dneva: str | None = None,
    ) -> dict:
        """Vrne proste termine za sestanek. Uporabi, ko stranka želi sestanek,
        ogled ali posvet. Stranki povej termine iz polja 'spoken' in ne več kot
        dva ali tri naenkrat — po telefonu si četrtega nihče ne zapomni.
        Termina si nikoli ne izmisli. Kadar je v izidu 'note', ravnaj po njem.

        Na vprašanje "kaj pa ob enajstih?" odgovori iz polja 'other_times': to so
        druge proste ure istega dne. Orodja zato ne kliči znova.

        Args:
            zeleni_datum: Neobvezno. Prvi dan, ki stranki ustreza, v obliki
                2027-01-11. "Naslednji teden" pomeni ponedeljek naslednjega tedna.
            del_dneva: Neobvezno. 'dopoldne' ali 'popoldne', samo če je stranka to
                povedala.
        """
        self._zabelezi_orodje()
        await mašilo(context, "isce", self._masilo_stanje)
        vsebina = {"action": "find"}
        for kljuc, vrednost in (("from_date", zeleni_datum), ("part_of_day", del_dneva)):
            if (vrednost or "").strip():
                vsebina[kljuc] = vrednost.strip()
        return await poklici_orodje("appointment", vsebina)

    @function_tool()
    async def rezerviraj_termin(
        self,
        context: RunContext,
        starts_at: str,
        name: str,
        phone: str = "",
        email: str | None = None,
        note: str | None = None,
    ) -> dict:
        """Rezervira izbrani termin. Uporabi šele, ko je stranka termin potrdila
        in si zbrala ime. Pred rezervacijo na kratko ponovi, kdaj je termin.

        Potrebuješ SAMO ime in telefonsko številko. E-pošta je neobvezna — če je
        stranka nima ali je noče dati, termin vseeno rezerviraj. Zahteva po vseh
        treh podatkih velja za povpraševanje, ne za termin.

        Args:
            starts_at: Termin natanko tako, kot ga je vrnilo orodje za proste termine.
                Za uro iz 'other_times' vzemi datum tistega dne: '2026-12-29 11:00'.
            name: Ime in priimek stranke.
            phone: Telefonska številka stranke. Če si jo v pogovoru izvedela,
                jo VPIŠI. Prazno pusti samo takrat, kadar je stranka ni povedala
                in kliče po telefonu — takrat se vzame številka, s katere kliče.
            email: Neobvezno, za potrditev po e-pošti.
            note: Kaj želi stranka na sestanku.
        """
        # Ista zapora kot pri povpraševanju: rezervacija je zapis, ki ga stranka
        # dobi po e-pošti in ga sodelavec upošteva v koledarju. Brez izrecne
        # potrditve zadnjega ponovljenega termina ga ni.
        if self._ni_potrjeno(context):
            return {
                "success": False,
                "data": None,
                "error": "Zadnje, kar je stranka povedala, ni potrditev termina.",
                "naslednji_korak": (
                    "Ponovi dan in uro termina ter ime, nato počakaj, da stranka to "
                    "izrecno potrdi. Šele nato pokliči to orodje znova."
                ),
            }

        if not (name or "").strip() or _je_nadomestek(name):
            return {
                "success": False,
                "data": None,
                "error": "Manjka ime.",
                "naslednji_korak": "Vprašaj stranko za ime in ne vpisuj nadomestka.",
            }

        self._zabelezi_orodje()
        await mašilo(context, "zapis", self._masilo_stanje)

        telefon = (phone or "").strip()
        if not telefon or _je_nadomestek(telefon):
            telefon = (self.telefon_klicatelja or "").strip()
        if not telefon:
            return {
                "success": False,
                "data": None,
                "error": "Manjka telefonska številka. Vprašaj stranko zanjo.",
            }

        # E-pošta je pri terminu neobvezna, a če jo stranka da, gre nanjo
        # potrdilo — napačen naslov pomeni potrdilo neznancu.
        if email:
            email, napaka = self._preveri_eposto(email, context)
            if napaka:
                return napaka

        vsebina = {
            "action": "book",
            "starts_at": starts_at,
            "name": name,
            "phone": telefon,
        }
        for kljuc, vrednost in (("email", email), ("note", note)):
            if vrednost:
                vsebina[kljuc] = vrednost

        return await poklici_orodje("appointment", vsebina)

    @function_tool()
    async def submit_inquiry(
        self,
        context: RunContext,
        name: str,
        phone: str,
        email: str,
        potrjeno: bool,
        product: str | None = None,
        quantity: str | None = None,
        note: str | None = None,
        eposta_nepotrjena: bool = False,
        povratni_klic: bool = False,
    ) -> dict:
        """Odda povpraševanje, da podjetje stranki pripravi ponudbo. Uporabi
        šele, ko imaš ime, telefonsko številko in e-pošto, in ko je stranka
        potrdila, da naj povpraševanje oddaš. Povpraševanje ni naročilo.
        Za povratni klic sodelavca e-pošta ni potrebna: glej povratni_klic.

        Args:
            name: Ime in priimek stranke ali naziv podjetja.
            phone: Telefonska številka za povratni klic. Če si jo v pogovoru
                izvedela, jo VPIŠI. Prazno pusti samo takrat, kadar je stranka ni
                povedala in kliče po telefonu.
            email: E-poštni naslov, na katerega gre ponudba. Nikoli sem ne vpiši
                telefonske številke; brez veljavnega naslova ponudbe ni. Prazno
                pusti samo pri povratni_klic=True, kadar ga stranka ni povedala.
            potrjeno: True samo takrat, ko si stranki prebrala nazaj podatke in kaj
                potrebuje, IN je ona to izrecno potrdila. Če se je po tej potrditvi
                kateri podatek spremenil ali dodal, prejšnje soglasje NE velja —
                preberi povzetek znova in znova počakaj na potrditev.
                Dokler te potrditve nimaš, tega orodja SPLOH NE KLIČI. Klic s
                potrjeno=False ni način, da preveriš, ali smeš — samo zavrnjen
                bo in stranka bo čakala po nepotrebnem.
            product: Kaj stranka potrebuje, z njenimi besedami.
            quantity: Obseg, če ga je navedla.
            note: Vse, kar je stranka povedala o projektu, od začetka pogovora do
                konca: kraj, panoga, želene funkcije, obseg, rok, obstoječa stran,
                proračun. Ne povzemaj v eno poved — sodelavec mora iz tega pripraviti
                ponudbo brez dodatnega klica. Kar izpustiš, je izgubljeno.
            eposta_nepotrjena: True samo, ko stranka naslova tudi po dveh
                popravkih ni potrdila. V email takrat vpiši naslov, kot si ga
                nazadnje slišala; povpraševanje gre s telefonsko številko in
                sodelavec stranko pokliče, da naslov preveri.
            povratni_klic: True samo, ko stranka želi, da jo sodelavec pokliče.
                Kadar želi ponudbo po e-pošti, pusti False in vprašaj za naslov.
        """
        # Povzetek in potrditev sta edino, kar loči zapisano povpraševanje od
        # napačno slišanega. Pravilo je bilo doslej samo v promptu in ga je model
        # kdaj preskočil — oddal je takoj, ko je izvedel ime. Zato zapora tu.
        if not potrjeno:
            return {
                "success": False,
                "data": None,
                "error": "Povpraševanje še ni potrjeno.",
                "naslednji_korak": (
                    "Preberi stranki nazaj ime, telefonsko številko, e-pošto in kaj "
                    "potrebuje, ter počakaj, da to izrecno potrdi. Šele nato pokliči "
                    "to orodje znova s potrjeno=True."
                ),
            }

        # `potrjeno` pove samo, kaj model trdi. Po spremembi podatka (druga
        # e-pošta, drug obseg) je ta zastavica ostala True, povzetka pa ni bilo.
        # Zato preverimo pri izvoru: zadnje, kar je stranka izgovorila, mora
        # biti potrditev. Sprememba podatka tega pogoja ne izpolni.
        # ponytail: nabor potrditev je kratek in jezikovno preprost. Nenavadna
        # potrditev pomeni en odvečen povzetek, nikoli napačen zapis — taka
        # napaka je poceni, obratna ni. Ko se v dnevnikih pokaže potrditev, ki
        # je nabor ne ujame, jo dodaj v POTRDITVE_BESEDE ali POTRDITVE_POLNILA.
        if self._ni_potrjeno(context):
            return {
                "success": False,
                "data": None,
                "error": "Zadnje, kar je stranka povedala, ni potrditev povzetka.",
                "naslednji_korak": (
                    "Preberi stranki nazaj cel povzetek s podatki, kakršni so zdaj — "
                    "tudi tiste, ki jih je pravkar spremenila — in počakaj, da to "
                    "izrecno potrdi. Šele nato pokliči to orodje znova."
                ),
            }

        # Potrditev sama ne pove, kaj je stranka potrdila: kontakt in "Ja, tako
        # je" zna povedati v istem stavku, potrditev pa velja za prejšnji
        # povzetek. Ime in e-pošta tako nista nikoli prebrana nazaj — in prav ta
        # dva podatka odločata, ali ponudba pride do stranke.
        zadnje_od_asistentke = _zadnje_od_asistentke(context)
        if zadnje_od_asistentke and not _povzetek_vsebuje_ime(zadnje_od_asistentke, name):
            return {
                "success": False,
                "data": None,
                "error": "Povzetek pred potrditvijo ni vseboval imena stranke.",
                "naslednji_korak": (
                    "Preberi nazaj ime, e-pošto in kaj stranka potrebuje, nato počakaj "
                    "na potrditev. Potrditev prejšnjega povzetka ne velja za podatke, "
                    "ki jih je stranka povedala za njim."
                ),
            }

        # Klic sodelavca e-pošte ne rabi. 27. 12. 2026 je v preizkusu stranka brez nje
        # povratni klic potrdila, orodje ga je zavrnilo in zapisa ni bilo.
        brez_eposte = povratni_klic and (not (email or "").strip() or _je_nadomestek(email))
        if brez_eposte:
            email = ""

        # Ime samo ne pove, na kateri naslov gre ponudba. Model je v polje že
        # zapisal naslov, ki ga stranka ni slišala. Kadar naslova ne prepoznamo v
        # povedanem, ga prosimo prebrati še enkrat, potem pa povpraševanja zaradi
        # tega ne zadržujemo več.
        naslov, _ = self._naslov_stranke(email, context)
        if (
            naslov
            and not eposta_nepotrjena
            and _zgodovina(context)
            and not self._stranka_je_slisala(naslov, context)
            and not self._ze_vprasano(naslov, context)
        ):
            return {
                "success": False,
                "data": None,
                "error": f"Naslova {naslov} stranka še ni slišala.",
                "naslednji_korak": (
                    f"Preberi stranki nazaj naslov {naslov}, počakaj na potrditev, nato "
                    f"pokliči to orodje znova in v polje email vpiši natanko {naslov}."
                ),
            }

        # Pri telefonskem klicu je številka znana iz povezave in prompt veleva, da
        # je asistentka ne sprašuje - zato pride `phone` prazen. Preverba je bila
        # prej pred to nadomeščbo in je tak klic zavrnila z "Manjka: telefonsko
        # številko", povpraševanje pa se ni shranilo. Kar stranka izrecno pove, ima
        # prednost: klicati zna s centrale in želeti povratni klic na mobilni.
        telefon = (phone or "").strip()
        if not telefon or _je_nadomestek(telefon):
            telefon = (self.telefon_klicatelja or "").strip()

        # Model si je v enem pogovoru izmislil nadomestke, da je orodje sploh
        # poklical. Kar ni slišal, mora vprašati, ne zapolniti.
        manjka = [
            ime_polja
            for ime_polja, vrednost in (("ime", name), ("telefonsko številko", telefon), ("e-pošto", email))
            if (not (vrednost or "").strip() or _je_nadomestek(vrednost))
            and not (brez_eposte and ime_polja == "e-pošto")
        ]
        if manjka:
            return {
                "success": False,
                "data": None,
                "error": "Manjka: " + ", ".join(manjka) + ".",
                "naslednji_korak": "Vprašaj stranko za to in ne vpisuj nadomestkov." + (
                    " Če stranka želi samo, da jo pokliče sodelavec, e-pošte ne rabiš: "
                    "pokliči to orodje znova s povratni_klic=True."
                    if manjka == ["e-pošto"] else ""
                ),
            }

        self._zabelezi_orodje()
        await mašilo(context, "zapis", self._masilo_stanje)

        if brez_eposte:
            naslov = ""
        elif eposta_nepotrjena:
            # Po telefonu se "s" pred "t" izgubi (linija reže nad 3,4 kHz) in
            # 21. 10. 2026 je stranka trikrat slišala "Tina" ter povpraševanja ni
            # mogla oddati. Povpraševanje ne sme propasti zaradi naslova, kadar
            # imamo telefon — a šele po dveh popravkih, sicer bi model bližnjico
            # izbral namesto črkovanja.
            narekovanj = sum(
                1 for v in _zgodovina(context)
                if getattr(v, "role", None) == "user" and je_narekovanje_eposte(besedilo_sporocila(v))
            )
            if _zgodovina(context) and narekovanj < NAREKOVANJ_PRED_NEPOTRJENO:
                return {
                    "success": False,
                    "data": None,
                    "error": "Naslov še ni bil dvakrat popravljen.",
                    "naslednji_korak": (
                        "Prosi stranko, naj del pred afno pove po črkah, počasi, "
                        "na primer 'S, T, I, N, A'. V polje email vpiši natanko to, "
                        "kar pove."
                    ),
                }
            naslov, _ = self._naslov_stranke(email, context)
            domena = (getattr(self, "eposta_podjetja", "") or "").rpartition("@")[2]
            # Strežnik zahteva veljaven naslov; kadar iz slišanega ni mogoče
            # sestaviti nobenega, gre nadomestni na domeno podjetja in opomba pove zakaj.
            zapisan = naslov or (f"eposta.ni.potrjena@{domena}" if domena else "")
            if not zapisan:
                return {
                    "success": False,
                    "data": None,
                    "error": "Iz slišanega ni mogoče sestaviti naslova.",
                    "naslednji_korak": "Prosi stranko, naj naslov pove še enkrat po črkah.",
                }
            note = opomba_nepotrjene_eposte(email, naslov, telefon, note)
            log.info("povpraševanje z nepotrjeno e-pošto: %s", zakrij_naslov(zapisan))
            naslov = zapisan
        else:
            naslov, napaka = self._preveri_eposto(email, context)
            if napaka:
                return napaka

        vsebina = {"name": name, "phone": telefon, "email": naslov, "confirmed": True,
                   "request_key": self._kljuc_oddaje}
        for kljuc, vrednost in (("product", product), ("quantity", quantity), ("note", note)):
            if vrednost:
                vsebina[kljuc] = vrednost
        if povratni_klic:
            vsebina["callback"] = True
        odgovor = await poklici_orodje("submit-inquiry", vsebina)

        # Navodilo v odgovoru orodja model upošteva bolj zanesljivo kot pravilo,
        # zakopano sredi sistemskega prompta. Brez tega je klic po oddanem
        # povpraševanju obvisel v tišini, dokler ni odložila stranka.
        if odgovor.get("success"):
            self._kljuc_oddaje = uuid.uuid4().hex
            sporocilo = (
                "povej številko povpraševanja in da jo sodelavec pokliče na telefon, "
                "da preveri e-poštni naslov — NE reci, da ponudbo pošljemo po e-pošti, "
                if eposta_nepotrjena and not brez_eposte
                else "povej številko povpraševanja in da jo sodelavec pokliče — "
                "NE reci, da ponudbo pošljemo po e-pošti, "
                if povratni_klic
                else "povej številko povpraševanja in da ponudbo pošljemo po e-pošti, "
            )
            odgovor["naslednji_korak"] = (
                "Po vrsti in ne vse naenkrat: "
                "1) " + sporocilo +
                "nato v istem odgovoru vprašaj, ali potrebuje še kaj; "
                "2) orodje koncaj_pogovor pokliči SAMO potem, ko je stranka odgovorila, "
                "da ne potrebuje nič več. Nikoli ga ne pokliči v istem odgovoru, v "
                "katerem poveš številko — sogovornik še ni imel priložnosti odgovoriti."
            )
        return odgovor

    @function_tool()
    async def predaj_cloveku(self, context: RunContext, razlog: str) -> dict:
        """Preveže klic sodelavcu podjetja. Uporabi, ko stranka izrecno želi
        govoriti s človekom, ko se pritožuje, ali ko ji dvakrat zapored nisi
        znala odgovoriti.

        Prevezave NE napovej sama — to stori orodje. Ti samo pokliči orodje.

        NE uporabljaj pri nujnih primerih. Reševalcev, policije in gasilcev
        podjetje ne more prevezati; tam je edini pravilni odgovor, naj sogovornik
        odloži in pokliče 112.

        Args:
            razlog: Zakaj prevezuješ, z nekaj besedami. Gre v dnevnik, ne stranki.
        """
        # Nujni primer ne sme nikoli skozi prevezo. Vsak poskus stane sekunde,
        # pri tem pa preveza na sodelavca podjetja tako ali tako ne pomaga
        # nikomur, ki potrebuje reševalce. Zapora je v kodi, ker se model v
        # vznemirjenem pogovoru vedno znova zateka k prevezi.
        if je_nujni_primer(razlog):
            log.warning("preveza zavrnjena, nujni primer")
            return {
                "success": False,
                "data": None,
                "error": "Nujnih primerov ni mogoče prevezati.",
                "naslednji_korak": (
                    "Tega NE prevezuj in ne poskušaj znova. Takoj povej, da je to napačna "
                    "številka, naj odloži in pokliče 112. Nič drugega, brez vprašanj in "
                    "brez predstavitve podjetja."
                ),
            }

        if not self.prevezi_na:
            # Zunaj delovnega časa ali brez nastavljene številke. Zvonjenje v
            # prazno je slabše od zabeležke, zato model dobi navodilo namesto
            # napake — sicer se opraviči in pogovor obvisi.
            return {
                "success": False,
                "data": None,
                "error": "Prevezovanje zdaj ni mogoče.",
                "naslednji_korak": (
                    "Povej, da sodelavca zdaj ni na voljo, in ponudi, da zabeležiš "
                    "povpraševanje ter da vas pokličejo nazaj."
                ),
            }

        log.info("preveza na sodelavca")

        # Napoved izgovori orodje, ne model. Doslej jo je napovedal model, nato
        # je preveza padla in model jo je napovedal znova - klicatelj je dvakrat
        # slisal "Prevezem vas", medtem ko se ni dogajalo nic.
        #
        # Čakanje je omejeno. "await session.say(...)" čaka na ročico govora in ta
        # se ne razreši, dokler govor ni odigran do konca; ob prekinitvi sploh ne.
        # 9. 10. 2026 je zato REFER odšel 11 s po klicu orodja in klicatelj je med
        # tiho linijo odložil - LiveKit je vrnil "unknown call", ker noge klica ni
        # bilo več. Stavek je dolg dve sekundi; če v štirih ni odigran, je preveza
        # pomembnejša od napovedi.
        try:
            rocica = context.session.say("Prevežem vas, trenutek.", add_to_chat_ctx=True)
            await asyncio.wait_for(rocica.wait_for_playout(), timeout=4.0)
        except Exception as e:  # noqa: BLE001
            log.debug("napovedi preveze ni bilo mogoče izgovoriti: %s", e)

        # Meritev: loči čakanje na napoved od časa, ki ga porabi LiveKit za REFER.
        # Brez te vrstice je iz dnevnika vidna samo skupna vrzel.
        log.info("napoved končana, pošiljam REFER na %s", self.prevezi_na)

        # Dva poskusa v kodi, ne v modelu. Prva napaka je pogosto trenutna
        # (zasedena linija, počasen odziv ponudnika), model pa bi med poskusoma
        # znova obljubil prevezo — klicatelj bi dvakrat slišal "Prevežem vas",
        # medtem ko se ne dogaja nič.
        zadnja_napaka: Exception | None = None
        self.prevezava_tece = True
        for poskus in (1, 2):
            try:
                await agents.get_job_context().transfer_sip_participant(
                    self.identiteta,
                    self.prevezi_na,
                    play_dialtone=True,
                )
                return {"success": True, "data": {"transferred": True}, "error": None}
            except Exception as e:  # noqa: BLE001
                zadnja_napaka = e
                log.warning("preveza, poskus %d, ni uspela: %s", poskus, e)
                if poskus == 1:
                    await asyncio.sleep(1.0)

        self.prevezava_tece = False
        log.warning("preveza dokončno ni uspela: %s", zadnja_napaka)

        # Nadomestni stavek izgovori orodje samo, ne model. Klicatelj je prevezo
        # že slišal napovedano in na liniji čaka; če bi bilo prepuščeno modelu,
        # bi včasih znova rekel "Prevežem vas" in klicatelj bi čakal na nekaj,
        # česar ni. To je edina pot, kjer sogovornik lahko obvisi v prepričanju,
        # da se nekaj dogaja, zato tu ne sme odločati verjetnost.
        sporocilo = (
            "Oprostite, sodelavca zdaj ne morem dobiti. Lahko zabeležim vaše "
            "podatke in vas pokličemo nazaj."
        )
        try:
            await context.session.say(sporocilo, add_to_chat_ctx=True)
        except Exception as e:  # noqa: BLE001
            log.debug("nadomestnega stavka ni bilo mogoče izgovoriti: %s", e)

        return {
            "success": False,
            "data": None,
            "error": "Prevezovanje ni uspelo po dveh poskusih.",
            "naslednji_korak": (
                "Stranki si to pravkar povedala na glas, zato tega NE ponavljaj in "
                "preveze NE obljubljaj znova. Nadaljuj tam, kjer si: vprašaj, ali naj "
                "zabeležiš povpraševanje za povratni klic."
            ),
        }

    @function_tool()
    async def koncaj_pogovor(self, context: RunContext, pozdrav: str) -> str:
        """Poslovi se in odloži slušalko. Uporabi, ko je pogovor končan: ko si
        oddala povpraševanje in stranka nima več vprašanj, ali ko se stranka
        sama poslovi. Ne uporabi je sredi pogovora ali kadar stranka še kaj
        sprašuje.

        Args:
            pozdrav: Poslovilni stavek. Mora vsebovati pravo slovo — "nasvidenje",
                "lep pozdrav", "lep dan", "se slišiva". Sam "V redu." ali "Hvala."
                ni slovo in orodje ga zavrne.
        """
        # Vprašanje in slovo zna sogovornik povedati v istem stavku, in slovo
        # takrat zmaga: model odloži, ne da bi odgovor izgovoril. Pravilo je v
        # promptu, zato tu šteje koda.
        if not self._konec_zavrnjen and _je_vprasanje(_zadnje_od_stranke(context)):
            self._konec_zavrnjen = True
            return {
                "success": False,
                "data": None,
                "error": "Stranka je v zadnjem stavku še nekaj vprašala.",
                "naslednji_korak": (
                    "Najprej izgovori odgovor na to vprašanje — če si ga že poiskala z "
                    "orodjem, povej tisto, kar je orodje vrnilo — in nato vprašaj, ali "
                    "potrebuje še kaj. To orodje pokliči šele po njenem odgovoru."
                ),
            }

        # Sogovornik mora slisati, da se poslavljas, ne samo da si nehala govoriti.
        # Pravilo v promptu ni zadoscalo: klic se je koncal z "V redu." in odlozeno
        # slusalko, kar zveni kot prekinjena zveza.
        if not je_pravi_pozdrav(pozdrav):
            return {
                "success": False,
                "data": None,
                "error": "To ni slovo.",
                "naslednji_korak": (
                    "Poslovi se s pravim pozdravom — na primer \"Hvala za klic in lep "
                    "pozdrav.\" ali \"V redu, hvala in nasvidenje.\" — in orodje pokliči "
                    "znova s tem besedilom."
                ),
            }

        await povej_do_konca(context.session, pozdrav)
        await odlozi(agents.get_job_context())
        return "Klic je končan."


# Zvok do slusalke potuje z zamikom in ga je treba pustiti odzveneti, sicer se
# zadnja beseda odreze. Ta premor pride PO tem, ko je predvajanje ze koncano.
ODLOZI_PO_SEKUNDAH = 0.6


async def povej_do_konca(session: AgentSession, besedilo: str) -> None:
    """Izgovori in počaka, da je res izgovorjeno.

    "await session.say(...)" ne zadošča: vrne se, ko je govor pripravljen, ne ko
    ga je sogovornik slišal. Klic se je zato končal sredi pozdrava.
    """
    try:
        rocica = session.say(besedilo, add_to_chat_ctx=True)
        await rocica.wait_for_playout()
    except Exception as e:  # noqa: BLE001 — konec klica ne sme pasti zaradi govora
        log.debug("stavka ni bilo mogoče izgovoriti do konca: %s", e)
        return

    # Se malo cez, ker med agentom in slusalko stoji se jitter buffer SIP.
    await asyncio.sleep(ODLOZI_PO_SEKUNDAH)


def izberi_prepis(kljucne: list[str] | None = None):
    """Azure, kadar je ključ nastavljen; sicer OpenAI.

    Azure prepisuje sproti, med govorom, in strežnik stoji v Italiji. OpenAI
    počaka, da sogovornik neha govoriti, nato pošlje ves posnetek čez Atlantik
    in čaka na odgovor. To je na vsak obrat nekaj sekund tišine v slušalki —
    največji posamezen vir zamika v tem skladu.
    """
    if os.getenv("STT_PONUDNIK", "openai").lower() == "azure" and os.getenv("AZURE_SPEECH_KEY"):
        log.info("prepis: Azure sl-SI")
        return azure.STT(
            language="sl-SI",
            phrase_list=kljucne or None,
            # Ta čas se sešteje z VAD_TISINA in KONEC_MIN — vsi trije čakajo na
            # isto tišino, eden za drugim. Popravljaj jih skupaj, ne enega samega.
            segmentation_silence_timeout_ms=int(os.getenv("STT_TISINA_MS", "500")),
        )

    # Privzetek je model, ki sprejme keywords (glej pogoj nižje). Pri starejšem
    # bi seznam ključnih besed tiho izpadel in tega se ob zagonu ne vidi.
    model = os.getenv("STT_MODEL", "gpt-transcribe")

    dodatno: dict = {}
    if kljucne:
        # Po telefonu je zvok 8 kHz. Imena storitev in blagovne znamke so prav
        # tiste besede, ki jih prepis najpogosteje zgreši — in hkrati edine, od
        # katerih je odvisen odgovor. Seznam pride iz kataloga na strežniku.
        dodatno["prompt"] = (
            "Pogovor v slovenščini s podjetjem. Pogoste besede: "
            + ", ".join(kljucne[:30])
            + "."
        )

        # keywords sprejmeta samo gpt-transcribe in gpt-live-transcribe. Drugim
        # modelom jih vtakniti pomeni ValueError ob vsakem klicu in nem telefon,
        # zato jih raje izpustimo — prompt zgoraj usmerja prepis tudi brez njih.
        if model.startswith(("gpt-transcribe", "gpt-live-transcribe")):
            dodatno["keywords"] = kljucne

    # Telefonska linija šumi. near_field je za slušalko ob ušesu; far_field bi
    # bil za mikrofon v prostoru.
    zmanjsanje_suma = os.getenv("STT_SUM")
    if zmanjsanje_suma:
        dodatno["noise_reduction_type"] = zmanjsanje_suma

    # Sproten prepis prek websocketa namesto čakanja na konec povedi. Obdrži
    # isti model, a odreže velik del tistih 963 ms — brez menjave na Azure.
    if os.getenv("STT_SPROTNO") == "1":
        dodatno["use_realtime"] = True

    log.info(
        "prepis: OpenAI %s, %d ključnih besed, %s",
        model,
        len(kljucne or []),
        "keywords vklopljen" if "keywords" in dodatno else "keywords ni podprt",
    )
    return openai.STT(model=model, language="sl", **dodatno)


# Toliko časa ima glavni glas za prvi zvok, preden poskusi znova oziroma prevzame
# rezerva. Običajno je prvi zvok v dobri sekundi; privzetih 10 s in trije ponovni
# poskusi bi pomenili 44 s tišine.
GLAS_CAKAJ_SEKUND = 5.0


class GlasZRezervo(tts.FallbackAdapter):
    """Glavni glas in rezerva, ki govori samo, kadar glavni odpove."""

    def __init__(self, glavni: tts.TTS, rezerva: tts.TTS) -> None:
        super().__init__(
            [glavni, rezerva],
            # Ena prekinjena povezava ni razlog, da se sredi klica zamenja glas.
            max_retry_per_tts=1,
            # Brez tega bi prevzel višjo frekvenco rezerve in bi zvok glavnega
            # glasu pretvarjal tudi takrat, ko vse dela.
            sample_rate=glavni.sample_rate,
        )

    def stream(self, *, conn_options=DEFAULT_API_CONNECT_OPTIONS):
        # Ponavlja že vsak glas zase, zato tu ne še enkrat.
        return super().stream(
            conn_options=dataclasses.replace(conn_options, max_retry=0, timeout=GLAS_CAKAJ_SEKUND)
        )


def izberi_glas():
    """Glas za klic, z rezervo, kadar jo imamo.

    Rezervo ima samo ElevenLabs: ko je zmanjkalo kreditov ali je povezava padla,
    je asistentka utihnila, linija pa je ostala odprta. Ključ Azure ima agent že
    zaradi prepisa.
    """
    glas = glavni_glas()
    if os.getenv("TTS_PONUDNIK") != "elevenlabs" or not os.getenv("ELEVEN_API_KEY"):
        return glas
    if not os.getenv("AZURE_SPEECH_KEY"):
        log.warning("AZURE_SPEECH_KEY ni nastavljen — glas nima rezerve")
        return glas
    try:
        return GlasZRezervo(glas, azure_glas())
    except Exception as e:  # noqa: BLE001 — napačna rezerva ne sme vzeti glavnega glasu
        log.error("rezervnega glasu ni bilo mogoče pripraviti: %s", e)
        return glas


def azure_glas() -> tts.TTS:
    return azure.TTS(
        voice=os.getenv("AZURE_TTS_VOICE", "sl-SI-PetraNeural"),
        language="sl-SI",
        # 24 kHz je privzetek pri Azure in zveni dobro. 16000 je vredno
        # poskusiti, če se pri daljših odgovorih pojavi praskanje.
        sample_rate=int(os.getenv("TTS_SAMPLE_RATE", "24000")),
    )


def glavni_glas() -> tts.TTS:
    """ElevenLabs, kadar je izbran in ima ključ, sicer Azure.

    Azure ima prava slovenska glasova in pravilno prebere števila.
    """
    # ElevenLabs je stikalo za preizkus, ne privzetek.
    #
    # Model NE spreminjaj brez preizkusa rokovanja. Izmerjeno 12. 10. 2026 na
    # `wss://.../multi-stream-input`, ki ga vtičnik uporablja: `eleven_v4_turbo`
    # in `eleven_v4` vrneta 400. V urejevalniku ElevenLabs v4 dela, prek te
    # vtičnice pa ne — zato je bil prvi pravi klic brez glasu in sogovornik je
    # slišal tišino. Rokovanje sprejmejo `eleven_turbo_v2_5`, `eleven_flash_v2_5`
    # in `eleven_multilingual_v2`, a nobeden od teh ne zna slovensko.
    # Slovenščino znata `eleven_v3` in `eleven_v3_conversational`; ta dva gresta
    # prek `/text-to-dialogue/multi-stream-input` in rokovanje sprejmeta.
    #
    # ponytail: brezplačni paket to pot tako ali tako zapre —
    # `402 paid_plan_required: Free users cannot use library voices via the API`.
    # Dokler paket ni plačan, stikala ni smiselno vklapljati.
    #
    # Brez ključa ostane Azure — manjkajoč ključ bi sicer podrl sejo.
    if os.getenv("TTS_PONUDNIK") == "elevenlabs":
        if os.getenv("ELEVEN_API_KEY"):
            from livekit.plugins import elevenlabs

            dodatno: dict = {}
            # Višja stabilnost je manj čustven, bolj uraden glas. Pri v3 gre prek
            # text-to-dialogue samo stability; similarity_boost vtičnik zahteva,
            # a ga ta pot ne pošlje.
            stabilnost = os.getenv("ELEVEN_STABILNOST")
            if stabilnost:
                dodatno["voice_settings"] = elevenlabs.VoiceSettings(
                    stability=float(stabilnost), similarity_boost=0.75
                )
            # Privzetek vtičnika (mp3_22050_32) za telefon zadošča. Posnetku za
            # predstavitev da demo_klic.py boljšega, ker se stiskanje tam sliši.
            zapis = os.getenv("ELEVEN_FORMAT")
            if zapis:
                dodatno["encoding"] = zapis
            return elevenlabs.TTS(
                voice_id=os.getenv("ELEVEN_TTS_VOICE", "WwFMMxYWrkm6h88c7f0n"),
                model=os.getenv("ELEVEN_TTS_MODEL", "eleven_v3_conversational"),
                language="sl",
                **dodatno,
            )
        log.warning("TTS_PONUDNIK=elevenlabs, a ELEVEN_API_KEY ni nastavljen — uporabljam Azure")

    # Tu je bil glas OpenAI. Ugasne 6. 1. 2027 in zamenjave za sintezo nima, zato bi
    # klic brez ključa Azure tekel v tišini. Izjema ga konča in v dnevnik zapiše razlog.
    if not os.getenv("AZURE_SPEECH_KEY"):
        raise RuntimeError("Glasu ni: nastavi AZURE_SPEECH_KEY ali TTS_PONUDNIK=elevenlabs in ELEVEN_API_KEY.")
    return azure_glas()


# Ponovni poskus je krajši od prvega: klicatelj medtem čaka v tišini.
PONOVI_PO_SEKUNDAH = 0.3
PONOVNI_TIMEOUT_SEKUND = 3.0


async def preberi_nastavitve() -> dict | None:
    """Prenese sistemski prompt s strežnika, da je enak kot pri besedilnem klepetu.

    Mora biti asinhrono. Prej je bil tu navaden httpx.post, ki ustavi celotno
    zanko dogodkov, dokler gostovanje ne odgovori — in ustavi jo za vse klice
    hkrati, ne le za tega.

    None pomeni, da strežnik ni dal uporabnih nastavitev niti v drugo. Izjema bi
    tu podrla klic pred pozdravom, soba pa bi ostala odprta: 24. 11. 2026 je
    gostitelj začel vračati 403 in klicatelji so poslušali tišino. Preverimo tudi
    vsebino, ker stran o vzdrževanju pride s stanjem 200.
    """
    if DEMO_PODJETJE:
        import demo_podjetje
        return demo_podjetje.nastavitve()
    for poskus, meja in enumerate((TIMEOUT_SEKUND, PONOVNI_TIMEOUT_SEKUND), 1):
        if poskus > 1:
            await asyncio.sleep(PONOVI_PO_SEKUNDAH)
        try:
            r = await odjemalec().post(f"{TOOLS_BASE_URL}/ai/agent-config.php", timeout=meja)
            r.raise_for_status()
            nastavitve = r.json()
        except (httpx.HTTPError, ValueError) as e:
            log.error("nastavitev ni bilo mogoče prebrati, poskus %d: %s %s", poskus, type(e).__name__, e)
            continue
        if isinstance(nastavitve, dict) and all(
            isinstance(nastavitve.get(kljuc), str) and nastavitve[kljuc].strip()
            for kljuc in ("system_prompt", "greeting")
        ):
            return nastavitve
        log.error("nastavitve s strežnika so nepopolne, poskus %d", poskus)
    return None


async def stevilka_klicatelja(ctx: agents.JobContext) -> tuple[str, str]:
    """Prebere številko, s katere kdo kliče, iz same telefonske povezave.

    LiveKit jo zapiše kot lastnost udeleženca SIP, zato je znana, še preden
    kdo spregovori. Stranki je tako ni treba narekovati — narekovanje po zvoku
    je najpogostejši vir napak v povpraševanju, ker se števke zamenjajo in
    ponudba odide v prazno.

    Klicatelj sme številko skriti. Takrat je vrnjen prazen niz in stranko za
    številko vseeno vprašamo.
    """
    try:
        await ctx.connect()
        udelezenec = await asyncio.wait_for(ctx.wait_for_participant(), timeout=10.0)
    except Exception as e:  # noqa: BLE001
        log.warning("udeleženca ni bilo mogoče prebrati: %s", e)
        return "", ""

    identiteta_udelezenca = (udelezenec.identity or "").strip()
    stevilka = (udelezenec.attributes.get("sip.phoneNumber") or "").strip()

    # Zasilna pot: LiveKit identiteto udeleženca SIP sestavi iz številke
    # ("sip_+38641234567"). Kadar lastnosti ni, je številka pogosto še vedno tu.
    if not stevilka and identiteta_udelezenca.startswith("sip_"):
        stevilka = identiteta_udelezenca[4:].strip()

    # Prevezo DIDWW izvede samo, če je From User na dohodnem trunku naša lastna
    # številka (CLI druge noge mora biti na računu). Potem je "klicatelj" pri
    # vseh klicih naša številka, vratar pa bi jih štel pod isto oznako. Taka
    # številka je enaka skriti: stranko vprašamo za pravo.
    # Prava številka je sicer v imenu v glavi From, a je LiveKit ne izpostavi.
    trunk =(udelezenec.attributes.get("sip.trunkPhoneNumber") or "").strip()
    if stevilka and trunk and "".join(filter(str.isdigit, stevilka)) == "".join(filter(str.isdigit, trunk)):
        stevilka = ""

    # Imena lastnosti gredo v dnevnik, vrednosti ne. Iz imen se vidi, kaj je
    # LiveKit sploh poslal, brez tega pa se manjkajoča številka išče na slepo.
    # Vrednosti so telefonske številke in v dnevnik ne sodijo.
    log.info(
        "udeleženec %s, lastnosti SIP: %s, številka %s",
        udelezenec.kind,
        sorted(k for k in udelezenec.attributes if k.startswith("sip.")),
        "znana" if stevilka else "SKRITA ALI NEZNANA",
    )
    return stevilka, identiteta_udelezenca


def _zadnje_izgovorjeno(session: AgentSession) -> str:
    """Zadnje, kar je asistentka izgovorila. Prazen niz, kadar zgodovine ni."""
    try:
        vnosi = list(session.history.items)
    except Exception as e:  # noqa: BLE001
        log.warning("zgodovine pogovora ni bilo mogoče prebrati: %s", e)
        return ""
    for vnos in reversed(vnosi):
        if getattr(vnos, "role", None) == "assistant":
            return besedilo_sporocila(vnos)
    return ""


async def ob_tisini(ctx: agents.JobContext, session: AgentSession, stanje: dict | None = None) -> None:
    """Vpraša, ali je sogovornik še tam, in po dodatni tišini konča klic.

    LiveKit po user_away_timeout sekundah tišine razglasi sogovornika za
    odsotnega, klica pa ne konča. Brez tega odložena slušalka poleg telefona
    teče do najdaljšega dovoljenega trajanja — deset minut, v katerih tečejo
    števci LiveKita, DIDWW, OpenAI in Azure, sogovornika pa ni.

    Vprašanje pride prvo, ker tišina ni vedno odsotnost: sogovornik lahko išče
    številko projekta ali se posvetuje z nekom v sobi.
    """
    cakaj = float(os.getenv("TISINA_KONEC", "20"))

    # Slovo je že izgovorjeno: tišina za njim ni negotovost, ampak odložena
    # slušalka. "Ste še tam?" za pozdravom zveni, kot da asistentka ne sledi
    # pogovoru, klic pa se konča z drugim slovesom za prvim.
    if je_pravi_pozdrav(_zadnje_izgovorjeno(session)):
        log.info("klic končan: slovo je bilo že izgovorjeno")
        await odlozi(ctx)
        return

    # Več kot dve vprašanji o prisotnosti sta nadlegovanje, ne skrb. Kdor se po
    # dveh ne oglasi, se tudi po tretjem ne bo.
    if stanje is not None:
        stanje["vprasanj"] = stanje.get("vprasanj", 0) + 1
        if stanje["vprasanj"] > 2:
            log.info("klic končan: dve vprašanji o prisotnosti brez odziva")
            await povej_do_konca(session, "Hvala za klic in lep pozdrav.")
            await odlozi(ctx)
            return

    try:
        await session.say("Ste še tam?", add_to_chat_ctx=True)
    except Exception as e:  # noqa: BLE001
        log.debug("vprašanja o tišini ni bilo mogoče izgovoriti: %s", e)

    await asyncio.sleep(cakaj)

    # Če se je medtem oglasil, je nalogo preklical poslušalec dogodkov.
    log.info("klic končan zaradi tišine")
    await povej_do_konca(session, "Videti je, da vas ni več. Hvala za klic in lep pozdrav.")
    await odlozi(ctx)


async def straza(ctx: agents.JobContext, session: AgentSession, sekund_max: int, zakljucek: str) -> None:
    """Zaključi klic, ki traja predolgo.

    Brez tega lahko ena sama odprta linija teče ure in vleče minute pri štirih
    ponudnikih hkrati — namerno ali pa zato, ker je kdo odložil slušalko poleg
    telefona. Pol minute prej pride opozorilo, da zaključek ne pride sredi
    stavka nekoga, ki resno povprašuje.
    """
    if sekund_max <= 0:
        return

    opozori_ob = max(1, sekund_max - 30)
    await asyncio.sleep(opozori_ob)
    try:
        await session.say("Oprostite, tale klic bom morala kmalu zaključiti.")
    except Exception as e:  # noqa: BLE001
        log.debug("opozorila ni bilo mogoče izgovoriti: %s", e)

    await asyncio.sleep(sekund_max - opozori_ob)
    await povej_do_konca(session, zakljucek)
    await odlozi(ctx)


_zaznavalnik = None


def ime_agenta() -> str:
    """Ime, pod katerim se agent prijavi; po njem strežnik loči porabo Krisp."""
    return os.getenv("AGENT_IME", "tatjana")


def izberi_filter_suma(porabljeno_sekund: int | None):
    """BVCTelephony, dokler je v paketu LiveKit še vključenih minut, nato NC.

    BVCTelephony je glasovna izolacija in je po dokumentaciji LiveKit vedno
    plačljiva; na paketu Build je vključenih 100 minut na mesec in dokumentacija
    ne pove, kaj se zgodi nad mejo (brez kartice doplačila ni mogoče zaračunati).
    NC je brezplačen, a odstrani samo promet in ventilatorje, ne glasov v ozadju.
    Boljši filter z napako v sredi klica je slabši od slabšega, ki dela.

    `KRISP_MEJA_MIN` je meja v minutah (privzeto 90 za Build; na Ship 900).
    0 pomeni brez meje. Neznana poraba (strežnik ne odgovori ali stara različica
    vratarja) pusti BVCTelephony: tako je teklo doslej.
    """
    meja = float(os.getenv("KRISP_MEJA_MIN", "90"))
    if meja > 0 and porabljeno_sekund is not None and porabljeno_sekund >= meja * 60:
        log.warning(
            "Krisp: porabljenih %.0f min od %.0f, preklop na brezplačni NC",
            porabljeno_sekund / 60, meja,
        )
        return "NC"
    return "BVC"


def odstranjevanje_suma(filter_suma: str = "BVC"):
    """Krisp BVC za telefon: odstrani ozadje in odmev, preden pride do zaznave govora.

    23. 10. 2026 je Maja na zvočniku slišala lasten pozdrav in govor v ozadju kot
    govor stranke; zaznava govora ni nikoli ugasnila, obrat se ni končal in
    odgovora ni bilo (`RM_txmHGraaQZL6`, 7 s prekrivanja). `VAD_PRAG` ozadja ne
    loči od klicatelja, to zmore samo filtriranje pred zaznavo.

    Vklop z `ODSTRANI_SUM=1`. Napaka pri nalaganju klic le izpusti — brez šuma
    klic dela, kot je delal prej.
    """
    if os.getenv("ODSTRANI_SUM") != "1":
        return None
    try:
        from livekit.plugins import noise_cancellation

        if filter_suma == "NC":
            return noise_cancellation.NC()
        log.info("odstranjevanje šuma: BVCTelephony")
        return noise_cancellation.BVCTelephony()
    except Exception as e:  # noqa: BLE001 — klic mora teči tudi brez filtra
        log.warning("odstranjevanja šuma ni mogoče vklopiti: %s", e)
        return None


def zaznavalnik_govora():
    """Zazna, kdaj je sogovornik nehal govoriti. Naloži se enkrat na proces.

    Nalaganje modela ONNX traja okoli 120 ms in poteka sinhrono. Ko je bilo
    znotraj sprejema klica, je za ta čas ustavilo celotno zanko dogodkov —
    LiveKit to javi kot "event loop blocked ... delays audio and turn handling",
    in to prav med vzpostavljanjem klica, ko šteje vsaka desetinka.

    Delovni procesi se med klici ponovno uporabijo, zato drugi klic v istem
    procesu modela ne nalaga več.
    """
    global _zaznavalnik
    if _zaznavalnik is None:
        _zaznavalnik = silero.VAD.load(
            min_silence_duration=float(os.getenv("VAD_TISINA", "0.55")),
            min_speech_duration=float(os.getenv("VAD_GOVOR", "0.10")),
            activation_threshold=float(os.getenv("VAD_PRAG", "0.5")),
        )
    return _zaznavalnik


def nastavitve_modela() -> dict:
    """Sestavi nastavitve modela, ki odgovarja.

    Zamenjava modela je ena vrstica v .env, ker je to edina odločitev, ki jo je
    treba preizkusiti s pravimi klici in ne prebrati iz preglednice.

    Novejše družine razmišljajo, preden odgovorijo. Po telefonu to slišiš kot
    tišino, zato je razmislek privzeto na najnižji stopnji — sogovornik čaka v
    živo in nekaj desetink je več vredno od malenkost boljše ubeseditve.
    """
    izbrano: dict = {"model": os.getenv("LLM_MODEL", "gpt-5.6-sol")}

    # "auto" ali prazno pomeni, da temperature ne pošljemo. Nekateri modeli je
    # ne sprejmejo in klic pade — takrat vpiši auto namesto številke.
    temperatura = os.getenv("LLM_TEMPERATURE", "0.6").strip().lower()
    if temperatura not in ("", "auto"):
        izbrano["temperature"] = float(temperatura)

    # Izmerjeno 11. 10. 2026: kadar so v zahtevi orodja, sprejmejo preizkušeni
    # modeli samo reasoning_effort="none", "low" vrne 400. Ta agent ima orodja
    # vedno, vtičnik pa vrednost sam napolni le modelom s svojega seznama —
    # novejši ostanejo brez nje. Zato privzetek tukaj in ne v .env.
    #
    # gpt-4.1 in starejši ne razmišljajo in oba parametra zavrnejo s 400.
    razmislja = izbrano["model"].startswith(("gpt-5", "o"))
    for kljuc, spremenljivka, privzeto in (
        ("reasoning_effort", "LLM_NAPOR", "none"),
        ("verbosity", "LLM_OBSEZNOST", ""),
    ):
        vrednost = os.getenv(spremenljivka) or privzeto
        if vrednost and razmislja:
            izbrano[kljuc] = vrednost

    # Sistemski prompt meri okrog 8 KB in gre v vsak obrat. S stalnim ključem ga
    # ponudnik hrani predpomnjenega: nižji čas do prve besede in nižja cena.
    izbrano["prompt_cache_key"] = os.getenv("LLM_PREDPOMNILNIK", "tatjana-telefon")

    # Napor je v dnevniku zato, ker se napačna vrednost ne pokaže kot napaka ob
    # zagonu, ampak kot asistentka, ki pozdravi in nato molči.
    log.info("model: %s, napor: %s", izbrano["model"], izbrano.get("reasoning_effort", "-"))
    return izbrano


def nastavljive_izboljsave() -> dict:
    """Izboljšave, ki jih je treba izmeriti, preden postanejo privzete.

    Vsaka od njih lahko odziv pospeši ali pa poslabša razumevanje — kaj od tega
    se zgodi, je odvisno od linije in od tega, kako govorijo pravi klicatelji.
    Ko jih je bilo več vklopljenih hkrati, se ni dalo ugotoviti, katera je kaj
    naredila. Zato so privzeto izklopljene: vklopi eno, opravi nekaj klicev,
    primerjaj, šele nato naslednjo.

    Vklop v .env, nato lk agent update-secrets.
    """
    izbrano: dict = {}

    # Model začne sestavljati odgovor, še preden sogovornik utihne. Prihrani
    # skoraj sekundo, a odgovori na nedokončano poved, če se ta konča drugače.
    if os.getenv("PREDCASNO") == "1":
        izbrano["preemptive_generation"] = True

    for kljuc, spremenljivka in (
        # Koliko tišine pomeni "sogovornik je končal".
        ("min_endpointing_delay", "KONEC_MIN"),
        ("max_endpointing_delay", "KONEC_MAX"),
        # Koliko govora od sogovornika utiša asistentko sredi stavka. Višje
        # pomeni manj sekanja od šuma na liniji, a počasnejši odziv na pravo
        # prekinitev.
        ("min_interruption_duration", "PREKIN_SEK"),
        ("false_interruption_timeout", "PREKIN_LAZNA"),
    ):
        vrednost = os.getenv(spremenljivka)
        if vrednost:
            izbrano[kljuc] = float(vrednost)

    besede = os.getenv("PREKIN_BESEDE")
    if besede:
        izbrano["min_interruption_words"] = int(besede)

    if izbrano:
        log.info("vklopljene izboljšave: %s", sorted(izbrano))
    return izbrano


async def skrij_izklopljena_orodja(asistent: Agent, nastavitve: dict) -> None:
    """Stranki brez terminov modelu ne ponudi orodij zanje.

    Strežnik jih zavrne s 404, a model tega ne ve vnaprej: termin bi ponudil in se nato
    opravičil za okvaro. Strežnik, ki seznama še ne pošilja, pusti vsa orodja.
    """
    dovoljena = nastavitve.get("tools")
    if isinstance(dovoljena, list) and "appointment" not in dovoljena:
        await asistent.update_tools(
            [o for o in asistent.tools if o.id not in ("prosti_termini", "rezerviraj_termin")]
        )


async def ogrej_predpomnilnik(model: llm.LLM, asistent: Agent) -> None:
    """Pošlje prompt in orodja modelu, medtem ko asistentka še pozdravlja.

    Prompt meri okrog 11.000 žetonov. Prvi obrat klica ga je obdelal brez
    predpomnilnika in čakal 1176 ms na prvo besedo (21. 10. 2026), naslednji
    obrati s predpomnilnikom krajše. Pozdrav traja nekaj sekund, dovolj, da
    ponudnik prompt obdela in shrani; prvi pravi obrat ga dobi že predpomnjenega.
    Odgovor se ne bere — tok se zapre ob prvem kosu.

    Cena: enkrat polni vhodni žetoni na klic (pri gpt-4.1 okrog 2 centa).
    """
    try:
        kontekst = llm.ChatContext()
        kontekst.add_message(role="system", content=asistent.instructions)
        async with model.chat(chat_ctx=kontekst, tools=list(asistent.tools)) as tok:
            async for _ in tok:
                break
    except Exception as e:  # noqa: BLE001 — ogrevanje ne sme podreti klica
        log.debug("ogrevanje predpomnilnika ni uspelo: %s", e)


async def odlozi(ctx: agents.JobContext) -> None:
    """Konča klic.

    Zapremo samo sobo. Seje tu ni mogoče zapreti: ta funkcija teče tudi znotraj
    orodja koncaj_pogovor, seja pa čaka, da se orodje konča — in orodje bi
    čakalo, da se zapre seja. Klic se zagozdi in nihče ne odloži.

    Cena je pet opozoril "room session transport is closed" v dnevniku, ker seja
    še nekaj trenutkov pošilja dogodke v sobo, ki je ni več. Napake to niso.
    Delujoča prekinitev je vredna več od čistega dnevnika.
    """
    await ctx.delete_room()


def opravicilo_ob_okvari(telefon: str = "") -> str:
    """Zadnji stavek klica, ki ga zaradi okvare ne moremo peljati.

    Telefon podjetja pride iz TELEFON_PODJETJA, kadar ga strežnik ni povedal:
    ravno takrat, ko strežnik ne dela, ga rabimo.
    """
    telefon = (telefon or os.getenv("TELEFON_PODJETJA") or "").strip()
    return (
        "Oprostite, zaradi tehnične težave vam zdaj ne morem pomagati. Prosim, pokličite "
        + (f"na {telefon} ali poskusite" if telefon else "malo")
        + " kasneje. Lep pozdrav."
    )


async def opravici_se_in_odlozi(ctx: agents.JobContext, klicatelj: str, identiteta: str) -> None:
    """Klic brez nastavitev s strežnika: opravičilo in konec.

    Seja ima samo glas. Brez navodil bi model ugibal, kdo je in kaj ponuja,
    prepis pa bi klicatelju dal vtis, da ga kdo posluša.
    """
    session = AgentSession(tts=izberi_glas(), vad=None)
    await session.start(room=ctx.room, agent=TelefonskiAsistent("", klicatelj, identiteta, ""))
    # Vratar je druga datoteka in lahko dela: 24. 11. 2026 je gostovanje zaprlo samo nastavitve.
    zabelezi_okvaro("strežnik ni dal nastavitev")
    await asyncio.gather(
        povej_opravicilo(session, "Pozdravljeni. " + opravicilo_ob_okvari()),
        vprasaj_vratarja("end", klicatelj),
    )
    await odlozi(ctx)


async def povej_opravicilo(session: AgentSession, besedilo: str) -> None:
    """Stavek traja dobrih deset sekund; glas, ki se ne odzove, bi klic zadržal še dve minuti."""
    try:
        await asyncio.wait_for(povej_do_konca(session, besedilo), timeout=30.0)
    except TimeoutError:
        log.error("opravičila ni bilo mogoče izgovoriti")


# Stavek po prvi napaki. Klicatelj je nekaj povedal in odgovora ni dobil.
NAPAKA_PONOVI = "Oprostite, prišlo je do tehnične težave. Lahko, prosim, ponovite?"

# Ponudnik brez odziva: LiveKit poskusi štirikrat po 10 s. Prvi iztek pustimo, ker
# drugi poskus pogosto uspe, po drugem pa klicatelj ne čaka več.
PREDOLGA_TISINA_SEKUND = 15.0


def spremljaj_napake(
    ctx: agents.JobContext, session: AgentSession, asistent: Agent, telefon: str, pozdrav: str
) -> None:
    """Poskrbi, da odpoved glasu ali modela med klicem ni tišina.

    LiveKit napake samo zapiše v dnevnik. Po četrti zapored zapre sejo, sobe pa
    ne, zato je klicatelj ostal na tihi liniji do najdaljšega trajanja klica.

    Prva napaka: povemo, da je šlo nekaj narobe, in prosimo, naj ponovi. Druga
    zapored: opravičilo s telefonom podjetja in konec. Uspel odgovor šteje znova
    od nič, da se dve ločeni motnji v dolgem klicu ne seštejeta.

    Napaka modela se bere z ročice odgovora in ne iz dogodka "error": tega
    sprožita tudi ogrevanje predpomnilnika in odgovor, ki ga LiveKit pripravlja
    vnaprej in potem zavrže, stranka pa v obeh primerih ni ostala brez česa.
    Napake glasu na ročici ni, zato pride iz dogodka.
    """
    stanje = {
        "model": 0, "glas": 0, "slisna": False, "konec": False, "od": 0.0, "odgovor": None, "napaka": None,
    }
    naloge: set[asyncio.Task] = set()

    def zazeni(opravilo) -> None:
        # Zanka drži samo šibko referenco; brez te množice lahko naloga izgine.
        naloga = asyncio.create_task(opravilo)
        naloge.add(naloga)
        naloga.add_done_callback(naloge.discard)

    async def koncaj(z_opravicilom: bool) -> None:
        # Med prevezo je klicatelj že na poti k sodelavcu. Zaprta soba bi jo prekinila.
        if stanje["konec"] or getattr(asistent, "prevezava_tece", False):
            return
        stanje["konec"] = True
        log.error("klic končan zaradi okvare: %s", {k: stanje[k] for k in ("model", "glas")})
        zadnja = stanje["napaka"]
        zabelezi_okvaro(VRSTE_OKVAR.get(getattr(zadnja, "type", ""), "seja"), getattr(zadnja, "error", None))
        if z_opravicilom:
            await povej_opravicilo(session, opravicilo_ob_okvari(telefon))
        await odlozi(ctx)

    def predolga_tisina() -> bool:
        # Med govorom klicatelj ni v tišini, čeprav naslednja poved zamuja.
        return (
            session.agent_state != "speaking"
            and time.perf_counter() - stanje["od"] >= PREDOLGA_TISINA_SEKUND
        )

    def ob_odpovedi(vrsta: str) -> None:
        if stanje["konec"]:
            return
        stanje[vrsta] += 1
        if stanje[vrsta] >= 2:
            # Brez glasu opravičila ni s čim izgovoriti.
            zazeni(koncaj(z_opravicilom=vrsta == "model"))
            return
        # Kdor še ni slišal ničesar, mora najprej slišati pozdrav, ker je v njem
        # obvestilo o snemanju.
        besedilo = NAPAKA_PONOVI if stanje["slisna"] else pozdrav
        try:
            session.say(besedilo, add_to_chat_ctx=False, allow_interruptions=besedilo != pozdrav)
        except RuntimeError as e:  # seja se že zapira; za sobo poskrbi ob_zaprtju
            log.debug("stavka ob napaki ni bilo mogoče izgovoriti: %s", e)

    def ob_koncu_odgovora(rocica) -> None:
        if rocica.interrupted:
            return
        if rocica.exception() is None:
            stanje["model"] = 0
        else:
            ob_odpovedi("model")

    def ob_govoru(dogodek) -> None:
        stanje["od"] = time.perf_counter()
        if dogodek.source == "generate_reply":
            stanje["odgovor"] = dogodek.speech_handle
            dogodek.speech_handle.add_done_callback(ob_koncu_odgovora)

    def ob_napaki(dogodek) -> None:
        napaka = stanje["napaka"] = dogodek.error
        vrsta = getattr(napaka, "type", "")
        iztek = isinstance(getattr(napaka, "error", None), APITimeoutError)
        if vrsta == "tts_error":
            if (iztek or not napaka.recoverable) and predolga_tisina():
                zazeni(koncaj(z_opravicilom=False))
            elif not napaka.recoverable:
                ob_odpovedi("glas")
        elif vrsta == "llm_error" and napaka.recoverable and iztek and predolga_tisina():
            odgovor = stanje["odgovor"]
            if odgovor is not None and not odgovor.done():
                odgovor.interrupt(force=True)
                ob_odpovedi("model")

    def ob_stanju(dogodek) -> None:
        stanje["od"] = time.perf_counter()
        if dogodek.new_state == "speaking":
            stanje["glas"], stanje["slisna"] = 0, True

    def ob_zaprtju(dogodek) -> None:
        if dogodek.reason == CloseReason.ERROR:
            zazeni(koncaj(z_opravicilom=False))

    def ob_menjavi_glasu(dogodek) -> None:
        # Klic teče naprej z rezervo in brez tega nihče ne izve, da glavni ne dela.
        if not dogodek.available:
            zabelezi_okvaro("glavni glas ne dela, govoril je rezervni")

    if isinstance(session.tts, GlasZRezervo):
        session.tts.on("tts_availability_changed", ob_menjavi_glasu)
    session.on("speech_created", ob_govoru)
    session.on("error", ob_napaki)
    session.on("agent_state_changed", ob_stanju)
    session.on("close", ob_zaprtju)


async def ali_odlozi(ctx: agents.JobContext, klic) -> None:
    """Izpelje začetek klica; če pade, zapre sobo.

    Ko agent pade, LiveKit sobe ne zapre in klicatelj ostane v njej sam, v
    tišini. Napaka gre naprej, da ostane v dnevniku in da se proces konča.
    """
    try:
        await klic
    except Exception as e:
        log.exception("začetek klica je padel, zapiram sobo")
        zabelezi_okvaro("začetek klica", e)
        await odlozi(ctx)
        raise


server = agents.AgentServer()


def ogrej_proces(proc: agents.JobProcess) -> None:
    """Naloži, kar bi sicer prvi klic plačal s tišino.

    Izmerjeno 21. 10. 2026 na prvem klicu svežega procesa: `silero.VAD.load()`
    je zanko ustavil za 458 ms, prvi HTTP zahtevek pa še za 117 ms pri uvozu
    `anyio`. Vse to se zgodi enkrat na proces, zato sodi v zagon procesa.
    """
    zaznavalnik_govora()
    importlib.import_module("anyio._backends._asyncio")
    # Vtičnik ob zagonu seje pokliče models.list(), ki uvozi ves openai.resources:
    # 430 ms zastoja zanke pred pozdravom, izmerjeno 21. 10. 2026.
    importlib.import_module("openai.resources")
    # izberi_glas() ga uvozi šele med klicem: 274 ms zastoja pred pozdravom.
    if os.getenv("TTS_PONUDNIK") == "elevenlabs":
        importlib.import_module("livekit.plugins.elevenlabs")


server.setup_fnc = ogrej_proces


# Ime, pod katerim se delavec prijavi za dispatch. Drugi deploy iste kode
# (Tatjana V2 v projektu maja) tece pod imenom tistega projekta, zato je
# ime nastavljivo; brez spremenljivke ostane "tatjana".
@server.rtc_session(agent_name=os.getenv("AGENT_IME", "tatjana"))
async def vstopna_tocka(ctx: agents.JobContext) -> None:
    await ali_odlozi(ctx, vodi_klic(ctx))


async def vodi_klic(ctx: agents.JobContext) -> None:
    zacetek_klica = time.perf_counter()

    # Oboje poteka hkrati. Zaporedno sta to dve čakanji na gostovanje, preden
    # asistentka sploh spregovori — sogovornik pa medtem posluša tišino.
    nastavitve, podatki_klicatelja = await asyncio.gather(
        preberi_nastavitve(),
        stevilka_klicatelja(ctx),
    )
    klicatelj, identiteta = podatki_klicatelja

    if nastavitve is None:
        await opravici_se_in_odlozi(ctx, klicatelj, identiteta)
        return

    # Drugi deploy iste kode (Tatjana V2) se predstavi z drugim imenom, prompt
    # in pozdrav pa pridejo z istega strežnika.
    ime = os.getenv("IME_ASISTENTKE")
    staro_ime = nastavitve.get("assistant_name") or ""
    if ime and staro_ime:
        for kljuc in ("system_prompt", "greeting"):
            nastavitve[kljuc] = nastavitve[kljuc].replace(staro_ime, ime)

    # Meje klicev varujejo telefonsko porabo. Simulacija ne telefonira, poleg
    # tega v njej ni udeleženca SIP — vse seje bi se štele pod isto oznako za
    # skrito številko in po desetih bi vratar zavrnil vse nadaljnje. Prvi tak
    # zagon je zato pokvaril vsakega naslednjega.
    # Demo posnetek (demo_klic.py) je enak simulaciji: v sobi ni udeleženca SIP,
    # zato bi ga vratar štel pod skrito številko, admin pa bi pokazal lažen pogovor.
    # Nastavi ga samo lokalni zagon, ki ga sproži demo_klic.py, nikoli oblak.
    simulacija = ctx.simulation_context() is not None or os.getenv("DEMO_POSNETEK") == "1"
    if simulacija:
        log.info("simulacija ali demo posnetek: meje klicev preskočene")
        vratar = {"allow": True}
    else:
        vratar = await vprasaj_vratarja("start", klicatelj)

    meritev("priprava_klica", zacetek_klica)

    krisp_uporabljen = {"bvc": False}

    # Trajanje se sporoči ob koncu, ne ob začetku: klic, ki se prekine po treh
    # sekundah, ne sme šteti enako kot desetminutni.
    async def ob_koncu() -> None:
        if simulacija:
            return
        await vprasaj_vratarja(
            "end", klicatelj, int(time.perf_counter() - zacetek_klica),
            krisp=krisp_uporabljen["bvc"],
        )

    ctx.add_shutdown_callback(ob_koncu)

    navodila = nastavitve["system_prompt"]

    # Navodilo o telefonski številki mora biti jasno v obeh primerih. Doslej je
    # obstajalo samo takrat, ko je bila številka znana; kadar je ni bilo, je model
    # ostal brez navodila in je povpraševanje oddal s praznim poljem, orodje pa ga
    # je zavrnilo. Stranka je morala podatek dati in potrditi dvakrat.
    if klicatelj:
        navodila += """

## Telefonska številka stranke
Telefonsko številko te stranke že imamo — prebrana je iz same telefonske
povezave in je pravilna.

Zanjo NE sprašuj, je NE potrjuj in je NE omenjaj. Tudi v povzetku pred
oddajo je ne naštej: povej samo ime, e-pošto in kaj stranka potrebuje.
Pri oddaji povpraševanja in pri rezervaciji termina pusti polje phone prazno.

Če stranka sama od sebe pove drugo številko za povratni klic, tisto zapiši
in jo potrdi po skupinah.
"""
    else:
        navodila += """

## Telefonska številka stranke
Številke te stranke NIMAMO — klic je brez nje ali pa gre za klepet.

Zato jo moraš vprašati in jo tudi zapisati. Brez nje povpraševanja in termina
ni mogoče oddati; orodje bo zavrnilo prazno polje in stranka bo morala podatek
dati dvakrat.

Vprašaj zanjo, preden pripraviš povzetek, in jo v povzetku naštej skupaj z
imenom in e-pošto. Ob potrditvi jo ponovi po skupinah s premori, ker se števke
prek zvoka pogosto zamenjajo.
"""

    # Po telefonu se "s" pred "t" izgubi: 21. 10. 2026 je "Stina" trikrat postala
    # "Tina" in povpraševanje ni bilo oddano. Črkovanje po črkah preživi linijo,
    # eposta.py ga zna sestaviti ("S, T in A", "es te i en a", "T I N A").
    navodila += """

## Kako napišeš e-poštni naslov, ko ga bereš nazaj
Zapiši ga v običajni obliki z afno kot znakom: janez.novak@gmail.com. Sistem ga
pred govorom sam prebere po črkah, da ga stranka lahko preveri. Ne razpisuj ga z
besedami ("janez pika novak afna gmail pika com") in ne črkuj ga sama.

Po telefonu prepis besedo "pika" pogosto zapiše kot "ika", "tika" ali "ilka",
začetni "s" pa izgubi. Ko v narekovanju naslova slišiš "stina ilka mavri", je to
najverjetneje stina.mavri — zapiši piko. Stranka bo naslov slišala po črkah in
napako popravila.

## Ko stranka reče, da je e-poštni naslov napačen
Ne prosi je, naj naslov samo ponovi. Prosi jo, naj del pred afno pove po
črkah, počasi, na primer "S, T, I, N, A".
Po telefonu se nekatere črke, posebej s na začetku besede, izgubijo.
V polje email vpiši natanko to, kar je povedala, tudi "S T I N A pika M A V R I";
naslov sestavi sistem in ti ga vrne, da ga prebereš nazaj.

Če naslova tudi po dveh popravkih ne potrdi, ne vztrajaj. Povej, da
povpraševanje oddaš s telefonsko številko in da jo sodelavec pokliče ter naslov
preveri. Preberi povzetek (ime, kaj potrebuje, da jo pokličemo), počakaj na
potrditev in pokliči submit_inquiry z eposta_nepotrjena=True ter naslovom, kot
si ga nazadnje slišala.
"""

    session = AgentSession(
        stt=izberi_prepis(nastavitve.get("stt_keywords") or []),
        # 0,3 je zvenelo kot posnetek: model je vedno izbral najbolj pricakovano
        # besedo. 0,6 da vec raznolikosti v ubeseditvi. Cene to ne ogrozi, ker
        # jih model prepise iz orodja, ne sestavlja sam - a prav to preveri,
        # ce vrednost se dvignes.
        llm=openai.LLM(**nastavitve_modela()),
        tts=izberi_glas(),
        # Zazna, kdaj je sogovornik nehal govoriti. Brez tega agent skače v besedo.
        #
        # Te tri vrednosti so edine, ki jih ni mogoče nastaviti vnaprej — odvisne
        # so od tega, kako hitro govorijo pravi klicatelji. Slovenci sredi stavka
        # pogosto premolknejo; prekratek premor pomeni, da asistentka skoči v
        # besedo, predolg pa neroden molk. Po nekaj klicih popravi v .env.
        vad=zaznavalnik_govora(),
        # Konec obrata določi VAD, kot je bilo ob uglaševanju VAD_TISINA in
        # KONEC_MIN. livekit-agents 1.8 brez tega privzame model LiveKit Inference
        # (inference.TurnDetector), ki čaka do 2,5 s, ali je sogovornik res
        # končal, in pri VAD_TISINA pod 0,25 s sejo podre z ValueError. 11. 10.
        # 2026 sta se po ponovni gradnji slike zgodila oba: tišina in padci klicev.
        turn_detection="vad",
        # Po tolikšni tišini velja sogovornik za odsotnega in ga vprašamo,
        # ali je še tam.
        user_away_timeout=float(os.getenv("TISINA_VPRASAJ", "15")),
        **nastavljive_izboljsave(),
    )

    asistent = TelefonskiAsistent(
        navodila,
        klicatelj,
        identiteta,
        nastavitve.get("transfer_phone") or "",
    )
    await skrij_izklopljena_orodja(asistent, nastavitve)
    # Kontakt podjetja rabi agent sam, kadar klic konča brez modela.
    asistent.telefon_podjetja = (nastavitve.get("business_phone") or "").strip()
    asistent.eposta_podjetja = (nastavitve.get("business_email") or "").strip()
    spremljaj_napake(ctx, session, asistent, asistent.telefon_podjetja, nastavitve["greeting"])

    zacetek = time.perf_counter()
    porabljeno = vratar.get("krisp_sekund_mesec")
    filter_suma = izberi_filter_suma(porabljeno if isinstance(porabljeno, int) else None)
    sum_ = odstranjevanje_suma(filter_suma)
    # Šteje se samo, če je bil filter plačljiv (BVC); NC je brezplačen.
    krisp_uporabljen["bvc"] = bool(sum_) and filter_suma == "BVC"
    await session.start(
        room=ctx.room,
        agent=asistent,
        **({"room_options": room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(noise_cancellation=sum_)
        )} if sum_ else {}),
    )
    meritev("zagon_seje", zacetek)

    if not vratar.get("allow", True):
        # Razloga ne povemo. Kdor mejo namerno preizkuša, iz vljudnega stavka
        # ne izve, katera meja je bila dosežena in koliko je do nje.
        # Klicatelj brez e-pošte ali tisti, ki hoče človeka, s samim e-naslovom
        # ni nikamor prišel. Zato tudi telefonska številka.
        telefon = (nastavitve.get("business_phone") or "").strip()
        posta = (nastavitve.get("business_email") or "").strip()
        kam = " ali ".join(x for x in (
            ("pokličete na " + telefon) if telefon else "",
            ("pišete na " + posta) if posta else "",
        ) if x)

        await povej_do_konca(
            session,
            "Oprostite, tega klica vam danes ne morem sprejeti. "
            + (("Prosim, da " + kam + ". ") if kam else "")
            + "Lep pozdrav.",
        )
        await odlozi(ctx)
        return

    if os.getenv("OGREJ_PROMPT") == "1":
        asyncio.create_task(ogrej_predpomnilnik(session.llm, asistent))
    # Brez prekinitve, ker je v pozdravu obvestilo o snemanju. 23. 12. 2026 je klicatelj
    # rekel "Zdravo", preden se je pozdrav zaslišal, in LiveKit ga je zavrgel. Kar
    # klicatelj reče med pozdravom, ne pride do prepisa; pozdrav se zato konča z vprašanjem.
    await session.say(nastavitve["greeting"], allow_interruptions=False)

    # Če vratar ni odgovoril, mejo vseeno postavimo. Nedosegljiv strežnik na
    # gostovanju ne sme pomeniti, da linija ostane odprta brez konca.
    sekund_max = int(vratar.get("max_seconds") or os.getenv("KLIC_MAX_SEK", "600"))
    nadzor = asyncio.create_task(
        straza(ctx, session, sekund_max, "Hvala za klic in lep pozdrav.")
    )

    async def ustavi_strazo() -> None:
        nadzor.cancel()

    ctx.add_shutdown_callback(ustavi_strazo)

    # Tišina: vprašaj, nato konec. Naloga se prekliče, brž ko se sogovornik oglasi.
    tisina: dict = {"naloga": None}

    def ob_spremembi_stanja(dogodek) -> None:
        novo_stanje = getattr(dogodek, "new_state", None)
        tekoca = tisina["naloga"]

        if novo_stanje == "away":
            if tekoca is None or tekoca.done():
                tisina["naloga"] = asyncio.create_task(ob_tisini(ctx, session, tisina))
        elif tekoca is not None and not tekoca.done():
            tekoca.cancel()
            tisina["naloga"] = None

    session.on("user_state_changed", ob_spremembi_stanja)

    # Ko asistentka prosi za ime, e-pošto ali črkovanje, klicatelj med besedami
    # in črkami pogosto premolkne dlje od običajnega premora ("Moje ime je ...
    # Tone", "S, T, I ... N, A"). 22. 10. 2026 ga je Maja zato sredi podatkov
    # ustavila z "Kar počasi" in "Nadaljujte". Čakanje podaljšamo samo ob taki
    # prošnji, ne za ves klic: globalno višji VAD_TISINA bi upočasnil vsak odgovor.
    cakaj_podatek = float(os.getenv("PODATKI_CAKAJ", "1.6"))
    osnova_min = float(os.getenv("KONEC_MIN") or 0.5)
    osnova_max = float(os.getenv("KONEC_MAX") or 3.0)
    cakanje = {"podatek": False}

    def ob_novem_sporocilu(dogodek) -> None:
        sporocilo = getattr(dogodek, "item", None)
        if cakaj_podatek <= 0 or getattr(sporocilo, "role", None) != "assistant":
            return
        potreben = prosi_za_podatek(besedilo_sporocila(sporocilo))
        if potreben == cakanje["podatek"]:
            return
        cakanje["podatek"] = potreben
        try:
            session.update_options(endpointing_opts={
                "min_delay": cakaj_podatek if potreben else osnova_min,
                "max_delay": max(osnova_max, cakaj_podatek + 1.0) if potreben else osnova_max,
            })
            log.info("čakanje na konec govora: %s", "podaljšano" if potreben else "običajno")
        except Exception as e:  # noqa: BLE001 — klic mora teči naprej
            log.warning("čakanja ni bilo mogoče spremeniti: %s", e)

    session.on("conversation_item_added", ob_novem_sporocilu)

    async def ustavi_nadzor_tisine() -> None:
        tekoca = tisina["naloga"]
        if tekoca is not None and not tekoca.done():
            tekoca.cancel()

    ctx.add_shutdown_callback(ustavi_nadzor_tisine)

    async def zapisi_ob_koncu() -> None:
        if simulacija:
            return
        await zapisi_pogovor(session, ctx.job.id if ctx.job else "-")

    ctx.add_shutdown_callback(zapisi_ob_koncu)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    # Ista slika teče tudi kot restavracijski agent (projekt miza). LiveKit
    # Cloud zahteva fiksen CMD brez ovojne skripte, zato program izbere ta
    # vrstica in ne Dockerfile. Brez AGENT_ZAGON teče agencija kot doslej.
    if os.getenv("AGENT_ZAGON") == "restavracija.py":
        import sys

        # restavracija.py uvozi "agent"; brez tega bi se ta datoteka naložila
        # drugič kot ločen modul, z drugim strežnikom in drugo konfiguracijo.
        sys.modules.setdefault("agent", sys.modules[__name__])
        import restavracija

        agents.cli.run_app(restavracija.server)
    else:
        agents.cli.run_app(server)
