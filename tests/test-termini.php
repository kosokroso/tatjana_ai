<?php
/**
 * Samotest pravil za sestanke in izgovora terminov. Zagon: php tests/test-termini.php
 *
 * Rezervacija nad pravo bazo je v tests/test-rezervacija.php.
 */
if (PHP_SAPI !== 'cli') {
    http_response_code(404); // mapa tests/ je na strežniku dosegljiva iz brskalnika
    exit;
}

require __DIR__ . '/../tools/core/SlovenianDate.php';
require __DIR__ . '/../tools/core/UrnikSestankov.php';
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

date_default_timezone_set('Europe/Ljubljana');

$cas    = static fn(string $t) => new DateTimeImmutable($t);
$zapis  = static fn(array $ure) => array_map(static fn($t) => $t->format('Y-m-d H:i'), $ure);
$izbrane = static fn(array $izbor) => $zapis(array_column($izbor, 0));

// Brez konstant v config.php, kot na strežniku, ki še ni dopolnjen.
$urnik = UrnikSestankov::izNastavitev();

echo "Klic 23. 12. 2026 ob 21:08\n";
$klic   = $cas('2026-12-23 21:08');
$ure    = $urnik->zacetki($klic);
$termin = $urnik->izbor($ure);
preveri('prvi možni dan', $urnik->prviDan($klic)->format('Y-m-d'), '2026-12-29');
preveri('ponudba: trije dnevi, izmenično dopoldne in popoldne', $izbrane($termin), ['2026-12-29 10:00', '2026-12-30 14:00', '2026-12-31 10:00']);
preveri('druge ure istega dne', array_map(static fn($t) => $t->format('H:i'), $termin[0][1]),
    ['09:00', '09:30', '10:30', '11:00', '11:30', '12:00', '12:30', '13:00', '13:30', '14:00', '14:30', '15:00', '15:30']);
foreach (['2026-12-24 00:00', '2026-12-24 10:00', '2026-12-25 10:00', '2026-12-28 10:00', '2026-12-29 00:00',
          '2026-12-29 08:30', '2026-12-29 16:00', '2026-12-29 10:10', '2027-01-01 10:00', '2027-01-02 10:00',
          '2027-01-03 10:00', '2028-01-05 10:00'] as $t) {
    preveri("$t ni dovoljen", $urnik->dovoljen($cas($t), $klic), false);
}
preveri('29. 12. ob 15:30 je dovoljen, konča se ob 16:00', $urnik->dovoljen($cas('2026-12-29 15:30'), $klic), true);

echo "Prvi možni dan\n";
foreach ([
    'ponedeljek zjutraj'         => ['2026-09-07 00:01', '2026-09-10'],
    'četrtek, vmes vikend'       => ['2026-09-10 12:00', '2026-09-15'],
    'petek'                      => ['2026-09-11 12:00', '2026-09-16'],
    'sobota'                     => ['2026-09-12 12:00', '2026-09-16'],
    'nedelja'                    => ['2026-09-13 23:59', '2026-09-16'],
    'velikonočni ponedeljek'     => ['2027-03-25 12:00', '2027-03-31'],
    'prvomajski prazniki'        => ['2026-04-24 12:00', '2026-04-30'],
    'praznik, ki ni dela prost'  => ['2026-09-21 12:00', '2026-09-24'],
] as $opis => [$zdaj, $prav]) {
    preveri($opis, $urnik->prviDan($cas($zdaj))->format('Y-m-d'), $prav);
}

echo "Velika noč\n";
$velikaNoc = (new ReflectionMethod(UrnikSestankov::class, 'velikaNoc'))->getClosure();
foreach (['2024-03-31', '2025-04-20', '2026-04-05', '2027-03-28', '2028-04-16', '2029-04-01', '2030-04-21', '2038-04-25'] as $dan) {
    preveri($dan, $velikaNoc((int) $dan)->format('Y-m-d'), $dan);
}

echo "Izbor\n";
preveri('samo popoldne', $izbrane($urnik->izbor($ure, 'popoldne')), ['2026-12-29 14:00', '2026-12-30 14:00', '2026-12-31 14:00']);
preveri('samo dopoldne', $izbrane($urnik->izbor($ure, 'dopoldne')), ['2026-12-29 10:00', '2026-12-30 10:00', '2026-12-31 10:00']);
$brezDesetih = array_values(array_filter($ure, static fn($t) => $t->format('m-d H:i') !== '12-29 10:00'));
preveri('zasedena deseta ura: najbližja prosta', $izbrane($urnik->izbor($brezDesetih))[0], '2026-12-29 09:30');
preveri('nič prostega', $urnik->izbor([]), []);

echo "Nastavitve\n";
$svoj = new UrnikSestankov(60, 1, '08:00', '12:30', [2, 6], ['2026-12-29'], 20);
preveri('zaprt datum, svoji dnevi in ure', array_slice($zapis($svoj->zacetki($klic)), 0, 5),
    ['2027-01-05 08:00', '2027-01-05 09:00', '2027-01-05 10:00', '2027-01-05 11:00', '2027-01-09 08:00']);
preveri('zaprt datum se ne šteje med delovne dni', (new UrnikSestankov(zaprto: ['2026-12-24']))->prviDan($klic)->format('Y-m-d'), '2026-12-30');
preveri('danes ne ponudi ure, ki je mimo', $zapis((new UrnikSestankov(delovnihDniPrej: 0))->zacetki($cas('2026-09-07 15:10')))[0], '2026-09-07 15:30');

// V svojem procesu, ker se konstanta ne da določiti dvakrat.
$koda = 'require "tools/core/UrnikSestankov.php"; define("APPOINTMENT_FROM", "9"); define("APPOINTMENT_TO", "99:00");'
    . 'define("APPOINTMENT_LEAD_MIN", 120); define("APPOINTMENT_CLOSED_DATES", ["2026-12-29"]);'
    . 'echo UrnikSestankov::izNastavitev()->zacetki(new DateTimeImmutable("2026-12-23 21:08"))[0]->format("Y-m-d H:i");';
$proces = proc_open([PHP_BINARY, '-r', $koda], [1 => ['pipe', 'w']], $cevi, dirname(__DIR__));
preveri('napačna ura v config.php ne odpre noči', stream_get_contents($cevi[1]), '2026-12-30 09:00');
proc_close($proces);

echo "Izgovor\n";
// Model polje `spoken` prebere stranki dobesedno, zato mora biti prav že tu.
$orodje   = (new ReflectionClass(AppointmentTool::class))->newInstanceWithoutConstructor();
$povedano = (new ReflectionMethod(AppointmentTool::class, 'povedano'))->getClosure($orodje);
$zdaj     = $cas('2026-12-25 18:30'); // petek

foreach ([
    '2026-12-25 19:00' => 'danes ob 19:00',
    '2026-12-26 09:00' => 'jutri ob 9:00',
    '2026-12-26 00:00' => 'jutri ob 0:00', // 23. 12. 2026 je bilo "jutri ob :00"
    '2026-12-26 00:30' => 'jutri ob 0:30',
    '2026-12-27 10:30' => 'pojutrišnjem ob 10:30',
    '2026-12-28 09:00' => 'ponedeljek, 28. decembra ob 9:00',
    '2027-01-01 10:00' => 'petek, 1. januarja ob 10:00',
    '2027-01-08 10:00' => 'petek, 8. januarja ob 10:00',
] as $termin => $prav) {
    preveri($termin, $povedano($cas($termin), $zdaj), $prav);
}

echo "\nvse v redu\n";
