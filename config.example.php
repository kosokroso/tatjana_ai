<?php
/**
 * Predloga konfiguracije.
 *
 * Kopiraj v config.php in vpiši prave vrednosti:
 *     cp config.example.php config.php
 *
 * config.php NIKOLI ne gre v git (glej .gitignore) — vsebuje gesla in API ključ.
 */

// ---------------------------------------------------------------
// Časovni pas — shared hosting pogosto teče v UTC, kar bi pokvarilo
// izračun "ali je zdaj odprto" in datume dostave.
// ---------------------------------------------------------------
define('TIMEZONE', 'Europe/Ljubljana');

// ---------------------------------------------------------------
// Baza
// ---------------------------------------------------------------
define('DB_HOST', 'localhost');
define('DB_NAME', 'asistent_test');
define('DB_USER', 'root');
define('DB_PASS', '');
define('DB_CHARSET', 'utf8mb4');
// Predpona tabel asistenta. Kadar asistent deli bazo s spletno stranjo,
// locuje njegove tabele od WordPressovih (ai_inquiries proti wp_posts) in
// naredi ocitno, cigave so - pomembno, ker vticniki za ciscenje baze neznane
// tabele ponudijo v brisanje.
define('DB_PREFIX', 'ai_');


// ---------------------------------------------------------------
// Adapter — določa, od kod tooli berejo podatke.
// Zamenjaš samo to vrstico, ko preideš na drug ERP.
//   'DirectMySQLAdapter' — testna/produkcijska MySQL baza
//   'VascoAdapter'       — Vasco ERP (še ni implementiran)
// ---------------------------------------------------------------
define('ADAPTER', 'DirectMySQLAdapter');

// ---------------------------------------------------------------
// Tooli, ki so dovoljeni prek HTTP. Karkoli drugega vrne 404.
//
// 'appointment' (rezervacija sestankov) ni na seznamu: dodaj ga samo stranki, ki termine
// res potrebuje, in prej preveri ure APPOINTMENT_* spodaj. Brez njega asistentka željo
// po sestanku zapiše kot povpraševanje.
// ---------------------------------------------------------------
define('ALLOWED_TOOLS', ['product-lookup', 'order-lookup', 'business-info', 'submit-inquiry', 'knowledge-lookup']);

// ---------------------------------------------------------------
// Logging
// ---------------------------------------------------------------
define('LOG_DIR', __DIR__ . '/logs');
// Maskiraj telefonske številke in e-pošto v logih (GDPR). Izklopi samo
// začasno pri razhroščevanju, nikoli v produkciji.
define('LOG_MASK_PII', true);
// Koliko dni hraniti loge. Starejši se samodejno brišejo.
define('LOG_RETENTION_DAYS', 14);

// ---------------------------------------------------------------
// Omejitve na IP za spletni klepet. Klepet je ukinjen (17. 10. 2026); te
// vrednosti bere ai/guard.php, ki ga bo podedoval novi klepet.
// Orodja v tools/ omejitve na IP nimajo: brez TOOL_SECRET vrnejo 401.
// ---------------------------------------------------------------

// Vsak klic klepeta stane pri OpenAI.
define('CHAT_RATE_LIMIT_PER_MINUTE', 20);
// Dnevna omejitev na IP in skupna dnevna kapica za chat.
// Skupna kapica je trda zgornja meja stroška pri OpenAI: ko je dosezena,
// klepet za ta dan neha odgovarjati, ne glede na to, od kod klici prihajajo.
define('CHAT_RATE_LIMIT_PER_DAY', 100);
define('CHAT_MAX_PER_DAY_TOTAL', 500);

// Dnevni proracun zetonov pri OpenAI. Stetje zahtevkov denarnice ne varuje:
// en klic z dolgo zgodovino stane toliko kot deset kratkih. 0 = brez omejitve.
// Pri gpt-4o-mini je 200.000 zetonov priblizno nekaj deset centov na dan.
define('DAILY_TOKEN_BUDGET', 200000);


// ---------------------------------------------------------------
// Meje za telefonske klice.
//
// Telefon ne gre skozi CHAT_RATE_LIMIT in DAILY_TOKEN_BUDGET - to velja samo
// za klepet na strani. Ob vsakem klicu tecejo stevci LiveKit, OpenAI, Azure in
// ponudnika stevilke hkrati, zato je brez teh mej strop tvoja kartica.
//
// 0 pomeni brez omejitve. Vrednosti so zacetne; popravi jih, ko vidis, koliko
// klicev res prihaja.
// ---------------------------------------------------------------

// Najdaljsi posamezen klic. Asistentka pol minute prej opozori in nato zakljuci.
// Resnicno povprasevanje se opravi v treh do petih minutah.
define('CALL_MAX_SECONDS', 600);

// Skupno stevilo minut klicev na dan, cez vse klicatelje skupaj.
define('CALL_DAILY_MINUTES', 120);

// Koliko klicev sme opraviti ista stevilka na dan. Klici s skrito stevilko se
// stejejo skupaj pod eno oznako.
define('CALL_MAX_PER_CALLER', 10);

// Koliko klicev na dan sme opraviti skrita stevilka - vsi taki klici se stejejo
// skupaj, ker jih ni mogoce lociti. Zato lastna, visja meja: pri isti meji kot
// za posameznika enajsti posten klic s skrito stevilko obvisi.
define('CALL_MAX_ANONYMOUS', 40);


// ---------------------------------------------------------------
// Skupna skrivnost za telefonskega agenta, glava "X-Tool-Secret: <vrednost>".
// Brez nje tools/*.php, ai/agent-config.php, ai/call-guard.php in
// ai/log-conversation.php vrnejo 401. Isti niz gre v voice-agent/.env.
// Generiraj naključen niz, npr.: bin2hex(random_bytes(24))
// Prazno = vse to je zaprto in telefon ne dela.
// ---------------------------------------------------------------
define('TOOL_SECRET', '');

// ---------------------------------------------------------------
// Zahtevaj HTTPS. Na lokalnem razvoju false, na hostingu true.
// ---------------------------------------------------------------
define('REQUIRE_HTTPS', false);

// ---------------------------------------------------------------
// OpenAI — za chat sloj (/ai)
// ---------------------------------------------------------------
define('OPENAI_API_KEY', '');
// Model mora biti isti kot na telefonu (LLM_MODEL v voice-agent/.env), sicer
// asistentka na strani in po telefonu odgovarja drugace.
define('OPENAI_MODEL', 'gpt-5.6-sol');
define('OPENAI_TIMEOUT_SECONDS', 20);

// Raznolikost ubeseditve. 0,3 zveni kot posnetek, 0,6 kot pogovor.
// Visje od 0,8 ne priporocam - model zacne prosto ravnati s podatki.
// 'auto' pomeni, da temperature ne posljemo. Novejsi modeli je pogosto ne
// sprejmejo in klic pade. Isto velja v voice-agent/.env.
define('LLM_TEMPERATURE', 'auto');

// Koliko naj model razmislja pred odgovorom. Prazno = privzetek modela.
// Izmerjeno 11. 10. 2026: kadar so v zahtevi orodja, sprejmejo preizkuseni
// modeli samo 'none'; 'low' vrne 400 pri vseh. 'minimal' na gpt-5.6-* ni
// preizkusen, zato ga ne uporabljaj. Isto velja za voice-agent/.env.
define('LLM_NAPOR', 'none');

// ---------------------------------------------------------------
// Govor (glasovni asistent na index.html)
// Imena modelov se pri OpenAI spreminjajo - preveri jih, preden krivis kodo.
// ---------------------------------------------------------------
// gpt-transcribe je novejsi, cenejsi in edini (poleg gpt-live-transcribe), ki
// sprejme seznam keywords. Pri starejsem modelu seznam tiho izpade.
define('STT_MODEL', 'gpt-transcribe');
define('SPEECH_LANGUAGE', 'sl');

// Ponudnik sinteze govora. Azure ima prava slovenska glasova (sl-SI-PetraNeural,
// sl-SI-RokNeural), zato pravilno prebere stevila in cene, prek SSML pa telefonsko
// stevilko po stevkah. Glas OpenAI 6. 1. 2027 ugasne. Telefon uporablja Azure, zato
// mora tudi stran - drugace isti asistent na dveh mestih govori z dvema glasovoma.
define('TTS_PROVIDER', 'azure');

define('AZURE_SPEECH_KEY',    '');
define('AZURE_SPEECH_REGION', 'westeurope');
define('AZURE_TTS_VOICE',     'sl-SI-PetraNeural');   // ali sl-SI-RokNeural

define('SYSTEM_PROMPT_FILE',    __DIR__ . '/ai/system-prompt.txt');
define('TOOL_DEFINITIONS_FILE', __DIR__ . '/ai/tool-definitions.json');

// Koliko krogov tool callinga dovolimo v enem odgovoru, preden prekinemo.
define('MAX_TOOL_ROUNDS', 4);

// Dovoljeni izvori za chat endpoint (CORS), npr. ['https://primer.si'].
// Prazno = brez preverjanja izvora (razvojni način, glej ai/guard.php).
define('CHAT_ALLOWED_ORIGINS', []);

// ---------------------------------------------------------------
// Podatki o poslovanju, ki niso v bazi (območja dostave, načini plačila).
// Ureja jih lahko podjetje samo, brez posega v kodo.
// ---------------------------------------------------------------
define('BUSINESS_INFO_FILE', __DIR__ . '/data/business-info.json');

// ---------------------------------------------------------------
// Podatki podjetja — vstavijo se v sistemski prompt in v odgovore.
// Sistemski prompt (ai/system-prompt.txt) nima nikjer vpisanega imena
// podjetja; vse pride od tu, zato se ista koda uporabi za drugo stranko
// s spremembo teh vrstic.
// ---------------------------------------------------------------
// Ime, s katerim se asistent predstavi stranki.
define('ASSISTANT_NAME', 'Tatjana');

define('BUSINESS_NAME',  'Kreativni Splet');

// Sklanjatev imena podjetja. Slovenscine ni mogoce zanesljivo sklanjati iz
// imena - "Kreativni Splet" gre v "Kreativnega spleta", "Mizarstvo Novak" pa
// ostane "Mizarstva Novak". Zato oblike vpises rocno.
//
// Brez teh dveh vrstic asistent uporabi imenovalnik povsod in rece
// "iz Kreativni Splet", kar je prvo, kar sogovornik slisi in opazi.
//
// RODILNIK  - za "iz", "od", "do":   iz Kreativnega spleta
// MESTNIK   - za "pri", "v", "o":    pri Kreativnem spletu
define('BUSINESS_NAME_RODILNIK', 'Kreativnega spleta');
define('BUSINESS_NAME_MESTNIK',  'Kreativnem spletu');

// Stevilka, na katero asistent preveze klicatelja, ki zahteva cloveka.
// Prazno = prevezovanje izklopljeno; asistent takrat ponudi povratni klic.
//
// DIDWW prevezov na tel: URI ne podpira - vrne "603 Unconfigured xfer for tel
// URIs". Zato tu zapisi celoten SIP URI odhodnega trunka, na primer
// 'sip:38631455881@fra.eu.out.didww.com'. Gostitelja vzemi s svojega odhodnega
// trunka pri DIDWW; stevilka je v E.164 brez plusa.
//
// Navadno stevilko ('+38631455881') agent pretvori v tel: URI - to deluje le
// pri ponudniku, ki tel: sprejme. Pri DIDWW tak zapis pade.
//
// Preveze samo znotraj delovnega casa iz ai_business_hours. Zunaj njega bi
// klicatelj pristal na zvonjenju v prazni pisarni, kar je slabse od zabelezke.
//
// POZOR: prevezovanje mora biti vklopljeno tudi pri ponudniku SIP (DIDWW).
// Brez tega LiveKit zahtevo poslje, ponudnik pa jo zavrne.
define('TRANSFER_PHONE', '');

// Obvestilo o snemanju klica, dodano pozdravu na telefonu.
//
// LiveKit Cloud klic posname, kadar je v projektu vklopljen Agent observability
// (PROJEKT.md, razdelek 15). V EU snemanje brez obvestila ni dopustno, zato mora
// klicatelj to slisati, preden kaj pove.
//
// Prazno = brez obvestila. Snemanja to NE izklopi: agent ga ne nastavlja
// (session.start brez record), zato ga v tem primeru izklopi v nastavitvah
// projekta LiveKit.
define('CALL_RECORDING_NOTICE', 'Klic se snema zaradi kakovosti storitve.');
define('BUSINESS_PHONE', '+386 31 455 881');
define('BUSINESS_EMAIL', 'info@kreativnisplet.si');

// Ena do dve povedi: s čim se podjetje ukvarja in kje posluje.
define('BUSINESS_DESCRIPTION', 'Podjetje izdeluje spletne strani in spletne trgovine ter vodi oglase na druzbenih omrezjih, SEO optimizacijo, oblikovanje znamke in fotografiranje. Sedez je v Braniku na Goriskem, dela pa po vsej Sloveniji in za tuje narocnike.');

// ---------------------------------------------------------------
// Povpraševanja
// Zapis gre vedno v bazo (tabela inquiries). E-pošta je samo obvestilo:
// če pošiljanje ne uspe, povpraševanje ostane shranjeno.
// Pusti prazno, da se obvestila ne pošiljajo.
// FROM naj bo naslov na tvoji domeni, sicer ga poštni strežniki zavrnejo.
// ---------------------------------------------------------------
define('INQUIRY_EMAIL_TO',   '');
define('INQUIRY_EMAIL_FROM', '');

// Naslov za opozorila. Takoj: okvara med klicem (ai/call-guard.php). Enkrat na dan
// iz cron/opozorila.php: prekoracen proracun, telefonske minute pri meji,
// povprasevanja, ki predolgo cakajo, napake orodij, baza brez odziva.
// Prazno = uporabi INQUIRY_EMAIL_TO.
//
// Cron v cPanelu, enkrat na dan:
//   /usr/local/bin/php /home/UPORABNIK/public_html/asistent/cron/opozorila.php
define('ALERT_EMAIL', '');

// Po koliko dneh velja povprasevanje v stanju "new" za spregledano.
define('INQUIRY_ALERT_DAYS', 2);

// ---------------------------------------------------------------
// Narocanje na termin
//
// Ure sestankov so locene od ai_business_hours: ta tabela pove, kdaj se podjetje
// oglasi na telefon, in je lahko odprta 24 ur. Dela prosti dnevi so v kodi
// (tools/core/UrnikSestankov.php), zasedeni termini v ai_appointments.
// ---------------------------------------------------------------

// Dolzina enega termina v minutah. Cas za sestanke se razdeli na taksne kose.
define('APPOINTMENT_MINUTES', 30);

// Koliko koledarskih dni vnaprej, steto od klica, je sestanek mogoc. Najvec 60.
define('APPOINTMENT_DAYS_AHEAD', 14);

// Najzgodnejsi sestanek: kateri delovni dan po klicu. Dan klica se ne steje.
define('APPOINTMENT_LEAD_WORKDAYS', 3);

// Sestanki so med tema urama; zadnji se mora do druge ure ze koncati.
define('APPOINTMENT_FROM', '09:00');
define('APPOINTMENT_TO', '16:00');

// Dnevi za sestanke, 1 = ponedeljek ... 7 = nedelja.
define('APPOINTMENT_WEEKDAYS', [1, 2, 3, 4, 5]);

// Dodatni zaprti dnevi, npr. kolektivni dopust: ['2026-12-31', '2027-08-09'].
define('APPOINTMENT_CLOSED_DATES', []);

// ---------------------------------------------------------------
// SMTP za obvestila o povprasevanjih.
// Na tem gostovanju je mail() izklopljen, zato posiljamo neposredno prek
// postnega predala. Iste vrednosti kot v vticniku FluentSMTP.
// Pusti host prazen, da se uporabi mail() (kjer deluje).
// ---------------------------------------------------------------
define('SMTP_HOST',   '');
define('SMTP_PORT',   465);
define('SMTP_SECURE', 'ssl');          // 'ssl' za 465, 'tls' za 587
define('SMTP_USER',   '');
define('SMTP_PASS',   '');

// ---------------------------------------------------------------
// Razvojni pregled baze (data-view.php). Prazno = stran je izklopljena.
// Stran prikazuje osebne podatke strank — pred predajo stranki jo odstrani.
// ---------------------------------------------------------------
define('DATA_VIEW_KEY', '');

// ---------------------------------------------------------------
// Skrbniski pregled povprasevanj (/admin).
// Geslo je shranjeno kot zgoscena vrednost, nikoli v cisti obliki.
// Zgeneriras ga z:
//     php -r "echo password_hash('tvoje-geslo', PASSWORD_DEFAULT);"
// Prazno = stran je izklopljena in vrne 404.
// ---------------------------------------------------------------
define('ADMIN_PASSWORD_HASH', '');
