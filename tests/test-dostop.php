<?php
/**
 * Samotest dostopa iz brskalnika. Zagon: php tests/test-dostop.php
 *
 * Pravila bere iz .htaccess in jih preizkusi na vseh datotekah v gitu, zato pade tudi, ko
 * kdo doda novo besedilo ali podatke, ki jih nobeno pravilo ne zapre.
 */
if (PHP_SAPI !== 'cli') {
    http_response_code(404); // mapa tests/ je na strežniku dosegljiva iz brskalnika
    exit;
}

$koren = dirname(__DIR__);

/** Pravila s pogojem (RewriteCond) preskočimo: kaj zaprejo, iz vzorca samega ni razvidno. */
$pravila = [];
$pogoj   = false;
foreach (file("$koren/.htaccess", FILE_IGNORE_NEW_LINES) as $vrstica) {
    if (preg_match('/^\s*RewriteCond\s/', $vrstica)) {
        $pogoj = true;
    } elseif (preg_match('/^\s*RewriteRule\s+(\S+)\s+-\s+\[F\b/', $vrstica, $m)) {
        if (!$pogoj) {
            $pravila[] = $m[1];
        }
        $pogoj = false;
    }
}

$zaprto = static function (string $pot) use ($pravila): bool {
    foreach ($pravila as $vzorec) {
        if (preg_match('#' . $vzorec . '#', $pot)) {
            return true;
        }
    }
    return preg_match('#^(logs|cron)/#', $pot) === 1; // imata svoj .htaccess
};

exec('git -C ' . escapeshellarg($koren) . ' ls-files', $datoteke, $koda);
if ($koda !== 0 || count($datoteke) < 50) {
    fwrite(STDERR, "NAPAKA: seznama datotek ni bilo mogoče prebrati\n");
    exit(1);
}

$napake = [];
foreach ($datoteke as $pot) {
    $odprta = preg_match('#^(ai|tools|admin)/.+\.php$|^[^/]+\.(php|ico|png)$#', $pot) === 1;
    if ($zaprto($pot) === $odprta) {
        $napake[] = ($odprta ? 'zaprta, a jo rabita klic ali skrbnik: ' : 'odprta v brskalnik: ') . $pot;
    }
}
if ($napake) {
    fwrite(STDERR, "NAPAKA:\n  " . implode("\n  ", $napake) . "\n");
    exit(1);
}
echo '  ok  ' . count($datoteke) . " datotek: odprti so samo PHP za klic in skrbnika ter ikoni\n\nvse v redu\n";
