<?php
/**
 * Pomoč preizkusom, ki potrebujejo pravo bazo MySQL ali MariaDB.
 *
 * SQLite (test-iskanje.php) ne pokaže zaklepanja, dolžine stolpcev in
 * ON DUPLICATE KEY. Priprava: poljubna prazna MariaDB na tem računalniku, nato
 *
 *   TEST_DB_PORT=33306 TEST_DB_USER=root TEST_DB_PASS=geslo \
 *     php -d extension=pdo_mysql tests/test-povprasevanje.php
 *
 * Žive baze se ne more dotakniti: gostitelj je vedno 127.0.0.1, baza dobi
 * naključno ime in se na koncu izbriše. Aplikacija teče iz kopije v začasni mapi
 * s svojim config.php, pravega ne prebere.
 */
if (PHP_SAPI !== 'cli') {
    http_response_code(404); // mapa tests/ je na strežniku dosegljiva iz brskalnika
    exit;
}

// Datoteka je hkrati lažni poštni strežnik, ki teče v svojem procesu.
if (realpath((string) ($argv[0] ?? '')) === __FILE__ && ($argv[1] ?? '') === 'posta') {
    laznaPosta((int) $argv[2], (string) $argv[3], (string) $argv[4]);
    exit;
}

function preveri(string $opis, $dobljeno, $pricakovano): void
{
    if ($dobljeno !== $pricakovano) {
        fwrite(STDERR, "NAPAKA $opis: dobil " . var_export($dobljeno, true) . ', pričakoval ' . var_export($pricakovano, true) . "\n");
        exit(1);
    }
    echo "  ok  $opis\n";
}

final class PreizkusnaNamestitev
{
    public PDO $pdo;
    public string $mapa;
    public string $dbHost;
    public string $dbIme;
    /** @var resource[] */
    private array $procesi = [];

    public function __construct(bool $sShemo = true)
    {
        $port = (int) getenv('TEST_DB_PORT');
        if ($port === 0 || !extension_loaded('pdo_mysql')) {
            // Ne 0: preskočen preizkus ne sme izgledati kot uspešen.
            fwrite(STDERR, "NI POGNANO: potrebna sta TEST_DB_PORT in razširitev pdo_mysql (glej tests/pomoc-baza.php).\n");
            exit(2);
        }

        $this->dbHost = '127.0.0.1;port=' . $port;
        $this->dbIme  = 'tatjana_preizkus_' . bin2hex(random_bytes(4));
        $this->pdo    = new PDO('mysql:host=' . $this->dbHost, self::uporabnik(), self::geslo(), [
            PDO::ATTR_ERRMODE            => PDO::ERRMODE_EXCEPTION,
            PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
        ]);
        $this->pdo->exec("CREATE DATABASE {$this->dbIme} CHARACTER SET utf8mb4");
        $this->pdo->exec("USE {$this->dbIme}");
        $this->pdo->exec("SET sql_mode = 'STRICT_TRANS_TABLES,NO_ENGINE_SUBSTITUTION', NAMES utf8mb4");

        $this->mapa = sys_get_temp_dir() . DIRECTORY_SEPARATOR . $this->dbIme;
        mkdir($this->mapa);
        register_shutdown_function([$this, 'pospravi']);

        $koren = dirname(__DIR__);
        foreach (['tools', 'sql', 'data', 'ai', 'cron'] as $podmapa) {
            self::prepisi("$koren/$podmapa", "{$this->mapa}/$podmapa");
        }
        foreach (['bootstrap.php', 'setup.php'] as $datoteka) {
            copy("$koren/$datoteka", "{$this->mapa}/$datoteka");
        }

        if ($sShemo) {
            $this->pozeni((string) file_get_contents("$koren/sql/schema.sql"));
        }
    }

    public static function uporabnik(): string
    {
        return getenv('TEST_DB_USER') ?: 'root';
    }

    public static function geslo(): string
    {
        return (string) getenv('TEST_DB_PASS');
    }

    /** Požene datoteko SQL stavek za stavkom, kot phpMyAdmin. */
    public function pozeni(string $sql): void
    {
        $sql = (string) preg_replace('/^--.*$/m', '', $sql);
        foreach (array_filter(array_map('trim', explode(';', $sql))) as $stavek) {
            $this->pdo->exec($stavek);
        }
    }

    public function stevilo(string $tabela): int
    {
        return (int) $this->pdo->query("SELECT COUNT(*) FROM $tabela")->fetchColumn();
    }

    /** Zapiše config.php kopije. Konstante, ki jih preizkus ne poda, ostanejo privzete. */
    public function nastavi(array $dodatno = []): void
    {
        $konstante = $dodatno + [
            'TIMEZONE'      => 'Europe/Ljubljana',
            'DB_HOST'       => $this->dbHost,
            'DB_NAME'       => $this->dbIme,
            'DB_USER'       => self::uporabnik(),
            'DB_PASS'       => self::geslo(),
            'DB_PREFIX'     => 'ai_',
            'ALLOWED_TOOLS' => ['submit-inquiry', 'knowledge-lookup'],
            'LOG_DIR'       => $this->mapa . '/logs',
            'SYSTEM_PROMPT_FILE' => $this->mapa . '/ai/system-prompt.txt',
            'TOOL_SECRET'   => 'preizkus',
            'BUSINESS_NAME' => 'Preizkus',
        ];
        $php = "<?php\n";
        foreach ($konstante as $ime => $vrednost) {
            $php .= 'define(' . var_export($ime, true) . ', ' . var_export($vrednost, true) . ");\n";
        }
        file_put_contents($this->mapa . '/config.php', $php);
    }

    /** Vgrajeni strežnik PHP nad kopijo. Obdela po en zahtevek, zato jih je za hkratnost treba več. */
    public function streznik(): string
    {
        $vrata = self::prostaVrata();
        $this->zazeni([PHP_BINARY, '-d', 'extension=pdo_mysql', '-S', "127.0.0.1:$vrata", '-t', $this->mapa]);
        self::pocakajNaVrata($vrata);
        return "http://127.0.0.1:$vrata";
    }

    /** Lažni poštni strežnik: "dela" sprejme pošto v datoteko, "tiho" se ne oglasi. */
    public function posta(string $nacin): array
    {
        $vrata = self::prostaVrata();
        $izhod = $this->mapa . "/posta-$vrata.txt";
        touch($izhod);
        $this->zazeni([PHP_BINARY, __DIR__ . '/pomoc-baza.php', 'posta', (string) $vrata, $nacin, $izhod]);
        self::pocakajNaVrata($vrata);

        return [$izhod, [
            'INQUIRY_EMAIL_TO'   => 'podjetje@example.com',
            'INQUIRY_EMAIL_FROM' => 'asistent@example.com',
            'SMTP_HOST'          => '127.0.0.1',
            'SMTP_PORT'          => $vrata,
            'SMTP_SECURE'        => '',
            'SMTP_USER'          => 'asistent@example.com',
            'SMTP_PASS'          => 'x',
        ]];
    }

    private function zazeni(array $ukaz): void
    {
        $dnevnik = ['file', $this->mapa . '/proces-' . count($this->procesi) . '.log', 'w'];
        $proces  = proc_open($ukaz, [['pipe', 'r'], $dnevnik, $dnevnik], $cevi, $this->mapa);
        if ($proces === false) {
            throw new RuntimeException('Procesa ni bilo mogoče zagnati: ' . implode(' ', $ukaz));
        }
        $this->procesi[] = $proces;
    }

    private static function prostaVrata(): int
    {
        $s = stream_socket_server('tcp://127.0.0.1:0');
        $vrata = (int) substr(strrchr((string) stream_socket_get_name($s, false), ':'), 1);
        fclose($s);
        return $vrata;
    }

    private static function pocakajNaVrata(int $vrata): void
    {
        for ($i = 0; $i < 100; $i++) {
            $s = @stream_socket_client("tcp://127.0.0.1:$vrata", $koda, $sporocilo, 0.2);
            if ($s !== false) {
                fclose($s);
                return;
            }
            usleep(50_000);
        }
        throw new RuntimeException("Na vratih $vrata se ni nihče oglasil.");
    }

    private static function prepisi(string $od, string $do): void
    {
        mkdir($do);
        foreach (scandir($od) ?: [] as $ime) {
            if ($ime === '.' || $ime === '..') {
                continue;
            }
            is_dir("$od/$ime") ? self::prepisi("$od/$ime", "$do/$ime") : copy("$od/$ime", "$do/$ime");
        }
    }

    public function pospravi(): void
    {
        foreach ($this->procesi as $proces) {
            proc_terminate($proces);
            proc_close($proces);
        }
        $this->pdo->exec("DROP DATABASE IF EXISTS {$this->dbIme}");
        self::izbrisi($this->mapa);
    }

    private static function izbrisi(string $pot): void
    {
        foreach (scandir($pot) ?: [] as $ime) {
            if ($ime !== '.' && $ime !== '..') {
                is_dir("$pot/$ime") ? self::izbrisi("$pot/$ime") : @unlink("$pot/$ime");
            }
        }
        @rmdir($pot);
    }
}

/**
 * Hkrati pošlje vse zahtevke in počaka na vse odgovore.
 *
 * @param array[] $zahtevki pari [naslov, vsebina]; vsebina kot polje gre v JSON, sicer kot obrazec
 * @return array[] kot zahtevki: 'json', 'telo', 'status', 'sekund'
 */
function poslji(array $zahtevki, bool $obrazec = false): array
{
    $vsi  = curl_multi_init();
    $poti = [];
    foreach ($zahtevki as $i => [$naslov, $vsebina]) {
        $c = curl_init($naslov);
        curl_setopt_array($c, [
            CURLOPT_POST           => true,
            CURLOPT_POSTFIELDS     => $obrazec ? http_build_query($vsebina) : json_encode($vsebina, JSON_UNESCAPED_UNICODE), // kot httpx v agentu
            CURLOPT_RETURNTRANSFER => true,
            CURLOPT_TIMEOUT        => 30,
            CURLOPT_HTTPHEADER     => $obrazec ? [] : ['Content-Type: application/json', 'X-Tool-Secret: preizkus'],
        ]);
        curl_multi_add_handle($vsi, $c);
        $poti[$i] = $c;
    }

    do {
        curl_multi_exec($vsi, $tece);
        curl_multi_select($vsi, 0.05);
    } while ($tece > 0);

    $izidi = [];
    foreach ($poti as $i => $c) {
        $telo = (string) curl_multi_getcontent($c);
        $izidi[$i] = [
            'json'   => json_decode($telo, true),
            'telo'   => $telo,
            'status' => curl_getinfo($c, CURLINFO_RESPONSE_CODE),
            'sekund' => curl_getinfo($c, CURLINFO_TOTAL_TIME),
        ];
    }
    return $izidi;
}

/** Sprejeta pošta: [[zadeva, telo], ...]. Počaka, da je sporočil vsaj $najmanj, največ 5 s. */
function prejetaPosta(string $izhod, int $najmanj): array
{
    for ($i = 0; $i < 100; $i++) {
        $vrstice = file($izhod, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES) ?: [];
        if (count($vrstice) >= $najmanj) {
            break;
        }
        usleep(50_000);
    }
    return array_map(static fn($v) => json_decode($v, true), $vrstice);
}

function laznaPosta(int $vrata, string $nacin, string $izhod): void
{
    $streznik = stream_socket_server("tcp://127.0.0.1:$vrata");
    $odprte   = [];
    while (true) {
        $p = @stream_socket_accept($streznik, 3600);
        if ($p === false) {
            continue;
        }
        if ($nacin === 'tiho') {
            $odprte[] = $p; // povezava ostane odprta, odgovora ni
            continue;
        }

        fwrite($p, "220 preizkus\r\n");
        while (($vrstica = fgets($p)) !== false) {
            $ukaz = strtoupper(substr($vrstica, 0, 4));
            if ($ukaz === 'DATA') {
                fwrite($p, "354 naprej\r\n");
                $sporocilo = '';
                while (($v = fgets($p)) !== false && rtrim($v, "\r\n") !== '.') {
                    $sporocilo .= $v;
                }
                [$glave, $telo] = explode("\r\n\r\n", $sporocilo, 2);
                preg_match('/^Subject: (.*)$/m', $glave, $z);
                file_put_contents($izhod, json_encode([
                    mb_decode_mimeheader(trim($z[1] ?? '')),
                    base64_decode($telo),
                ]) . "\n", FILE_APPEND);
                fwrite($p, "250 sprejeto\r\n");
                continue;
            }
            // Uporabnik in geslo prideta v dveh vrsticah brez ukaza.
            static $prijava = 0;
            if ($ukaz === 'AUTH') {
                $prijava = 2;
                fwrite($p, "334 VXNlcm5hbWU6\r\n");
            } elseif ($prijava > 0) {
                fwrite($p, --$prijava === 0 ? "235 ok\r\n" : "334 UGFzc3dvcmQ6\r\n");
            } elseif ($ukaz === 'QUIT') {
                fwrite($p, "221 adijo\r\n");
                break;
            } else {
                fwrite($p, "250 ok\r\n");
            }
        }
        fclose($p);
    }
}
