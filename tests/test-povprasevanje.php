<?php
/**
 * Oddaja povpraševanja proti pravi bazi. Zagon: glej tests/pomoc-baza.php.
 *
 * Agent na odgovor čaka 6 s (TIMEOUT_SEKUND v voice-agent/agent.py), nato stranki
 * reče, da sistem ne odgovori, in po navodilu prompta poskusi še enkrat.
 */
require __DIR__ . '/pomoc-baza.php';

$stranka = [
    'name'      => 'Marko Zupan',
    'phone'     => '041 234 567',
    'email'     => 'marko.zupan@example.com',
    'product'   => 'spletna stran',
    'note'      => 'Mizarstvo, rok marec.',
    'confirmed' => true,
];
$oddaj = static fn(string $naslov, array $vsebina) => poslji([["$naslov/tools/submit-inquiry.php", $vsebina]])[0];

$n = new PreizkusnaNamestitev();

echo "Počasna pošta\n";
[, $tiha] = $n->posta('tiho');
$n->nastavi($tiha);
$izid = $oddaj($n->streznik(), $stranka);
preveri('povpraševanje je sprejeto', $izid['json']['success'] ?? null, true);
preveri('odgovor ne čaka na poštni strežnik', $izid['sekund'] < 3, true);
preveri('zapis je v bazi', $n->stevilo('ai_inquiries'), 1);

echo "Obvestilo podjetju\n";
[$posta, $dela] = $n->posta('dela');
$n->nastavi($dela);
$naslov = $n->streznik();
$prvo = $oddaj($naslov, $stranka + ['request_key' => 'klic-1']);
$id   = $prvo['json']['data']['id'];
$sporocila = prejetaPosta($posta, 1);
preveri('pošta pride po odgovoru', count($sporocila), 1);
preveri('v zadevi je številka', $sporocila[0][0], "Novo povpraševanje #$id");

echo "Ponovljena oddaja\n";
$ponovno = $oddaj($naslov, $stranka + ['request_key' => 'klic-1']);
preveri('ista številka', $ponovno['json']['data']['id'], $id);
preveri('brez drugega zapisa', $n->stevilo('ai_inquiries'), 2);

$popravek = $oddaj($naslov, ['phone' => '041 765 432', 'request_key' => 'klic-1'] + $stranka);
preveri('popravljen podatek: ista številka', $popravek['json']['data']['id'], $id);
preveri('popravljen podatek je zapisan', $n->pdo->query("SELECT phone FROM ai_inquiries WHERE id = $id")->fetchColumn(), '041 765 432');
$sporocila = prejetaPosta($posta, 2);
preveri('enaka ponovitev ne pošlje druge pošte, popravek jo', array_column($sporocila, 0), ["Novo povpraševanje #$id", "Popravljeno povpraševanje #$id"]);

$drugo = $oddaj($naslov, $stranka + ['request_key' => 'klic-2']);
preveri('drug ključ je novo povpraševanje', $drugo['json']['data']['id'] > $id, true);

echo "Star agent brez ključa\n";
$a = $oddaj($naslov, $stranka);
$b = $oddaj($naslov, $stranka);
preveri('oddaja dela po starem', $a['json']['success'] && $b['json']['success'], true);
preveri('brez ključa ne ugiba, da gre za ponovitev', $a['json']['data']['id'] === $b['json']['data']['id'], false);

echo "Hkratne ponovitve\n";
$n->nastavi(); // brez pošte
$prej = $n->stevilo('ai_inquiries');
$zahtevki = [];
for ($i = 0; $i < 5; $i++) {
    $zahtevki[] = [$n->streznik() . '/tools/submit-inquiry.php', $stranka + ['request_key' => 'hkrati']];
}
$stevilke = array_map(static fn($i) => $i['json']['data']['id'] ?? null, poslji($zahtevki));
preveri('pet hkratnih zahtevkov dobi eno številko', count(array_unique($stevilke)), 1);
preveri('v bazi je en zapis', $n->stevilo('ai_inquiries') - $prej, 1);

echo "Stara baza, preden lastnik požene SQL\n";
$tabela = static fn() => preg_replace('/ AUTO_INCREMENT=\d+/', '', $n->pdo->query('SHOW CREATE TABLE ai_inquiries')->fetch()['Create Table']);
$sveza  = $tabela();
$sql    = file_get_contents(__DIR__ . '/../sql/povprasevanja-ponovitev.sql');
preg_match('/^-- +(ALTER TABLE .*;)\s*$/m', $sql, $nazaj);
$n->pozeni($nazaj[1]);
$prej = $n->stevilo('ai_inquiries');
$izid = $oddaj($naslov, $stranka + ['request_key' => 'klic-3']);
preveri('oddaja uspe', $izid['json']['success'] ?? null, true);
preveri('zapis je v bazi', $n->stevilo('ai_inquiries') - $prej, 1);

echo "Nadgradnja stare baze\n";
$prej = $n->pdo->query('SELECT id, name, phone, email, product, note, created_at FROM ai_inquiries ORDER BY id')->fetchAll();
$n->pozeni($sql);
preveri('tabela je enaka kot pri novi namestitvi', $tabela(), $sveza);
preveri('obstoječa povpraševanja so nespremenjena', $n->pdo->query('SELECT id, name, phone, email, product, note, created_at FROM ai_inquiries ORDER BY id')->fetchAll(), $prej);
$a = $oddaj($naslov, $stranka + ['request_key' => 'klic-4']);
$b = $oddaj($naslov, $stranka + ['request_key' => 'klic-4']);
preveri('ponovitev zdaj dobi isto številko', $b['json']['data']['id'], $a['json']['data']['id']);

echo "vse v redu\n";
