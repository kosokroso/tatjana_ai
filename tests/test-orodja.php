<?php
/**
 * Samotest izklopljenih terminov. Zagon: glej tests/pomoc-baza.php.
 *
 * Orodje je izklopljeno šele, ko zanj ne ve niti asistentka. Sam odgovor 404 bi pomenil,
 * da termin ponudi, nato pa se opraviči za okvaro.
 */
require __DIR__ . '/pomoc-baza.php';

$koren  = dirname(__DIR__);
$n      = new PreizkusnaNamestitev();
$naslov = $n->streznik() . '/ai/agent-config.php';

$nastavitve = static function (array $orodja) use ($n, $naslov): array {
    $n->nastavi(['ALLOWED_TOOLS' => $orodja]);
    [$izid] = poslji([[$naslov, []]]);
    preveri('agent dobi nastavitve', $izid['status'], 200);
    return $izid['json'];
};
$sestanki = static function (string $prompt): string {
    preg_match('/^## Sestanki\R.*?(?=^## )/msu', str_replace("\r\n", "\n", $prompt), $m);
    return $m[0] ?? '';
};

$brez    = ['product-lookup', 'business-info', 'submit-inquiry', 'knowledge-lookup'];
$izvirni = (string) file_get_contents("$koren/ai/system-prompt.txt");

$odgovor = $nastavitve([...$brez, 'appointment']);
preveri('vklopljeni termini: agent izve, katera orodja ima', $odgovor['tools'] ?? null, [...$brez, 'appointment']);
preveri('vklopljeni termini: navodila so nespremenjena', $sestanki($odgovor['system_prompt']), $sestanki($izvirni));

$odgovor = $nastavitve($brez);
preveri('izklopljeni termini: agent izve, da jih ni', $odgovor['tools'] ?? null, $brez);
$razdelek = $sestanki($odgovor['system_prompt']);
preveri('izklopljeni termini: navodila ne omenjajo orodja', preg_match('/orodj|spoken|rezerviraj /u', $razdelek), 0);
preveri('izklopljeni termini: željo zapiše kot povpraševanje', str_contains($razdelek, 'povpraševanje'), true);
foreach (['## Povpraševanj', '## Kadar orodje javi napako', '## Posebnosti telefonskega pogovora'] as $naslovRazdelka) {
    preveri(
        "izklopljeni termini: razdelek \"$naslovRazdelka\" ostane",
        str_contains($odgovor['system_prompt'], $naslovRazdelka),
        str_contains($izvirni, $naslovRazdelka) || str_starts_with($naslovRazdelka, '## Posebnosti')
    );
}

foreach (['config.example.php', 'setup.php'] as $datoteka) {
    preg_match('/^define\(\'ALLOWED_TOOLS\', \[(.*?)\]\);/m', (string) file_get_contents("$koren/$datoteka"), $m);
    preveri("$datoteka: nova stranka začne brez terminov", str_contains($m[1] ?? 'appointment', 'appointment'), false);
}

echo "\nvse v redu\n";
