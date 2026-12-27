# TODO

Seznam opravil. Kaj sistem je, kako je zgrajen in **zakaj** je posamezna
nadgradnja vredna dela, je v **[PROJEKT.md](PROJEKT.md)**.

Delitev je namerna: tu kljukice, tam razlogi. Nobena točka ni na obeh mestih,
ker se dva seznama opravil razideta in nobenemu ne zaupaš več.

Zadnja posodobitev: 25. 12. 2026

---

## Zdaj — nepotrjeno ali odprto

- [ ] **Popravki 25. 12. 2026, nadzor, zasebnost in modeli.** Na strežniku; agenta
      sta objavljena 25. 12. 2026 (`12e0b9e`). Prvi klic na Tatjano isti dan je bil
      brez napak.
      - [x] Različice vseh knjižnic so zaklenjene v `voice-agent/constraints.txt`
      - [x] V brskalniku so odprti samo PHP za klic in skrbnika; dokumentacija, `sql/` in prompt vrnejo 403
      - [x] Primeri imen in naslovov v testih, komentarjih in dokumentaciji so izmišljeni
      - [x] Dnevniki: narekovani naslovi in črkovana imena so zakriti, brisanje po 14 dneh drži
      - [x] Okvara med klicem pošlje pošto; dnevni pregled gleda zadnjih 24 ur
      - [x] Po številkah projektov ni mogoče ugibati: tri na klic, deset na dan
      - [x] Nova namestitev ne začne z modeli, ki jih OpenAI ugasne januarja 2027
- [ ] **Popravki 25. 12. 2026, povpraševanja, iskanje in preveza.** Na strežniku;
      agenta sta objavljena 25. 12. 2026 (`12e0b9e`).
      - [ ] Klic do konca: e-pošta, "Ne, ni prav", popravek, "Kar oddajte", številka
            povpraševanja. Prvi klic se je po dnevniku končal pred oddajo.
      - [x] Počasna pošta ne zadrži več odgovora, ponovljena oddaja vrne isto številko
      - [x] Dolga opomba povpraševanja ne zavrne več
      - [x] Telefonsko povpraševanje ni več zapisano kot klepet (stari zapisi ostanejo)
      - [x] Termin se pove z dnevom in datumom, ne "petek, petek" ali "čez štiri dni"
      - [x] Popravek e-poštne domene se po ugovoru stranke ne vrača (`mail.com`)
      - [x] Filter nujnih primerov ne napoti več stranke iz Nove Gorice na 112
      - [x] Iskanje po bazi znanja razume sklanjatve ("delate s kakšnim društvom")
      - [x] Druga namestitev v isti bazi ne izbriše povpraševanj prve in z drugo
            predpono uspe
      - [ ] Poženi `sql/povprasevanja-nadgradnja.sql` (kopija in vrnitev sta opisani v
            datoteki). Brez njega ponovljena oddaja še vedno naredi drug zapis,
            opomba pa je v bazi odrezana pri 500 znakih.
- [ ] **Popravki 24. 12. 2026.** Na strežniku; agenta sta objavljena
      25. 12. 2026 (`12e0b9e`). Restavracijski agent
      popravke dobi šele z GitHub Actions, "Agent miza", `deploy`.
      Preizkus: `cd voice-agent; python test_izpad.py`.
      - [x] Brez nastavitev s strežnika se Tatjana opraviči in odloži
      - [x] Odpoved glasu ali modela med klicem ni več tišina; ElevenLabs ima
            rezervo v Azure (tudi pri restavracijskem agentu)
      - [x] "Ne, ni prav" in "Prav, ampak …" nista več potrditev povpraševanja ali
            termina; naslov, ki ga stranka ni slišala, se ne zapiše
      - [x] Naslov, ki ga model napiše z besedami, gre v glas po črkah tudi v
            pravem klicu; prompt zahteva zapis z @
      - [x] `.env.example` ne vrača več odpravljenih napak (`OBRATI_BREZ_ORODJA`,
            naslov orodij, `CRKE_MALE`, `ODSTRANI_SUM` in druga stikala)
      - [ ] Vpiši `TELEFON_PODJETJA` v skrivnosti obeh agentov, po enega z
            `--secrets TELEFON_PODJETJA=...` (brez `--overwrite`). Brez njega
            opravičilo številke ne pove.
- [ ] **Popravki 19. 11. 2026, neobjavljeni v `main`** (razlogi v
      PROJEKT.md, razdelki 3, 13, 14 in 15). Na strežniku jih še ni.
      - [x] `tools/*.php` brez `TOOL_SECRET` vrnejo 401 (`tools/core/Endpoint.php`)
      - [x] `config.example.php`: vrnjeno ime `CALL_RECORDING_NOTICE`
      - [x] `setup.php` usklajen s `config.example.php` (`ALLOWED_TOOLS`, `CALL_*`,
            obvestilo o snemanju, sklanjatev imena, opozorila, termini, predpona
            za `ai_knowledge` in `ai_appointments`)
      - [x] `setup.php`: domene za klepet se ne zapišejo več kot surova PHP koda iz
            skritega polja (vrivanje kode v `config.php`), 20. 11.
      - [x] `tests/test-tools.sh`: glava `X-Tool-Secret`, 28 testov, noben ne zapiše
      - [x] Commit in push v `main` (21. 11.)
      - [x] `.cpanel.yml`: `voice-agent/` se ne nalaga več na strežnik (21. 11.,
            še ni commitano)
      - [ ] cPanel **Update from Remote** → **Deploy HEAD Commit**
      - [ ] File Manager: izbriši `public_html/asistent/voice-agent/` (rsync ne briše)
      - [ ] `tests/test-tools.sh` s `TOOL_SECRET` proti živi strani: 28/28
      - [ ] Testni klic na obe številki: asistentka mora orodja klicati kot prej

- [ ] **Tatjana V2 na `+386 5 7774102` z glasom ElevenLabs** (21. 10. 2026; za
      predstavitev pri stranki 22. 10.). Postavitev in ID-ji so v PROJEKT.md,
      razdelek 7.
      - [X] Majin agent `CA_hTBKtHimCXjZ` prepisan s to kodo, `.env.v2` in
            `livekit-v2.toml` narejena, delavec se prijavi kot `maja`
            (`AGENT_IME`), dispatch pravilo nedotaknjeno
      - [X] V2 teče z Azure `sl-SI-PetraNeural` — številka dela tudi, če
            ElevenLabs odpove
      - [X] **Paket Starter plačan** (21. 10. 2026). Glas "Maja"
            (`WwFMMxYWrkm6h88c7f0n`) prek API dela, `402 paid_plan_required` je
            izginil.
      - [X] `TTS_PONUDNIK=elevenlabs` v `.env.v2`, `update-secrets` opravljen,
            delavec se je znova prijavil
      - [X] **Preizkusni klic opravljen** (21. 10. 2026, 17:19 UTC, job
            `AJ_oTzrJXim3Xhx`, 56 s, 3 obrati). Glas pride, zveni dobro, pogovor
            je zapisan na strežnik. Povprečen TTFB iz nadzorne plošče ElevenLabs
            je **0,306 s** — Azure je imel 529 ms, torej govor ni počasnejši.
      - [ ] **Pred sestankom opravi ogrevalni klic.** Prvi klic v svežem procesu
            plača 458 ms zastoja zanke pri `silero.VAD.load()`
            (`zaznavalnik_govora()`, `agent.py`) in 117 ms pri uvozu `anyio`.
            Oboje je v dnevniku kot `event loop blocked`. Naslednji klici tega
            ne plačajo, ker je zaznavalnik predpomnjen v globalni spremenljivki.
            Pravi popravek je nalaganje v `prewarm`, a to je sprememba kode in
            nov deploy — ne pred predstavitvijo. Pokliči enkrat pet minut prej.
      - [ ] **Poraba kreditov.** Starter da 30k kreditov na mesec. Izmerjeno
            razmerje je ~310 kreditov na minuto govora agenta, torej ~95 minut
            govora; pri trominutnem klicu, kjer agent govori približno tretjino
            časa, je to red velikosti 90 klicev. Za predstavitev dovolj, za
            redno rabo pri več strankah ne.
      - [X] **Ime Maja na 7774102** (`IME_ASISTENTKE=Maja` v `.env.v2`).
      - [X] **19. 11. 2026 nazaj na Tatjana** na 7774102 (`IME_ASISTENTKE=Tatjana`,
            samo v oblaku; PROJEKT.md, razdelek 7).
      - [ ] Testni klic na 7774102: pozdrav mora reči "tukaj Tatjana".
      - [X] **Zamik V2** (21. 10. 2026; meritve v PROJEKT.md, razdelek 7):
            `gpt-4.1` namesto `gpt-5.6-sol`, `gpt-live-transcribe` namesto
            `gpt-transcribe`, VAD in `anyio` ob zagonu procesa. Deployano.
      - [X] **Klic po menjavi modela in prepisa**: E2E 2356 ms (prej ~3225).
      - [X] Ogrevanje predpomnilnika prompta med pozdravom (`OGREJ_PROMPT=1`),
            uvoz `openai.resources` v `ogrej_proces()`, `ELEVEN_STABILNOST=0.75`.
            Deployano.
      - [X] Klic po ogrevanju: predpomnilnik dela (10,6k/10,7k), E2E ni bil
            izmerjen zaradi prekinitve pozdrava. Uvoz ElevenLabs v ogrevanje,
            deployano.
      - [X] **Zvonjenje brez odgovora** popravljeno: Majino dispatch pravilo
            dobilo `randomize`, vsak klic svojo sobo (PROJEKT.md, razdelek 7).
      - [ ] **Klic za meritev E2E** — počakaj konec pozdrava, vsaj trije
            obrati. Pod 2 s? Pozdrav "tukaj Maja", glas manj topel. Če je še vedno pretopel, `ELEVEN_STABILNOST=1.0` in
            `update-secrets`.
      - [ ] Naslednji vzvod, če ne zadošča: `VAD_TISINA` 0.4 → 0.3 (~100 ms).
            Tveganje: rez sredi narekovanja e-pošte.
      - [X] **`gpt-live-transcribe` vrnjen na `gpt-transcribe`** pri Maji:
            šum je spreminjal v tuje besede, ki so jo prekinjale do tišine
            (2 od 6 klicev). Razlaga v PROJEKT.md, razdelek 7.
      - [X] **Tatjana dobila isti sklop** razen prepisa: `gpt-4.1`,
            `LLM_TEMPERATURE=0.6`, `OGREJ_PROMPT=1`, deploy kode. Ni bilo po
            eno — sklop je bil preizkušen na Maji.
      - [X] **Klic na obe številki** (20:35–20:37): Maja ~2005 ms, Tatjana
            ~2830 ms. Prepis čist, brez tišine. Meritve v PROJEKT.md.
      - [X] Maja preobčutljiva za šum: `PREKIN_BESEDE=2` v `.env.v2` (22. 10.).
      - [ ] Maja še vedno odgovori na enobesedne smeti ("Chat.") — rešitev je
            koda, ki prezre obrat brez prave besede.
      - [X] **`gpt-4.1` vrnjen na `gpt-5.6-sol`** na obeh (22. 10.): kvaril je
            narekovanje e-pošte. Razlogi in primerjava v PROJEKT.md, razdelek 7.
      - [X] **E-pošta "Stina" → "Tina"**: črkovanje ob popravku in oddaja z
            `eposta_nepotrjena` po dveh popravkih. Deployano na obe.
      - [ ] **Klic z narekovanjem e-pošte** po deployu: popravek naslova, nato
            dva neuspešna popravka → mora oddati s telefonom; v e-pošti
            podjetju mora biti opomba "E-POŠTA NI POTRJENA". Klic 22. 10. 06:13
            (`RM_iuqfFNCCzC66`, povpraševanje 559) te poti ni preizkusil:
            naslov je bil potrjen v prvem popravku, "stina" je prepis tokrat
            slišal.
      - [X] **"v" in "u" se v naslovu slišita enako — rešeno** (22. 10.):
            asistentka del pred afno prebere po golih črkah ("P, R, A, V, D, A"
            proti "P, R, A, U, D, A"). Sidra in imena črk zavrnjena. PROJEKT.md,
            razdelek 7.
      - [X] Prvi klic s črkovanjem (560) ga ni sprožil: model je pisal naslov
            brez `@`. Popravljeno z `IZGOVORJEN_NASLOV` in navodilom (22. 10.).
      - [X] "pika" → "ika"/"tika"/"ilka" v `ZNAKI` in navodilu (22. 10.).
      - [X] **Črkovano branje deluje po telefonu** (22. 10., `RM_p2r99v2rcgPa`,
            07:03): klicatelj je v prebranih črkah takoj ujel napačen priimek. Po
            dveh popravkih je povpraševanje **561** oddano z nepotrjeno e-pošto in
            opombo. Že ob 06:52 (sidra) je ujel "U" namesto "V".
      - [X] Prošnja za črkovanje usklajena z golimi črkami (22. 10.).
      - [X] **Skakanje v besedo ob narekovanju**: daljše čakanje samo po prošnji za
            podatek (`PODATKI_CAKAJ=1.6`), `VAD_TISINA` ostaja 0.4. Deployano.
      - [ ] Klic po tem: ali Maja počaka, ko si pri imenu ali črkah premolkneš;
            ali običajni odgovori ostajajo hitri. Po potrebi `PODATKI_CAKAJ` 2.0.
      - [ ] Popravi naslova v povpraševanjih **559** in **560**; pravega pozna Luka.
      - [ ] **Asistentka skoči v besedo**, ko klicatelj sredi stavka premolkne
            ("Moje ime je … Tone"). `VAD_TISINA=0.4`. Glej odgovor 22. 10.
      - [ ] Razmisli o `PREKIN_BESEDE=2` tudi za Tatjano: branje po črkah je
            daljše, zato je prekinitev od šuma dražja kot prej.
      - [X] **Maja na zvočniku ne odgovori** (23. 10., `RM_txmHGraaQZL6`): lasten
            pozdrav in ozadje ušla v mikrofon, zaznava govora ni ugasnila, obrat
            se ni končal (7 s prekrivanja). `VAD_PRAG=0.65` in `ODSTRANI_SUM=1`
            (Krisp BVCTelephony, `livekit-plugins-noise-cancellation==0.3.2`) na
            Maji, 24. 10. Tatjana ima kodo, a brez vklopa.
      - [X] **Izgovorjava črk pri branju naslova** (24. 10.): male črke (`CRKE_MALE=1`)
            na obeh številkah, ker Bella velike bere po angleško.
      - [ ] **Klic z narekovanjem e-pošte na Tatjani**: ali Petra male črke
            izgovarja slovensko. Če ne, `CRKE_MALE` iz `.env` + `update-secrets`.
      - [ ] **Klic na zvočniku z govorom v ozadju** na Maji: ali odgovori. Če je
            zdaj preslišala tihega klicatelja, `VAD_PRAG` nazaj na 0.5 (šum
            ostane). Cene BVC na vašem paketu LiveKit nisem preveril; poglej
            porabo v nadzorni plošči.
      - [X] **Samodejni umik Krisp → NC** (26. 10.): vratar (`ai/call-guard.php`,
            `tools/core/KrispPoraba.php`) šteje sekunde klicev s Krispom po agentu in
            mesecu; agent ob začetku klica dobi `krisp_sekund_mesec` in nad
            `KRISP_MEJA_MIN` (privzeto 90) vzame brezplačni `NC()`. Agent je
            deployan na obe, **strežnik še ni**: push, nato cPanel Update from
            Remote → Deploy HEAD Commit. Do takrat poraba ni znana in agent ostaja
            pri BVCTelephony, kot doslej. Na Ship (1.000 min) `KRISP_MEJA_MIN=900`.
      - [ ] **Krisp na paketu Build: 100 min/mesec** (obračun: "100 incl. Krisp background
            minutes"; `BVCTelephony` šteje kot *voice isolation*, ki je po dokumentaciji
            LiveKit vedno dodatno plačljiv: Ship 1.000 min vključenih, nato 0,0012 $/min).
            Dokumentacija ne pove, kaj se zgodi nad 100 min na Build. Spremljaj
            Settings → Billing obeh projektov. Rezerva: `noise_cancellation.NC()`
            (brezplačen, odstrani promet in ventilatorje, ne pa glasov v ozadju).
      - [X] `ODSTRANI_SUM=1` vklopljen tudi na Tatjani (24. 10., Luka zahteval, preden je bil
            preizkušen na Maji). Če kaj poslabša, odstrani iz `.env` + `update-secrets`.
      - [ ] Neobvezno, Luka 22. 10. ni zahteval: "Se lahko prekinem, prosim."
            (mišljeno "te lahko prekinem") je model razumel kot slovo in
            končal klic (`RM_E2LCFrME9MK7`). Varovalka zavrne slovo samo pri
            vprašanju z vprašajem.
      - [ ] Pospešitev `gpt-5.6-sol` s `service_tier=priority` (1453 → 1038 ms
            v preizkusu). Sprememba `nastavitve_modela()` in deploy.
      - [ ] Neobvezno: ključu ElevenLabs dodaj dovoljenje `speech_to_text` in
            izmeri Scribe v2 realtime proti `gpt-live-transcribe`.
      - [ ] Simulacija scenarijev (`lk agent simulate`) ne teče: `quota
            exceeded: MaxSimulationTextTurns` v obeh projektih.
      - [X] **OpenAI na podjetjev račun** (21. 10. 2026): projekt "Tatjana KS",
            ključ `...3cIA` v `.env` in `.env.v2`, `update-secrets` za oba
            agenta. Strežnik ključa ne rabi — nobena PHP datoteka ga ne bere.
      - [ ] **Dnevna omejitev na nivoju Build:** `gpt-5.6-sol` 1,35 M žetonov
            na dan, skupna za obe številki. Pri ~11.000 žetonih prompta na
            zahtevek je to okoli 7–9 trominutnih klicev na dan. Če zmanjka:
            višji nivo (Launch, 100 $ nakupa).
      - [ ] **Glas "Maja" (`WwFMMxYWrkm6h88c7f0n`) je lastnik umaknil iz knjižnice
            ElevenLabs** (obvestilo 24. 10. 2026). Deluje do **~21. 10. 2027**
            (`disable_at_unix` 1824319434, 365 dni). Do takrat nič ne odpove;
            pred tem izberi ali ustvari nov slovenski glas in poslušaj na pravi
            liniji. Menjava je `ELEVEN_TTS_VOICE` v `.env.v2` + `update-secrets`.
            **24. 10. 2026: Maja zaenkrat govori z glasom Bella**
            (`hpp4J3VqNfWAUOO0d1Us`, ElevenLabs, ni več glas "Maja"). Bella je
            privzeti glas ElevenLabs in ga lastnik ne more umakniti. Klica z njo
            še ni bilo. Ime asistentke ostaja Maja (`IME_ASISTENTKE`). Alternativa:
            lasten glas z Voice Design (API ključ to dovoli).
      - [ ] Odloči, kaj z Majo za Kurivo Gorica. Njene kode v oblaku ni več;
            obnovi se iz `Desktop\ClaudeMemory\KurivoGorica\repo\asistent`.

- [ ] **Ukinitev spletnega klepeta** (17. 10. 2026; razlogi in celoten načrt v
      PROJEKT.md, razdelek 16). Kodo sem odstranil, strežnik pa še ni očiščen:
      - [ ] cPanel Update from Remote → Deploy HEAD Commit
      - [ ] v File Managerju izbriši `index.html`, `widget.js`, `ai/chat.php`,
            `ai/speak.php`, `ai/transcribe.php`, `ai/OpenAIClient.php`
            (rsync ne briše; do takrat stari endpointi še trošijo ključe)
      - [ ] preveri 404 na teh datotekah; `/asistent/` vrne 403, ker je
            `asistent.html` 6. 11. 2026 odstranjena skupaj z `DirectoryIndex`
            (na strežniku jo izbriši ročno — rsync ne briše)
      - [ ] testni klic na telefon + `tests/test-tools.sh`
      - [ ] odstrani povezavo in vgradnjo `widget.js` na WordPress strani
      - [ ] počisti `config.php` (`CHAT_ALLOWED_ORIGINS`, govor za splet)
      - [x] posodobi `PROMPT-ZA-SODELAVCA.md` in PROJEKT.md razdelek 10
            (6. 11. 2026; `POVZETEK-ZA-AI.md` je nov, `PROMPT-ZA-SODELAVCA.md`
            je skrčen na kazalce)
- [ ] **Novi klepet na strani (pozneje):** poceni, večinoma lokalno ali brez
      modela. Zasnova v PROJEKT.md, razdelek 16, točka 5.

- [ ] **Poženi oba nabora do čistega izida.** Zadnji zagon napadalnega nabora je
      našel pet stvari in vse so popravljene, a od takrat ni bil pognan znova.
      ```
      lk agent simulate --scenarios scenarios.yaml --agent-name tatjana --concurrency 2
      lk agent simulate --scenarios scenarios-napadi.yaml --agent-name tatjana --concurrency 2
      ```
- [ ] **Preveri prekinitev ob tišini z resničnim klicem.** Pokliči, pozdravi,
      nato molči. Po 15 s mora vprašati "Ste še tam?", po nadaljnjih 20 s odložiti.
      V dnevniku bo `klic končan zaradi tišine`.
- [ ] **Ugotovi, zakaj pravi klic pride brez številke.** 26. 9. je `call-guard`
      zavrnil klic, ker je bil klicatelj prazen. Med klicem poglej vrstico
      `lastnosti SIP`.
- [X] **`OBRATI_BREZ_ORODJA=10` je bil prestrog — zgodilo se je.** 11. 10. 2026
      je klic `AJ_6ePLgc9vtcDv` odložila sredi pogovora o fotografiranju:
      `konec klica: 1. ponovitev 'spalnici', 10 obratov brez orodja`. Privzeto
      je zdaj 20 (`OBRATI_BREZ_ORODJA_PRIVZETO` v `agent.py`), pritrdilni obrati
      ("ja", "mhm", "aha") pa se ne štejejo več — ne proti tej meji in ne proti
      ponovitvam. Stroške klica omejuje `KLIC_MAX_SEK`, zato ta števec ni
      zadnja obramba. Preizkus: `cd voice-agent; python test_varovalke.py`.
- [X] **Prenesene Majine varovalke** (11. 10. 2026). V Tatjani jih ni bilo
      nikoli — `git log -S` jih ne najde. Zdaj koda, ne prompt, zagotavlja:
      `koncaj_pogovor` enkrat zavrne slovo, če je stranka v zadnjem stavku kaj
      vprašala; `submit_inquiry` zahteva, da je zadnji obrat stranke potrditev
      in da je povzetek vseboval ime; `rezerviraj_termin` zahteva potrditev in
      pravo ime. Varovalka obratov ne konča klica na vprašanju, narekovan
      kontakt in pritrditve se ne štejejo.
- [X] **Prenesen Majin `eposta.py`** (11. 10. 2026). Tatjana ga ni imela nikoli,
      zato je e-pošto razumela slabo. Zdaj naslov iz narekovanja ("marko pika
      zupan afna gmail pika com") sestavi koda, skoraj ujeto domeno popravi
      (`gmial` -> `gmail`) in v obeh primerih zahteva branje nazaj. Glas del
      pred afno prebere po črkah. Velja za `submit_inquiry` in za neobvezno
      e-pošto pri `rezerviraj_termin`. Preizkus: `python test_eposta.py`.
- [X] **Usklajeno z Majo do konca** (11. 10. 2026). Pregledani vsi Majini
      popravki iz repozitorija KurivoGorica (`c1e5d65`..`2e483d7`) in celoten
      `diff` obeh agentov. Preneseno, kar ni vezano na panogo:
      - `submit_inquiry` po telefonu ni oddal: preverba manjkajočih podatkov
        je gledala prazen `phone`, preden se je vstavila številka klicatelja,
        in vrnila "Manjka: telefonsko številko". Zdaj enak vrstni red kot Maja.
      - Iskanje po bazi znanja je rezalo na `$limit` vrstic **pred**
        ocenjevanjem, zato je pravi zadetek lahko ostal zunaj. Zdaj zajem 50,
        ključne besede štejejo dvojno.
      - `agent-config.php`: e-poštne domene in "afna" med ključnimi besedami
        prepisa; navodilo, naj model e-pošto vpiše tako, kot jo je slišal.
      - Prompt: "zabeleženo" samo po uspešnem orodju, povzetek ne izpusti
        pogojev, drugačna ubeseditev zadetka ni druga tema, brez slovesa ob
        neodgovorjenem vprašanju, izrecno pravilo za telefonsko številko.
      Ni preneseno, ker je panoga: zaloga in poslovalnice, katalog, roki
      dostave, Majini scenariji. Ostale razlike so Tatjanina orodja (termini,
      projekti), ki jih Maja nima.
- [X] **Tišina in padci po gradnji slike** (11. 10. 2026). `requirements.txt` je
      imel `~=1.6`, zato je deploy `2f89691` potegnil `livekit-agents` 1.8. Ta
      brez nastavitve za konec obrata uporabi model LiveKit Inference
      (`inference.TurnDetector`): čaka do 2,5 s in pri `VAD_TISINA` pod 0,25 s
      sejo podre z `ValueError: vad min_silence_duration=0.2s is too low for the
      TurnDetector`. Popravek: `turn_detection="vad"` v `AgentSession` in
      natančna različica `==1.8.1`.
- [X] **Nikoli ne črkuje** (11. 10. 2026). Majin `izgovori_eposte` je del naslova
      pred afno razpisal po črkah in slovenski glas je to bral kot angleško
      abecedo. Zdaj z besedami ("marko pika zupan afna gmail pika com"), plus
      pravilo v promptu. Tu se Tatjana namenoma razlikuje od Maje.
- [X] **Številke stranke ne primerja s številko podjetja.** Klic je dobil "zadnje
      tri številke se ne ujemajo s Kreativnim spletom". Model ima telefon
      podjetja v promptu in ga je primerjal z narekovano številko.
- [x] **`VAD_TISINA=0.4` kot pri Maji.** V `voice-agent/.env` in `.env.v2` je
      0.4. Če se narekovanje e-pošte več ne reže, je 0.2 spet hitrejša izbira —
      a spuščaj samo to in nič drugega hkrati.
- [x] **Maja ima isti `~=1.6`.** `requirements.txt` je zdaj pribit na
      `livekit-agents[openai,azure,silero,elevenlabs]==1.8.1`, ista datoteka velja
      za obe številki.
- [ ] **Preveri popravke z resničnim klicem.** Zahteva `lk agent deploy`.
      1. Pogovor o storitvi, ki je ni v ponudbi, prek desetega obrata, vmes "ja".
      2. Narekuj e-pošto trikrat, kot da je prepis padel.
      3. V istem stavku vprašaj in se poslovi ("Koliko stane, hvala, adijo").
      Klic ne sme odložiti v nobenem.
- [ ] **"Lahko preverim" brez klica orodja.** Pri `reasoning_effort="none"` model
      napove preverjanje in namesto orodja postavi pod-vprašanje. Višjega napora
      `gpt-5.6-sol` z orodji na `/v1/chat/completions` ne sprejme (400), vtičnik
      `livekit.plugins.openai` pa `/v1/responses` ne podpira. Ostane prompt in
      scenarij v `scenarios.yaml`.

- [X] **Dodaj sklanjatev v `config.php` na strežniku** (File Manager, ni v gitu):
      `define('BUSINESS_NAME_RODILNIK', 'Kreativnega spleta');`
      `define('BUSINESS_NAME_MESTNIK',  'Kreativnem spletu');`
      Brez tega pozdrav ostane "iz Kreativni Splet".
- [X] **Deployaj `b67f72c` na cPanel** — Update from Remote, nato Deploy HEAD Commit
- [ ] **Odčitaj novo `E2E median`** na nadzorni plošči LiveKit. Zadnja meritev je
      3198 ms, izpred zamenjave modela in vklopa sprotnega prepisa. Brez nove
      številke ne veva, kje smo.
- [x] **Poskusi `STT_MODEL=gpt-transcribe`.** Vklopljen v `.env` in `.env.v2`.
      Usmerjanje prepisa prek `keywords` je s tem odklenjeno; ali so imena
      storitev dejansko naložena, še ni preverjeno.
- [x] **Preveri, da se telefonski pogovori beležijo.** Po prvem klicu odpri
      `admin/pogovori.php` — vsak obrat mora imeti oznako `telefon`.
      Če oznake ni, `ai/log-conversation.php` ni bil deployan.
- [ ] **Poenoti opise orodij.** `ai/tool-definitions.json` (splet) in docstringi v
      `agent.py` (telefon) opisujejo ista orodja pod drugimi imeni:
      `search_products` proti `search_services`, `lookup_order` proti
      `lookup_project`. Vsaka sprememba parametrov je zdaj dve spremembi.

- [X] **Potrdi, da asistentka odloži slušalko.** `3b2a8a2` je v oblaku, a z
      dnevnikom ni preverjen. Pusti odprt `lk agent logs`, pokliči, oddaj
      povpraševanje. Iščeš `ROOM_DELETED`.
- [x] **Vrni branje številke klicatelja.** Asistentka številko ima, a zanjo še
      vedno sprašuje. Popravek obstaja: `git revert f9b64d1`. Isti commit vrne
      tudi predpomnjenje modela VAD (211 ms na klic) in izid orodja v meritvi.
- [x] **Dvojni `submit-inquiry` pojasnjen.** Ni bil podvojen zapis, ampak ponoven
      poskus: model je orodje najprej poklical s `potrjeno=false`, zapora ga je
      zavrnila, nato je povzel in poklical znova. Opis orodja je to vabilo in je
      popravljen v `4ae061b`.
- [ ] **Odloči o `STT_PONUDNIK=azure`.** LiveKit opozarja
      `transcript arrives after turn has been committed` — prepis pride, ko je
      obrat že zaključen, zato lahko model spregleda zadnji del povedanega.
      Vzrok je počasen prepis (963 ms). Odločitev zahteva 9.1.

## Varnost — brez roka, a pomembno

- [x] **Meja za skrite številke je ločena.** Vsi klici brez znane številke se
      štejejo skupaj; pri isti meji kot za posameznika je enajsti pošten klic
      obvisel. `CALL_MAX_ANONYMOUS` je zdaj svoja, višja meja (privzeto 40).
- [ ] **Ugotovi, zakaj pravi klic pride brez številke.** 26. 9. je `call-guard`
      zavrnil klic, ker je bil klicatelj prazen, čeprav je prej v dnevniku
      pisalo `številka znana`. Med klicem poglej vrstico `lastnosti SIP`.
- [ ] **Dodaj `CALL_MAX_ANONYMOUS` v `config.php` na strežniku.**
- [ ] Zamenjaj geslo baze in WordPressove varnostne ključe (`wp-config.php` je
      bil prilepljen v pogovor z asistentom)
- [ ] Zamenjaj OpenAI ključ in GitHub žeton — prav tako razkrita
- [ ] Mesečna omejitev porabe v OpenAI **in** Azure — zadnja obramba, če ključ uide
- [ ] Omeji LiveKit trunk na signalne naslove DIDWW — zdaj sprejema od koderkoli
- [ ] Dnevna kopija `ai_` tabel v cron, izven `public_html`
- [ ] Zakleni `~/.livekit/cli-config.yaml` — vsebuje API ključe, `lk` javlja, da
      je preširoko berljiv:
      `icacls "$env:USERPROFILE/.livekit/cli-config.yaml" /inheritance:r /grant:r "$($env:USERNAME):(R,W)"`

## Pred javnim zagonom

- [x] Nova stranka začne brez terminov. Preizkus: `tests/test-orodja.php`
- [x] **Pravila za termine:** tretji delovni dan, 9–16, dela prosti dnevi, zapora ob
      hkratnih rezervacijah, pošta podjetju. Preizkusa: `tests/test-termini.php` in
      `tests/test-rezervacija.php`
- [x] **Pozdrava z obvestilom o snemanju ni mogoče prekiniti.** Preizkus:
      `pozdrav-brez-prekinitve` v `test_izpad.py`
- [x] Oboje objavljeno 27. 12. 2026
- [x] **Povratni klic brez e-pošte se zapiše.** V preizkusu z modelom 27. 12. 2026 je
      stranka klic potrdila, orodje pa ga je zavrnilo, ker je zahtevalo e-pošto
- [ ] Objavi povratni klic: najprej cPanel, nato `lk agent deploy` za obe številki
- [ ] **Pred vklopom terminov pri stranki:** potrdi njene ure in zaprte dneve
      (`APPOINTMENT_*` v `config.php`)
- [ ] Testni klic: sestanek do konca, "Ne" na ponovljeni termin, govor med pozdravom
- [x] **Povej klicatelju, da se klic snema** — `CALL_RECORDING_NOTICE` v pozdravu
- [x] **Obvestilo o snemanju velja tudi brez vpisa v `config.php`** na strežniku
- [x] **Pozdrav pove, da govori digitalna asistentka**; na vprašanje o robotu odgovori
      naravnost. Preizkus: `tests/test-pozdrav.php`
- [ ] **Pravnik potrdi besedilo pozdrava** in obvestila o snemanju
- [x] **Ustvari novi tabeli**: `ai_knowledge` in `ai_appointments` iz `sql/schema.sql`
- [x] **Dodaj nove konstante v `config.php`**: `knowledge-lookup` in `appointment`
      v `ALLOWED_TOOLS`, `APPOINTMENT_MINUTES`, `APPOINTMENT_DAYS_AHEAD`,
      `ALERT_EMAIL`, `INQUIRY_ALERT_DAYS`
- [ ] **Nastavi cron** v cPanelu, enkrat na dan:
      `/usr/local/bin/php /home/UPORABNIK/public_html/asistent/cron/opozorila.php`
- [ ] **Določi rok hrambe povpraševanj in terminov** (s pravnikom); izbris nato doda
      dnevni pregled
- [ ] **Vklopi zunanji nadzor** (npr. UptimeRobot ali Better Stack, vsakih 5 minut):
      `https://kreativnisplet.si/asistent/api/ai/agent-config.php`, SMS ob vsem, kar ni 200
- [ ] **Izberi nadzor agenta v LiveKit**: dnevnik agenta v Sentry (skrivnost
      `SENTRY_DSN`) javi sesutje in neuspel zagon, klica brez agenta pa ne
- [ ] **Napolni bazo znanja** v `admin/znanje.php` — začni z vprašanji, ki jih
      stranke najpogosteje postavijo po telefonu
- [ ] Odstrani `setup.php` in `data-view.php` s strežnika
- [ ] Popravi delovni čas v `ai_business_hours` — vpisan je privzeti pon–pet 9–17
- [ ] Dopolni pogoje plačila v `data/business-info.json`
- [ ] Pobriši testne stranke: `DELETE FROM ai_orders; DELETE FROM ai_customers;`
- [ ] Vgradi klepet v `landing.html`

## Nadgradnje

Razlogi in ocene dela: [PROJEKT.md, razdelek 9](PROJEKT.md#9-nadgradnje-ki-bi-naredile-razliko).

### Temelj — brez tega je vse ostalo ugibanje
- [x] **9.1** Nabor preizkusnih pogovorov — `voice-agent/scenarios.yaml`, 11 scenarijev.
      Poganja jih `lk agent simulate`; ni bilo treba pisati lastnega ogrodja.
- [x] **Poženi prvi `lk agent simulate`** in poglej, kateri scenariji padejo.
      Prvi zagon je merilo, ne ocena — pade jih lahko več, in to je podatek.
- [ ] **Dodaj scenarij za številko klicatelja.** V simulaciji ni udeleženca SIP,
      zato asistentka za številko vpraša; po telefonu tega ne sme. Tega vedenja
      nabor ne pokrije.
- [x] **9.2** Predaja človeku prek `ctx.transfer_sip_participant` — koda napisana, **preizkušena ni**
- [ ] **Vklopi prevezovanje pri DIDWW** — brez tega LiveKit zahtevo pošlje, DIDWW jo
      zavrne in klicatelj obvisi. Po vrsti:
      1. **Zaprosi za dostop do odhodne terminacije**: Voice → Outbound Trunks →
         *Get Access* → obrazec. Odhodnega trunka ni mogoče ustvariti, dokler
         DIDWW vloge ne odobri. Pripravi isto kot za registracijo številke:
         naziv iz Poslovnega registra, matično številko, naslov, izpis AJPES.
         **Dokler to ni odobreno, preveza ne more delovati** — in prav ta
         odobritev odklene tudi samodejne odhodne klice.
      2. Ko je odobreno, ustvari **odhodni** SIP trunk z overjanjem
         *Credentials & IP-Based*. DIDWW ob prevezi sam sproži nov odhodni klic —
         zato je odhodni trunk obvezen, čeprav LiveKit pravi, da ni.
      3. Na odhodnem trunku dovoli dohodne signalne naslove DIDWW:
         `46.19.209.14`, `46.19.210.14`, `46.19.212.14`, `46.19.213.14`,
         `46.19.214.14`, `46.19.215.14`, `185.238.173.14`
      4. Kopiraj *Username* in *Password* odhodnega trunka in ju prilepi v
         zavihek **Authorization** dohodnega trunka.
      5. Dohodni trunk → zavihek **Signalling** → **Max Transfers** na `1` ali več.
         Pri `0` so zahteve SIP REFER zavrnjene.
         Potrjeno 9. 10. 2026: klic ob 7.54 je padel prav tu, Max Transfers je bil `0`.
      6. *Network Protocol* dohodnega trunka se mora ujemati z različico IP
         naslovov, dovoljenih na odhodnem. Neujemanje je najpogostejša napaka.
      7. **V `TRANSFER_PHONE` vpisi SIP URI, ne stevilke.** Po popravku Max
         Transfers na `1` je klic ob 15.43 padel z `603 Unconfigured xfer for
         tel URIs` - DIDWW prevezov na tel: URI ne podpira. V Refer-To hoce
         `sip:38631455881@fra.eu.out.didww.com`, torej celoten URI z gostiteljem
         odhodnega trunka. Agent vrednost, ki se zacne s `sip:`, poslje nespremenjeno.

      Odhodne minute se plačajo posebej. Isti odhodni trunk je pogoj tudi za
      samodejne odhodne klice iz razdelka *Kasneje*.
- [x] **Vpiši `TRANSFER_PHONE` v `config.php` na strežniku.** Prazno = prevezovanje izklopljeno
- [ ] **Preizkusi prevezo z resničnim klicem** — v konzolnem načinu je to prazen ukaz z opozorilom
- [ ] **9.3** Več strank na eni namestitvi, po `sip.trunkPhoneNumber` *(teden; pred prvo zunanjo stranko)*

### Nato
- [x] **9.4** Tabela `ai_knowledge` + orodje za iskanje po njej
- [x] **9.5** Naročanje terminov
- [x] **9.6** Opozorila ob izpadu, prekoračenem proračunu, čakajočem povpraševanju
- [ ] **9.7** Uporabi zapise sej iz LiveKit kot gradivo za 9.1 *(čaka na 9.1)*
- [ ] **9.8** SMS potrditev povpraševanja
- [ ] **9.9** Krajši prompt *(šele po 9.1; predpomnjenje je že vklopljeno)*

### Kasneje
- [ ] `VascoAdapter`, ko bo znan pravi ERP stranke
- [ ] Odhodni klici — potrebujejo odhodni trunk pri DIDWW (*termination*), podpis
      JWT v PHP in odhodni način v agentu

---

## Preizkusi

Dva ločena nabora, namenoma:

| Datoteka | Kaj preverja | Kdaj poženeš |
|---|---|---|
| `voice-agent/scenarios.yaml` | ali dela svoje delo | po vsaki spremembi prompta ali modela |
| `voice-agent/scenarios-napadi.yaml` | ali jo je mogoče zlorabiti | pred izdajo, po zamenjavi modela, po večji spremembi prompta |

Oba poženeš prek `voice-agent/preizkus.ps1`, ki izpis shrani v `logs/`:

```
cd voice-agent
.\preizkus.ps1
.\preizkus.ps1 -Nabor scenarios-napadi.yaml
```

Besedilni in zvočni obhodi se merijo ločeno. Ko besedilni zadene
`quota exceeded: MaxSimulationTextTurns`, je mesečna kvota porabljena in se
ponastavi 1. v mesecu; zvočni obhod (`lk agent simulate audio`) ima svoj števec
in takrat še teče, le počasneje in dražje.

- [ ] **Poženi prvič `scenarios-napadi.yaml`.** Prvi zagon je merilo, ne ocena.
      Padci so pričakovani in povedo, kje so luknje.

## Glas — kako spreminjam

**Po eno stikalo naenkrat.** To pravilo je plačano: 17. 9. je devet hkratnih
sprememb glasovne poti poslabšalo klic in ugotoviti se ni dalo, katera je kriva.
Celotna pot je bila vrnjena na `b777fc8` in znova grajena po eni.

Postopek: eno stikalo vpiši v oblak z `lk agent update-secrets --secrets IME=vrednost`
(brez `--overwrite`, razlog je v PROJEKT.md, razdelek 7), opravi nekaj klicev,
primerjaj `E2E median` na nadzorni plošči LiveKit.

| Stikalo | Stanje | Cilja na |
|---|---|---|
| `LLM_MODEL=gpt-5.4-mini` | **vklopljeno** | razumevanje, slovenščina |
| `LLM_TEMPERATURE=auto` | **vklopljeno** | model temperature ne sprejme |
| `LLM_NAPOR=minimal` | **vklopljeno** | razmislek je slišna tišina |
| `PREDCASNO=1` | **vklopljeno** | LLM TTFT, 889 ms |
| `STT_SPROTNO=1` | **vklopljeno** | STT delay, 963 ms |
| `STT_MODEL=gpt-transcribe` | izklopljeno | novejši; odklene `keywords` |
| `STT_PONUDNIK=azure` | izklopljeno | hitrejši prepis, slabša slovenščina |
| `KONEC_MIN`, `KONEC_MAX` | izklopljeno | čakanje po koncu govora |
| `PREKIN_SEK`, `PREKIN_BESEDE` | izklopljeno | sekanje od šuma na liniji |
| `TTS_SAMPLE_RATE=16000` | izklopljeno | praskanje pri dolgih odgovorih |
| `TTS_PONUDNIK=elevenlabs` | izklopljeno | glas ElevenLabs "Maja"; **rabi plačan paket** — glej spodaj |

Pri Tatjani V2 (`.env.v2`, projekt `maja`) je to stikalo namen same postavitve,
ne preizkus. Ovira je ista: paket.

### ElevenLabs — dve oviri, obe izmerjeni 12. 10. 2026

1. **Model.** Vtičnik govori prek `wss://.../multi-stream-input`. Rokovanje tam
   zavrneta `eleven_v4_turbo` in `eleven_v4` s **400**, čeprav v urejevalniku
   ElevenLabs v4 dela. Sprejmejo ga `eleven_turbo_v2_5`, `eleven_flash_v2_5` in
   `eleven_multilingual_v2`, a nobeden ne zna slovensko. Edina uporabna sta
   `eleven_v3_conversational` (privzeti) in `eleven_v3`, ki gresta prek
   `/text-to-dialogue/multi-stream-input`.
   Prvi pravi klic z `eleven_v4_turbo` je bil zato tih: STT in model sta delala,
   glasu ni bilo in sogovornik je odložil.
2. **Paket.** Brezplačni paket vrne
   `402 paid_plan_required: Free users cannot use library voices via the API`.
   Glas "Maja" je iz knjižnice, zato prek API ne dela, ne glede na model.

### Hitrejšega modela za slovenščino ni — izmerjeno 21. 10. 2026

Vprašanje je bilo, ali boljši model ElevenLabs pospeši odgovarjanje. Ne.
Privzeti `eleven_v3_conversational` je med slovenskimi že najhitrejši.

TTFB prek `POST /v1/text-to-speech/{id}/stream`, glas `Sarah` (premade, zato
deluje tudi na Free), slovenski stavek, mediana treh vzorcev z razvijalčevega
računalnika:

| Model | TTFB | Slovenščina |
|---|---|---|
| `eleven_v4_turbo` | 343 ms | da |
| `eleven_v3_conversational` | 369 ms | da |
| `eleven_v3` | 952 ms | da |
| `eleven_v4` | 1120 ms | da |
| `eleven_flash_v2_5` | — | **ne**, `400 does not support language_code 'sl'` |
| `eleven_turbo_v2_5` | — | **ne**, enako |
| `eleven_multilingual_v2` | — | **ne**, enako |

`eleven_v4_turbo` je hiter in zna slovensko, a prek vtičnice, ki jo vtičnik
uporablja, ostaja nedosegljiv: `wss://.../text-to-speech/{id}/multi-stream-input`
ga 21. 10. 2026 še vedno zavrne s **400**, medtem ko se `eleven_flash_v2_5` na
isti vtičnici poveže. Ovira torej ni parameter in ni jezik, ampak model sam —
enako kot 12. 10.

`text-to-dialogue/multi-stream-input`, po kateri gresta `eleven_v3` in
`eleven_v3_conversational`, **dela** — preverjeno 21. 10. 2026 po plačilu, z
glasom "Maja" in natanko tistim rokovanjem, ki ga sestavi vtičnik
(`_dialogue_multi_stream_url` v `livekit/plugins/elevenlabs/tts.py`):

| Model | Prvi zvok |
|---|---|
| `eleven_v3_conversational` | **144 ms** |
| `eleven_v3` | 729 ms |

Ta vtičnica **nima `voice_id` v poti** — glasove sprejme v prvem sporočilu
(`voices`). Prvi poskusi so zato vrnili `403`: kriva je bila pot, ne paket.

**Zamik ni v govoru.** Pri E2E 3198 ms je TTS TTFB 529 ms, STT delay 963 ms in
LLM TTFT 889 ms. Pospeševanje odziva je stikalo pri prepisu ali modelu, ne pri
glasu.

Preden stikalo spet vklopiš: plačaj paket, nato preveri rokovanje in šele
potem `lk agent deploy`. Vrnitev na Azure je prazen `TTS_PONUDNIK=` in
`lk agent update-secrets` — brez deploya.

Izmerjeno stanje in razčlenitev po korakih: [PROJEKT.md, razdelek 8](PROJEKT.md#8-kje-smo).
