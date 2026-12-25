<?php
/**
 * Samotest dnevnika: kaj v njem ostane in kako dolgo. Zagon: php tests/test-dnevnik.php
 */
if (PHP_SAPI !== 'cli') {
    http_response_code(404); // mapa tests/ je na strežniku dosegljiva iz brskalnika
    exit;
}

require __DIR__ . '/../tools/core/Logger.php';

function preveri(string $opis, $dobljeno, $pricakovano): void
{
    if ($dobljeno !== $pricakovano) {
        fwrite(STDERR, "NAPAKA $opis: dobil " . var_export($dobljeno, true) . ", pričakoval " . var_export($pricakovano, true) . "\n");
        exit(1);
    }
    echo "  ok  $opis\n";
}

$mapa = sys_get_temp_dir() . '/dnevnik-test-' . bin2hex(random_bytes(4));
mkdir($mapa);
register_shutdown_function(static function () use ($mapa): void {
    array_map('unlink', glob("$mapa/*"));
    rmdir($mapa);
});

echo "Hramba\n";
foreach (['conversations-2026-01-01.log' => 15, 'agent-config-2026-01-02.log' => 15, 'tool-calls-2026-01-03.log' => 13] as $ime => $dni) {
    touch("$mapa/$ime", time() - $dni * 86400);
}
$dnevnik = new Logger($mapa, true, 14);
$zapisi  = static function (string $besedilo) use ($dnevnik, $mapa): string {
    $dnevnik->logConversation(['user_message' => $besedilo]);
    $vrstice = file("$mapa/conversations-" . date('Y-m-d') . '.log', FILE_IGNORE_NEW_LINES);
    return json_decode(end($vrstice), true)['user_message'];
};
$zapisi('Dober dan');
$ostalo = array_map('basename', glob("$mapa/*-01-*.log"));
preveri('prvi zapis v dnevu pobriše vse, kar je starejše od roka', $ostalo, ['tool-calls-2026-01-03.log']);

echo "Narekovani podatki\n";
foreach ([
    'marko pika zupan afna gmail pika com'                  => '[narekovano] afna gmail pika com',
    'Moj mail je marko pika zupan pika ena afna siol pika net' => 'Moj mail je [narekovano] afna siol pika net',
    'M, A, R, K, O, pika, Z, U, P, A, N, afna gmail pika com'  => '[narekovano] afna gmail pika com',
    'ka o es afna gmail pika com'                           => '[narekovano] afna gmail pika com',
    'info at zupan pika si'                                 => '[narekovano] at zupan pika si',
    'Del pred afno je S T I N A pika P R A V D A.'          => 'Del pred afno je [narekovano].',
    'Pišem se Z, U, P, A, N.'                               => 'Pišem se [narekovano].',
    'Pišem se Z-U-P-A-N, hvala'                             => 'Pišem se [narekovano], hvala',
    'Številka je 041, 234, 567.'                            => 'Številka je [tel:***567].',
    'Pokličite na 041 234 567'                              => 'Pokličite na [tel:***567]',
    'Pišite na marko.zupan@example.com'                     => 'Pišite na m***@example.com',
] as $besedilo => $prav) {
    preveri($besedilo, $zapisi($besedilo), $prav);
}

echo "Vse drugo ostane berljivo\n";
foreach ([
    'Koliko stane spletna stran in kdaj bi bila končana?',
    'Cena je od 1.200,00 €, vzdrževanje 45,00 € na mesec.',
    'Rad bi termin v ponedeljek, 28. decembra ob 9:00.',
    'Imam 1, 2 ali 3 podstrani.',
    'A je v ceni tudi e-pošta? Če je, vzamem.',
    'Povejte del pred afno po črkah, prosim.',
] as $besedilo) {
    preveri($besedilo, $zapisi($besedilo), $besedilo);
}

echo "\nvse v redu\n";
