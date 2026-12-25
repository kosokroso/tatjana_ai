<?php
/**
 * Samotest iskanja po katalogu in bazi znanja. Zagon: php tests/test-iskanje.php
 *
 * Prave baze ne potrebuje: podatki so v SQLite v pomnilniku, stavki SQL pa so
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

echo "\nBaza znanja\n";
$baza->exec('CREATE TABLE ai_knowledge (id INTEGER PRIMARY KEY, question TEXT, answer TEXT, keywords TEXT, active INTEGER)');
$vpisi = static function (array $zapisi) use ($baza): void {
    $baza->exec('DELETE FROM ai_knowledge');
    $vnos = $baza->prepare('INSERT INTO ai_knowledge (question, answer, keywords, active) VALUES (?, ?, ?, 1)');
    foreach ($zapisi as $zapis) {
        $vnos->execute($zapis);
    }
};
$znanje = static fn(string $q) => array_column($adapter->searchKnowledge($q), 'question');

$zapisi = [
    ['Ali delate tudi za društva?', 'Da, društva in šole dobijo popust.', 'društva, klubi, šole'],
    ['Ali delate tudi za stranke izven vaše okolice?', 'Da, pridemo po vsej Sloveniji.', 'okolica, kraj, teren, prevoz'],
    ['Kakšna je garancija?', 'Na opravljeno delo damo dve leti.', 'garancija, reklamacija'],
    ['Ali imate parkirišče?', 'Pred delavnico je pet mest.', 'parkirišče, parkiranje'],
    ['Katere storitve ponujate?', 'Mize, vrata in kuhinje po meri.', 'kaj delate, kaj ponujate, ponudba'],
    ['Ali popravljate stare izdelke?', 'Da, če je popravilo smiselno.', 'popravilo, obnova'],
    ['Kako poteka izdelava spletne strani?', 'Pogovor, načrt, izvedba.', 'spletna stran, potek'],
    ['Koliko stane spletna stran?', 'Ceno potrdimo v ponudbi.', 'spletna stran, cena'],
    ['Ali spletno stran tudi vzdržujete?', 'Da, mesečno.', 'spletna stran, vzdrževanje'],
    ['Ali posnamete fotografije?', 'Da, za spletno stran in oglase.', 'fotografiranje, video'],
];
$vpisi($zapisi);

// Slovenščina sklanja. Iste besede v drugem sklonu do 25. 12. 2026 niso našle ničesar.
foreach ([
    'delate s kakšnim društvom'       => 'Ali delate tudi za društva?',
    'kako je z garancijo'             => 'Kakšna je garancija?',
    'kako je s parkiriščem'           => 'Ali imate parkirišče?',
    'kje lahko parkiram'              => 'Ali imate parkirišče?',
    'rad bi uveljavljal reklamacijo'  => 'Kakšna je garancija?',
    'ali pridete na teren'            => 'Ali delate tudi za stranke izven vaše okolice?',
    'ali popravite omaro'             => 'Ali popravljate stare izdelke?',
    'smo šola in nas zanima popust'   => 'Ali delate tudi za društva?', // kratka beseda, "šola" proti "šole"
] as $vprasanje => $prav) {
    preveri($vprasanje, $znanje($vprasanje)[0] ?? null, $prav);
}
preveri('samo splošne besede iščejo kot prej', $znanje('kaj delate')[0], 'Katere storitve ponujate?');
// "spletna stran" je v štirih zapisih, fotografije v enem: pravi mora biti prvi.
preveri('redka beseda pove več od pogoste', $znanje('ali naredite fotografije za spletno stran')[0], 'Ali posnamete fotografije?');

// Česar v bazi ni, ne sme potrditi zapis o drugi temi.
$vpisi(array_slice($zapisi, 1));
preveri('društev ni v bazi', $znanje('Ali delate tudi za društva'), []);
preveri('društev ni v bazi, drug sklon', $znanje('delate s kakšnim društvom'), []);
preveri('"stranke" niso "stran"', $znanje('ali imate kakšne zadovoljne stranke'), []);
preveri('"delate" samo ni zadetek', $znanje('ali delate ob sobotah'), []);
preveri('"voda" ni "vodenje"', $znanje('ali prodajate vodo'), []);
preveri('sama mašila niso vprašanje', $znanje('ali je to tako'), []);

// Zajem kandidatov ne sme odrezati pravega zapisa, ko baza zraste.
$vpisi(array_merge(array_fill(0, 200, ['Kako naročim spletno stran?', 'Po telefonu.', 'naročilo']), $zapisi));
preveri('velika baza', $znanje('kako je s parkiriščem pred stranko')[0] ?? null, 'Ali imate parkirišče?');

echo "\nvse v redu\n";
