<?php
/**
 * POST /ai/call-guard.php   (glava X-Tool-Secret)
 *
 * Vratar za telefonske klice. Agent vpraša ob začetku klica, ali sme naprej,
 * in ob koncu sporoči, koliko je klic trajal.
 *
 * Zakaj tu in ne v agentu: agent teče v LiveKit Cloud, kjer se replika lahko
 * kadar koli ustavi in zažene znova s praznim diskom. Števec v agentu bi se
 * vrnil na nič ravno takrat, ko bi bil najbolj potreben. Tu, na gostovanju,
 * datoteka preživi in jo vidijo vse replike hkrati.
 *
 * Dve dejanji:
 *   { "action": "start", "caller": "+38641234567", "agent": "maja" }
 *       -> { "allow": true,  "max_seconds": 600, "krisp_sekund_mesec": 1840 }
 *       -> { "allow": false, "reason": "dnevna_meja_minut" }
 *   { "action": "end", "caller": "+38641234567", "seconds": 143, "agent": "maja", "krisp": true,
 *     "okvara": "model (APIStatusError 429)" }
 *       -> { "ok": true }
 *
 * `agent`, `krisp` in `okvara` so neobvezni: stari agent jih ne pošlje in vse dela kot
 * prej. `okvara` pride samo, kadar je kaj odpovedalo; skrbnik takrat dobi pošto.
 * `krisp_sekund_mesec` je poraba odstranjevanja glasov v ozadju tega agenta v
 * tekočem mesecu; po njej agent izbere plačljiv ali brezplačen filter.
 */

$registry = require __DIR__ . '/../bootstrap.php';
require_once __DIR__ . '/../tools/core/KrispPoraba.php';

header('Content-Type: application/json; charset=utf-8');
header('X-Content-Type-Options: nosniff');
header('Cache-Control: no-store');

if (($_SERVER['REQUEST_METHOD'] ?? 'GET') !== 'POST') {
    header('Allow: POST');
    odgovori(405, ['error' => 'Dovoljena je samo metoda POST.']);
}

$skrivnost = defined('TOOL_SECRET') ? TOOL_SECRET : '';
$podana    = $_SERVER['HTTP_X_TOOL_SECRET'] ?? '';

if ($skrivnost === '' || !is_string($podana) || !hash_equals($skrivnost, $podana)) {
    odgovori(401, ['error' => 'Neveljavna skrivnost.']);
}

$telo = json_decode((string) file_get_contents('php://input'), true);
if (!is_array($telo)) {
    odgovori(400, ['error' => 'Telo zahtevka ni veljaven JSON objekt.']);
}

$dejanje = is_string($telo['action'] ?? null) ? $telo['action'] : '';
$klicatelj = is_string($telo['caller'] ?? null) ? trim($telo['caller']) : '';

// Klicatelj lahko skrije številko. Takšni klici se štejejo skupaj pod eno
// oznako: brez tega bi bila skrita številka luknja, skozi katero bi šlo
// poljubno število klicev mimo meje na klicatelja.
if ($klicatelj === '') {
    $klicatelj = 'skrita-stevilka';
}

$meje = new CallLimits(
    LOG_DIR . '/klici',
    defined('CALL_MAX_SECONDS')     ? (int) CALL_MAX_SECONDS     : 600,
    defined('CALL_DAILY_MINUTES')   ? (int) CALL_DAILY_MINUTES   : 120,
    defined('CALL_MAX_PER_CALLER')  ? (int) CALL_MAX_PER_CALLER  : 10,
    defined('CALL_MAX_ANONYMOUS')   ? (int) CALL_MAX_ANONYMOUS   : 40
);

$oznaka = CallLimits::oznaka($klicatelj);

$agent = is_string($telo['agent'] ?? null) ? strtolower(trim($telo['agent'])) : '';
$krisp = new KrispPoraba(LOG_DIR . '/klici');

if ($dejanje === 'start') {
    $razlog = $meje->zavrnitev($oznaka);
    if ($razlog !== null) {
        error_log('call-guard: klic zavrnjen (' . $razlog . ')');
        odgovori(200, ['allow' => false, 'reason' => $razlog]);
    }
    $odgovor = ['allow' => true, 'max_seconds' => $meje->maxSecondsPerCall()];
    if (KrispPoraba::jeVeljavenAgent($agent)) {
        $odgovor['krisp_sekund_mesec'] = $krisp->sekundVMesecu($agent);
    }
    odgovori(200, $odgovor);
}

if ($dejanje === 'end') {
    $sekund = (int) ($telo['seconds'] ?? 0);
    // Zgornja meja pri zapisu je nujna: brez nje bi napaka ali podtaknjena
    // vrednost v enem zahtevku porabila celo dnevno kapico.
    $sekund = max(0, min($sekund, 4 * 3600));
    $meje->zabelezi($oznaka, $sekund);
    if (!empty($telo['krisp'])) {
        $krisp->dodaj($agent, $sekund);
    }
    $okvara = is_string($telo['okvara'] ?? null) ? mb_substr(trim($telo['okvara']), 0, 300) : '';
    if ($okvara !== '') {
        javi_okvaro($registry->logger(), KrispPoraba::jeVeljavenAgent($agent) ? $agent : 'neznan', $okvara);
    }
    odgovori(200, ['ok' => true]);
}

odgovori(400, ['error' => 'Neznano dejanje. Pricakujem start ali end.']);

/**
 * Do 25. 12. 2026 je za klic, ki ga je končala okvara, vedel samo dnevnik v LiveKit.
 *
 * Pošta gre največ enkrat na uro za vsako številko: ko zmanjka kreditov, pade vsak
 * klic, in sto enakih sporočil bi zasulo predal. Vse prešteje dnevni pregled.
 */
function javi_okvaro(Logger $dnevnik, string $agent, string $okvara): void
{
    $dnevnik->logToolCall([
        'tool'       => 'klic',
        'source'     => $agent,
        'success'    => false,
        'error_code' => 'okvara',
        'error'      => $okvara,
    ]);
    if (!(new RateLimiter(LOG_DIR . '/ratelimit', 1, 3600))->allow('okvara:' . $agent)) {
        return;
    }

    register_shutdown_function(static function () use ($agent, $okvara): void {
        require_once __DIR__ . '/../tools/core/Endpoint.php';
        require_once __DIR__ . '/../tools/core/Opozorilo.php';
        Endpoint::oddajPredKoncem(); // agent se zapira in na pošto ne sme čakati

        $napaka = Opozorilo::poslji(
            'Okvara pri klicu (' . $agent . ')',
            "Med klicem je nekaj odpovedalo.\n\n"
            . 'Kdaj:   ' . date('d.m.Y H:i') . "\n"
            . 'Agent:  ' . $agent . "\n"
            . 'Kaj:    ' . $okvara . "\n\n"
            . "Pokliči številko in preveri, ali se asistentka oglasi in odgovarja.\n"
            . "Koda 401 pomeni napačen ključ, 402 ali 429 porabljen kredit pri ponudniku.\n"
            . "Podrobnosti so v LiveKit Cloud pri tem klicu.\n\n"
            . "O novih okvarah istega agenta to uro ne pride več nobeno sporočilo.\n"
        );
        if ($napaka !== null) {
            error_log('call-guard: opozorila o okvari ni bilo mogoce poslati: ' . $napaka);
        }
    });
}

function odgovori(int $status, array $podatki): void
{
    http_response_code($status);
    echo json_encode($podatki, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}
