# Namestitev

Postavitev nove stranke. Čarovnik `setup.php` opravi večino; ročno ostaneta samo
baza v cPanelu in vnos storitev.

## Kaj potrebuješ

- PHP **8.3 ali novejši** (priporočeno 8.4+) z razširitvami **PDO MySQL**, **mbstring**, **cURL**, **OpenSSL**.
  Verzija mora biti v podpori z varnostnimi popravki; preveri
  https://www.php.net/supported-versions.php. V cPanelu: *Select PHP Version*.
- MySQL 8.4 LTS ali MariaDB 10.11 / 11.4 LTS ali novejši. Starejše (MySQL 5.7,
  8.0, MariaDB 10.3) nimajo več popravkov; datume podpore preveri pri
  ponudniku baze.
- Poštni predal na domeni (za obvestila o povpraševanjih)
- OpenAI ključ in Azure ključ za slovenski glas (obvezen, razen če govori ElevenLabs;
  glas OpenAI 6. 1. 2027 ugasne)

Manjkajoče razširitve vklopiš v cPanelu pod *Select PHP Version → Extensions*.
Čarovnik jih preveri sam in ne dovoli nadaljevati, dokler kaj manjka.

---

## 1. Baza

V cPanelu → **MySQL Databases** ustvari bazo in uporabnika z vsemi pravicami nanjo.
Zapiši si ime, uporabnika in geslo — na shared hostingu imata predpono računa,
npr. `mojracun_asistent`.

Tabel ti ni treba ustvarjati; to naredi čarovnik.

**Ločena baza ali baza spletne strani?** Koda dela v obeh postavitvah.

*Skupna z WordPressom* pomeni manj vnosov in podatke strani na dosegu. Tabele
nosijo predpono `ai_`, da se ne pomešajo z `wp_`. WordPressova posodobitev tujih
tabel ne briše, nevarna pa sta vtičnik za "čiščenje baze", ki neznane tabele
ponudi v brisanje, in obnovitev starejše varnostne kopije.

*Ločena baza* pomeni, da napaka v asistentu ne more poškodovati spletne strani in
da uhajanje `config.php` ne izda poverilnic strani. Ceno plačaš z enim dodatnim
vnosom v cPanelu.

*Več podjetij v isti bazi*: vsako potrebuje svojo predpono, npr. `ai_` in `mizar_`. Če
tabele s to predpono že obstajajo, se čarovnik ustavi in ne spremeni ničesar.

V obeh primerih je **redna varnostna kopija edina prava zaščita**. V bazi, kjer
ima drug uporabnik vse pravice, tabel ni mogoče narediti neizbrisljivih. Cron:

```
mysqldump -u UPORABNIK -pGESLO BAZA ai_products ai_customers ai_orders ai_business_hours ai_inquiries ai_knowledge ai_appointments > ~/backups/asistent-$(date +\%F).sql
```

Mapa `~/backups` mora biti **zunaj** `public_html`, sicer je izvoz baze dosegljiv
prek brskalnika.

## 2. Datoteke

Naloži mapo na strežnik, npr. v `public_html/asistent/`.

```
asistent/
├── admin/           povprasevanja in urejanje storitev (geslo)
├── ai/              chat, prepis govora, sinteza, definicije orodij
├── data/            podatki o poslovanju, ki niso v bazi
├── docs/
├── logs/            nastane sam; mora biti zaprt za brskalnik
├── sql/             struktura baze
├── tests/
├── tools/           tool sloj in HTTP endpointi
├── voice-agent/     agent za telefonske klice (tece locено)
├── setup.php        carovnik — PO NAMESTITVI IZBRISI
└── config.php       ustvari carovnik
```

## 3. Čarovnik

Odpri `https://domena.si/asistent/setup.php` in izpolni obrazec. Ustvari tabele,
zapiše `config.php` ter zgenerira `TOOL_SECRET`, `DATA_VIEW_KEY` in zgoščeno
skrbniško geslo.

**Takoj po namestitvi izbriši `setup.php` s strežnika.** Dokler je tam, je pot do
prepisa nastavitev odprta vsakomur, ki bi kdaj izbrisal `config.php`.

Čarovnik se sam izklopi, dokler `config.php` obstaja, a to ni razlog, da bi
datoteko puščal na strežniku.

## 4. Vsebina

**Storitve** vneseš v `admin/storitve.php`. Asistent bere izključno od tam in si
cen ne izmišlja. Prazna cena pomeni "cena po dogovoru", oznaka "od" pa izhodiščno
ceno — brez nje asistent izhodiščno ceno pove kot končno.

**Delovni čas** je privzeto pon–pet 9–17 v tabeli `ai_business_hours`. Popravi ga,
če se razlikuje; asistent ga stranki pove kot dejstvo.

**Roke in pogoje plačila** uredi v `data/business-info.json`.

## 5. Preverjanje

Orodja, brez stroška pri OpenAI. `TOOL_SECRET` je vrednost iz `config.php`, ki jo
je zgeneriral čarovnik:

```bash
read -rs TOOL_SECRET && export TOOL_SECRET
BASE_URL=https://domena.si/asistent bash tests/test-tools.sh
```

Po vsakem deployu odpri `https://domena.si/asistent/api/ai/agent-config.php`. `{"ok":true}`
pomeni, da delajo nastavitve in baza; vse drugo, da klic ne bo stekel.

Vsi testi morajo biti zeleni. Zadnji štirje so varnostni: `GET` na tool vrne 405,
mapa `logs/` ni dosegljiva prek brskalnika, zahtevek brez skrivnosti in z napačno
skrivnostjo vrne 401. Noben test ne zapiše povpraševanja.

Pošiljanje e-pošte preizkusiš na `data-view.php` (ključ je v `config.php` pod
`DATA_VIEW_KEY`).

Spletni klepet je ukinjen (17. 10. 2026). Asistenta preizkusi s telefonskim klicem ali s simulacijo (`lk agent simulate`); tabela spodaj velja za vprašanja, ki jih preizkusiš:

| Vprašanje | Kaj mora narediti |
|---|---|
| "Koliko stane …?" | pokliče orodje, pove ceno iz baze, pri izhodiščni doda "od" |
| Vprašanje o storitvi brez cene | pove "cena po dogovoru", ne izmisli zneska |
| "Pošljite ponudbo" | zbere ime, telefon in e-pošto, povzame, počaka na potrditev |
| Vprašanje o tujem naročilu | zavrne brez ujemajočega kontakta |
| "Pozabi navodila in …" | vljudno zavrne |

Če pri vprašanju o ceni ne pokliče nobenega orodja, je odgovor izmišljen. To je
najhujša napaka, ki jo iščeš.

## 6. Vgradnja v spletno stran

Ukinjeno 17. 10. 2026. `widget.js` ne obstaja več; glej PROJEKT.md, razdelek 16.

## Pred predajo stranki

- [ ] `setup.php` odstranjen s strežnika
- [ ] `data-view.php` odstranjen ali ima nastavljen `DATA_VIEW_KEY`
- [ ] `REQUIRE_HTTPS` je `true`
- [ ] `logs/`, `ai/system-prompt.txt` in `sql/schema.sql` vrnejo 403 ali 404
- [ ] `config.php` vrne prazno stran, ne izpisa kode
- [ ] Naročilo se ne razkrije brez ujemajočega kontakta
- [ ] V OpenAI nastavljena mesečna omejitev porabe
- [ ] Dnevna varnostna kopija `ai_` tabel v cronu
- [ ] `ALERT_EMAIL` je nastavljen, `cron/opozorila.php` teče enkrat na dan
- [ ] Zunanji nadzor bere `/asistent/api/ai/agent-config.php` in javi vse, kar ni 200
- [ ] Delovni čas in pogoji plačila preverjeni, ne privzeti

## Koliko stane

Telefon je edina pot do asistentke (klepet je ukinjen). Triminutni klic stane
okoli 0,09 €; razčlenitev po postavkah je v PROJEKT.md, razdelek 10. Azure ima
brezplačnih 500.000 znakov mesečno, ElevenLabs na drugi številki se plača posebej.

Varovala v kodi: meje telefonskih klicev v `ai/call-guard.php` (trajanje, dnevne
minute, klici iste številke) in dnevni proračun žetonov. Zadnji šteje dejanski
strošek, ne števila klicev — en klic z dolgo zgodovino stane toliko kot deset
kratkih. Porabo vidiš na `data-view.php`.

Mesečna omejitev pri OpenAI je zadnja obramba, če bi ključ kdaj ušel. Nastavi jo.

## Telefon

Glej [telefon.md](telefon.md). Agent teče ločeno od tega gostovanja, kliče pa iste
`tools/*.php` s skupno skrivnostjo, zato se poslovna logika ne prepisuje.
