<?php
/**
 * Ali skrbnik izve, da asistent ne dela. Zagon: glej tests/pomoc-baza.php.
 */
require __DIR__ . '/pomoc-baza.php';

$n = new PreizkusnaNamestitev();
[$posta, $dela] = $n->posta('dela');
$dela['ALERT_EMAIL'] = 'skrbnik@example.com';
$n->nastavi($dela);
$naslov = $n->streznik();

/** @return array{int, string} stanje in telo; brez skrivnosti, kot jo vidi zunanji nadzor */
$poglej = static function (string $metoda) use ($naslov): array {
    $c = curl_init("$naslov/ai/nastavitve-agenta.php");
    curl_setopt_array($c, [CURLOPT_CUSTOMREQUEST => $metoda, CURLOPT_NOBODY => $metoda === 'HEAD', CURLOPT_RETURNTRANSFER => true]);
    return [(curl_exec($c) ?: '') . '', curl_getinfo($c, CURLINFO_RESPONSE_CODE)];
};

echo "Zunanji nadzor\n";
preveri('strežnik in baza delata', $poglej('GET'), ['{"ok":true}', 200]);
preveri('nadzor, ki vpraša samo za glavo', $poglej('HEAD')[1], 200);
preveri('nastavitve brez skrivnosti ostanejo zaprte', $poglej('POST')[1], 401);
$n->nastavi($dela + ['DB_NAME' => 'baze_ni']);
preveri('baza ne dela, razlog ostane na strežniku', $poglej('GET'), ['{"ok":false}', 503]);
$n->nastavi($dela + ['SYSTEM_PROMPT_FILE' => $n->mapa . '/ni-ga.txt']);
preveri('brez navodil klica ni', $poglej('GET')[1], 503);
$n->nastavi($dela);

echo "Okvara med klicem\n";
$koncaj = static fn(array $dodatno) => poslji([["$naslov/ai/call-guard.php", $dodatno + [
    'action' => 'end', 'caller' => '+38641234567', 'seconds' => 20, 'agent' => 'tatjana',
]]])[0]['json'];
preveri('klic brez okvare', $koncaj([]), ['ok' => true]);
preveri('klic z okvaro', $koncaj(['okvara' => 'model (APIStatusError 429)']), ['ok' => true]);
$sporocila = prejetaPosta($posta, 1);
preveri('pošta pride takoj, samo za okvaro', array_column($sporocila, 0), ['Okvara pri klicu (tatjana)']);
preveri('v njej je razlog', strpos($sporocila[0][1], 'model (APIStatusError 429)') !== false, true);
preveri('številke klicatelja v njej ni', strpos($sporocila[0][1], '41234567') === false, true);
$koncaj(['okvara' => 'model (APIStatusError 429)']);
$koncaj(['okvara' => 'glas (APITimeoutError)', 'agent' => 'maja']);
preveri('ista številka v isti uri ne pošlje druge, druga številka jo', array_column(prejetaPosta($posta, 2), 0), [
    'Okvara pri klicu (tatjana)', 'Okvara pri klicu (maja)',
]);

echo "Dnevni pregled\n";
$zapisi = static function (string $kdaj, string $koda) use ($n): void {
    $cas = new DateTimeImmutable($kdaj, new DateTimeZone('Europe/Ljubljana'));
    file_put_contents(
        $n->mapa . '/logs/tool-calls-' . $cas->format('Y-m-d') . '.log',
        json_encode(['ts' => $cas->format('c'), 'success' => false, 'error_code' => $koda]) . "\n",
        FILE_APPEND
    );
};
$zapisi('-16 hours', 'system_error');
$zapisi('-23 hours', 'system_error');
$zapisi('-30 hours', 'tool_error');
$zapisi('-1 hour', 'verification_failed');
$zapisi('-1 hour', 'not_found');
touch($n->mapa . '/logs/conversations-2026-01-01.log', time() - 15 * 86400);
exec(escapeshellarg(PHP_BINARY) . ' -d extension=pdo_mysql ' . escapeshellarg($n->mapa . '/cron/opozorila.php'), $izpis, $koda);
preveri('pregled se konča brez napake', $koda, 0);
preveri('pobriše dnevnike, starejše od roka', is_file($n->mapa . '/logs/conversations-2026-01-01.log'), false);
$sporocila = prejetaPosta($posta, 3);
preveri('pošlje eno sporočilo', count($sporocila), 3);
preg_match('/Napake.*$/m', $sporocila[2][1], $napake);
preveri(
    'včerajšnje napake so zraven, starejše in napačno vpisani podatki ne',
    $napake[0] ?? '',
    'Napake v zadnjih 24 urah — okvara: 3x, system_error: 2x'
);

echo "\nvse v redu\n";
