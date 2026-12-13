"""Demo klic: Tatjana in AI stranka se pogovarjata, posnetek gre na splet.

Stranke na strani slišijo pravo Tatjano: isti prompt, isti katalog, isti glas
in ista hitrost odziva kot pri pravem klicu. Zmontiran posnetek bi obljubljal
več, kot agentka zmore; tak, ki nastane iz pravega pogovora, ne more. Uredi se
samo igralec na drugi strani: strankini premori in zvok (demo_zvok.py).

Kako teče:
1. Lokalno zažene agent.py z AGENT_IME=<agent>-demo in DEMO_POSNETEK=1.
   Ime je drugačno od oblačnega, zato klic pride samo k temu procesu, ne k
   telefonskemu agentu. DEMO_POSNETEK preskoči vratarja in dnevnik pogovorov,
   da demo ne šteje pod skrito številko in v adminu ne pusti lažnega pogovora.
2. V novo sobo vstopi "stranka": druga AgentSession z drugim glasom, zgodbo in
   temami iz scenarija.
3. Skriti snemalnik v isti sobi posname vsak glas posebej in prepis.
4. Po trajanje_sek se stranka poslovi, soba se zapre, lokalni agent ugasne.
5. demo_zvok.uredi() iz sledi naredi posnetek. Ta je krajši od pogovora, ker
   strankino razmišljanje odpade.

Zagon iz mape voice-agent (za drugo podjetje: --stran https://primer.si):
    venv\\Scripts\\python.exe demo_klic.py demo\\kreativni-splet.json
    venv\\Scripts\\python.exe demo_klic.py demo\\kreativni-splet.json --env .env.v2   (glas ElevenLabs)

Za drugo podjetje:
    venv\\Scripts\\python.exe demo_klic.py --stran https://primer.si --env .env.v2
    (najprej lahko --samo-priprava in ročni pregled demo\\<domena>.json)

Izid gre v demo-posnetki\\: .wav, .mp3 (ali .m4a), .txt in .srt.

Klicatelj ne sme pustiti kontakta. Če ga Tatjana vseeno dobi in odda
povpraševanje, ga pobriši v adminu, sicer ga sodelavec pokliče.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import logging
import os
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np
from dotenv import dotenv_values, load_dotenv
from livekit import api, rtc
import re

from livekit.agents import Agent, AgentSession, StopResponse, llm, room_io, utils
from livekit.plugins import azure, elevenlabs, openai, silero

import demo_zvok

TU = Path(__file__).resolve().parent
load_dotenv(TU / ".env")

SR = 48000
log = logging.getLogger("demo")

# Tatjana prepis lastnega govora objavi s tem atributom; po njem ločimo njen
# govor od prepisa, ki ga o njej naredi stranka (ta je slabši, ker gre skozi STT).
ATR_SLED = "lk.transcribed_track_id"
ATR_SEGMENT = "lk.segment_id"


# Tatjana med iskanjem po katalogu reče "trenutek" in utihne. Če stranka na to
# odgovori ("ni problema, počakam"), skoči v Tatjanin pravi odgovor in ga prekine.
ZAPOLNILO = re.compile(r"^\W*(samo |en )?(trenutek|hip|moment|sekundo|malo)\b.{0,25}$", re.IGNORECASE)
SLOVO = re.compile(r"nasvidenje|na svidenje|lep pozdrav|adijo|lep dan|se slišimo", re.IGNORECASE)

# Glas stranke: ElevenLabs "Eric", če je ključ; sicer Azure Rok, ki zveni bolj
# strojno. Scenarij lahko z "glas_stranke" izbere drugega (id ElevenLabs ali
# ime Azure, npr. sl-SI-RokNeural).
GLAS_STRANKE = "cjVigY5qzO86Huf0OWal"

# Oznake, kot je [laughs], ElevenLabs v3 odigra. V prepis in k Azure ne smejo.
OZNAKA = re.compile(r"\s*\[[^\]]{1,30}\]")

# Kar ima številka V2 nastavljeno v oblaku, v lokalni .env.v2 pa ne: brez tega bi
# bil demo počasnejši od pravega klica. ELEVEN_FORMAT je samo za posnetek, ker
# telefon boljšega zvoka ne prenese.
NASTAVITVE_V2 = {"OGREJ_PROMPT": "1", "PREKIN_BESEDE": "2", "ELEVEN_FORMAT": "mp3_44100_128"}


def glas_stranke(scenarij: dict, env_datoteka: Path | None):
    izbran = scenarij.get("glas_stranke") or GLAS_STRANKE
    kljuc = os.getenv("ELEVEN_API_KEY") or dotenv_values(env_datoteka or TU / ".env.v2").get("ELEVEN_API_KEY")
    if izbran.endswith("Neural") or not kljuc:
        return azure.TTS(voice=izbran if izbran.endswith("Neural") else "sl-SI-RokNeural", language="sl-SI")
    return elevenlabs.TTS(
        voice_id=izbran, model="eleven_v3_conversational", language="sl",
        encoding="mp3_44100_128", api_key=kljuc,
    )


def model_stranke() -> llm.LLM:
    # Med gpt-4.1, gpt-5.6-sol in gpt-5.5 je zadnji v vaji zvenel najbolj človeško
    # (13. 12. 2026). Razmišljanje bi samo podaljšalo klic.
    model = os.getenv("DEMO_LLM", "gpt-5.5")
    return openai.LLM(model=model, **({"reasoning_effort": "none"} if model.startswith("gpt-5") else {}))


class Stranka(Agent):
    def __init__(self, instructions: str, snemalnik: Snemalnik) -> None:
        super().__init__(instructions=instructions)
        self._snemalnik = snemalnik
        self._slisano_do = 0.0

    async def on_user_turn_completed(
        self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage
    ) -> None:
        besedilo = (new_message.text_content or "").strip()
        if ZAPOLNILO.match(besedilo):
            log.info("stranka čaka, Tatjana preverja: %r", besedilo)
            raise StopResponse()
        # Prepis je samo približek: "mesni meni" je stranka slišala kot "mestni"
        # in to komentirala. Človek sliši prav, zato dobi Tatjanino besedilo.
        tocno = self._snemalnik.povedala_tatjana(self._slisano_do)
        self._slisano_do = self._snemalnik.cas()
        if tocno:
            new_message.content = [tocno]

    async def tts_node(self, text, model_settings):
        # Model pošilja besedilo po kosih in glas začne z "Zanima me," še preden
        # je stavek cel. Premor do naslednjega kosa Tatjana razume kot konec
        # govora in skoči v besedo. Zato stranka najprej sestavi cel odgovor in
        # skrajša premore v njem.
        celota = "".join([kos async for kos in text])
        if not isinstance(self.session.tts, elevenlabs.TTS):
            celota = OZNAKA.sub("", celota)

        log.info("stranka: %s", celota)

        async def en_kos():
            yield celota

        okvirji = [o async for o in Agent.default.tts_node(self, en_kos(), model_settings)]
        if not okvirji:
            return
        sr = okvirji[0].sample_rate
        zvok = np.concatenate([np.frombuffer(o.data, dtype=np.int16) for o in okvirji])
        zvok = demo_zvok.strni_premore(zvok.astype(np.float32) / 32768, sr)
        podatki = (zvok * 32767).astype(np.int16)
        yield rtc.AudioFrame(podatki.tobytes(), sr, 1, len(podatki))


def zeton(soba: str, identiteta: str, ime: str, skrit: bool = False) -> str:
    pravice = api.VideoGrants(
        room_join=True,
        room=soba,
        hidden=skrit,
        can_publish=not skrit,
        can_publish_data=not skrit,
    )
    return (
        api.AccessToken()
        .with_identity(identiteta)
        .with_name(ime)
        .with_grants(pravice)
        .to_jwt()
    )


class Snemalnik:
    """Skrit udeleženec, ki posname vse zvočne sledi in prepis govora.

    Skrit je zato, ker Tatjana posluša prvega navadnega udeleženca v sobi. Če
    bi bil viden in bi vstopil prvi, bi se pogovarjala s snemalnikom.
    """

    def __init__(self, oznake: dict[str, str]) -> None:
        self.soba = rtc.Room()
        self.oznake = oznake
        self.zacetek = 0.0
        self.kosi: dict[str, list[tuple[int, np.ndarray]]] = {}
        self.lastnik_sledi: dict[str, str] = {}
        self.vrstice: dict[str, tuple[float, str, str]] = {}
        self._naloge: list[asyncio.Task] = []

        @self.soba.on("track_subscribed")
        def _sled(track, publikacija, udelezenec) -> None:
            self.lastnik_sledi[publikacija.sid] = udelezenec.identity
            if track.kind == rtc.TrackKind.KIND_AUDIO:
                self._naloge.append(asyncio.create_task(self._beri(track, udelezenec.identity)))

        @self.soba.on("track_published")
        def _objava(publikacija, udelezenec) -> None:
            self.lastnik_sledi[publikacija.sid] = udelezenec.identity

        self.soba.register_text_stream_handler("lk.transcription", self._prepis)

    async def povezi(self, url: str, zeton_: str) -> None:
        self.zacetek = time.monotonic()
        await self.soba.connect(url, zeton_)
        for udelezenec in self.soba.remote_participants.values():
            for pub in udelezenec.track_publications.values():
                self.lastnik_sledi[pub.sid] = udelezenec.identity

    async def _beri(self, track: rtc.Track, identiteta: str) -> None:
        tok = rtc.AudioStream(track, sample_rate=SR, num_channels=1)
        kosi = self.kosi.setdefault(identiteta, [])
        polozaj: int | None = None
        async for dogodek in tok:
            okvir = dogodek.frame
            podatki = np.frombuffer(okvir.data, dtype=np.int16).copy()
            zdaj = int((time.monotonic() - self.zacetek) * SR)
            # Okvirji pridejo zvezno, zato jih nizamo enega za drugim. Le ob
            # vrzeli (sled je bila utišana ali objavljena pozneje) skočimo na
            # dejanski čas, sicer bi govor obeh zdrsnil narazen.
            if polozaj is None or zdaj - polozaj > SR // 5:
                polozaj = zdaj
            kosi.append((polozaj, podatki))
            polozaj += len(podatki)

    def _prepis(self, bralec: rtc.TextStreamReader, identiteta: str) -> None:
        cas = time.monotonic() - self.zacetek

        async def beri() -> None:
            besedilo = (await bralec.read_all()).strip()
            atributi = bralec.info.attributes or {}
            sled = atributi.get(ATR_SLED, "")
            # Samo prepis lastnega govora: Tatjana o Tatjani, stranka o stranki.
            # Stranko zapiše seja sama (zapisi_stranko): tok jo razbije na stavke
            # in vsak stavek pride dvakrat.
            if identiteta == "demo-stranka":
                return
            if not besedilo or self.lastnik_sledi.get(sled) != identiteta:
                return
            segment = atributi.get(ATR_SEGMENT) or f"{identiteta}-{cas:.2f}"
            prej = self.vrstice.get(segment)
            self.vrstice[segment] = (prej[0] if prej else cas, identiteta, besedilo)

        self._naloge.append(asyncio.create_task(beri()))

    def cas(self) -> float:
        return time.monotonic() - self.zacetek

    def povedala_tatjana(self, od: float) -> str:
        """Kar je Tatjana rekla po času od, brez mašil."""
        return " ".join(
            besedilo for cas, kdo, besedilo in sorted(self.vrstice.values())
            if cas > od and kdo != "demo-stranka" and not ZAPOLNILO.match(besedilo)
        )

    def zapisi_stranko(self, besedilo: str, zacel: float) -> None:
        # Sporočilo pride v zgodovino šele, ko je izgovorjeno; podnapis pa
        # mora začeti takrat, ko je stranka začela govoriti.
        cas = (zacel or time.monotonic()) - self.zacetek
        self.vrstice[f"stranka-{cas:.3f}"] = (cas, "demo-stranka", OZNAKA.sub("", besedilo).strip())

    async def ustavi(self) -> None:
        await self.soba.disconnect()
        for naloga in self._naloge:
            naloga.cancel()

    def sledi(self) -> dict[str, np.ndarray]:
        """Vsak govorec na svoji sledi, vse na isti časovni osi."""
        dolzina = max(
            (p + len(d) for kosi in self.kosi.values() for p, d in kosi), default=0
        )
        izid = {}
        for identiteta, kosi in self.kosi.items():
            sled = izid[identiteta] = np.zeros(dolzina, dtype=np.float32)
            for p, d in kosi:
                sled[p : p + len(d)] += d / 32768
        return izid

    def prepis(self) -> list[tuple[float, str, str]]:
        return sorted(
            (cas, self.oznake.get(ident, "Tatjana"), besedilo)
            for cas, ident, besedilo in self.vrstice.values()
        )


def shrani(zvok: np.ndarray, prepis: list, osnova: Path) -> list[Path]:
    izid: list[Path] = []
    wav = osnova.with_suffix(".wav")
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(zvok.tobytes())
    izid.append(wav)

    stisnjen = pretvori(wav)
    if stisnjen:
        izid.append(stisnjen)

    txt = osnova.with_suffix(".txt")
    txt.write_text(
        "\n\n".join(f"{kdo}: {besedilo}" for _, kdo, besedilo in prepis) + "\n",
        encoding="utf-8",
    )
    izid.append(txt)

    srt = osnova.with_suffix(".srt")
    konec_posnetka = len(zvok) / SR
    bloki = []
    for i, (cas, kdo, besedilo) in enumerate(prepis):
        od = max(0.0, cas)
        naslednji = prepis[i + 1][0] if i + 1 < len(prepis) else konec_posnetka
        do = min(naslednji, od + max(2.0, len(besedilo) / 14))
        bloki.append(f"{i + 1}\n{srt_cas(od)} --> {srt_cas(do)}\n{kdo}: {besedilo}\n")
    srt.write_text("\n".join(bloki), encoding="utf-8")
    izid.append(srt)
    return izid


def srt_cas(s: float) -> str:
    ms = int(round(s * 1000))
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def pretvori(wav: Path) -> Path | None:
    """WAV v MP3 (ali M4A, če ffmpeg v PyAV nima kodirnika MP3)."""
    import av

    for koncnica, kodek in ((".mp3", "mp3"), (".m4a", "aac")):
        cilj = wav.with_suffix(koncnica)
        try:
            with av.open(str(wav)) as vhod, av.open(str(cilj), "w") as izhod:
                tok = izhod.add_stream(kodek, rate=SR, layout="mono")
                tok.bit_rate = 128000
                for okvir in vhod.decode(audio=0):
                    okvir.pts = None
                    for paket in tok.encode(okvir):
                        izhod.mux(paket)
                for paket in tok.encode(None):
                    izhod.mux(paket)
            return cilj
        except Exception as e:  # noqa: BLE001 — poskusi naslednji format
            log.warning("pretvorba v %s ni uspela: %s", koncnica, e)
            cilj.unlink(missing_ok=True)
    return None


def zazeni_agenta(
    ime: str, dnevnik: Path, nastavitve: dict | None = None, env_datoteka: Path | None = None
) -> subprocess.Popen:
    # nastavitve: spremenljivke iz .env, ki veljajo samo za demo (scenarij,
    # ključ "tatjana_nastavitve"). Oblačni agent jih ne vidi.
    okolje = dict(os.environ)
    if env_datoteka:
        # Druga različica agenta (.env.v2: glas ElevenLabs). Povezava LiveKit
        # ostane iz .env, ker je soba v tem projektu; brez tega bi se agent
        # prijavil v drug projekt in v sobo nikoli ne bi prišel.
        okolje.update({
            k: v for k, v in dotenv_values(env_datoteka).items()
            if v is not None and not k.startswith("LIVEKIT_") and k != "AGENT_IME"
        })
    if okolje.get("TTS_PONUDNIK") == "elevenlabs":
        for kljuc, vrednost in NASTAVITVE_V2.items():
            okolje.setdefault(kljuc, vrednost)
    okolje.update(AGENT_IME=ime, DEMO_POSNETEK="1", PYTHONIOENCODING="utf-8")
    okolje.update({k: str(v) for k, v in (nastavitve or {}).items() if not k.startswith("_")})
    izhod = open(dnevnik, "w", encoding="utf-8")
    return subprocess.Popen(
        [sys.executable, str(TU / "agent.py"), "start"],
        cwd=TU,
        env=okolje,
        stdout=izhod,
        stderr=subprocess.STDOUT,
    )


async def pocakaj_prijavo(proces: subprocess.Popen, dnevnik: Path, rok: float = 90) -> None:
    konec = time.monotonic() + rok
    while time.monotonic() < konec:
        if proces.poll() is not None:
            raise RuntimeError(f"agent se je ustavil, poglej {dnevnik}")
        if "registered worker" in dnevnik.read_text(encoding="utf-8", errors="ignore"):
            return
        await asyncio.sleep(1)
    raise RuntimeError(f"agent se ni prijavil v {rok:.0f} s, poglej {dnevnik}")


def navodila_stranke(scenarij: dict) -> str:
    teme = "\n".join(f"{i}. {v}" for i, v in enumerate(scenarij["vprasanja"], 1))
    return f"""{scenarij["stranka"]}

Kličeš po telefonu in oglasi se asistentka podjetja. Govoriš, ne pišeš: tvoje
besede gredo naravnost v glas. Zveniš kot navaden človek, ki med klicem hodi po
pisarni, ne kot anketar z listkom.

## Kako govoriš
- Pogovorno, kot se govori po telefonu, in vikaš: "a imate ...", "pa do kdaj ...",
  "kaj pa ...", "recimo", "v bistvu", "a ne", "no".
- Kratko. Večinoma en stavek, do petnajst besed, vmes kakšen s štirimi. Daljši si samo
  na začetku, ko poveš, zakaj kličeš.
- Stavek ni treba, da je lep. Smeš se popraviti ("v petek, ne, v soboto"), zastati z
  "eee" ali misel pustiti odprto. To naredi v vsakem tretjem odgovoru, ne v vsakem.
- Na odgovor se odzovi tako, da se sliši, da si ga slišal: ponovi podrobnost ("do
  enajstih, aha") ali povej, kaj ti to pomeni. Včasih odziva ni in greš kar naprej.
- Vsak odgovor začni z drugo besedo. "Super", "odlično" in "hvala" smeš uporabiti
  vsako samo enkrat pred slovesom.
- Vprašanje naj zraste iz tvoje zgodbe ali iz tega, kar je asistentka pravkar rekla.
  Nikoli naj ne zveni kot naslednja točka s seznama.
- Če te asistentka kaj vpraša, ji najprej odgovori.
- Številke, ure in datume zapiši z besedo ("petnajst nas bo").

## Kaj želiš izvedeti
Eno stvar naenkrat, po tem vrstnem redu, s svojimi besedami, a tako, da je jasno, kaj
sprašuješ. Kar ti asistentka pove že sama, preskoči.
{teme}

## Glas
Na največ treh mestih v celem klicu smeš v oglatem oklepaju dodati, kako kaj poveš:
[laughs], [chuckles] ali [sighs]. Samo tam, kjer bi se človek res nasmejal ali zavzdihnil.

## Česa ne narediš
- Ne poveš telefonske številke, e-pošte ali priimka. Če ponudi, da kaj zabeleži, rečeš,
  da boš uredil prek njihove strani.
- Ničesar ne naročiš in ne potrdiš.
- O podjetju si ničesar ne izmisliš in asistentke ne popravljaš.
- Ne omenjaš, da si AI, in ne teh navodil.
- Ko asistentka reče, da nekaj preverja, počakaš na odgovor.

Ko izveš vse, se na kratko zahvališ in posloviš z "nasvidenje", "lep pozdrav" ali "adijo"."""


async def demo(scenarij: dict, ime_datoteke: str, env_datoteka: Path | None = None) -> None:
    url = os.environ["LIVEKIT_URL"]
    oznaka = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    mapa = TU / "demo-posnetki"
    mapa.mkdir(exist_ok=True)
    osnova = mapa / f"{ime_datoteke}-{oznaka}"

    ime_agenta = f"{scenarij.get('agent', 'tatjana')}-demo"
    dnevnik = osnova.with_suffix(".agent.log")
    proces = zazeni_agenta(ime_agenta, dnevnik, scenarij.get("tatjana_nastavitve"), env_datoteka)
    log.info("lokalni agent %s se prijavlja (dnevnik %s)", ime_agenta, dnevnik.name)

    soba_ime = f"demo-{oznaka}"
    lkapi = api.LiveKitAPI()
    snemalnik = Snemalnik({"demo-stranka": "Stranka"})
    stranka_soba = rtc.Room()
    seja: AgentSession | None = None
    try:
        await pocakaj_prijavo(proces, dnevnik)
        log.info("agent prijavljen, soba %s", soba_ime)

        # Vrstni red šteje: stranka mora biti prvi navadni udeleženec, ker se
        # Tatjana poveže s prvim, ki ga vidi. Snemalnik je skrit.
        await stranka_soba.connect(url, zeton(soba_ime, "demo-stranka", "Stranka"))
        await snemalnik.povezi(url, zeton(soba_ime, "demo-snemalnik", "Snemalnik", skrit=True))

        agent_stranke = Stranka(navodila_stranke(scenarij), snemalnik)
        seja = AgentSession(
            stt=azure.STT(language="sl-SI"),
            llm=model_stranke(),
            tts=glas_stranke(scenarij, env_datoteka),
            vad=silero.VAD.load(),
            # Stranka počaka sekundo in pol tišine, preden spregovori, da Tatjani
            # ne skoči v besedo sredi misli. Če Tatjana vseeno nadaljuje, stranka
            # utihne (prekinitev ostane vklopljena), kot bi naredil človek. Na
            # posnetku se to čakanje ne sliši, demo_zvok ga skrajša.
            turn_handling={
                "turn_detection": "vad",
                "endpointing": {"min_delay": 1.5, "max_delay": 3.0},
            },
        )

        poslovil = asyncio.Event()

        def ob_sporocilu(dogodek) -> None:
            sporocilo = getattr(dogodek, "item", None)
            if getattr(sporocilo, "role", None) != "assistant":
                return
            besedilo = (sporocilo.text_content or "").strip()
            if besedilo:
                snemalnik.zapisi_stranko(besedilo, stanje["stranka_od"])
            if SLOVO.search(besedilo):
                poslovil.set()

        seja.on("conversation_item_added", ob_sporocilu)

        # Kdo trenutno govori. "user" je za stranko Tatjana.
        stanje = {"stranka": "listening", "stranka_od": 0.0, "tatjana": "listening", "tatjana_tiho": time.monotonic()}

        def ob_stranki(dogodek) -> None:
            stanje["stranka"] = dogodek.new_state
            if dogodek.new_state == "speaking":
                stanje["stranka_od"] = time.monotonic()

        def ob_tatjani(dogodek) -> None:
            stanje["tatjana"] = dogodek.new_state
            if dogodek.new_state != "speaking":
                stanje["tatjana_tiho"] = time.monotonic()

        seja.on("agent_state_changed", ob_stranki)
        seja.on("user_state_changed", ob_tatjani)

        await seja.start(
            agent=agent_stranke,
            room=stranka_soba,
            room_options=room_io.RoomOptions(
                participant_kinds=[rtc.ParticipantKind.PARTICIPANT_KIND_AGENT],
                close_on_disconnect=False,
            ),
        )

        await lkapi.agent_dispatch.create_dispatch(
            api.CreateAgentDispatchRequest(agent_name=ime_agenta, room=soba_ime)
        )
        zacetek = time.monotonic()

        trajanje = float(scenarij.get("trajanje_sek", 120))
        konec_sobe = asyncio.Event()
        stranka_soba.on("disconnected", lambda *_: konec_sobe.set())

        async def cakaj(dogodek: asyncio.Event, sekund: float) -> bool:
            try:
                await asyncio.wait_for(dogodek.wait(), timeout=max(0.0, sekund))
                return True
            except asyncio.TimeoutError:
                return False

        # Pogovor teče sam, dokler se stranka ne poslovi. trajanje_sek je zgornja
        # meja: 25 s pred njo stranka dobi navodilo, naj zaključi.
        naloge = [asyncio.ensure_future(konec_sobe.wait()), asyncio.ensure_future(poslovil.wait())]
        await asyncio.wait(naloge, timeout=max(0.0, trajanje - 25), return_when=asyncio.FIRST_COMPLETED)
        for naloga in naloge:
            naloga.cancel()
        if not poslovil.is_set() and not konec_sobe.is_set():
            await agent_stranke.update_instructions(
                navodila_stranke(scenarij)
                + "\n\nČas se izteka. Na naslednji odgovor se samo zahvali za informacije"
                " in se v enem stavku poslovi. Ne postavi novega vprašanja."
            )
            log.info("stranka se poslavlja")
            await cakaj(poslovil, 35)
        # Po slovesu stranke še Tatjanin pozdrav: počakamo, da stranka konča,
        # Tatjana spregovori in nato 1,5 s molči. Tatjana klic pogosto zaključi
        # sama in zapre sobo. 25 s je meja, če pozdrava ni.
        if poslovil.is_set():
            meja = time.monotonic() + 25
            slisana = False
            while time.monotonic() < meja and not konec_sobe.is_set():
                if stanje["tatjana"] == "speaking":
                    slisana = True
                elif (
                    slisana
                    and stanje["stranka"] != "speaking"
                    and time.monotonic() - stanje["tatjana_tiho"] > 1.5
                ):
                    break
                await asyncio.sleep(0.2)
        log.info("konec po %.0f s", time.monotonic() - zacetek)
    finally:
        if seja is not None:
            await seja.aclose()
        await snemalnik.ustavi()
        await stranka_soba.disconnect()
        try:
            await lkapi.room.delete_room(api.DeleteRoomRequest(room=soba_ime))
        except Exception:  # noqa: BLE001 — Tatjana je sobo morda že zaprla
            pass
        await lkapi.aclose()
        proces.terminate()
        try:
            proces.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proces.kill()

    zvok, cas = demo_zvok.uredi(snemalnik.sledi(), "demo-stranka", SR)
    prepis = [(cas(t), kdo, besedilo) for t, kdo, besedilo in snemalnik.prepis()]
    for datoteka in shrani(zvok, prepis, osnova):
        print(datoteka)
    print(f"trajanje posnetka: {len(zvok) / SR:.0f} s, vrstic prepisa: {len(prepis)}")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("scenarij", type=Path, nargs="?", help="JSON s stranko in vprašanji")
    p.add_argument("--stran", help="spletna stran drugega podjetja: scenarij se pripravi iz nje")
    p.add_argument("--samo-priprava", action="store_true",
                   help="z --stran: samo pripravi scenarij za pregled, brez klica")
    p.add_argument("--env", type=Path, help="druga .env za agenta, npr. .env.v2 za glas ElevenLabs")
    a = p.parse_args()
    if a.stran:
        import demo_stran
        a.scenarij = demo_stran.pripravi(a.stran if "://" in a.stran else "https://" + a.stran)
        if a.samo_priprava:
            return
    if not a.scenarij:
        p.error("podaj scenarij (JSON) ali --stran")
    scenarij = json.loads(a.scenarij.read_text(encoding="utf-8"))
    if "podjetje" in scenarij:
        # Drugo podjetje: lokalni agent bere nastavitve in orodja iz tega
        # scenarija (demo_podjetje.py), ne z našega strežnika. Agent okolje
        # podeduje od tega procesa.
        os.environ["DEMO_PODJETJE"] = str(a.scenarij.resolve())

    async def z_http() -> None:
        # Vtičniki (Azure TTS) zunaj delavca LiveKit nimajo svoje seje HTTP.
        async with utils.http_context.open():
            await demo(scenarij, a.scenarij.stem + ("-" + a.env.name.lstrip(".").replace(".", "-") if a.env else ""), a.env)

    asyncio.run(z_http())
    # Niti knjižnice livekit ob izhodu včasih ostanejo žive in proces visi,
    # čeprav je posnetek že shranjen. Izid je zapisan, zato izstopimo trdo.
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
