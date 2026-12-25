<?php
/**
 * Ugibanje številk projektov. Zagon: glej tests/pomoc-baza.php.
 *
 * Številke so zaporedne, telefon podjetja pa je pogosto javen. Kdor ga pozna, bi
 * sicer preizkusil vse po vrsti in ob zadetku slišal ime stranke in stanje.
 */
require __DIR__ . '/pomoc-baza.php';

$n = new PreizkusnaNamestitev();
$n->nastavi(['ALLOWED_TOOLS' => ['order-lookup']]);
$n->pozeni("
INSERT INTO ai_products (id, name, category, unit) VALUES (1, 'Spletna stran', 'splet', 'projekt');
INSERT INTO ai_customers (id, name, phone, email, created_date) VALUES
  (1, 'Zupan mizarstvo', '+38641234567', 'info@zupan.example', '2026-01-05'),
  (2, 'Hrast vrtnarstvo', '+38640111222', 'hrast@hrast.example', '2026-01-05');
INSERT INTO ai_orders (id, customer_id, product_id, order_date) VALUES
  (10012, 1, 1, '2026-11-02'), (10013, 2, 1, '2026-11-02');
");
$naslov  = $n->streznik();
$vprasaj = static fn(int $stevilka, string $kontakt) => poslji([[
    "$naslov/tools/order-lookup.php", ['order_id' => (string) $stevilka, 'verify' => $kontakt],
]])[0]['json'];

echo "Stranka\n";
preveri('sliši stanje svojega projekta', $vprasaj(10012, '041 234 567')['success'], true);
preveri('tuj projekt je kot neobstoječ', $vprasaj(10013, '041 234 567')['error'], $vprasaj(99999, '041 234 567')['error']);

echo "Ugibanje po vrsti\n";
$zapisi = ['041 234 567', '+386 41 234 567', '00386 41 234-567'];
$ugibal = 0;
for ($i = 0; $i < 60; $i++) {
    $ugibal += $vprasaj(10100 + $i, $zapisi[$i % 3])['error_code'] === 'not_found' ? 1 : 0;
}
preveri('60 ugibanj zapored se ustavi pri desetem preverjanju na dan', $ugibal, 7);
$prava = $vprasaj(10012, '041 234 567');
preveri('prava številka potem ne pove ničesar', [$prava['success'], $prava['data']], [false, null]);
preveri('odgovor je enak kot za napačno', $prava, $vprasaj(10999, '041 234 567'));

echo "Drugi\n";
preveri('druga stranka ne čuti ničesar', $vprasaj(10013, 'Hrast@hrast.example')['success'], true);
for ($i = 0; $i < 9; $i++) {
    $vprasaj(10100 + $i, $i % 2 ? 'hrast@hrast.example' : 'HRAST@hrast.example');
}
preveri('meja velja tudi za e-pošto', $vprasaj(10013, 'hrast@hrast.example')['error_code'], 'rate_limited');

echo "Pospravljanje števcev\n";
require __DIR__ . '/../tools/core/RateLimiter.php';
$mapa   = $n->mapa . '/stevci';
$dnevni = new RateLimiter($mapa, 1, 86400);
$dnevni->allow('kontakt');
array_map(static fn($d) => touch($d, time() - 7200), glob("$mapa/*.cnt")); // zadnji poskus pred dvema urama
(new ReflectionMethod(RateLimiter::class, 'purgeStale'))->invoke(new RateLimiter($mapa, 10, 900));
preveri('prijava v admin ne pobriše dnevnega števca', $dnevni->allow('kontakt'), false);

echo "\nvse v redu\n";
