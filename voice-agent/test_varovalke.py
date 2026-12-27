"""Preveri varovalki, ki končata klic: ponovitve in obrati brez orodja.

Zagon iz mape voice-agent:
    python test_varovalke.py

Zakaj obstaja: 11. 10. 2026 je varovalka obratov brez orodja odložila zdrav
klic sredi pogovora. Meja je bila dosežena tudi zato, ker je vsak "ja" štel
kot obrat. Oboje se brez preizkusa ne opazi, ker se pokaže šele po telefonu.
"""

import asyncio
import logging
import os
import time
from types import SimpleNamespace

from livekit.agents import DEFAULT_API_CONNECT_OPTIONS, AgentSession, llm, tts
from livekit.agents.voice import io

import agent
from agent import (
    OBRATI_BREZ_ORODJA_PRIVZETO,
    TelefonskiAsistent,
    _je_potrditev,
    _je_vprasanje,
    _povzetek_vsebuje_ime,
    izberi_filter_suma,
    je_narekovanje_eposte,
    je_nujni_primer,
    je_podatek_stranke,
    je_samo_pritrditev,
    kljuc_vprasanja,
    mašilo,
    opomba_nepotrjene_eposte,
    prosi_za_podatek,
)


def preveri_pritrditve() -> None:
    for besedilo in ("Ja", "ja ja", "Mhm.", "Aha!", "ok", "Hvala.", "Ja, prosim"):
        assert je_samo_pritrditev(besedilo), besedilo

    for besedilo in (
        "Koliko stane spletna stran",
        "Ja, zanima me spletna trgovina",
        "Fotografiranje na domu",
        "",
    ):
        assert not je_samo_pritrditev(besedilo), besedilo


def preveri_kljuc() -> None:
    # Isto vprašanje z drugimi besedami mora dati isti ključ.
    assert kljuc_vprasanja("Koliko stane spletna stran") == kljuc_vprasanja(
        "In koliko bi stala ena spletna stran"
    )
    # Dve različni vprašanji se ne smeta zliti v isto ponovitev.
    assert kljuc_vprasanja("Koliko stane spletna stran") != kljuc_vprasanja(
        "Kako poteka delo pri vas"
    )
    assert kljuc_vprasanja("") == ""


def preveri_podatke_stranke() -> None:
    # Narekovan kontakt ni ponovljeno vprašanje in ne sme končati klica.
    for besedilo in (
        "marko.zupan@gmail.com",
        "Marko pika Zupan at gmail.com",
        "041 234 567",
        "+386 41 234 567",
    ):
        assert je_podatek_stranke(besedilo), besedilo

    for besedilo in (
        "Koliko stane spletna stran",
        "Imamo 5 zaposlenih",
        "",
    ):
        assert not je_podatek_stranke(besedilo), besedilo


def preveri_vprasanja() -> None:
    # Klic se ne sme končati, dokler stranka sprašuje.
    for besedilo in (
        "Koliko stane spletna stran?",
        "kako poteka delo pri vas",
        "In kdaj bi lahko začeli",
        "Kje imate pisarno",
    ):
        assert _je_vprasanje(besedilo), besedilo

    # "ali" in "a" sta tudi veznika — slovo se ne sme zavrniti po nepotrebnem.
    for besedilo in (
        "Hvala, to mi pomaga",
        "Ja, oddajte povpraševanje",
        "Lep pozdrav in nasvidenje",
        "Spletno stran ali trgovino, obojno bi rad",
        "",
    ):
        assert not _je_vprasanje(besedilo), besedilo


def preveri_potrditve() -> None:
    for besedilo in ("Ja", "Tako je", "V redu", "Se strinjam", "Kar oddaj", "Potrjujem"):
        assert _je_potrditev(besedilo), besedilo

    # Sprememba podatka ni potrditev povzetka.
    for besedilo in (
        "Ne, e-pošta je marko pri gmail",
        "Raje osem kubikov",
        "Koliko stane",
    ):
        assert not _je_potrditev(besedilo), besedilo

    # Do 24. 12. 2026 je zadoščala ena pritrdilna beseda kjer koli v stavku.
    for besedilo in (
        "Ne, ni prav.",
        "Ne drži.",
        "Seveda ne.",
        "Ni v redu.",
        "To ni tako.",
        "Ne potrjujem.",
        "Ne oddajte še.",
        "Ne, še ne oddajte.",
        "Prav, ampak e-pošta je druga.",
        "Prav, ampak telefon je drug.",
        "Ja, ampak e-pošta je napačna.",
        "Ne, ni v redu, popravite priimek.",
        "Ja, samo priimek je Zupančič.",
        "Ja, še blog dodajte.",
        "Ja, koliko pa to stane?",
        "Ja, telefon je 041 234 568.",
        "Ja, marko pika zupan afna gmail pika com.",
        "Ja, spletno trgovino.",
        "Ne, vse je narobe.",
        "Odpovej.",
    ):
        assert not _je_potrditev(besedilo), besedilo

    # Kar je veljalo doslej, mora veljati še naprej.
    for besedilo in (
        "Ja, tako je.",
        "Kar oddajte.",
        "Oddajte, prosim.",
        "Ja, kar pošljite.",
        "Ja, lahko oddate.",
        "Ja, nič drugega.",
        "Ne, vse je v redu.",
        "Ja, vse je prav, hvala lepa.",
        "Ja, seveda, kar oddajte povpraševanje.",
        "Drži, hvala.",
        "Ja ja, to je to.",
        "Ja, potrjujem, rezervirajte.",
        "Mhm, ja.",
    ):
        assert _je_potrditev(besedilo), besedilo

    # Povzetek mora vsebovati ime, drugače potrditev ne pove, kaj je potrjeno.
    assert _povzetek_vsebuje_ime("Torej Marko Zupan, 041 234 567, prav?", "Marko Zupan")
    assert not _povzetek_vsebuje_ime("Torej 041 234 567, prav?", "Marko Zupan")
    assert not _povzetek_vsebuje_ime("", "Marko Zupan")


async def preveri_oddajo_povprasevanja() -> None:
    """Orodje samo: kaj stranka sliši in reče, preden gre zapis na strežnik."""
    poslano: list[dict] = []

    async def orodje(_ime, vsebina):
        poslano.append(vsebina)
        return {"success": True, "data": {"inquiry_number": "P-1"}, "error": None}

    async def tiho(*_, **__):
        return None

    prej = agent.poklici_orodje, agent.mašilo
    agent.poklici_orodje, agent.mašilo = orodje, tiho
    naslov = "marko.zupan@gmail.com"

    class Pogovor:
        def __init__(self, *vrstice: str) -> None:
            self.asistent = TelefonskiAsistent("", "+38641234567")
            self.vnosi: list = []
            self.dodaj(*vrstice)

        def dodaj(self, *vrstice: str) -> None:
            for vrstica in vrstice:
                kdo, besedilo = vrstica.split(": ", 1)
                vloga = "assistant" if kdo == "T" else "user"
                self.vnosi.append(llm.ChatMessage(role=vloga, content=[besedilo]))

        def okolje(self) -> SimpleNamespace:
            return SimpleNamespace(session=SimpleNamespace(history=SimpleNamespace(items=self.vnosi)))

        async def oddaj(self, **drugace) -> bool:
            podatki = {"name": "Marko Zupan", "phone": "", "email": naslov, "potrjeno": True, **drugace}
            izid = await self.asistent.submit_inquiry(self.okolje(), **podatki)
            assert izid["success"] or izid["naslednji_korak"], izid
            return izid["success"]

        async def rezerviraj(self, email: str) -> bool:
            izid = await self.asistent.rezerviraj_termin(
                self.okolje(), "2027-01-08 10:00", "Marko Zupan", email=email
            )
            return izid["success"]

    povzetek = f"T: Torej Marko Zupan, {naslov}, spletna stran. Oddam?"
    try:
        # Naslov je lahko zapisan na vsak način, ki ga stranka sliši kot naslov.
        for zapis in (
            naslov,
            "marko pika zupan afna gmail pika com",
            "M, A, R, K, O, pika, Z, U, P, A, N, afna gmail pika com",
        ):
            assert await Pogovor(f"T: Torej Marko Zupan, {zapis}. Oddam?", "S: Ja, tako je.").oddaj(), zapis

        for odgovor in ("Ne, ni prav.", "Prav, ampak telefon je drug."):
            p = Pogovor(povzetek, f"S: {odgovor}")
            assert not await p.oddaj() and not await p.oddaj(), odgovor
            # Zavrnitev ostane zavrnitev tudi, ko jo stranka ponovi.
            p.dodaj(povzetek, f"S: {odgovor}")
            assert not await p.oddaj(), odgovor
        # Zavrnjeni pogovori niso ničesar zapisali.
        assert len(poslano) == 3, poslano

        # Pritrdilen odgovor z neznano besedo: enkrat povprašamo še enkrat, v
        # zanko pa stranke ne spravimo. Isti odgovor brez novega obrata ne velja.
        p = Pogovor(povzetek, "S: Ja, kar dejte to noter.")
        assert not await p.oddaj() and not await p.oddaj()
        p.dodaj(povzetek, "S: Ja, kar dejte to noter.")
        assert await p.oddaj()

        # Naslov, ki ga stranka ni slišala, se ne zapiše.
        p = Pogovor("T: Torej Marko Zupan, spletna stran. Oddam?", "S: Ja.")
        assert not await p.oddaj() and not await p.oddaj()
        p.dodaj(povzetek, "S: Ja, tako je.")
        assert await p.oddaj()

        # Prebran je bil drug naslov, kot ga hoče zapisati model.
        p = Pogovor(povzetek, "S: Ja.")
        assert not await p.oddaj(email="marko.zupan@siol.net")
        # Velja zadnji prebrani naslov, ne prejšnji.
        p = Pogovor(povzetek, "S: Ne, siol.", "T: Marko Zupan, marko.zupan@siol.net. Prav?", "S: Ja.")
        assert not await p.oddaj()
        assert await p.oddaj(email="marko.zupan@siol.net")

        # Naslov potrjen prej, zadnji povzetek ga ne ponovi: ni razlog za zavrnitev.
        assert await Pogovor(
            f"T: Vaš naslov je {naslov}. Drži?", "S: Drži.",
            "T: Torej Marko Zupan, spletna stran. Oddam?", "S: Ja.",
        ).oddaj()

        # Če zapisa ne prepoznamo tudi v drugo, povpraševanja ne izgubimo.
        p = Pogovor("T: Marko Zupan, marko zupan pri google pošti. Prav?", "S: Ja.")
        assert not await p.oddaj()
        p.dodaj("T: Marko Zupan, marko zupan pri google pošti. Prav?", "S: Ja.")
        assert await p.oddaj()

        # Brez zgodovine zapora ne drži: povpraševanje ne sme pasti zaradi dnevnika.
        assert await Pogovor().oddaj()

        # mail.com je večinoma preslišan gmail.com, zato popravek ponudimo. Kdor po
        # njem ostane pri svojem, ima prav; prej se je popravek vračal brez konca.
        redka = "marko.zupan@mail.com"
        for zapis in (redka, "marko pika zupan afna mail pika com"):
            p = Pogovor(f"T: Marko Zupan, {zapis}. Oddam?", "S: Ja.")
            assert not await p.oddaj(email=zapis) and not await p.oddaj(email=zapis), zapis
            p.dodaj(povzetek, "S: Ne, mail pika com, brez g.", f"T: Marko Zupan, {redka}. Prav?", "S: Ja.")
            assert await p.oddaj(email=redka), zapis
            assert poslano[-1]["email"] == redka, poslano[-1]
        # Isto pri terminu.
        p = Pogovor(f"T: Petek ob desetih, {redka}. Drži?", "S: Ja.")
        assert not await p.rezerviraj(redka)
        p.dodaj(f"T: Vaš naslov je {naslov}?", "S: Ne, mail.", f"T: {redka}. Prav?", "S: Ja.")
        assert await p.rezerviraj(redka)
        assert poslano[-1]["email"] == redka, poslano[-1]
        # Stranka je potrdila gmail.com, model pa je v polje spet vpisal mail.com.
        p = Pogovor(f"T: Petek ob desetih, {redka}. Drži?", "S: Ja.")
        assert not await p.rezerviraj(redka)
        p.dodaj(f"T: Vaš naslov je {naslov}?", "S: Ja.")
        assert not await p.rezerviraj(redka)
        assert await p.rezerviraj(naslov)
        assert poslano[-1]["email"] == naslov, poslano[-1]
    finally:
        agent.poklici_orodje, agent.mašilo = prej


async def preveri_povratni_klic() -> None:
    """Kdor želi samo klic sodelavca, e-pošte ne rabi; ponudba brez nje ne gre."""
    poslano: list[dict] = []

    async def orodje(_ime, vsebina):
        poslano.append(vsebina)
        return {"success": True, "data": {"id": 500}, "error": None}

    async def tiho(*_, **__):
        return None

    def okolje(povzetek: str, odgovor: str = "Ja, tako je.") -> SimpleNamespace:
        vnosi = [
            llm.ChatMessage(role="assistant", content=[povzetek]),
            llm.ChatMessage(role="user", content=[odgovor]),
        ]
        return SimpleNamespace(session=SimpleNamespace(history=SimpleNamespace(items=vnosi)))

    prej = agent.poklici_orodje, agent.mašilo
    agent.poklici_orodje, agent.mašilo = orodje, tiho
    povzetek = "Torej Marko Zupan, nova spletna stran, pokliče vas sodelavec. Oddam?"
    podatki = {"name": "Marko Zupan", "phone": "", "email": "", "potrjeno": True}
    asistent = TelefonskiAsistent("", "+38641234567")
    try:
        izid = await asistent.submit_inquiry(okolje(povzetek), **podatki)
        assert not izid["success"] and "povratni_klic" in izid["naslednji_korak"], izid
        assert not poslano, poslano

        for email in ("", "brez"):
            izid = await asistent.submit_inquiry(okolje(povzetek), **{**podatki, "email": email}, povratni_klic=True)
            assert izid["success"], izid
            assert poslano[-1]["email"] == "" and poslano[-1]["callback"] is True, poslano[-1]
            assert poslano[-1]["phone"] == "+38641234567", poslano[-1]
            assert "pokliče" in izid["naslednji_korak"], izid

        # Zadržki za ponudbo veljajo tudi za klic: potrditev, ime v povzetku, telefon.
        for kje, kdo in (
            (okolje(povzetek, "Ne, ni prav."), asistent),
            (okolje("Pokliče vas sodelavec. Oddam?"), asistent),
            (okolje(povzetek), TelefonskiAsistent("", "")),
        ):
            assert not (await kdo.submit_inquiry(kje, **podatki, povratni_klic=True))["success"]
        assert len(poslano) == 2, poslano

        # Naslov, ki ga stranka pove, se zapiše tudi pri klicu.
        naslov = "marko.zupan@gmail.com"
        izid = await asistent.submit_inquiry(
            okolje(f"Marko Zupan, {naslov}, pokliče vas sodelavec. Oddam?"),
            **{**podatki, "email": naslov}, povratni_klic=True,
        )
        assert izid["success"] and poslano[-1]["email"] == naslov, poslano[-1]
        # Star strežnik polja ne pozna; ponudba ga zato ne pošilja.
        await asistent.submit_inquiry(okolje(f"Marko Zupan, {naslov}. Oddam?"), **{**podatki, "email": naslov})
        assert "callback" not in poslano[-1], poslano[-1]
    finally:
        agent.poklici_orodje, agent.mašilo = prej


async def preveri_iskanje_terminov() -> None:
    """Želja stranke pride do strežnika; brez nje gre zahtevek tak kot prej."""
    poslano: list[dict] = []

    async def orodje(_ime, vsebina):
        poslano.append(vsebina)
        return {"success": True, "data": {"slots": []}, "error": None}

    async def tiho(*_, **__):
        return None

    prej = agent.poklici_orodje, agent.mašilo
    agent.poklici_orodje, agent.mašilo = orodje, tiho
    asistent, okolje = TelefonskiAsistent("", "+38641234567"), SimpleNamespace()
    try:
        await asistent.prosti_termini(okolje)
        await asistent.prosti_termini(okolje, zeleni_datum="2027-01-11", del_dneva="popoldne")
        await asistent.prosti_termini(okolje, zeleni_datum="", del_dneva=" ")
    finally:
        agent.poklici_orodje, agent.mašilo = prej
    assert poslano == [
        {"action": "find"},
        {"action": "find", "from_date": "2027-01-11", "part_of_day": "popoldne"},
        {"action": "find"},
    ], poslano


async def preveri_kljuc_oddaje() -> None:
    """Kadar odgovora ni, agent ne ve, ali je povpraševanje shranjeno.

    Ponovitev gre zato z istim ključem in strežnik vrne isto številko. Drugo
    povpraševanje v istem klicu je novo in dobi svoj ključ.
    """
    kljuci: list[str] = []
    izidi = [False, True, True]

    async def orodje(_ime, vsebina):
        kljuci.append(vsebina["request_key"])
        return {"success": izidi[len(kljuci) - 1], "data": None, "error": None}

    async def tiho(*_, **__):
        return None

    prej = agent.poklici_orodje, agent.mašilo
    agent.poklici_orodje, agent.mašilo = orodje, tiho
    okolje = SimpleNamespace(session=SimpleNamespace(history=SimpleNamespace(items=[])))
    podatki = {"name": "Marko Zupan", "phone": "", "email": "marko.zupan@gmail.com", "potrjeno": True}
    try:
        prvi_klic = TelefonskiAsistent("", "+38641234567")
        for _ in izidi:
            await prvi_klic.submit_inquiry(okolje, **podatki)
        izidi.append(True)
        await TelefonskiAsistent("", "+38641234567").submit_inquiry(okolje, **podatki)
    finally:
        agent.poklici_orodje, agent.mašilo = prej

    assert kljuci[0] == kljuci[1], kljuci
    assert len(set(kljuci)) == 3, kljuci


async def preveri_ugibanje_projektov() -> None:
    """V enem klicu gredo na strežnik največ trije neuspeli poskusi, tudi hkratni.

    Številke projektov so zaporedne. Model sme v enem obratu poklicati orodje večkrat.
    """
    odgovori: list[dict] = []
    poslano: list[str] = []
    ni_najden = {"success": False, "data": None, "error": "Ne najdem.", "error_code": "not_found"}

    async def orodje(_ime, vsebina):
        poslano.append(vsebina["order_id"])
        await asyncio.sleep(0)
        return odgovori.pop(0) if odgovori else ni_najden

    async def tiho(*_, **__):
        return None

    prej = agent.poklici_orodje, agent.mašilo
    agent.poklici_orodje, agent.mašilo = orodje, tiho

    async def ugibaj(asistent, koliko: int) -> list[dict]:
        return await asyncio.gather(
            *(asistent.lookup_project(None, str(10001 + i), "041 234 567") for i in range(koliko))
        )

    try:
        izidi = await ugibaj(TelefonskiAsistent("", "+38640111222"), 10)
        assert len(poslano) == 3, poslano
        assert izidi[-1]["naslednji_korak"] and not izidi[-1]["success"], izidi[-1]

        # Uspeh in strežnik, ki ne odgovori, nista ugibanje.
        poslano.clear()
        stranka = TelefonskiAsistent("", "+38640111222")
        odgovori += [{"success": True, "data": {"id": 10001}, "error": None}, {"success": False, "error": "Sistem"}] * 4
        for _ in range(8):
            await ugibaj(stranka, 1)
        assert len(poslano) == 8, poslano
    finally:
        agent.poklici_orodje, agent.mašilo = prej


async def preveri_dnevnik_brez_podatkov() -> None:
    """Dnevnik agenta bere vsak z dostopom do LiveKit in ga je mogoče pošiljati drugam."""
    vrstice: list[str] = []

    class Zbiralnik(logging.Handler):
        def emit(self, zapis) -> None:
            vrstice.append(zapis.getMessage())

    async def orodje(*_):
        return {"success": True, "data": {"id": 1}, "error": None}

    async def tiho(*_, **__):
        return None

    prej = agent.poklici_orodje, agent.mašilo, agent.log.level
    agent.poklici_orodje, agent.mašilo = orodje, tiho
    zbiralnik = Zbiralnik()
    agent.log.addHandler(zbiralnik)
    agent.log.setLevel(logging.DEBUG)
    okolje = SimpleNamespace(session=SimpleNamespace(history=SimpleNamespace(items=[])))
    try:
        t = TelefonskiAsistent("", "+38641234567")
        t.eposta_podjetja = "info@primer.si"
        # Popravek domene, nepotrjen naslov, nujni primer, preveza in ponavljanje.
        await t.submit_inquiry(
            okolje, name="Marko Zupan", phone="", email="marko pika zupan afna mail pika com", potrjeno=True
        )
        await t.submit_inquiry(
            okolje, name="Marko Zupan", phone="041 234 567", email="marko pika zupan afna", potrjeno=True,
            eposta_nepotrjena=True,
        )
        await t.predaj_cloveku(okolje, "Marko Zupan ima infarkt")
        for _ in range(5):
            t._preveri_ponovitve("Ali Marko Zupan še dela pri vas")
    finally:
        agent.log.removeHandler(zbiralnik)
        agent.poklici_orodje, agent.mašilo = prej[:2]
        agent.log.setLevel(prej[2])

    assert len(vrstice) >= 4, vrstice
    for vrstica in vrstice:
        for podatek in ("zupan", "infarkt", "234"):
            assert podatek not in vrstica.lower(), vrstica


async def _v_glas(razred, besedilo: str, velikost: int) -> list[str]:
    """Kaj gre v glas, kadar besedilo pride iz modela po kosih. Element na kos."""
    kosi: list[str] = [""]

    async def model():
        for i in range(0, len(besedilo), velikost):
            yield besedilo[i : i + velikost]
            kosi.append("")

    async def glas(_agent, izhod, _nastavitve):
        async for del_besedila in izhod:
            kosi[-1] += del_besedila
        return
        yield

    asistent = SimpleNamespace(eposta_podjetja="info@primer.si", _masilo_stanje={})
    asistent.izgovori_dodatno = lambda b: TelefonskiAsistent.izgovori_dodatno(asistent, b)
    prej = agent.Agent.default.tts_node
    agent.Agent.default.tts_node = staticmethod(glas)
    try:
        async for _ in razred.tts_node(asistent, model(), None):
            pass
    finally:
        agent.Agent.default.tts_node = prej
    return kosi


async def preveri_naslov_po_kosih() -> None:
    """V klicu besedilo ne pride v enem kosu. Do 24. 12. 2026 je bila "janez" že v
    glasu, ko je prišla "pika", zato narekovan naslov ni bil nikoli črkovan."""
    from restavracija import RestavracijskiAsistent as Restavracija

    # Kot na obeh številkah; sicer izid določa .env tistega, ki preizkus zažene.
    os.environ["CRKE_MALE"] = "1"
    crkovano = "j, a, n, e, z, pika, n, o, v, a, k afna gmail pika com"
    for besedilo, pricakovano in (
        ("Vaš naslov je janez pika novak afna gmail pika com, drži?", crkovano),
        ("Vaš naslov je janez.novak@gmail.com, drži?", crkovano),
        ("Zabeležila sem. Naslov janez pika novak afna gmail pika com. Drži?", crkovano),
        ("Naslov je janez pika novak afna gmail pika com", crkovano),
        ("Pišite na info afna primer pika si, prosim.", "info afna primer pika si"),
        ("Cena je 800 evrov plus DDV. Vas zanima?", "osemsto evrov plus"),
    ):
        v_enem = "".join(await _v_glas(TelefonskiAsistent, besedilo, 10_000))
        assert pricakovano in v_enem, v_enem
        for razred in (TelefonskiAsistent, Restavracija):
            for velikost in (1, 2, 4, 5, 9, 17):
                po_kosih = "".join(await _v_glas(razred, besedilo, velikost))
                assert po_kosih == v_enem, (razred.__name__, velikost, po_kosih, v_enem)

    # Čakanje na naslov ne sme zadržati konca povedi: glas začne govoriti šele, ko
    # ima celo, zato bi vsaka beseda več podaljšala tišino pred odgovorom.
    kosi = await _v_glas(TelefonskiAsistent, "Dober dan. Kako vam lahko pomagam?", 1)
    assert "".join(kosi[: len("Dober dan. ")]) == "Dober dan. ", kosi


def preveri_privzeto_mejo() -> None:
    # Meja 10 je odložila zdrav klic. Nižja vrednost je regresija.
    assert OBRATI_BREZ_ORODJA_PRIVZETO >= 20, OBRATI_BREZ_ORODJA_PRIVZETO


def preveri_prosnjo_za_podatek() -> None:
    # Stavki iz klicev 22. 10. 2026. Ob prvih mora asistentka dalj cakati, ob drugih ne:
    # globalno daljse cakanje bi upocasnilo vsak odgovor.
    for besedilo in (
        "Mi poveste še vaše ime in e-poštni naslov, kamor naj pošljemo ponudbo?",
        "Povejte ime in priimek, prosim.",
        "Prosim, povejte del pred afno po črkah, počasi.",
        "Mi poveste še telefonsko številko?",
    ):
        assert prosi_za_podatek(besedilo), besedilo
    for besedilo in (
        "Kar povejte, kaj vas zanima.",
        "Slišala sem S, T, I, N, A. Je naslov pravilen?",
        "Enostavna spletna stran je od 399 €.",
        "Zabeleženo pod številko 561, potrebujete še kaj?",
        "Povejte mi primer, prosim.",
    ):
        assert not prosi_za_podatek(besedilo), besedilo


def preveri_izbiro_filtra() -> None:
    import os

    # Build: 100 minut vključenih, meja 90. Nad njo brezplačen NC, da klic ne odpove.
    os.environ.pop("KRISP_MEJA_MIN", None)
    assert izberi_filter_suma(0) == "BVC"
    assert izberi_filter_suma(89 * 60) == "BVC"
    assert izberi_filter_suma(90 * 60) == "NC"
    assert izberi_filter_suma(500 * 60) == "NC"
    # Poraba neznana (stari vratar, strežnik ne odgovori): kot doslej.
    assert izberi_filter_suma(None) == "BVC"
    # Ship: 1000 min vključenih, meja 900; 0 izklopi mejo.
    os.environ["KRISP_MEJA_MIN"] = "900"
    assert izberi_filter_suma(500 * 60) == "BVC"
    assert izberi_filter_suma(900 * 60) == "NC"
    os.environ["KRISP_MEJA_MIN"] = "0"
    assert izberi_filter_suma(10**9) == "BVC"
    os.environ.pop("KRISP_MEJA_MIN", None)


def preveri_glas_brez_kljuca() -> None:
    """Brez ključa za glas se klic konča z razlogom v dnevniku, ne v tišini.

    Do 25. 12. 2026 je govoril glas OpenAI. Ta 6. 1. 2027 ugasne brez zamenjave.
    """
    prej = {i: os.environ.pop(i, None) for i in ("TTS_PONUDNIK", "ELEVEN_API_KEY", "AZURE_SPEECH_KEY")}
    try:
        agent.izberi_glas()
    except RuntimeError as e:
        assert "AZURE_SPEECH_KEY" in str(e), e
    else:
        raise AssertionError("glas brez ključa")
    finally:
        os.environ.update({i: v for i, v in prej.items() if v is not None})


def preveri_nepotrjeno_eposto() -> None:
    # Obrati iz klica RM_bp3hDovVKhfp (21. 10. 2026), kjer "Stina" ni mogla oddati;
    # priimek je izmišljen.
    for besedilo in (
        "afna gmail pika com.",
        "S, T in A. P, R, A, V, D, A.",
        "T I N A pika P R A V D A afna gmail pika com.",
        "stina.pravda@gmail.com",
    ):
        assert je_narekovanje_eposte(besedilo), besedilo
    for besedilo in (
        "Tina, ne Tina.",
        "Ja, prosim.",
        "Koliko stane spletna stran?",
        "",
    ):
        assert not je_narekovanje_eposte(besedilo), besedilo

    opomba = opomba_nepotrjene_eposte("tina pika pravda afna gmail pika com", "tina.pravda@gmail.com",
                                      "041 234 567", "Fotografiranje 50 artiklov.")
    assert opomba.startswith("E-POŠTA NI POTRJENA."), opomba
    assert "041 234 567" in opomba and "Fotografiranje 50 artiklov." in opomba, opomba
    # Kar je stranka povedala, pride do sodelavca celo. Dolžino uredi strežnik.
    assert "a" * 2000 in opomba_nepotrjene_eposte("x", "", "041 234 567", "a" * 2000)


class _Glas(tts.TTS):
    """Pol sekunde tišine za vsak stavek, brez mreže."""

    def __init__(self) -> None:
        super().__init__(capabilities=tts.TTSCapabilities(streaming=False), sample_rate=24000, num_channels=1)

    def synthesize(self, text, *, conn_options=DEFAULT_API_CONNECT_OPTIONS):
        return _Tok(tts=self, input_text=text, conn_options=conn_options)


class _Tok(tts.ChunkedStream):
    async def _run(self, izhod) -> None:
        izhod.initialize(request_id="preizkus", sample_rate=24000, num_channels=1, mime_type="audio/pcm")
        izhod.push(b"\0\0" * 12000)
        izhod.flush()


class _Slusalka(io.AudioOutput):
    """Predvaja v realnem času in si zapiše, kdaj se je kateri govor začel in končal."""

    def __init__(self) -> None:
        super().__init__(label="preizkus", capabilities=io.AudioOutputCapabilities(pause=False))
        self.govori: list[list[float]] = []
        self._dolzina = 0.0

    async def capture_frame(self, okvir) -> None:
        await super().capture_frame(okvir)
        if not self._dolzina:
            self.govori.append([time.perf_counter(), 0.0])
            self.on_playback_started(created_at=time.time())
        self._dolzina += okvir.duration

    def flush(self) -> None:
        super().flush()
        if self._dolzina:
            self._naloga = asyncio.create_task(self._konec(self.govori[-1], self._dolzina))
            self._dolzina = 0.0

    def clear_buffer(self) -> None:
        pass

    async def _konec(self, govor: list[float], dolzina: float) -> None:
        await asyncio.sleep(max(0.0, govor[0] + dolzina - time.perf_counter()))
        govor[1] = time.perf_counter()
        self.on_playback_finished(playback_position=dolzina, interrupted=False)


async def preveri_nujne_primere() -> None:
    """Preveza ne zavrne prave stranke in ne spregleda nujnega primera.

    Do 25. 12. 2026 je filter iskal dele besed. Stranka iz Nove Gorice, ki je želela
    govoriti s sodelavcem, je slišala, naj odloži in pokliče 112.
    """
    for razlog in (
        "Stranka iz Nove Gorice želi govoriti s sodelavcem",
        "Vprašanje o kategoriji izdelkov",
        "Stranka nujno želi govoriti s človekom",
        "Nujna zadeva glede računa",
        "Nujen primer: spletna stran ne deluje",
        "Nujni primer, naročilo ni prišlo",
        "Stranka nujno potrebuje pomoč pri spletni strani",
        "Stranka nujno potrebuje pomoč sodelavca",
        "Spletna stran je padla, stranka želi človeka",
        "Stranka: stran je padla",
        "Gospod pravi, da je strežnik padel",
        "Prodaja je padla, želi pogovor o oglasih",
        "Stranki je padla omara s stene",
        "Gasilsko društvo želi ponudbo",
        "Prostovoljni gasilci, društvo iz okolice, želijo ponudbo",
        "Vprašanje o požarnih vratih",
        "Po nesreči je izbrisala naročilo",
        "Popravilo avta po prometni nesreči",
        "Grozi s policijo zaradi neplačanega računa",
        "Sodelavec je že reševal njeno težavo",
        "Hotel v Kranjski Gori želi ponudbo",
        "Na armaturi gori lučka za olje",
        "Želi klic na 041 112 345",
        "Naročilo številka 112",
        "Pritožba zaradi zneska 1130 evrov",
        "Želi govoriti s človekom",
        "",
    ):
        assert not je_nujni_primer(razlog), razlog

    for razlog in (
        "Nujen primer",
        "nujni primer",
        "Klicatelj ima nujen primer in želi govoriti s človekom",
        "Nujna medicinska pomoč",
        "Nujno potrebuje pomoč",
        "Nujno potrebuje zdravnika",
        "Nekdo je padel",
        "Nujen primer, nekdo je padel",
        "Mama mi je padla",
        "Padla je babica",
        "V trgovini je otrok padel s kolesa",
        "Klicateljica je padla po stopnicah",
        "Je padla in ne more vstati",
        "Moški ne diha",
        "Oseba je v nezavesti",
        "Potrebuje reševalce",
        "potrebuje resevalce",
        "Kliče reševalno vozilo",
        "Potrebuje rešilca",
        "Želi policijo",
        "Išče gasilce",
        "Požar v stanovanju",
        "Hiša gori",
        "Gori!",
        "Infarkt",
        "Srčni napad",
        "Očeta je zadela kap",
        "Teče kri",
        "Močno krvavi",
        "Prometna nesreča",
        "Zastrupitev z gobami",
        "Otrok se utaplja",
        "Hotel je poklicati 112",
        "Želi 113.",
    ):
        assert je_nujni_primer(razlog), razlog

    # Isto skozi orodje: stranka iz Nove Gorice dobi povratni klic, ne številke 112.
    okolje = SimpleNamespace(session=None)
    klic = TelefonskiAsistent("", "+38641234567")
    odgovor = await klic.predaj_cloveku(okolje, razlog="Stranka iz Nove Gorice želi sodelavca")
    assert "112" not in odgovor["naslednji_korak"], odgovor
    odgovor = await klic.predaj_cloveku(okolje, razlog="Nujen primer, nekdo je padel")
    assert "112" in odgovor["naslednji_korak"], odgovor


def preveri_premor_po_masilu() -> None:
    # 12. 12. 2026 je mašilo čakalo samo nase: LiveKit ga v tts_node pošlje po
    # kosih ("Moment, pogledam" in "."), koda pa je primerjala cel stavek. Pred
    # vsakim odgovorom iz orodja je bilo 6 s tišine. Zato gre preizkus skozi
    # pravo sejo in ne kliče premor_po_masilu naravnost.
    async def potek() -> tuple[float, float]:
        slusalka, asistent = _Slusalka(), TelefonskiAsistent("", "", "", "")
        async with AgentSession(tts=_Glas()) as seja:
            seja.output.audio = slusalka
            await seja.start(asistent)
            zacetek = time.perf_counter()
            await mašilo(SimpleNamespace(session=seja), "isce", asistent._masilo_stanje)
            await seja.say("Ja, imamo dva menija.").wait_for_playout()
        (masilo_od, masilo_do), (odgovor_od, _) = slusalka.govori
        return masilo_od - zacetek, odgovor_od - masilo_do

    do_masila, premor = asyncio.run(potek())
    assert do_masila < 1.5, f"mašilo se je oglasilo šele po {do_masila:.1f} s"
    assert 1.0 < premor < 1.8, f"premor po mašilu je {premor:.1f} s, pričakovano 1,2 s"


if __name__ == "__main__":
    preveri_premor_po_masilu()
    preveri_izbiro_filtra()
    preveri_glas_brez_kljuca()
    preveri_prosnjo_za_podatek()
    preveri_nepotrjeno_eposto()
    preveri_pritrditve()
    preveri_podatke_stranke()
    preveri_vprasanja()
    preveri_potrditve()
    asyncio.run(preveri_oddajo_povprasevanja())
    asyncio.run(preveri_povratni_klic())
    asyncio.run(preveri_iskanje_terminov())
    asyncio.run(preveri_kljuc_oddaje())
    asyncio.run(preveri_ugibanje_projektov())
    asyncio.run(preveri_dnevnik_brez_podatkov())
    asyncio.run(preveri_naslov_po_kosih())
    asyncio.run(preveri_nujne_primere())
    preveri_kljuc()
    preveri_privzeto_mejo()
    print("vse v redu")
