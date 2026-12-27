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
preveri('podjetje ve, da je prišlo po telefonu', strtok($sporocila[0][1], "\n"), 'Novo povpraševanje po telefonu.');
preveri('v bazi je zapisano kot telefonsko', $n->pdo->query("SELECT source FROM ai_inquiries WHERE id = $id")->fetchColumn(), 'voice');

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

echo "Dolga opomba\n";
$opomba = static fn(int $id) => $n->pdo->query("SELECT note FROM ai_inquiries WHERE id = $id")->fetchColumn();
$dolga  = str_repeat('Želi katalog izdelkov, rok marec. ', 40) . 'Konec.'; // 1366 znakov
$obseg  = str_repeat('okoli petdeset podstrani ', 5) . 'in blog';
$izid   = $oddaj($naslov, ['note' => $dolga, 'quantity' => $obseg] + $stranka);
preveri('povpraševanje je sprejeto', $izid['json']['success'] ?? null, true);
$telo = prejetaPosta($posta, 4)[3][1];
preveri('podjetje dobi po pošti celo besedilo', str_contains($telo, $dolga) && str_contains($telo, $obseg), true);
preveri('v bazi je cela opomba', $opomba($izid['json']['data']['id']), $dolga);
$izid = $oddaj($naslov, ['note' => str_repeat('č', 3000)] + $stranka);
preveri('predolga za bazo se odreže z oznako', $opomba($izid['json']['data']['id']), str_repeat('č', 1999) . '…');

echo "Povratni klic brez e-pošte\n";
$prej  = $n->stevilo('ai_inquiries');
$klic  = ['email' => '', 'callback' => true] + $stranka;
$izid  = $oddaj($naslov, $klic);
$zapis = $n->pdo->query('SELECT * FROM ai_inquiries ORDER BY id DESC LIMIT 1')->fetch();
preveri('povpraševanje je sprejeto', $izid['json']['success'] ?? null, true);
preveri('zapisano je brez naslova', [$zapis['phone'], $zapis['email']], ['041 234 567', '']);
preveri('opomba pove, da čaka na klic', $zapis['note'], 'Stranka želi povratni klic. Mizarstvo, rok marec.');
preveri('odgovor ne obljublja ponudbe po e-pošti', str_contains($izid['json']['data']['message'], 'e-poštni'), false);
$telo = prejetaPosta($posta, 6)[5][1];
preveri('podjetje dobi telefon in razlog', [str_contains($telo, '041 234 567'), str_contains($telo, 'želi povratni klic'), str_contains($telo, 'E-pošta:   -')], [true, true, true]);
preveri('z e-pošto se tudi pri klicu zapiše', $oddaj($naslov, ['callback' => true] + $stranka)['json']['success'] ?? null, true);
foreach ([
    'ponudba brez e-pošte'        => ['email' => ''] + $stranka,
    'povratni klic brez telefona' => ['phone' => ''] + $klic,
    'povratni klic z napačno e-pošto' => ['email' => 'marko'] + $klic,
    'povratni klic brez potrditve' => ['confirmed' => false] + $klic,
] as $opis => $vsebina) {
    preveri("$opis: zavrnjeno", $oddaj($naslov, $vsebina)['status'], 400);
}
preveri('zavrnjeno ni zapisano', $n->stevilo('ai_inquiries'), $prej + 2);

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
$sql    = file_get_contents(__DIR__ . '/../sql/povprasevanja-nadgradnja.sql');
preg_match('/^-- +(ALTER TABLE .*;)\s*$/m', $sql, $nazaj);
$n->pozeni($nazaj[1]);
$n->pdo->exec('DELETE FROM ai_inquiries WHERE CHAR_LENGTH(note) > 500');
$n->pdo->exec('ALTER TABLE ai_inquiries MODIFY note VARCHAR(500) NULL');
$prej = $n->stevilo('ai_inquiries');
$izid = $oddaj($naslov, ['note' => $dolga] + $stranka + ['request_key' => 'klic-3']);
preveri('oddaja uspe', $izid['json']['success'] ?? null, true);
preveri('zapis je v bazi', $n->stevilo('ai_inquiries') - $prej, 1);
preveri('opomba je odrezana na stari stolpec', $opomba($izid['json']['data']['id']), mb_substr($dolga, 0, 499) . '…');

echo "Nadgradnja stare baze\n";
$prej = $n->pdo->query('SELECT id, name, phone, email, product, note, created_at FROM ai_inquiries ORDER BY id')->fetchAll();
$n->pozeni($sql);
preveri('tabela je enaka kot pri novi namestitvi', $tabela(), $sveza);
preveri('obstoječa povpraševanja so nespremenjena', $n->pdo->query('SELECT id, name, phone, email, product, note, created_at FROM ai_inquiries ORDER BY id')->fetchAll(), $prej);
$a = $oddaj($naslov, $stranka + ['request_key' => 'klic-4']);
$b = $oddaj($naslov, $stranka + ['request_key' => 'klic-4']);
preveri('ponovitev zdaj dobi isto številko', $b['json']['data']['id'], $a['json']['data']['id']);

echo "vse v redu\n";
