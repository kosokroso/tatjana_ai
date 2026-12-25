<?php
/**
 * POST /ai/agent-config.php   (glava X-Tool-Secret)
 *
 * Vrne sistemski prompt in podatke podjetja glasovnemu agentu, ki teče drugje
 * (LiveKit Cloud, VPS). Agent si prompta ne nosi s sabo — če bi ga, bi se
 * besedilni in glasovni asistent sčasoma razšla in bi vsako spremembo branda
 * bilo treba narediti na dveh mestih.
 *
 * Zaščiteno s TOOL_SECRET: prompt razkriva, kako je asistent nastavljen, in
 * je zato koristen vsakomur, ki bi ga hotel pretentati.
 *
 * GET (brez skrivnosti) pove samo, ali strežnik lahko vodi klic: 200 ali 503. Je za
 * zunanji nadzor in namenoma na isti poti, kot jo rabi agent: 24. 11. 2026 je
 * gostovanje zaprlo samo to datoteko, vse drugo pa je delalo.
 */

$registry = require __DIR__ . '/../bootstrap.php';

header('Content-Type: application/json; charset=utf-8');
header('X-Content-Type-Options: nosniff');
header('Cache-Control: no-store');

if (in_array($_SERVER['REQUEST_METHOD'] ?? 'GET', ['GET', 'HEAD'], true)) {
    $dela = defined('TOOL_SECRET') && TOOL_SECRET !== '' && is_readable(SYSTEM_PROMPT_FILE);
    try {
        $registry->adapter()->listProducts();
    } catch (Throwable $e) {
        error_log('agent-config: nadzor: ' . $e->getMessage());
        $dela = false;
    }
    odgovori($dela ? 200 : 503, ['ok' => $dela]);
}

if (($_SERVER['REQUEST_METHOD'] ?? 'GET') !== 'POST') {
    header('Allow: GET, HEAD, POST');
    odgovori(405, ['error' => 'Dovoljena je samo metoda POST.']);
}

$skrivnost = defined('TOOL_SECRET') ? TOOL_SECRET : '';
$podana    = $_SERVER['HTTP_X_TOOL_SECRET'] ?? '';

if ($skrivnost === '' || !is_string($podana) || !hash_equals($skrivnost, $podana)) {
    odgovori(401, ['error' => 'Neveljavna skrivnost.']);
}

$prompt = @file_get_contents(SYSTEM_PROMPT_FILE);
if ($prompt === false) {
    odgovori(500, ['error' => 'Sistemskega prompta ni mogoče prebrati.']);
}

$orodja = defined('ALLOWED_TOOLS') ? array_values(ALLOWED_TOOLS) : [];
if (!in_array('appointment', $orodja, true)) {
    $prompt = brez_terminov($prompt);
}

$ime      = defined('BUSINESS_NAME') ? BUSINESS_NAME : '';
$rodilnik = defined('BUSINESS_NAME_RODILNIK') && BUSINESS_NAME_RODILNIK !== ''
    ? BUSINESS_NAME_RODILNIK
    : $ime;
$mestnik  = defined('BUSINESS_NAME_MESTNIK') && BUSINESS_NAME_MESTNIK !== ''
    ? BUSINESS_NAME_MESTNIK
    : $ime;

$prompt = strtr($prompt, [
    '{BUSINESS_PHONE}'       => defined('BUSINESS_PHONE')       ? BUSINESS_PHONE       : '',
    '{BUSINESS_EMAIL}'       => defined('BUSINESS_EMAIL')       ? BUSINESS_EMAIL       : '',
    '{BUSINESS_NAME}'        => $ime,
    '{BUSINESS_NAME_RODILNIK}' => $rodilnik,
    '{BUSINESS_NAME_MESTNIK}'  => $mestnik,
    '{BUSINESS_DESCRIPTION}' => defined('BUSINESS_DESCRIPTION') ? BUSINESS_DESCRIPTION : '',
    '{ASSISTANT_NAME}'       => defined('ASSISTANT_NAME')       ? ASSISTANT_NAME       : 'asistent',
]);

// Po telefonu veljajo drugačna pravila kot v klepetu: sogovornik ne vidi
// besedila, zato mora asistent ponoviti, kar je slišal, in govoriti krajše.
$prompt .= "\n\n## Posebnosti telefonskega pogovora\n"
    . "- Stranka tvojih odgovorov ne vidi zapisanih, zato govori kratko: en do dva stavka naenkrat.\n"
    . "- Ko ti stranka pove telefonsko številko ali e-pošto, ju ponovi nazaj po delih in počakaj na potrditev. "
    . "Napačno slišan naslov pomeni izgubljeno ponudbo.\n"
    . "- Če česa ne slišiš dobro, prosi, naj ponovi, namesto da ugibaš.\n"
    . "- E-pošto vpiši v orodje natanko tako, kot jo je stranka povedala. Če jo je narekovala "
    . "po črkah, prepiši črke po vrsti ('ka o es afna ge em a i el pika ce o em') — naslov "
    . "sestavi sistem in ti ga vrne, da ga prebereš nazaj. Ne ugibaj, kaj je hotela reči.\n"
    . "- Ne naštevaj več kot dveh storitev naenkrat. Po telefonu si tretje nihče ne zapomni.\n";

$now = new DateTimeImmutable('now');
$prompt .= "\n## Trenutni čas\nDanes je " . SlovenianDate::longDate($now) . ' ' . $now->format('Y')
    . ', ura je ' . $now->format('H:i') . ".\n";

// Besede, na katere naj prepis pazi.
//
// Po telefonu je zvok 8 kHz in imena storitev ter blagovne znamke so prav tiste
// besede, ki jih prepis najpogosteje zgreši - in hkrati edine, na katerih je
// odvisen odgovor. Seznam pride iz kataloga, ne iz kode, da velja za vsako
// stranko brez posega v agenta.
$kljucne = [];
if (defined('BUSINESS_NAME') && BUSINESS_NAME !== '') {
    $kljucne[] = BUSINESS_NAME;
}

// E-postne domene in narekovalne besede stojijo pred katalogom, ker prezivijo
// rez na koncu seznama. Naslov je edini podatek, brez katerega ponudba ne pride
// nikamor, imena domen pa prepis po 8 kHz liniji najpogosteje zgresi.
$kljucne = array_merge($kljucne, [
    'gmail.com', 'siol.net', 'telemach.net', 't-2.net', 'amis.net', 'volja.net',
    'outlook.com', 'hotmail.com', 'gov.si', 'guest.arnes.si',
    'afna', 'podcrtaj', 'dvojni ve', 'ipsilon',
]);
try {
    foreach ($registry->adapter()->listProducts() as $storitev) {
        if (!empty($storitev['active'])) {
            $kljucne[] = (string) $storitev['name'];
            if (!empty($storitev['category'])) {
                $kljucne[] = (string) $storitev['category'];
            }
        }
    }
} catch (Throwable $e) {
    // Prepis brez seznama deluje, le malo slabse. Katalog, ki ne odgovori, ne
    // sme pomeniti, da se agent ne zazene.
    error_log('agent-config: kljucnih besed ni bilo mogoce prebrati: ' . $e->getMessage());
}

// Ponovitve stanejo prostor v pozivu in ne prinesejo nic. Meja je pri 60, ker
// predolg seznam prepis zacne vleci k tem besedam tudi tam, kjer jih ni.
$kljucne = array_slice(array_values(array_unique(array_filter($kljucne))), 0, 60);

// Prevezovanje na cloveka.
//
// Stevilko posljemo samo, kadar je podjetje odprto. Zunaj delovnega casa bi
// klicatelj pristal na zvonjenju v prazni pisarni - to je slabse od tega, da
// asistent zabelezi povprasevanje in obljubi povratni klic.
$prevezi = defined('TRANSFER_PHONE') ? trim((string) TRANSFER_PHONE) : '';
if ($prevezi !== '') {
    try {
        $ure = $registry->call('business-info', ['info_type' => 'hours'], 'internal')->toArray();
        if (empty($ure['data']['open_now'])) {
            $prevezi = '';
        }
    } catch (Throwable $e) {
        // Ce delovnega casa ne moremo prebrati, rajsi ne prevezujemo. Napacna
        // preveza konca s klicateljem, ki posluca zvonjenje in odlozi.
        error_log('agent-config: delovnega casa ni bilo mogoce prebrati: ' . $e->getMessage());
        $prevezi = '';
    }
}

odgovori(200, [
    'transfer_phone' => $prevezi,
    'assistant_name' => defined('ASSISTANT_NAME') ? ASSISTANT_NAME : 'asistent',
    'stt_keywords'   => $kljucne,
    'business_name'  => defined('BUSINESS_NAME')  ? BUSINESS_NAME  : '',
    'business_phone' => defined('BUSINESS_PHONE') ? BUSINESS_PHONE : '',
    'business_email' => defined('BUSINESS_EMAIL') ? BUSINESS_EMAIL : '',
    'system_prompt'  => $prompt,
    'greeting'       => sestavi_pozdrav($ime),
    // Agent iz seznama skrije orodja, ki jih stranka nima. Starejši agent ga prezre.
    'tools'          => $orodja,
]);

/**
 * Navodila za stranko, ki terminov nima.
 *
 * Samo izklopljeno orodje ni dovolj: asistentka bi termin ponudila, dobila 404 in se
 * opravičila za okvaro. Zato razdelek o sestankih zamenja pot do povratnega klica.
 */
function brez_terminov(string $prompt): string
{
    $razdelek = "## Sestanki\n\n"
        . "- Sestankov, ogledov in posvetov ne rezerviraš in prostih ur ne poznaš. Kadar jih stranka želi, "
        . "zabeleži povpraševanje: v opombo zapiši, da želi sestanek, in kdaj ji ustreza.\n"
        . "- Povej, da uro potrdi sodelavec. Dneva in ure ne obljubi, tudi če stranka vztraja.\n\n";

    $novi = preg_replace('/^## Sestanki\R.*?(?=^## |\z)/msu', $razdelek, $prompt, 1, $zamenjav);
    // Brez razdelka v promptu gre pravilo na konec, da vseeno velja.
    return $novi !== null && $zamenjav === 1 ? $novi : rtrim($prompt) . "\n\n" . $razdelek;
}

/**
 * Pozdrav, s katerim se asistent javi na telefon.
 *
 * "Digitalna asistentka" je v prvem stavku, ker mora klicatelj izvedeti, da ne govori
 * s človekom (50. člen Akta o UI). Ime podjetja je v osnovni obliki: za besedo
 * "podjetja" se ne sklanja.
 *
 * Obvestilo o snemanju pride takoj za predstavitvijo in pred vprasanjem — ne na
 * konec. Klicatelj mora vedeti, da se snema, preden kaj pove, sicer je obvestilo
 * brez pomena. Brez konstante v config.php velja običajno besedilo, ker LiveKit klic
 * posname ne glede nanjo; izklopi ga samo prazna vrednost.
 */
function sestavi_pozdrav(string $podjetje): string
{
    $ime = defined('ASSISTANT_NAME') ? ASSISTANT_NAME : 'asistent';
    $pozdrav = 'Pozdravljeni, tukaj ' . $ime . ', digitalna asistentka'
        . ($podjetje !== '' ? ' podjetja ' . $podjetje : '') . '.';

    $obvestilo = trim(defined('CALL_RECORDING_NOTICE')
        ? (string) CALL_RECORDING_NOTICE
        : 'Klic se snema zaradi kakovosti storitve.');
    if ($obvestilo !== '') {
        $pozdrav .= ' ' . rtrim($obvestilo, '.') . '.';
    }

    return $pozdrav . ' Kako vam lahko pomagam?';
}

function odgovori(int $status, array $podatki): void
{
    http_response_code($status);
    echo json_encode($podatki, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}
