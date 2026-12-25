<?php
/**
 * Samotest izgovora terminov. Zagon: php tests/test-termini.php
 *
 * Model polje `spoken` prebere stranki dobesedno, zato mora biti prav že tu.
 */
if (PHP_SAPI !== 'cli') {
    http_response_code(404); // mapa tests/ je na strežniku dosegljiva iz brskalnika
    exit;
}

require __DIR__ . '/../tools/core/SlovenianDate.php';
require __DIR__ . '/../tools/core/Tool.php';
require __DIR__ . '/../tools/implementations/AppointmentTool.php';

function preveri(string $opis, $dobljeno, $pricakovano): void
{
    if ($dobljeno !== $pricakovano) {
        fwrite(STDERR, "NAPAKA $opis: dobil " . var_export($dobljeno, true) . ", pričakoval " . var_export($pricakovano, true) . "\n");
        exit(1);
    }
    echo "  ok  $opis\n";
}

$orodje   = (new ReflectionClass(AppointmentTool::class))->newInstanceWithoutConstructor();
$povedano = (new ReflectionMethod(AppointmentTool::class, 'povedano'))->getClosure($orodje);
$zdaj     = new DateTimeImmutable('2026-12-25 18:30'); // petek

foreach ([
    '2026-12-25 19:00' => 'danes ob 19:00',
    '2026-12-26 09:00' => 'jutri ob 9:00',
    '2026-12-27 10:30' => 'pojutrišnjem ob 10:30',
    '2026-12-28 09:00' => 'ponedeljek, 28. decembra ob 9:00',
    '2027-01-01 10:00' => 'petek, 1. januarja ob 10:00',
    '2027-01-08 10:00' => 'petek, 8. januarja ob 10:00',
] as $termin => $prav) {
    preveri($termin, $povedano(new DateTimeImmutable($termin), $zdaj), $prav);
}

echo "\nvse v redu\n";
