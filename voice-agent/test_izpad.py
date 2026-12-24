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

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("content-length") or 0))
        stanje, telo = 200, '{"success": true, "data": null}'
        if self.path.endswith("call-guard.php"):
            telo = '{"allow": true, "max_seconds": 600}'
        elif self.path.endswith("agent-config.php"):
            _Streznik.zahtevkov += 1
            telo = json.dumps(NASTAVITVE)
            if SCENARIJ == "k1-403":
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
        # Kar agent pričakuje od JobContext.
        self.room = self.job = None

    def cas(self) -> float:
        return time.perf_counter() - self.zacetek

    def slisi(self, besedilo: str) -> None:
        self.slisano.append((self.cas(), besedilo))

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

    def add_shutdown_callback(self, _) -> None: ...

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

    from livekit.agents import inference
    from livekit.agents.voice import AgentSession

    import agent
    import test_varovalke as lazno

    class Tok(lazno._Tok):
        async def _run(self, izhod) -> None:
            await super()._run(izhod)
            klic.slisi(self._input_text)

    class Glas(lazno._Glas):
        def synthesize(self, text, *, conn_options=lazno.DEFAULT_API_CONNECT_OPTIONS):
            return Tok(tts=self, input_text=text, conn_options=conn_options)

    class Seja(AgentSession):
        """Prava seja, le da zvok ne gre v sobo LiveKit."""

        async def start(self, agent=None, **_):
            klic.seja = self
            self.output.audio = lazno._Slusalka()
            return await super().start(agent=agent)

    agent.AgentSession = Seja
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


def _vsi() -> int:
    procesi = {
        ime: subprocess.Popen(
            [sys.executable, os.path.abspath(__file__), ime],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        for ime in SCENARIJI
    }
    padlo = 0
    for ime, proces in procesi.items():
        izpis = proces.communicate()[0]
        print(("  ok  " if proces.returncode == 0 else "NAPAKA ") + ime)
        if proces.returncode:
            padlo += 1
            print("        " + izpis.strip().replace("\n", "\n        "))
    print("vse v redu" if not padlo else f"{padlo} neuspešnih")
    return 1 if padlo else 0


if __name__ == "__main__":
    if SCENARIJ and SCENARIJ not in SCENARIJI:
        sys.exit("Neznan scenarij. Na voljo: " + ", ".join(SCENARIJI))
    sys.exit(_en_scenarij() if SCENARIJ else _vsi())
