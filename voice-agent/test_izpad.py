"""Preveri, da klicatelj ob izpadu ne posluša tišine.

Zagon iz mape voice-agent:
    python test_izpad.py              # vsi scenariji hkrati, vsak v svojem procesu
    python test_izpad.py k1-403       # en scenarij, z izpisom poteka

Zakaj obstaja: 24. 11. 2026 je gostitelj začel vračati 403 na nastavitve in klic
se je sesul pred pozdravom. Poskus je pokazal, da soba takrat ostane odprta in
tiha. Pravilo za vsak scenarij: klicatelj nekaj sliši ali pa se klic konča.

Strežnik, soba, glas in model so lažni. Noben pravi ponudnik ni klican.
"""

import asyncio
import json
import logging
import os
import subprocess
import sys
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

SCENARIJ = sys.argv[1] if len(sys.argv) > 1 else ""

NASTAVITVE = {
    "system_prompt": "Si Tatjana.",
    "greeting": "Pozdravljeni, tukaj Tatjana.",
    "assistant_name": "Tatjana",
    "business_phone": "+386 1 000 00 00",
    "business_email": "info@primer.si",
    "stt_keywords": [],
    "transfer_phone": "",
}
TELEFON = "01 000 00 00"


class _Streznik(BaseHTTPRequestHandler):
    """Lažno gostovanje: nastavitve, vratar in orodja."""

    zahtevkov = 0
    konci: list[dict] = []  # kaj je agent sporočil vratarju ob koncu klica

    def do_POST(self) -> None:
        vsebina = self.rfile.read(int(self.headers.get("content-length") or 0))
        stanje, telo = 200, '{"success": true, "data": null}'
        if self.path.endswith("call-guard.php"):
            telo = '{"allow": true, "max_seconds": 600}'
            if json.loads(vsebina)["action"] == "end":
                _Streznik.konci.append(json.loads(vsebina))
        elif self.path.endswith("agent-config.php"):
            _Streznik.zahtevkov += 1
            telo = json.dumps(NASTAVITVE)
            if SCENARIJ in ("k1-403", "v11-nastavitve"):
                stanje, telo = 403, "<html>403</html>"
            elif SCENARIJ == "k1-brez-odziva":
                time.sleep(8)
            elif SCENARIJ == "k1-ni-json":
                telo = "<html>vzdrževanje</html>"
            elif SCENARIJ == "k1-prazne":
                telo = "{}"
            elif SCENARIJ == "k1-samo-prvic" and _Streznik.zahtevkov == 1:
                stanje, telo = 503, ""
        try:
            self.send_response(stanje)
            self.end_headers()
            self.wfile.write(telo.encode())
        except OSError:
            pass  # agent je po poteku časa že zaprl povezavo

    def log_message(self, *_) -> None:
        pass


def _nadomesti_blokirani_modul() -> None:
    """Windows na razvojnem računalniku blokira DLL z modelom VAD.

    Preizkus ga ne rabi (klicatelj "govori" z besedilom), brez njega pa se
    livekit.agents ne uvozi. Kjer se modul naloži, ostane pravi.
    """
    try:
        import livekit.local_inference  # noqa: F401
    except ImportError:
        import livekit

        class Tiho:
            def __init__(self, *_, **__) -> None: ...
            def predict(self, *_, **__) -> float:
                return 0.0
            def reset(self) -> None: ...
            def close(self) -> None: ...

        modul = types.ModuleType("livekit.local_inference")
        modul.VAD = modul.EOT = Tiho
        modul.VAD_WINDOW_SAMPLES, modul.EOT_MAX_SAMPLES, modul.EOT_THRESHOLDS = 512, 32000, {}
        modul.init_vad = modul.init_eot = lambda: None
        sys.modules["livekit.local_inference"] = modul
        livekit.local_inference = modul


class Klic:
    """Lažen klic: kaj je klicatelj slišal in kdaj se je končal."""

    def __init__(self) -> None:
        self.zacetek = time.perf_counter()
        self.slisano: list[tuple[float, str]] = []
        self.konec: float | None = None
        self.seja = None
        # Stikala za lažnega ponudnika: koliko poskusov naj še pade (-1 = vsi).
        self.glas_pada = self.rezerva_pada = self.model_pada = 0
        self.glas_visi = self.glavni_visi = self.model_visi = False
        self.glas_zamudi = 0  # koliko povedi naj se prvič izteče, nato pa uspe
        self.odgovor_modela = "Seveda, povejte mi več. "
        self.najprej_orodje = False
        self.orodja: set[str] = set()  # kaj je agent ponudil modelu
        # Kar agent pričakuje od JobContext.
        self.room = self.job = None
        self.ob_zakljucku: list = []

    def cas(self) -> float:
        return time.perf_counter() - self.zacetek

    def slisi(self, besedilo: str) -> None:
        self.slisano.append((self.cas(), besedilo))

    def pade(self, stikalo: str) -> bool:
        """Ali naj ta poskus pade; šteje poskuse navzdol."""
        preostalo = getattr(self, stikalo)
        if preostalo > 0:
            setattr(self, stikalo, preostalo - 1)
        return preostalo != 0

    @property
    def vse(self) -> str:
        return " ".join(b for _, b in self.slisano)

    async def connect(self) -> None: ...

    async def wait_for_participant(self):
        return SimpleNamespace(
            identity="sip_x", kind=3, attributes={"sip.phoneNumber": "+38600000000"}
        )

    def simulation_context(self):
        return None

    def add_shutdown_callback(self, opravilo) -> None:
        self.ob_zakljucku.append(opravilo)

    async def sporoceno(self) -> dict:
        """Zaključi klic kot LiveKit in vrne, kaj je izvedel vratar."""
        await asyncio.gather(*(opravilo() for opravilo in self.ob_zakljucku))
        assert len(_Streznik.konci) == 1, _Streznik.konci
        return _Streznik.konci[0]

    def delete_room(self, *_, **__):
        if self.konec is None:
            self.konec = self.cas()
        koncano = asyncio.get_running_loop().create_future()
        koncano.set_result(None)
        return koncano


async def _pocakaj(pogoj, sekund: float) -> bool:
    konec = time.perf_counter() + sekund
    while time.perf_counter() < konec:
        if pogoj():
            return True
        await asyncio.sleep(0.05)
    return bool(pogoj())


def pripravi(klic: Klic):
    """Uvozi agenta z lažnimi ponudniki in vrne modul."""
    streznik = ThreadingHTTPServer(("127.0.0.1", 0), _Streznik)
    streznik.daemon_threads = True
    threading.Thread(target=streznik.serve_forever, daemon=True).start()
    # Že nastavljene spremenljivke imajo prednost pred .env, zato pravi ključi
    # iz .env do lažnih ponudnikov ne pridejo.
    os.environ.update(
        TOOLS_BASE_URL=f"http://127.0.0.1:{streznik.server_port}", TOOL_SECRET="preizkus",
        MIZA_API_URL="http://127.0.0.1:9", MIZA_API_KEY="preizkus",
        OPENAI_API_KEY="preizkus", AZURE_SPEECH_KEY="preizkus", AZURE_SPEECH_REGION="westeurope",
        ELEVEN_API_KEY="preizkus", TTS_PONUDNIK="azure", STT_PONUDNIK="azure",
        ODSTRANI_SUM="0", OGREJ_PROMPT="0", IME_ASISTENTKE="", TELEFON_PODJETJA=TELEFON,
        TISINA_VPRASAJ="15", TISINA_KONEC="20", DEMO_PODJETJE="", DEMO_POSNETEK="",
    )
    _nadomesti_blokirani_modul()
    logging.disable(logging.CRITICAL)

    from livekit.agents import APIConnectionError, APITimeoutError, inference, llm, tts
    from livekit.agents.voice import AgentSession

    import agent
    import test_varovalke as lazno

    class Tok(lazno._Tok):
        async def _run(self, izhod) -> None:
            if klic.glas_visi:
                await asyncio.sleep(self._conn_options.timeout)
                raise APITimeoutError()
            if klic.pade(self._tts.stikalo):
                raise APIConnectionError("glas ne dela")
            if klic.glas_zamudi and "Druga" in self._input_text:
                klic.glas_zamudi -= 1
                await asyncio.sleep(0.2)  # prva poved se medtem že predvaja
                raise APITimeoutError()
            await super()._run(izhod)
            klic.slisi(self._tts.oznaka + self._input_text)

    class Glas(lazno._Glas):
        stikalo, oznaka = "glas_pada", ""

        def synthesize(self, text, *, conn_options=lazno.DEFAULT_API_CONNECT_OPTIONS):
            return Tok(tts=self, input_text=text, conn_options=conn_options)

    class RezervniGlas(Glas):
        stikalo, oznaka = "rezerva_pada", "(rezerva) "

    class TekociTok(tts.SynthesizeStream):
        async def _run(self, izhod) -> None:
            izhod.initialize(
                request_id="1", sample_rate=22050, num_channels=1, mime_type="audio/pcm", stream=True
            )
            izhod.start_segment(segment_id="1")
            besedilo = "".join([k async for k in self._input_ch if isinstance(k, str)])
            self._mark_started()
            if klic.glavni_visi:
                await asyncio.sleep(self._conn_options.timeout)
                raise APITimeoutError()
            if klic.pade("glas_pada"):
                raise APIConnectionError("glas ne dela")
            izhod.push(b"\0\0" * 11025)
            izhod.end_segment()
            klic.slisi(besedilo)

    class TekociGlas(tts.TTS):
        """Kot ElevenLabs: besedilo sprejema sproti in ima drugo frekvenco kot rezerva."""

        def __init__(self) -> None:
            super().__init__(
                capabilities=tts.TTSCapabilities(streaming=True), sample_rate=22050, num_channels=1
            )

        def synthesize(self, text, **_):
            raise NotImplementedError

        def stream(self, *, conn_options=lazno.DEFAULT_API_CONNECT_OPTIONS):
            return TekociTok(tts=self, conn_options=conn_options)

    class Odgovor(llm.LLMStream):
        async def _run(self) -> None:
            if klic.model_visi:
                await asyncio.sleep(self._conn_options.timeout)
                raise APITimeoutError()
            if klic.pade("model_pada"):
                raise APIConnectionError("model ne dela")
            if klic.najprej_orodje:
                klic.najprej_orodje, klic.model_pada = False, 4
                self._event_ch.send_nowait(llm.ChatChunk(id="1", delta=llm.ChoiceDelta(
                    role="assistant", tool_calls=[llm.FunctionToolCall(
                        name="search_services", arguments='{"query": "spletna stran"}', call_id="1"
                    )],
                )))
                return
            self._event_ch.send_nowait(llm.ChatChunk(
                id="1", delta=llm.ChoiceDelta(role="assistant", content=klic.odgovor_modela)
            ))

    class Model(llm.LLM):
        def chat(self, *, chat_ctx, tools=None, conn_options=lazno.DEFAULT_API_CONNECT_OPTIONS, **_):
            klic.orodja = {orodje.id for orodje in tools or []}
            return Odgovor(self, chat_ctx=chat_ctx, tools=tools or [], conn_options=conn_options)

    class Seja(AgentSession):
        """Prava seja, le da zvok ne gre v sobo LiveKit."""

        async def start(self, agent=None, **_):
            klic.seja = self
            self.output.audio = lazno._Slusalka()
            return await super().start(agent=agent)

    agent.AgentSession = Seja
    agent.openai = SimpleNamespace(LLM=lambda **_: Model())
    if "rezerva" in SCENARIJ:
        agent.glavni_glas, agent.azure_glas = TekociGlas, RezervniGlas
        os.environ["TTS_PONUDNIK"] = "elevenlabs"
    else:
        agent.izberi_glas = Glas
    agent.izberi_prepis = lambda kljucne=None: None
    agent.zaznavalnik_govora = lambda: inference.VAD()
    klic.zacetek = time.perf_counter()  # uvoz knjižnic ni del klica
    return agent


# ---------- K1: strežnik ne vrne nastavitev ----------


async def _brez_nastavitev(klic: Klic, najvec: float) -> None:
    agent = pripravi(klic)
    await agent.vstopna_tocka(klic)
    assert "Oprostite" in klic.vse, f"klicatelj ni slišal opravičila: {klic.slisano}"
    assert TELEFON in klic.vse, f"ni telefona podjetja: {klic.vse}"
    assert klic.konec is not None, "soba je ostala odprta"
    assert klic.konec < najvec, f"klic se je končal šele po {klic.konec:.1f} s"


async def k1_403(klic):
    await _brez_nastavitev(klic, 5)


async def k1_brez_odziva(klic):
    await _brez_nastavitev(klic, 14)


async def k1_ni_json(klic):
    await _brez_nastavitev(klic, 5)


async def k1_prazne(klic):
    await _brez_nastavitev(klic, 5)


async def k1_samo_prvic(klic):
    # Kratka motnja gostovanja ne sme odkloniti klica.
    agent = pripravi(klic)
    await agent.vstopna_tocka(klic)
    assert "tukaj Tatjana" in klic.vse and "Oprostite" not in klic.vse, klic.slisano
    assert klic.konec is None, "zdrav klic se je končal"


async def k1_nepricakovana_napaka(klic):
    # Karkoli drugega podre začetek klica, sobe ne sme pustiti odprte.
    agent = pripravi(klic)

    def pokvarjen_glas():
        raise ValueError("napačna nastavitev glasu")

    agent.izberi_glas = pokvarjen_glas
    try:
        await agent.vstopna_tocka(klic)
    except ValueError:
        pass
    assert klic.konec is not None, "soba je ostala odprta"


async def zdrav_klic(klic):
    agent = pripravi(klic)
    await agent.vstopna_tocka(klic)
    assert [b for _, b in klic.slisano] == [NASTAVITVE["greeting"]], klic.slisano
    assert _Streznik.zahtevkov == 1, "nastavitve so bile po nepotrebnem brane dvakrat"
    assert klic.konec is None


async def pozdrav_brez_prekinitve(klic):
    """23. 12. 2026 je klicatelj rekel "Zdravo", še preden se je pozdrav zaslišal.

    LiveKit ga je zavrgel, z njim pa obvestilo o snemanju. Preizkus pošlje seji iste
    dogodke, kot jih pošljeta zaznavalnik govora in prepis.
    """
    from livekit.agents.voice.audio_recognition import _EndOfTurnInfo, _EndOfTurnMetrics

    agent = pripravi(klic)
    klic_tece = asyncio.create_task(agent.vstopna_tocka(klic))
    assert await _pocakaj(lambda: klic.seja and klic.seja.current_speech, 15)
    pozdrav, dejavnost = klic.seja.current_speech, klic.seja._activity
    dejavnost.on_start_of_speech(None, time.time())
    await asyncio.sleep(0.2)
    dejavnost.on_end_of_speech(None)
    dejavnost.on_end_of_turn(_EndOfTurnInfo(
        skip_reply=False, new_transcript="Zdravo.", transcript_confidence=1.0,
        metrics=_EndOfTurnMetrics(None, None, None, None),
    ))
    await klic_tece
    await pozdrav.wait_for_playout()
    assert not pozdrav.interrupted, "pozdrav je bil prekinjen"
    assert klic.slisano[0][1] == NASTAVITVE["greeting"], klic.slisano
    # Po pozdravu mora pogovor teči naprej.
    await _stranka(klic, "Zanima me spletna stran")
    assert "povejte mi več" in klic.vse and klic.konec is None, klic.slisano


async def pozdrav_ponovljen_brez_prekinitve(klic):
    """Pozdrav, ponovljen po motnji glasu, je edini, ki ga klicatelj sliši."""
    agent = pripravi(klic)
    klic.glas_pada = 4
    govori = []
    pravi = agent.AgentSession.say

    def say(seja, besedilo, **kako):
        govori.append((besedilo, pravi(seja, besedilo, **kako)))
        return govori[-1][1]

    agent.AgentSession.say = say
    await agent.vstopna_tocka(klic)
    assert await _pocakaj(lambda: NASTAVITVE["greeting"] in klic.vse, 5), klic.slisano
    assert [(b, r.allow_interruptions) for b, r in govori] == [(NASTAVITVE["greeting"], False)] * 2, govori


# ---------- K2: glas ali model odpove med klicem ----------

PONOVI = "Lahko, prosim, ponovite?"


async def _stranka(klic: Klic, besedilo: str, cakaj: float = 30) -> None:
    """Obrat stranke. Vrne se, ko je odgovor končan ali je klica konec."""
    rocica = klic.seja.generate_reply(user_input=besedilo)
    await _pocakaj(lambda: rocica.done() or klic.konec is not None, cakaj)
    await asyncio.sleep(1.5)  # da pride na vrsto stavek, ki ga sproži napaka


async def k2_glas_pozdrav(klic):
    agent = pripravi(klic)
    klic.glas_pada = -1
    await agent.vstopna_tocka(klic)
    assert await _pocakaj(lambda: klic.konec is not None, 12), "tišina: soba po 12 s še odprta"


async def k2_glas_pozdrav_kratka_motnja(klic):
    # Prvi stavek propade v celoti, nato glas spet dela. Klicatelj mora slišati
    # pozdrav (v njem je obvestilo o snemanju), klic pa se ne sme končati.
    agent = pripravi(klic)
    klic.glas_pada = 4
    await agent.vstopna_tocka(klic)
    assert await _pocakaj(lambda: NASTAVITVE["greeting"] in klic.vse, 5), klic.slisano
    await _stranka(klic, "Zanima me spletna stran")
    assert "povejte mi več" in klic.vse and klic.konec is None, (klic.slisano, klic.konec)


async def k2_glas_brez_odziva(klic):
    agent = pripravi(klic)
    klic.glas_visi = True
    naloga = asyncio.create_task(agent.vstopna_tocka(klic))
    assert await _pocakaj(lambda: klic.konec is not None, 25), "tišina: soba po 25 s še odprta"
    naloga.cancel()


async def k2_glas_sredi(klic):
    agent = pripravi(klic)
    await agent.vstopna_tocka(klic)
    klic.glas_pada = -1
    od = klic.cas()
    await _stranka(klic, "Zanima me spletna stran")
    assert await _pocakaj(lambda: klic.konec is not None, 10), "tišina: soba še odprta"
    assert klic.konec - od < 12, klic.konec - od


async def _model_sredi(klic: Klic, telefon: str) -> None:
    klic.model_pada = -1
    await _stranka(klic, "Zanima me spletna stran")
    assert PONOVI in klic.vse, f"po prvi napaki tišina: {klic.slisano}"
    assert klic.konec is None, "ena napaka modela ne sme končati klica"
    await _stranka(klic, "Spletna stran")
    assert await _pocakaj(lambda: klic.konec is not None, 6), "soba je ostala odprta"
    assert telefon in klic.vse and "Lep pozdrav" in klic.vse, klic.slisano


async def k2_model_sredi(klic):
    agent = pripravi(klic)
    await agent.vstopna_tocka(klic)
    await _model_sredi(klic, NASTAVITVE["business_phone"])


async def k2_model_po_orodju(klic):
    # Orodje uspe, odgovor po njem pa ne: stranka je slišala "Trenutek, preverim".
    agent = pripravi(klic)
    await agent.vstopna_tocka(klic)
    klic.najprej_orodje = True
    klic.seja.generate_reply(user_input="Koliko stane spletna stran")
    assert await _pocakaj(lambda: PONOVI in klic.vse, 15), f"tišina po orodju: {klic.slisano}"
    await _stranka(klic, "Koliko stane spletna stran")
    assert "povejte mi več" in klic.vse and klic.konec is None, (klic.slisano, klic.konec)


async def k2_model_brez_odziva(klic):
    agent = pripravi(klic)
    await agent.vstopna_tocka(klic)
    klic.model_visi = True
    od = klic.cas()
    klic.seja.generate_reply(user_input="Zanima me spletna stran")
    assert await _pocakaj(lambda: PONOVI in klic.vse, 24), f"po {klic.cas() - od:.0f} s še tišina"


async def k2_model_dve_loceni_motnji(klic):
    # Napaki, med katerima je model odgovoril, se ne seštejeta.
    agent = pripravi(klic)
    await agent.vstopna_tocka(klic)
    for obrat in range(2):
        klic.model_pada = 4
        await _stranka(klic, f"Zanima me spletna stran {obrat}")
        await _stranka(klic, f"Spletna stran {obrat}")
    assert klic.vse.count(PONOVI) == 2 and klic.vse.count("povejte mi več") == 2, klic.slisano
    assert klic.konec is None, "zdrav klic se je končal"


async def k2_ogrevanje_pade(klic):
    # Ogrevanje predpomnilnika kliče isti model, klicatelj pa še ni nič vprašal.
    agent = pripravi(klic)
    os.environ["OGREJ_PROMPT"] = "1"
    klic.model_pada = 4
    await agent.vstopna_tocka(klic)
    await asyncio.sleep(6)
    assert [b for _, b in klic.slisano] == [NASTAVITVE["greeting"]], klic.slisano
    await _stranka(klic, "Zanima me spletna stran")
    assert "povejte mi več" in klic.vse and klic.konec is None, klic.slisano


async def k2_iztek_sredi_dolgega_odgovora(klic):
    # Med dolgim odgovorom ena poved zamudi in v drugo uspe. Klicatelj ves čas
    # posluša, zato to ni razlog za konec klica.
    agent = pripravi(klic)
    agent.PREDOLGA_TISINA_SEKUND = 0
    await agent.vstopna_tocka(klic)
    klic.odgovor_modela = "To je prva poved odgovora. Druga poved odgovora je tukaj. "
    klic.glas_zamudi = 1
    await _stranka(klic, "Zanima me spletna stran")
    assert klic.konec is None, "zdrav klic se je končal"
    assert "Druga poved" in klic.vse and "Oprostite" not in klic.vse, klic.slisano


async def k2_tuja_napaka_ne_prekine_govora(klic):
    # Zapoznela napaka ogrevanja pride, medtem ko Tatjana že govori.
    agent = pripravi(klic)
    from livekit.agents import APITimeoutError, ErrorEvent, llm

    agent.PREDOLGA_TISINA_SEKUND = 0
    await agent.vstopna_tocka(klic)
    rocica = klic.seja.generate_reply(user_input="Zanima me spletna stran")
    assert await _pocakaj(lambda: klic.seja.agent_state == "speaking", 5)
    klic.seja.emit("error", ErrorEvent(source=None, error=llm.LLMError(
        timestamp=0.0, label="ogrevanje", error=APITimeoutError(), recoverable=True
    )))
    await _pocakaj(rocica.done, 5)
    assert not rocica.interrupted and "Oprostite" not in klic.vse, klic.slisano


async def k2_rezerva_prevzame(klic):
    agent = pripravi(klic)
    klic.glas_pada = -1
    await agent.vstopna_tocka(klic)
    await _stranka(klic, "Zanima me spletna stran")
    assert klic.slisano and all(b.startswith("(rezerva)") for _, b in klic.slisano), klic.slisano
    assert klic.slisano[0][0] < 2, f"rezerva se je oglasila šele po {klic.slisano[0][0]:.1f} s"
    assert "tukaj Tatjana" in klic.vse and "povejte mi več" in klic.vse, klic.slisano
    assert klic.konec is None


async def k2_rezerva_ob_glasu_brez_odziva(klic):
    agent = pripravi(klic)
    klic.glavni_visi = True
    await agent.vstopna_tocka(klic)
    assert klic.slisano and klic.slisano[0][0] < 12, klic.slisano
    od = klic.cas()
    await _stranka(klic, "Zanima me spletna stran")
    assert "povejte mi več" in klic.vse and klic.konec is None, (klic.slisano, klic.konec)
    # Glas, ki je enkrat odpovedal, se v naslednjem obratu ne čaka znova.
    assert klic.slisano[-1][0] - od < 2, klic.slisano


async def k2_rezerva_molci_ko_glavni_dela(klic):
    agent = pripravi(klic)
    klic.glas_pada = 1  # ena prekinjena povezava še ni razlog za drug glas
    await agent.vstopna_tocka(klic)
    await _stranka(klic, "Zanima me spletna stran")
    assert "rezerva" not in klic.vse and "povejte mi več" in klic.vse, klic.slisano


async def k2_rezerva_odpove_oboje(klic):
    agent = pripravi(klic)
    klic.glas_pada = klic.rezerva_pada = -1
    await agent.vstopna_tocka(klic)
    assert await _pocakaj(lambda: klic.konec is not None, 12), "tišina: soba še odprta"


async def k2_seja_zaprta_zaradi_napake(klic):
    # Tudi prepis (STT) po več napakah zapre sejo. Soba mora slediti.
    agent = pripravi(klic)
    from livekit.agents import CloseReason

    await agent.vstopna_tocka(klic)
    await klic.seja._aclose_impl(reason=CloseReason.ERROR)
    assert await _pocakaj(lambda: klic.konec is not None, 3), "seja zaprta, soba odprta"


# ---------- V11: okvara pride do strežnika, ta pa obvesti skrbnika ----------


async def v11_zdrav_klic(klic):
    agent = pripravi(klic)
    await agent.vstopna_tocka(klic)
    await _stranka(klic, "Zanima me spletna stran")
    assert "okvara" not in await klic.sporoceno()


async def v11_model(klic):
    agent = pripravi(klic)
    await agent.vstopna_tocka(klic)
    await _model_sredi(klic, NASTAVITVE["business_phone"])
    assert (await klic.sporoceno())["okvara"] == "model (APIConnectionError)", _Streznik.konci


async def v11_nastavitve(klic):
    agent = pripravi(klic)
    await agent.vstopna_tocka(klic)
    assert (await klic.sporoceno())["okvara"] == "strežnik ni dal nastavitev", _Streznik.konci


async def v11_zacetek(klic):
    agent = pripravi(klic)

    def pokvarjen_glas():
        raise ValueError("napačna nastavitev glasu")

    agent.izberi_glas = pokvarjen_glas
    try:
        await agent.vstopna_tocka(klic)
    except ValueError:
        pass
    assert (await klic.sporoceno())["okvara"] == "začetek klica (ValueError)", _Streznik.konci


async def v11_rezerva(klic):
    # Klic teče naprej, skrbnik pa mora izvedeti, da glavni glas ne dela.
    agent = pripravi(klic)
    klic.glas_pada = -1
    await agent.vstopna_tocka(klic)
    await _stranka(klic, "Zanima me spletna stran")
    assert klic.konec is None
    assert (await klic.sporoceno())["okvara"] == "glavni glas ne dela, govoril je rezervni", _Streznik.konci


# ---------- restavracijski agent si deli glas in ravnanje ob napaki ----------


def _miza(klic: Klic):
    agent = pripravi(klic)
    import restavracija

    async def miza(pot, _):
        if pot == "info":
            return {"ok": True, "restaurant": "Primer", "phone": TELEFON, "now": "2026-12-24 10:00"}
        return {"ok": True, "menu": []}

    restavracija.miza, restavracija.openai = miza, agent.openai
    restavracija.AgentSession = agent.AgentSession
    return restavracija


async def miza_zdrav_klic(klic):
    await _miza(klic).vstopna_tocka(klic)
    await _stranka(klic, "Rad bi rezerviral mizo")
    assert "povejte mi več" in klic.vse and "Oprostite" not in klic.vse, klic.slisano
    assert klic.konec is None


async def miza_glas_pozdrav(klic):
    restavracija = _miza(klic)
    klic.glas_pada = -1
    await restavracija.vstopna_tocka(klic)
    assert await _pocakaj(lambda: klic.konec is not None, 12), "tišina: soba še odprta"


async def miza_model_sredi(klic):
    await _miza(klic).vstopna_tocka(klic)
    await _model_sredi(klic, TELEFON)
    assert (await klic.sporoceno())["okvara"] == "model (APIConnectionError)", _Streznik.konci


# ---------- V6: stranka brez terminov ----------

TERMINI = {"prosti_termini", "rezerviraj_termin"}


async def v6_termini_izklopljeni(klic):
    NASTAVITVE["tools"] = ["product-lookup", "submit-inquiry"]
    agent = pripravi(klic)
    await agent.vstopna_tocka(klic)
    await _stranka(klic, "Rad bi sestanek")
    assert not klic.orodja & TERMINI, klic.orodja
    assert {"submit_inquiry", "koncaj_pogovor", "predaj_cloveku"} <= klic.orodja, klic.orodja


async def v6_star_streznik_ne_pove_orodij(klic):
    # Prej objavljen strežnik seznama ne pošlje. Klic mora teči kot doslej.
    agent = pripravi(klic)
    await agent.vstopna_tocka(klic)
    await _stranka(klic, "Rad bi sestanek")
    assert TERMINI <= klic.orodja, klic.orodja


SCENARIJI = {
    ime.replace("_", "-"): f
    for ime, f in list(globals().items())
    if asyncio.iscoroutinefunction(f) and not ime.startswith("_")
}


def _en_scenarij() -> int:
    klic = Klic()
    try:
        asyncio.run(asyncio.wait_for(SCENARIJI[SCENARIJ](klic), timeout=60))
        izid = 0
    except Exception as e:  # noqa: BLE001 — vsak padec je neuspel preizkus
        print(f"{type(e).__name__}: {e}")
        izid = 1
    for cas, besedilo in klic.slisano:
        print(f"{cas:6.1f} s  {besedilo}")
    print("konec klica:", "—" if klic.konec is None else f"{klic.konec:.1f} s")
    sys.stdout.flush()
    os._exit(izid)  # lažne seje in strežnik ne smejo zadrževati izhoda


def _v_procesu(ime: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, os.path.abspath(__file__), ime],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )


def _vsi() -> int:
    padlo = 0
    # Scenariji večinoma čakajo. Več kot osem hkrati pa preobremeni uvoz knjižnic
    # in izmerjeni časi ne veljajo več.
    with ThreadPoolExecutor(max_workers=8) as bazen:
        for ime, proces in zip(SCENARIJI, bazen.map(_v_procesu, SCENARIJI)):
            print(("  ok  " if proces.returncode == 0 else "NAPAKA ") + ime)
            if proces.returncode:
                padlo += 1
                print("        " + proces.stdout.strip().replace("\n", "\n        "))
    print("vse v redu" if not padlo else f"{padlo} neuspešnih")
    return 1 if padlo else 0


if __name__ == "__main__":
    if SCENARIJ and SCENARIJ not in SCENARIJI:
        sys.exit("Neznan scenarij. Na voljo: " + ", ".join(SCENARIJI))
    sys.exit(_en_scenarij() if SCENARIJ else _vsi())
