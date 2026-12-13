<?php
/**
 * Samotest iskanja po katalogu. Zagon: php tests/test-iskanje.php
 *
 * Prave baze ne potrebuje: katalog je v SQLite v pomnilniku, stavki SQL pa so
 * isti kot na strežniku. Dve razliki med bazama preizkus izravna:
 * - MySQL (utf8mb4_unicode_ci) ne loči "š" od "s", SQLite ju, zato nadomesti LIKE;
 * - MySQL zavrne parameter, ki v stavku nastopi dvakrat, SQLite ne, zato to
 *   preveri PreizkusniPdo.
 */
if (PHP_SAPI !== 'cli') {
    http_response_code(404); // mapa tests/ je na strežniku dosegljiva iz brskalnika
    exit;
}

require __DIR__ . '/../tools/core/AdapterInterface.php';
require __DIR__ . '/../tools/adapters/DirectMySQLAdapter.php';

final class PreizkusniPdo extends PDO
{
    public function prepare(string $query, array $options = []): PDOStatement|false
    {
        preg_match_all('/:\w+/', $query, $m);
        if (count($m[0]) !== count(array_unique($m[0]))) {
            throw new RuntimeException('parameter nastopi dvakrat: ' . $query);
        }
        return parent::prepare($query, $options);
    }
}

function preveri(string $opis, $dobljeno, $pricakovano): void
{
    if ($dobljeno !== $pricakovano) {
        fwrite(STDERR, "NAPAKA $opis: dobil " . var_export($dobljeno, true) . ", pričakoval " . var_export($pricakovano, true) . "\n");
        exit(1);
    }
    echo "  ok  $opis\n";
}

$baza = new PreizkusniPdo('sqlite::memory:', null, null, [
    PDO::ATTR_ERRMODE            => PDO::ERRMODE_EXCEPTION,
    PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
]);
$brezStresic = static fn(string $s) => strtr(mb_strtolower($s), ['č' => 'c', 'ć' => 'c', 'š' => 's', 'ž' => 'z', 'đ' => 'd']);
$baza->sqliteCreateFunction('like', static fn(string $vzorec, ?string $vrednost) => $vrednost === null
    ? null
    : (int) str_contains($brezStresic($vrednost), trim($brezStresic($vzorec), '%')), 2);

$baza->exec('CREATE TABLE ai_products (id INTEGER PRIMARY KEY, name TEXT, category TEXT, unit TEXT,
    price_per_unit REAL, price_from INTEGER, stock_quantity REAL, description TEXT, active INTEGER)');
$vnos = $baza->prepare('INSERT INTO ai_products (name, category, price_per_unit, description, unit, price_from, stock_quantity, active)
    VALUES (?, ?, ?, ?, \'paket\', 1, 1, 1)');
foreach ([
    ['AI optimizacija spletne strani', 'ai-resitve', 600, 'Da podjetje najdejo AI pomočniki. Mesečno spremljanje je ločena postavka.'],
    ['Mesečno spremljanje AI optimizacije', 'ai-resitve', 20, 'Mesečni del AI optimizacije spletne strani.'],
    ['Glasovni AI agent za telefon (Tatjana)', 'ai-resitve', 800, 'Sprejme klic in odgovarja na vprašanja o ponudbi.'],
    ['AI asistent za spletno stran', 'ai-resitve', null, 'Klepetalni asistent. Cena je odvisna od obsega.'],
    ['Logotip in celostna graficna podoba', 'oblikovanje', null, 'Oblikovanje logotipa.'],
    ['Enostavna spletna stran', 'spletne-strani', 399, 'Kontaktni obrazec in SSL certifikat. Izdelava dva tedna.'],
    ['Napredna spletna stran', 'spletne-strani', 899, 'Za podjetja, ki redno objavljajo vsebine.'],
    ['Spletna trgovina Shopify', 'spletne-strani', 1100, 'Urejanje izdelkov in placilni sistemi.'],
    ['Meta oglasi (Facebook in Instagram)', 'trzenje', null, 'Vodenje oglasnih kampanj. Cena je odvisna od obsega.'],
    ['Vodenje druzbenih omrezij', 'trzenje', null, 'Vodenje profilov na TikToku in Instagramu.'],
    ['Vzdrzevanje spletne strani', 'vzdrzevanje', 30, null],
] as $vrstica) {
    $vnos->execute($vrstica);
}

$adapter = new DirectMySQLAdapter(['prefix' => 'ai_']);
(new ReflectionProperty($adapter, 'pdo'))->setValue($adapter, $baza);
$najdi = static fn(string $q, int $meja = 5, ?string $kategorija = null) =>
    array_column($adapter->searchProducts($q, $kategorija, $meja), 'name');

// Kratko vprašanje: vse besede zadete, vrstni red po ceni kot doslej.
preveri('kratko vprašanje', $najdi('spletna trgovina'), ['Spletna trgovina Shopify']);
preveri('vrstni red po ceni', $najdi('spletna stran', 3), ['Mesečno spremljanje AI optimizacije', 'Vzdrzevanje spletne strani', 'Enostavna spletna stran']);
preveri('kategorija', $najdi('spletna stran', 5, 'vzdrzevanje'), ['Vzdrzevanje spletne strani']);

// Dolga vprašanja, ki so 13. 12. 2026 vrnila pet najcenejših storitev.
preveri('trgovina za oblačila', $najdi('spletna trgovina za prodajo oblačil')[0], 'Spletna trgovina Shopify');
preveri('trgovina za čevlje', $najdi('koliko stane spletna trgovina za prodajo čevljev')[0], 'Spletna trgovina Shopify');
preveri('logotip brez cene ni odrezan', $najdi('izdelava logotipa za novo podjetje'), ['Logotip in celostna graficna podoba']);
preveri('telefonska asistentka', in_array('Glasovni AI agent za telefon (Tatjana)', $najdi('AI telefonska asistentka za gostilno', 3), true), true);
preveri('prazen opis ne pokvari točk', $najdi('vzdrževanje spletne trgovine')[0], 'Vzdrzevanje spletne strani');
preveri('ime pred opisom', $najdi('TikTok oglasi'), ['Meta oglasi (Facebook in Instagram)', 'Vodenje druzbenih omrezij']);

// "cena" ne sme iskati po opisih.
preveri('cena spletne strani', in_array('Enostavna spletna stran', $najdi('cena spletne strani', 3), true), true);
preveri('cena trgovine', $najdi('kakšna je cena spletne trgovine'), ['Spletna trgovina Shopify']);

// Samo splošna beseda ("podjetje", "izdelava") ni zadetek.
preveri('česar ni v katalogu', $najdi('izdelava nakita za novo podjetje'), []);
preveri('same splošne besede iščejo kot prej', $najdi('izdelava izdelkov'), ['Enostavna spletna stran', 'Spletna trgovina Shopify']);
preveri('sama mašila niso ves katalog', $najdi('koliko stane'), []);

echo "\nvse v redu\n";
