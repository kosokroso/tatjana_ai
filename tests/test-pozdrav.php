<?php
/**
 * Samotest pozdrava in odgovora na vprašanje o robotu.
 * Zagon: glej tests/pomoc-baza.php.
 *
 * Klicatelj mora v prvem stavku izvedeti, da govori z digitalno asistentko, in pred
 * prvim vprašanjem, da se klic snema.
 */
require __DIR__ . '/pomoc-baza.php';

$n      = new PreizkusnaNamestitev();
$naslov = $n->streznik() . '/ai/agent-config.php';

$nastavitve = static function (array $konstante) use ($n, $naslov): array {
    $n->nastavi($konstante + [
        'ASSISTANT_NAME'         => 'Tatjana',
        'BUSINESS_NAME'          => 'Kreativni Splet',
        'BUSINESS_NAME_RODILNIK' => 'Kreativnega spleta',
    ]);
    [$izid] = poslji([[$naslov, []]]);
    preveri('agent dobi nastavitve', $izid['status'], 200);
    return $izid['json'];
};

$predstavitev = 'Pozdravljeni, tukaj Tatjana, digitalna asistentka podjetja Kreativni Splet.';
$snemanje     = 'Klic se snema zaradi kakovosti storitve.';
$vprasanje    = 'Kako vam lahko pomagam?';

$odgovor = $nastavitve(['CALL_RECORDING_NOTICE' => $snemanje]);
preveri('pozdrav pove, da je asistentka digitalna in da se klic snema', $odgovor['greeting'], "$predstavitev $snemanje $vprasanje");

// Strežnik, postavljen pred obvestilom, konstante v config.php nima, klic pa se vseeno snema.
preveri('brez nastavitve velja običajno obvestilo', $nastavitve([])['greeting'], "$predstavitev $snemanje $vprasanje");
preveri('lastno obvestilo ostane', $nastavitve(['CALL_RECORDING_NOTICE' => 'Pogovor snemamo'])['greeting'], "$predstavitev Pogovor snemamo. $vprasanje");
preveri('prazna nastavitev obvestilo izklopi', $nastavitve(['CALL_RECORDING_NOTICE' => ''])['greeting'], "$predstavitev $vprasanje");
preveri('brez imena podjetja je stavek še vedno cel', $nastavitve(['BUSINESS_NAME' => '', 'BUSINESS_NAME_RODILNIK' => ''])['greeting'], "Pozdravljeni, tukaj Tatjana, digitalna asistentka. $snemanje $vprasanje");

preg_match('/Sogovornik: "A si ti robot\?"\RTi: "([^"]+)"/u', $odgovor['system_prompt'], $m);
preveri(
    'na vprašanje o robotu odgovori naravnost',
    $m[1] ?? '',
    'Da, sem digitalna asistentka, ne človek. Povejte, kaj potrebujete, ali pa vas pokliče sodelavec.'
);

echo "\nvse v redu\n";
