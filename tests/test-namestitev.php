<?php
/**
 * Čarovnik setup.php nad pravo bazo. Zagon: glej tests/pomoc-baza.php.
 *
 * Več namestitev si lahko deli eno bazo. Nova ne sme spremeniti ničesar, kar je
 * v njej že bilo.
 */
require __DIR__ . '/pomoc-baza.php';

$n      = new PreizkusnaNamestitev(false);
$naslov = $n->streznik();
$config = $n->mapa . '/config.php';

// Druga namestitev je druga mapa z isto bazo, zato pred vsakim zagonom ni config.php.
$namesti = static function (string $predpona) use ($n, $naslov, $config): array {
    @unlink($config);
    $stran = poslji([["$naslov/setup.php", [
        'db_host'        => $n->dbHost,
        'db_name'        => $n->dbIme,
        'db_user'        => PreizkusnaNamestitev::uporabnik(),
        'db_pass'        => PreizkusnaNamestitev::geslo(),
        'db_prefix'      => $predpona,
        'business_name'  => 'Preizkus',
        'admin_password' => 'deset-znakov-ali-vec',
        'timezone'       => 'Europe/Ljubljana',
    ]]], true)[0]['telo'];
    preg_match('/<div class="obvestilo err">(.*?)<\/div>/s', $stran, $napaka);
    clearstatcache();

    return [
        'uspelo' => str_contains($stran, 'Namestitev končana'),
        'config' => is_file($config),
        'napaka' => trim((string) preg_replace('/\s+/', ' ', strip_tags($napaka[1] ?? ''))),
    ];
};
$tabele = static fn(string $predpona) => count(array_filter(
    $n->pdo->query('SHOW TABLES')->fetchAll(PDO::FETCH_COLUMN),
    static fn($ime) => str_starts_with($ime, $predpona)
));

echo "Prva namestitev\n";
$izid = $namesti('ai_');
preveri('uspe', $izid, ['uspelo' => true, 'config' => true, 'napaka' => '']);
preveri('ustvari vseh sedem tabel', $tabele('ai_'), 7);
$n->pdo->exec("INSERT INTO ai_inquiries (created_at, name, phone, email) VALUES
    (NOW(), 'Marko Zupan', '041 234 567', 'marko@example.com'), (NOW(), 'Tina Kos', '041 765 432', 'tina@example.com')");

echo "Druga namestitev z isto predpono\n";
$izid = $namesti('ai_');
preveri('povpraševanja prve ostanejo', $n->stevilo('ai_inquiries'), 2);
preveri('se ustavi in ne zapiše nastavitev', [$izid['uspelo'], $izid['config']], [false, false]);
preveri('pove, katere tabele so v napoto', str_contains($izid['napaka'], 'ai_inquiries'), true);

echo "Druga namestitev z drugo predpono\n";
$izid = $namesti('b_');
preveri('uspe', $izid, ['uspelo' => true, 'config' => true, 'napaka' => '']);
preveri('ima svojih sedem tabel', $tabele('b_'), 7);
preveri('povpraševanja prve ostanejo', [$n->stevilo('ai_inquiries'), $n->stevilo('b_inquiries')], [2, 0]);

echo "Ena sama tuja tabela\n";
$n->pdo->exec('CREATE TABLE c_appointments (id INT)');
$izid = $namesti('c_');
preveri('se ustavi, preden kaj ustvari', [$izid['uspelo'], $tabele('c_')], [false, 1]);

echo "vse v redu\n";
