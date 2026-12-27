<?php
/**
 * Adapter za neposredno MySQL bazo (testna in MVP produkcijska raba).
 *
 * Vse poizvedbe gredo prek pripravljenih stavkov (PDO prepared statements),
 * zato vhod stranke nikoli ne pride v SQL kot besedilo.
 */
final class DirectMySQLAdapter implements AdapterInterface
{
    /** Besede, ki se ujamejo z vsem in ne povejo, kaj stranka išče. */
    private const MASILA = [
        'ali', 'kaj', 'kako', 'kje', 'kdaj', 'kdo', 'zakaj', 'koliko',
        'tudi', 'samo', 'lahko', 'sem', 'ste', 'sta', 'smo', 'mi', 'vi',
        'vas', 'nas', 'vam', 'nam', 'moj', 'vaš', 'vas', 'pri', 'zelo',
        'bi', 'je', 'so', 'in', 'za', 'na', 'se', 'pa', 'ki', 'to', 'ta',
        'me', 'mu', 'ga', 'jo', 'jih', 'bil', 'bilo', 'bila', 'bom', 'bo',
    ];

    /** Enako, a samo pri katalogu: s temi stranka vpraša po ceni ali ponudbi. */
    private const MASILA_KATALOGA = [
        'cena', 'cene', 'ceno', 'cenik', 'stane', 'stanejo', 'imate', 'imam',
        'imamo', 'ima', 'kakšen', 'kakšna', 'kakšno', 'kakšne', 'rad', 'rada',
        'radi', 'želim', 'želimo', 'zanima', 'prosim', 'kot', 'ter', 'od',
        'do', 'po', 'iz', 'ob', 'en', 'ena', 'eno', 'ne', 'ni', 'da', 'če',
        'še', 'že', 'ko', 'si', 'ker', 'kar', 'vse',
    ];

    /**
     * Koreni besed, ki ustrezajo skoraj vsaki storitvi ("izdelava", "podjetje").
     * Vrstni red izboljšajo, sami pa niso razlog, da je storitev zadetek.
     */
    private const SPLOSNI_KORENI = [
        'izdel', 'podje', 'potre', 'stori', 'ponud', 'nov', 'nova', 'novo',
        'nove', 'novi', 'majhn', 'manjš',
    ];

    /**
     * Besede, ki so v skoraj vsakem vprašanju ali zapisu baze znanja. Vrstni red
     * izboljšajo, same pa niso razlog, da je zapis zadetek: "Ali delate tudi za
     * društva" je našlo vse, kar ima med ključnimi besedami "kaj delate". "Stranka"
     * je tu tudi zato, ker ima isti koren kot "stran".
     */
    private const SPLOSNE_BESEDE_ZNANJA = [
        'delate', 'delamo', 'delajo', 'delo', 'imate', 'imam', 'imajo', 'nudite', 'ponujate',
        'kakšen', 'kakšna', 'vaša', 'vaših', 'vašim', 'želim', 'želite', 'zanima', 'prosim',
        'moram', 'dobim', 'dobite', 'rabim', 'potrebujem', 'mogoče', 'potem', 'podjetje', 'stranka',
    ];

    /** @var PDO|null */
    private $pdo = null;
    /** @var array */
    private $config;
    /** @var string */
    private $prefix;

    /**
     * @param array $config host, name, user, pass, charset, prefix
     */
    public function __construct(array $config)
    {
        $this->config = $config;

        // Imena tabel ne morejo skozi pripravljen stavek, zato se predpona
        // zlepi v SQL. Iz konfiguracije sicer ne pride uporabnikov vnos, a
        // znak zunaj tega nabora bi vseeno pomenil zlomljen ali vrinjen SQL.
        $prefix = (string) ($config['prefix'] ?? '');
        if ($prefix !== '' && !preg_match('/^[A-Za-z0-9_]{1,32}$/', $prefix)) {
            throw new AdapterException('DB_PREFIX sme vsebovati samo črke, številke in podčrtaj.');
        }
        $this->prefix = $prefix;
    }

    /** Ime tabele s predpono, npr. "products" -> "ai_products". */
    private function table(string $name): string
    {
        return $this->prefix . $name;
    }

    private function pdo(): PDO
    {
        if ($this->pdo !== null) {
            return $this->pdo;
        }

        $dsn = sprintf(
            'mysql:host=%s;dbname=%s;charset=%s',
            $this->config['host'],
            $this->config['name'],
            $this->config['charset'] ?? 'utf8mb4'
        );

        try {
            $this->pdo = new PDO($dsn, $this->config['user'], $this->config['pass'], [
                PDO::ATTR_ERRMODE            => PDO::ERRMODE_EXCEPTION,
                PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
                PDO::ATTR_EMULATE_PREPARES   => false,
            ]);
        } catch (PDOException $e) {
            // Sporočilo PDO vsebuje uporabniško ime in gostitelja — ne sme ven.
            error_log('DirectMySQLAdapter: povezava neuspešna: ' . $e->getMessage());
            throw new AdapterException('Povezava s podatkovno bazo ni uspela.');
        }

        return $this->pdo;
    }

    public function searchProducts(string $query, ?string $category = null, int $limit = 10): array
    {
        $tokens = $this->tokenize($query);
        $limit  = max(1, min($limit, 25));

        // Najprej strogo: vsak iskalni izraz se mora pojaviti (AND).
        $rows = $this->runProductSearch($tokens, $category, $limit, 'AND');
        if (!$rows && count($tokens) > 1) {
            // Če ni zadetka, popustimo — stranka je morda dodala odvečne besede.
            // Zadeta mora biti vsaj ena, ki pove, kaj išče: na "izdelava nakita
            // za podjetje" je "ni zadetkov" boljši odgovor od petih storitev, ki
            // omenjajo podjetja.
            $bistveni = array_values(array_diff($tokens, self::SPLOSNI_KORENI)) ?: $tokens;
            $rows = $this->runProductSearch($bistveni, $category, $limit, 'OR', $tokens);
        }

        return array_map([$this, 'mapProduct'], $rows);
    }

    /**
     * @param string[] $tokens     izrazi, ki jih mora storitev vsebovati: vse (AND) ali vsaj enega (OR)
     * @param string[] $razvrstiPo izrazi, po katerih se zadetki razvrstijo; brez njih odločata zaloga in cena
     */
    private function runProductSearch(
        array $tokens,
        ?string $category,
        int $limit,
        string $glue,
        array $razvrstiPo = []
    ): array {
        $where  = ['active = 1'];
        $params = [];

        if ($tokens) {
            // Vsak placeholder sme v pripravljenem stavku (native prepare) nastopiti
            // samo enkrat — zato tri ločene vezave namesto enega :tN, ponovljenega
            // trikrat, kar PDO MySQL zavrne z "Invalid parameter number".
            $clauses = [];
            foreach ($tokens as $i => $token) {
                $keyName = ':t' . $i . 'n';
                $keyDesc = ':t' . $i . 'd';
                $keyCat  = ':t' . $i . 'c';
                $clauses[] = "(name LIKE {$keyName} OR description LIKE {$keyDesc} OR category LIKE {$keyCat})";

                $value               = '%' . $token . '%';
                $params[$keyName]    = $value;
                $params[$keyDesc]    = $value;
                $params[$keyCat]     = $value;
            }
            $where[] = '(' . implode(" {$glue} ", $clauses) . ')';
        }

        if ($category !== null && $category !== '') {
            $where[]         = 'category = :category';
            $params[':category'] = $category;
        }

        // Pri OR zadene že ena beseda, zato šteje, koliko jih je zadetih; ime pove
        // več kot opis. Samo po ceni je "spletna trgovina za prodajo čevljev" vrnila
        // pet najcenejših storitev, trgovine pa ne (13. 12. 2026). Točkuje baza in ne
        // PHP, ker njena primerjava ne loči "š" od "s", katalog pa je pisan oboje.
        $tocke = [];
        foreach ($razvrstiPo as $i => $token) {
            $keyName = ':r' . $i . 'n';
            $keyDesc = ':r' . $i . 'd';
            $keyCat  = ':r' . $i . 'c';
            $tocke[] = "(CASE WHEN name LIKE {$keyName} THEN 3"
                . " WHEN description LIKE {$keyDesc} OR category LIKE {$keyCat} THEN 1 ELSE 0 END)";

            $value            = '%' . $token . '%';
            $params[$keyName] = $value;
            $params[$keyDesc] = $value;
            $params[$keyCat]  = $value;
        }
        $najprej = $tocke ? '(' . implode(' + ', $tocke) . ') DESC, ' : '';

        // Storitve brez objavljene cene (NULL) naj pridejo na konec, ne na zacetek.
        $sql = 'SELECT id, name, category, unit, price_per_unit, price_from, stock_quantity, description
                FROM ' . $this->table('products') . '
                WHERE ' . implode(' AND ', $where) . '
                ORDER BY ' . $najprej . '(stock_quantity > 0) DESC, (price_per_unit IS NULL) ASC, price_per_unit ASC
                LIMIT ' . (int) $limit;

        try {
            $stmt = $this->pdo()->prepare($sql);
            $stmt->execute($params);
            return $stmt->fetchAll();
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::searchProducts: ' . $e->getMessage());
            throw new AdapterException('Iskanje izdelkov ni uspelo.');
        }
    }

    public function getProductById(int $id): ?array
    {
        try {
            $stmt = $this->pdo()->prepare(
                'SELECT id, name, category, unit, price_per_unit, price_from, stock_quantity, description
                 FROM ' . $this->table('products') . ' WHERE id = :id AND active = 1'
            );
            $stmt->execute([':id' => $id]);
            $row = $stmt->fetch();
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::getProductById: ' . $e->getMessage());
            throw new AdapterException('Branje izdelka ni uspelo.');
        }

        return $row ? $this->mapProduct($row) : null;
    }

    public function findOrderById(int $orderId): ?array
    {
        try {
            $stmt = $this->pdo()->prepare(
                'SELECT o.id, o.status, o.order_date, o.delivery_date, o.quantity, o.note,
                        p.name AS product_name, p.unit AS product_unit, p.price_per_unit,
                        c.id AS customer_id, c.name AS customer_name,
                        c.phone AS customer_phone, c.email AS customer_email
                 FROM ' . $this->table('orders') . ' o
                 JOIN ' . $this->table('products') . '  p ON p.id = o.product_id
                 JOIN ' . $this->table('customers') . ' c ON c.id = o.customer_id
                 WHERE o.id = :id'
            );
            $stmt->execute([':id' => $orderId]);
            $row = $stmt->fetch();
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::findOrderById: ' . $e->getMessage());
            throw new AdapterException('Branje naročila ni uspelo.');
        }

        if (!$row) {
            return null;
        }

        return [
            'id'             => (int) $row['id'],
            'status'         => (string) $row['status'],
            'order_date'     => $row['order_date'],
            'delivery_date'  => $row['delivery_date'],
            'quantity'       => (float) $row['quantity'],
            'note'           => $row['note'],
            'product_name'   => $row['product_name'],
            'product_unit'   => $row['product_unit'],
            'price_per_unit' => (float) $row['price_per_unit'],
            'customer_id'    => (int) $row['customer_id'],
            'customer_name'  => $row['customer_name'],
            'customer_phone' => $row['customer_phone'],
            'customer_email' => $row['customer_email'],
        ];
    }

    public function getBusinessHours(): array
    {
        try {
            $stmt = $this->pdo()->query(
                'SELECT day_of_week, opens_at, closes_at, closed FROM ' . $this->table('business_hours') . ' ORDER BY day_of_week'
            );
            $rows = $stmt->fetchAll();
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::getBusinessHours: ' . $e->getMessage());
            throw new AdapterException('Branje delovnega časa ni uspelo.');
        }

        $hours = [];
        foreach ($rows as $row) {
            $day = (int) $row['day_of_week'];
            $hours[$day] = [
                'day_of_week' => $day,
                'opens_at'    => $row['opens_at'] ? substr($row['opens_at'], 0, 5) : null,
                'closes_at'   => $row['closes_at'] ? substr($row['closes_at'], 0, 5) : null,
                'closed'      => (bool) $row['closed'],
            ];
        }

        return $hours;
    }

    public function createInquiry(array $inquiry): array
    {
        $vTabeli   = $this->stolpci('inquiries');
        $vrednosti = [
            ':name'     => $inquiry['name'],
            ':phone'    => $inquiry['phone'],
            ':email'    => $inquiry['email']    ?? null,
            ':product'  => self::zaStolpec($inquiry['product']  ?? null, $vTabeli['product']  ?? 'varchar(160)'),
            ':quantity' => self::zaStolpec($inquiry['quantity'] ?? null, $vTabeli['quantity'] ?? 'varchar(60)'),
            ':note'     => self::zaStolpec($inquiry['note']     ?? null, $vTabeli['note']     ?? 'varchar(500)'),
            ':source'   => $inquiry['source']   ?? 'chat',
        ];
        $stolpci = 'name, phone, email, product, quantity, note, source';
        $mesta   = implode(', ', array_keys($vrednosti));
        $ponovno = '';

        try {
            $kljuc = (string) ($inquiry['request_key'] ?? '');
            if ($kljuc !== '' && isset($vTabeli['request_key'])) {
                $vrednosti[':request_key'] = $kljuc;
                $stolpci .= ', request_key';
                $mesta   .= ', :request_key';
                // Odloči enoličen indeks in ne preverba pred zapisom: ponovitev lahko
                // pride, ko prva oddaja še teče.
                $ponovno = ' ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(id), name = VALUES(name),
                    phone = VALUES(phone), email = VALUES(email), product = VALUES(product),
                    quantity = VALUES(quantity), note = VALUES(note)';
            }

            $stmt = $this->pdo()->prepare(
                'INSERT INTO ' . $this->table('inquiries') . " ({$stolpci}, status, created_at)
                 VALUES ({$mesta}, 'new', NOW())" . $ponovno
            );
            $stmt->execute($vrednosti);

            // Baza pri ON DUPLICATE KEY vrne 1 za nov zapis, 2 za spremenjen in 0 za enak.
            $spremembe = [0 => 'none', 1 => 'new'];

            return [
                'id'     => (int) $this->pdo()->lastInsertId(),
                'change' => $spremembe[$stmt->rowCount()] ?? 'updated',
            ];
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::createInquiry: ' . $e->getMessage());
            throw new AdapterException('Povpraševanja ni bilo mogoče shraniti.');
        }
    }

    /**
     * Besedilo, kolikor ga gre v stolpec. Odrezano se konča s "…", da se v skrbniški
     * strani vidi, da ni celo.
     */
    private static function zaStolpec(?string $besedilo, string $vrsta): ?string
    {
        $meja = (int) preg_replace('/\D+/', '', $vrsta);
        if ($besedilo === null || $meja === 0 || mb_strlen($besedilo) <= $meja) {
            return $besedilo;
        }

        return mb_substr($besedilo, 0, $meja - 1) . '…';
    }

    /**
     * Stolpci tabele in njihove vrste, npr. ['phone' => 'varchar(40)'].
     *
     * Obstoječa namestitev dobi nov stolpec šele, ko lastnik ročno požene SQL iz
     * mape sql/. Do takrat mora koda delati po starem. Kadar branje ne uspe, vrne
     * prazno: povpraševanje zaradi same preverbe ne sme pasti.
     *
     * @return array<string, string>
     */
    private function stolpci(string $tabela): array
    {
        try {
            $stmt = $this->pdo()->query('SHOW COLUMNS FROM ' . $this->table($tabela));

            return array_column($stmt->fetchAll(), 'Type', 'Field');
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::stolpci: ' . $e->getMessage());
            return [];
        }
    }

    /** Stanja, ki jih dovoljuje shema. Vrednost od drugod se zavrne. */
    private const STANJA = ['new', 'handled', 'discarded'];

    public function listInquiries(array $filter = []): array
    {
        $where  = [];
        $params = [];

        $status = $filter['status'] ?? '';
        if ($status !== '' && in_array($status, self::STANJA, true)) {
            $where[]           = 'status = :status';
            $params[':status'] = $status;
        }

        $search = trim((string) ($filter['search'] ?? ''));
        if ($search !== '') {
            // Vsako polje dobi svoj placeholder — isti se v pripravljenem
            // stavku ne sme ponoviti.
            $where[] = '(name LIKE :s1 OR phone LIKE :s2 OR email LIKE :s3 OR product LIKE :s4 OR note LIKE :s5)';
            foreach (['s1', 's2', 's3', 's4', 's5'] as $k) {
                $params[':' . $k] = '%' . $search . '%';
            }
        }

        $sqlWhere = $where ? ' WHERE ' . implode(' AND ', $where) : '';
        $limit    = max(1, min((int) ($filter['limit'] ?? 50), 200));
        $offset   = max(0, (int) ($filter['offset'] ?? 0));

        try {
            $stmt = $this->pdo()->prepare(
                'SELECT COUNT(*) FROM ' . $this->table('inquiries') . $sqlWhere
            );
            $stmt->execute($params);
            $total = (int) $stmt->fetchColumn();

            $stmt = $this->pdo()->prepare(
                'SELECT id, created_at, name, phone, email, product, quantity, note, source, status
                 FROM ' . $this->table('inquiries') . $sqlWhere . '
                 ORDER BY id DESC
                 LIMIT ' . $limit . ' OFFSET ' . $offset
            );
            $stmt->execute($params);

            return ['items' => $stmt->fetchAll(), 'total' => $total];
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::listInquiries: ' . $e->getMessage());
            throw new AdapterException('Branje povpraševanj ni uspelo.');
        }
    }

    public function updateInquiryStatus(int $id, string $status): bool
    {
        if (!in_array($status, self::STANJA, true)) {
            throw new AdapterException('Neveljavno stanje povpraševanja.');
        }

        try {
            $stmt = $this->pdo()->prepare(
                'UPDATE ' . $this->table('inquiries') . ' SET status = :status WHERE id = :id'
            );
            $stmt->execute([':status' => $status, ':id' => $id]);

            return $stmt->rowCount() > 0;
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::updateInquiryStatus: ' . $e->getMessage());
            throw new AdapterException('Sprememba stanja ni uspela.');
        }
    }

    public function listProducts(): array
    {
        try {
            $stmt = $this->pdo()->query(
                'SELECT id, name, category, unit, price_per_unit, price_from, stock_quantity,
                        description, active
                 FROM ' . $this->table('products') . '
                 ORDER BY active DESC, category, name'
            );
            return $stmt->fetchAll();
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::listProducts: ' . $e->getMessage());
            throw new AdapterException('Branje storitev ni uspelo.');
        }
    }

    public function saveProduct(array $product): int
    {
        // Cena sme biti prazna — takrat asistent pove "cena po dogovoru".
        // Prazen niz ni isto kot nič: (float)'' bi dal 0 in asistent bi
        // stranki povedal, da je storitev zastonj.
        $cena = $product['price_per_unit'];
        $cena = ($cena === null || $cena === '') ? null : (float) $cena;

        $polja = [
            ':name'        => trim((string) $product['name']),
            ':category'    => (string) $product['category'],
            ':unit'        => (string) $product['unit'],
            ':price'       => $cena,
            ':price_from'  => !empty($product['price_from']) ? 1 : 0,
            ':description' => ($product['description'] ?? '') !== '' ? (string) $product['description'] : null,
            ':active'      => !empty($product['active']) ? 1 : 0,
        ];

        try {
            $id = (int) ($product['id'] ?? 0);

            if ($id > 0) {
                $stmt = $this->pdo()->prepare(
                    'UPDATE ' . $this->table('products') . '
                     SET name = :name, category = :category, unit = :unit,
                         price_per_unit = :price, price_from = :price_from,
                         description = :description, active = :active
                     WHERE id = :id'
                );
                $stmt->execute($polja + [':id' => $id]);
                return $id;
            }

            $stmt = $this->pdo()->prepare(
                'INSERT INTO ' . $this->table('products') . '
                 (name, category, unit, price_per_unit, price_from, description, active, stock_quantity)
                 VALUES (:name, :category, :unit, :price, :price_from, :description, :active, 1)'
            );
            $stmt->execute($polja);

            return (int) $this->pdo()->lastInsertId();
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::saveProduct: ' . $e->getMessage());
            throw new AdapterException('Shranjevanje storitve ni uspelo.');
        }
    }

    // ----------------------------------------------------------------

    private function mapProduct(array $row): array
    {
        return [
            'id'             => (int) $row['id'],
            'name'           => $row['name'],
            'category'       => $row['category'],
            'unit'           => $row['unit'],
            // NULL ostane NULL — pomeni "cena po dogovoru". Pretvorba v (float)
            // bi jo spremenila v 0 in asistent bi stranki povedal, da je zastonj.
            'price_per_unit' => $row['price_per_unit'] === null ? null : (float) $row['price_per_unit'],
            'price_from'     => (bool) ($row['price_from'] ?? false),
            'stock_quantity' => (float) $row['stock_quantity'],
            'description'    => $row['description'],
        ];
    }

    /**
     * Razbije iskalni niz na izraze in daljše skrajša na koren.
     *
     * Slovenščina sklanja: "bukovih peletov" mora najti "Peleti A1 bukev".
     * Skrajšanje na prvih 5 znakov ("bukovih" -> "bukov", "peletov" -> "pelet")
     * pokrije večino sklonov brez pravega lematizatorja.
     *
     * Mašila izpusti. "cena spletne strani" je vrnila AI optimizacijo za 600 €
     * ("ločena postavka" v opisu za bazo vsebuje "cena"), spletne strani za 399 €
     * pa ne (13. 12. 2026). Če so v nizu samo mašila, obdrži vsa.
     *
     * @return string[]
     */
    private function tokenize(string $query): array
    {
        $query  = mb_strtolower(trim($query));
        $parts  = preg_split('/[^\p{L}\p{N}]+/u', $query, -1, PREG_SPLIT_NO_EMPTY) ?: [];
        $bistvene = array_filter(
            $parts,
            static fn($p) => mb_strlen($p) >= 2
                && !in_array($p, self::MASILA, true)
                && !in_array($p, self::MASILA_KATALOGA, true)
        );
        $tokens = [];

        foreach ($bistvene ?: $parts as $part) {
            if (mb_strlen($part) < 2) {
                continue;
            }
            $tokens[] = mb_strlen($part) > 5 ? mb_substr($part, 0, 5) : $part;
            if (count($tokens) >= 6) {
                break;
            }
        }

        return array_values(array_unique($tokens));
    }

    /**
     * Koren besede in vzorec, ki jo v besedilu brez strešic najde tudi v drugem sklonu.
     *
     * Daljša beseda se skrajša na prvih pet črk, enako kot v katalogu. Kratki bi to
     * pustilo končnico ("mizo" ne najde "miza"), zato izgubi končni samoglasnik, v
     * besedilu pa sme imeti največ dve črki več: "vodo" ne sme najti "vodenje".
     *
     * @return array{0: string, 1: string}
     */
    private static function korenBesede(string $beseda): array
    {
        $beseda = self::brezStresic($beseda);
        if (mb_strlen($beseda) > 5) {
            $koren = mb_substr($beseda, 0, 5);
            return [$koren, '/\b' . $koren . '/u'];
        }

        $koren = (string) preg_replace('/[aeiou]$/', '', $beseda);
        return [$koren, '/\b' . $koren . '\w{0,2}\b/u'];
    }

    /** Baza pri LIKE ne loči "š" od "s". Primerjava v PHP mora ravnati enako. */
    private static function brezStresic(string $besedilo): string
    {
        return strtr(mb_strtolower($besedilo), ['č' => 'c', 'ć' => 'c', 'š' => 's', 'ž' => 'z', 'đ' => 'd']);
    }

    public function searchKnowledge(string $query, int $limit = 3): array
    {
        // Locila se drzijo besede: "organizacije?" se z "organizacije" ne ujema.
        $besede = preg_split('/[^\p{L}\p{N}]+/u', mb_strtolower(trim($query)), -1, PREG_SPLIT_NO_EMPTY) ?: [];

        // Mašilne besede se ujamejo z vsem in prinesejo napačen zadetek.
        // "Ali delate tudi za društva" se je ujelo z zapisom "Ali delate tudi za
        // stranke izven vaše okolice", ki govori o geografiji — asistent je nato
        // trdil, da delajo za društva, česar ni vedel nihče.
        $besede = array_filter(
            $besede,
            static fn($b) => mb_strlen($b) >= 4 && !in_array($b, self::MASILA, true)
        );
        $besede = array_slice(array_values(array_unique($besede)), 0, 6);

        if (!$besede) {
            // Vprašanje iz samih mašil ni vprašanje. Prazen izid je pravilnejši
            // od naključnega zadetka.
            return [];
        }

        // Stranka sklanja, zapis pa ima svojo obliko: "delate s kakšnim društvom" do
        // 25. 12. 2026 ni našlo zapisa "Ali delate tudi za društva".
        $vzorci = [];
        foreach ($besede as $beseda) {
            [$koren, $vzorec] = self::korenBesede($beseda);
            $vzorci[$koren] ??= $vzorec;
        }
        $splosni    = array_map(static fn($b) => self::korenBesede($b)[0], self::SPLOSNE_BESEDE_ZNANJA);
        $vsebinski  = array_diff(array_map('strval', array_keys($vzorci)), $splosni) ?: array_keys($vzorci);

        // LIKE in ne MATCH: polnotekstovni indeks slovenscine ne pregiba, zato
        // "drustva" ne najde "drustvo". LIKE z delnim ujemanjem to premosti,
        // pri nekaj sto zapisih pa je hitrost brez pomena.
        $pogoji = [];
        $parametri = [];
        foreach (array_keys($vzorci) as $i => $koren) {
            // Vsaka pojavitev rabi svoj imenovani parameter: isti dvakrat
            // pomeni SQLSTATE[HY093] pri pravih pripravljenih stavkih.
            $kv = ':v' . $i . 'q';
            $ka = ':v' . $i . 'a';
            $kk = ':v' . $i . 'k';
            $pogoji[] = "(question LIKE {$kv} OR answer LIKE {$ka} OR keywords LIKE {$kk})";
            $delno = '%' . $koren . '%';
            $parametri[$kv] = $delno;
            $parametri[$ka] = $delno;
            $parametri[$kk] = $delno;
        }

        // LIMIT tu je zajem kandidatov, ne koncno stevilo zadetkov: omejitev na
        // $limit je rezala pred ocenjevanjem, zato je pravi zadetek lahko ostal
        // zunaj, ocenile pa so se tri nakljucne vrstice. Koren zadene vec vrstic kot
        // cela beseda, zato je zajem vecji od vsake baze, ki jo ureja clovek.
        $sql = 'SELECT id, question, answer, keywords
                FROM ' . $this->table('knowledge') . '
                WHERE active = 1 AND (' . implode(' OR ', $pogoji) . ')
                LIMIT 1000';

        try {
            $stmt = $this->pdo()->prepare($sql);
            $stmt->execute($parametri);
            $vrstice = $stmt->fetchAll();
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::searchKnowledge: ' . $e->getMessage());
            throw new AdapterException('Iskanje po bazi znanja ni uspelo.');
        }

        // Ena sama ujemajoca beseda je prevec ohlapna. "Ali delate tudi za
        // drustva" se je z zapisom "Ali delate tudi za stranke izven vase
        // okolice" ujelo samo na besedi "delate" - in asistent je iz zapisa o
        // geografiji sklepal o drustvih. Zato mora biti zadeta vsaj ena beseda, ki
        // ni splosna, in ko je takih vec, sta potrebni dve tocki.
        $najmanj = count($vsebinski) > 1 ? 2 : 1;

        $tocke     = [];
        $pogostost = array_fill_keys(array_keys($vzorci), 0);
        foreach ($vrstice as $i => $vrstica) {
            $kljucne = self::brezStresic((string) ($vrstica['keywords'] ?? ''));
            $seno    = self::brezStresic($vrstica['question'] . ' ' . $vrstica['answer']);
            foreach ($vzorci as $koren => $vzorec) {
                // Zadetek v kljucnih besedah steje dvojno, ker so te vpisane
                // rocno in povedo temo vnosa. Vprasanje se po masilih skrci na
                // dve besedi; ce glagola v bazi ni nikjer, prag dveh besed ni
                // dosegljiv in pravi vnos pade ven. Lazni zadetek iz vprasanja
                // ali odgovora (zgodba o drustvih zgoraj) s tem ne pridobi nicesar.
                $steje = preg_match($vzorec, $kljucne) ? 2 : (int) preg_match($vzorec, $seno);
                if ($steje > 0) {
                    $tocke[$i][$koren] = $steje;
                    $pogostost[$koren]++;
                }
            }
        }

        $ocenjeni = [];
        foreach ($tocke as $i => $poBesedah) {
            if (!array_intersect_key($poBesedah, array_flip($vsebinski)) || array_sum($poBesedah) < $najmanj) {
                continue;
            }
            // Vrstni red: beseda, ki je v polovici zapisov, o pravem ne pove skoraj nič.
            $ocena = 0.0;
            foreach ($poBesedah as $koren => $steje) {
                $ocena += $steje / sqrt($pogostost[$koren]);
            }
            $ocenjeni[] = ['tocke' => $ocena, 'vrstica' => $vrstice[$i]];
        }

        usort($ocenjeni, static fn($a, $b) => $b['tocke'] <=> $a['tocke']);

        return array_map(
            static fn(array $z) => ['question' => $z['vrstica']['question'], 'answer' => $z['vrstica']['answer']],
            array_slice($ocenjeni, 0, max(1, min($limit, 10)))
        );
    }

    public function listKnowledge(): array
    {
        try {
            $stmt = $this->pdo()->query(
                'SELECT id, question, answer, keywords, active, updated_at
                 FROM ' . $this->table('knowledge') . '
                 ORDER BY active DESC, updated_at DESC'
            );
            return $stmt->fetchAll();
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::listKnowledge: ' . $e->getMessage());
            throw new AdapterException('Branje baze znanja ni uspelo.');
        }
    }

    public function saveKnowledge(array $entry): int
    {
        $polja = [
            'question' => (string) ($entry['question'] ?? ''),
            'answer'   => (string) ($entry['answer'] ?? ''),
            'keywords' => ($entry['keywords'] ?? '') === '' ? null : (string) $entry['keywords'],
            'active'   => !empty($entry['active']) ? 1 : 0,
        ];

        try {
            $id = (int) ($entry['id'] ?? 0);
            if ($id > 0) {
                $stmt = $this->pdo()->prepare(
                    'UPDATE ' . $this->table('knowledge') . '
                     SET question = :question, answer = :answer, keywords = :keywords, active = :active
                     WHERE id = :id'
                );
                $stmt->execute($polja + ['id' => $id]);
                return $id;
            }

            $stmt = $this->pdo()->prepare(
                'INSERT INTO ' . $this->table('knowledge') . ' (question, answer, keywords, active)
                 VALUES (:question, :answer, :keywords, :active)'
            );
            $stmt->execute($polja);
            return (int) $this->pdo()->lastInsertId();
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::saveKnowledge: ' . $e->getMessage());
            throw new AdapterException('Shranjevanje zapisa ni uspelo.');
        }
    }

    public function deleteKnowledge(int $id): bool
    {
        try {
            $stmt = $this->pdo()->prepare('DELETE FROM ' . $this->table('knowledge') . ' WHERE id = :id');
            $stmt->execute(['id' => $id]);
            return $stmt->rowCount() > 0;
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::deleteKnowledge: ' . $e->getMessage());
            throw new AdapterException('Brisanje zapisa ni uspelo.');
        }
    }

    public function findFreeSlots(array $candidates, int $durationMin): array
    {
        if (!$candidates) {
            return [];
        }

        // Dan rezerve na obeh straneh: sestanek, ki se je začel prej, lahko sega v prvi termin.
        $zasedeni = $this->zasedeniTermini(
            reset($candidates)->modify('-1 day'),
            end($candidates)->modify('+1 day')
        );

        return array_values(array_filter(
            $candidates,
            fn(DateTimeImmutable $t): bool => !$this->seKrije($t, $durationMin, $zasedeni)
        ));
    }

    /** @return array[] pari zacetek/konec zasedenih terminov */
    private function zasedeniTermini(DateTimeImmutable $od, DateTimeImmutable $do): array
    {
        try {
            $stmt = $this->pdo()->prepare(
                'SELECT starts_at, duration_min FROM ' . $this->table('appointments') . '
                 WHERE status = :status AND starts_at >= :od AND starts_at < :do'
            );
            $stmt->execute([
                'status' => 'booked',
                'od'     => $od->format('Y-m-d H:i:s'),
                'do'     => $do->format('Y-m-d H:i:s'),
            ]);
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::zasedeniTermini: ' . $e->getMessage());
            throw new AdapterException('Branje terminov ni uspelo.');
        }

        $zasedeni = [];
        foreach ($stmt->fetchAll() as $vrstica) {
            $z = new DateTimeImmutable((string) $vrstica['starts_at']);
            $zasedeni[] = [$z, $z->modify('+' . (int) $vrstica['duration_min'] . ' minutes')];
        }
        return $zasedeni;
    }

    /** @param array[] $zasedeni */
    private function seKrije(DateTimeImmutable $zacetek, int $durationMin, array $zasedeni): bool
    {
        $konec = $zacetek->modify('+' . $durationMin . ' minutes');
        foreach ($zasedeni as [$zasedenOd, $zasedenDo]) {
            if ($zacetek < $zasedenDo && $konec > $zasedenOd) {
                return true;
            }
        }
        return false;
    }

    public function createAppointment(array $appointment): int
    {
        $zacetek = new DateTimeImmutable((string) $appointment['starts_at']);
        $trajanje = max(10, min((int) ($appointment['duration_min'] ?? 30), 240));

        $this->zakleniTermine();
        try {
            // Med tem, ko je stranka povedala ime in telefon, je termin lahko vzel
            // nekdo drug. Preverimo tik pred zapisom, sicer se dve stranki dobita
            // ob isti uri in to opazi sele podjetje.
            if ($this->seKrije($zacetek, $trajanje, $this->zasedeniTermini(
                $zacetek->modify('-1 day'),
                $zacetek->modify('+1 day')
            ))) {
                return 0;
            }

            $stmt = $this->pdo()->prepare(
                'INSERT INTO ' . $this->table('appointments') . '
                 (starts_at, duration_min, name, phone, email, note)
                 VALUES (:starts_at, :duration_min, :name, :phone, :email, :note)'
            );
            $stmt->execute([
                'starts_at'    => $zacetek->format('Y-m-d H:i:s'),
                'duration_min' => $trajanje,
                'name'         => (string) ($appointment['name'] ?? ''),
                'phone'        => (string) ($appointment['phone'] ?? ''),
                'email'        => ($appointment['email'] ?? '') === '' ? null : (string) $appointment['email'],
                'note'         => ($appointment['note'] ?? '') === '' ? null : self::zaStolpec((string) $appointment['note'], 'varchar(600)'),
            ]);
            return (int) $this->pdo()->lastInsertId();
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::createAppointment: ' . $e->getMessage());
            throw new AdapterException('Rezervacija termina ni uspela.');
        } finally {
            $this->odkleniTermine();
        }
    }

    /**
     * Preverba in zapis morata teči brez drugega klica vmes. Enoličen indeks na uri
     * začetka ne zadošča: ne vidi prekrivanja različno dolgih terminov, odpovedan
     * termin pa bi uro zasedel za vedno. Zapora ne rabi spremembe baze, in če PHP med
     * zapisom pade, jo baza sprosti sama.
     */
    private function zakleniTermine(): void
    {
        try {
            $stmt = $this->pdo()->prepare('SELECT GET_LOCK(:ime, 3)');
            $stmt->execute(['ime' => $this->imeZapore()]);
            $dobljena = (int) $stmt->fetchColumn() === 1;
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::zakleniTermine: ' . $e->getMessage());
            $dobljena = false;
        }
        if (!$dobljena) {
            throw new AdapterException('Rezervacija termina ni uspela.');
        }
    }

    private function odkleniTermine(): void
    {
        try {
            $this->pdo()->prepare('SELECT RELEASE_LOCK(:ime)')->execute(['ime' => $this->imeZapore()]);
        } catch (PDOException $e) {
            // Termin je že zapisan; zaporo sprosti konec povezave.
            error_log('DirectMySQLAdapter::odkleniTermine: ' . $e->getMessage());
        }
    }

    /** Zapore veljajo za ves strežnik MySQL, zato je v imenu tudi baza. */
    private function imeZapore(): string
    {
        return 'termini_' . md5($this->config['name'] . '.' . $this->table('appointments'));
    }

    public function listAppointments(array $filter = []): array
    {
        $od = $filter['from'] ?? new DateTimeImmutable('today');

        try {
            $stmt = $this->pdo()->prepare(
                'SELECT id, starts_at, duration_min, name, phone, email, note, status, created_at
                 FROM ' . $this->table('appointments') . '
                 WHERE starts_at >= :od
                 ORDER BY starts_at
                 LIMIT 200'
            );
            $stmt->execute(['od' => $od->format('Y-m-d H:i:s')]);
            return $stmt->fetchAll();
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::listAppointments: ' . $e->getMessage());
            throw new AdapterException('Branje terminov ni uspelo.');
        }
    }

    public function cancelAppointment(int $id): bool
    {
        try {
            $stmt = $this->pdo()->prepare(
                'UPDATE ' . $this->table('appointments') . ' SET status = :status WHERE id = :id'
            );
            $stmt->execute(['status' => 'cancelled', 'id' => $id]);
            return $stmt->rowCount() > 0;
        } catch (PDOException $e) {
            error_log('DirectMySQLAdapter::cancelAppointment: ' . $e->getMessage());
            throw new AdapterException('Odpoved termina ni uspela.');
        }
    }
}
