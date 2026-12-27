<?php
/**
 * Kdaj so sestanki sploh mogoči.
 *
 * Namenoma ločeno od ai_business_hours. Ta tabela pove, kdaj se podjetje oglasi na
 * telefon, in je pri Kreativnem spletu nastavljena na 24 ur. 23. 12. 2026 je Tatjana
 * zato stranki ponudila sestanek ob polnoči in jo izgubila.
 *
 * Privzete vrednosti so v kodi, da veljajo tudi na strežniku, ki novih konstant v
 * config.php še nima.
 */
final class UrnikSestankov
{
    /** Dela prosti dnevi s stalnim datumom. Praznik brez dela prostega dne (npr. 23. 9.) tu ni. */
    private const PROSTI_DNEVI = [
        '01-01', '01-02', '02-08', '04-27', '05-01', '05-02', '06-25',
        '08-15', '10-31', '11-01', '12-25', '12-26',
    ];

    /** Uri, okoli katerih se izbira ponudba. */
    private const CILJ = ['dopoldne' => 10 * 60, 'popoldne' => 14 * 60];

    /**
     * @param int[]    $dnevi  dnevi za sestanke, 1 = ponedeljek ... 7 = nedelja
     * @param string[] $zaprto dodatni zaprti datumi, "2026-12-31"
     */
    public function __construct(
        private int $trajanje = 30,
        private int $delovnihDniPrej = 3,
        private string $od = '09:00',
        private string $do = '16:00',
        private array $dnevi = [1, 2, 3, 4, 5],
        private array $zaprto = [],
        private int $dniNaprej = 14
    ) {
    }

    public static function izNastavitev(): self
    {
        $ura = static fn(string $konstanta, string $privzeto): string =>
            defined($konstanta) && preg_match('/^([01]?\d|2[0-3]):[0-5]\d$/', (string) constant($konstanta))
                ? (string) constant($konstanta)
                : $privzeto;

        return new self(
            max(10, min(defined('APPOINTMENT_MINUTES') ? (int) APPOINTMENT_MINUTES : 30, 240)),
            max(0, defined('APPOINTMENT_LEAD_WORKDAYS') ? (int) APPOINTMENT_LEAD_WORKDAYS : 3),
            $ura('APPOINTMENT_FROM', '09:00'),
            $ura('APPOINTMENT_TO', '16:00'),
            defined('APPOINTMENT_WEEKDAYS') ? (array) APPOINTMENT_WEEKDAYS : [1, 2, 3, 4, 5],
            defined('APPOINTMENT_CLOSED_DATES') ? (array) APPOINTMENT_CLOSED_DATES : [],
            max(1, min(defined('APPOINTMENT_DAYS_AHEAD') ? (int) APPOINTMENT_DAYS_AHEAD : 14, 60))
        );
    }

    public function trajanje(): int
    {
        return $this->trajanje;
    }

    public function dniNaprej(): int
    {
        return $this->dniNaprej;
    }

    /** Prvi dan, na katerega je sestanek mogoč. Dan klica se ne šteje. */
    public function prviDan(DateTimeImmutable $zdaj): DateTimeImmutable
    {
        $dan = $zdaj->setTime(0, 0);
        for ($delovnih = 0; $delovnih < $this->delovnihDniPrej;) {
            $dan = $dan->modify('+1 day');
            if ((int) $dan->format('N') <= 5 && !$this->jeZaprto($dan)) {
                $delovnih++;
            }
        }
        return $dan;
    }

    /**
     * Vsi začetki, ki jih pravila dovolijo, ne glede na zasedenost.
     *
     * @return DateTimeImmutable[]
     */
    public function zacetki(DateTimeImmutable $zdaj): array
    {
        [$uraOd, $minutaOd] = array_map('intval', explode(':', $this->od));
        [$uraDo, $minutaDo] = array_map('intval', explode(':', $this->do));

        $zacetki = [];
        $zadnji  = $zdaj->setTime(0, 0)->modify("+{$this->dniNaprej} days");
        for ($dan = $this->prviDan($zdaj); $dan <= $zadnji; $dan = $dan->modify('+1 day')) {
            if (!in_array((int) $dan->format('N'), $this->dnevi, false) || $this->jeZaprto($dan)) {
                continue;
            }
            $konec = $dan->setTime($uraDo, $minutaDo);
            for (
                $t = $dan->setTime($uraOd, $minutaOd);
                $t->modify("+{$this->trajanje} minutes") <= $konec;
                $t = $t->modify("+{$this->trajanje} minutes")
            ) {
                if ($t > $zdaj) {
                    $zacetki[] = $t;
                }
            }
        }
        return $zacetki;
    }

    /** Ali sme biti sestanek zapisan ob tej uri. Isto pravilo kot pri ponudbi. */
    public function dovoljen(DateTimeImmutable $termin, DateTimeImmutable $zdaj): bool
    {
        foreach ($this->zacetki($zdaj) as $zacetek) {
            if ($zacetek->format('Y-m-d H:i:s') === $termin->format('Y-m-d H:i:s')) {
                return true;
            }
        }
        return false;
    }

    /**
     * Do tri ure na različne dni, izmenično dopoldne in popoldne.
     *
     * Prej je ponudba vzela prvih nekaj zaporednih ur istega dne, torej polnoč, pol enih
     * in ena. Komur ne ustreza prva, mu zato niso ustrezale niti druge.
     *
     * @param DateTimeImmutable[] $prosti
     * @param string|null $del "dopoldne" ali "popoldne", kadar stranka to želi
     * @return array[] pari [izbrana ura, druge proste ure istega dne]
     */
    public function izbor(array $prosti, ?string $del = null): array
    {
        $poDnevih = [];
        foreach ($prosti as $t) {
            $poDnevih[$t->format('Y-m-d')][] = $t;
        }

        $izbor = [];
        foreach ($poDnevih as $ure) {
            $mozne = $del === null
                ? $ure
                : array_filter($ure, static fn($t) => ((int) $t->format('G') < 12) === ($del === 'dopoldne'));
            if (!$mozne) {
                continue;
            }

            $cilj = self::CILJ[$del ?? (count($izbor) % 2 === 0 ? 'dopoldne' : 'popoldne')];
            $oddaljenost = static fn($t) => abs((int) $t->format('G') * 60 + (int) $t->format('i') - $cilj);
            usort($mozne, static fn($a, $b) => $oddaljenost($a) <=> $oddaljenost($b));

            $izbrana = $mozne[0];
            $izbor[] = [$izbrana, array_values(array_filter($ure, static fn($t) => $t != $izbrana))];
            if (count($izbor) === 3) {
                break;
            }
        }
        return $izbor;
    }

    private function jeZaprto(DateTimeImmutable $dan): bool
    {
        if (in_array($dan->format('m-d'), self::PROSTI_DNEVI, true)
            || in_array($dan->format('Y-m-d'), $this->zaprto, true)) {
            return true;
        }

        // Velika noč, velikonočni ponedeljek in binkošti.
        $velikaNoc = self::velikaNoc((int) $dan->format('Y'));
        foreach ([0, 1, 49] as $zamik) {
            if ($dan->format('Y-m-d') === $velikaNoc->modify("+$zamik days")->format('Y-m-d')) {
                return true;
            }
        }
        return false;
    }

    /** Gregorijanski izračun. easter_date() rabi razširitev calendar, ki je na gostovanju morda ni. */
    private static function velikaNoc(int $leto): DateTimeImmutable
    {
        $a = $leto % 19;
        $b = intdiv($leto, 100);
        $c = $leto % 100;
        $h = (19 * $a + $b - intdiv($b, 4) - intdiv($b - intdiv($b + 8, 25) + 1, 3) + 15) % 30;
        $l = (32 + 2 * ($b % 4) + 2 * intdiv($c, 4) - $h - $c % 4) % 7;
        $m = intdiv($a + 11 * $h + 22 * $l, 451);
        $n = $h + $l - 7 * $m + 114;

        return new DateTimeImmutable(sprintf('%d-%02d-%02d', $leto, intdiv($n, 31), $n % 31 + 1));
    }
}
