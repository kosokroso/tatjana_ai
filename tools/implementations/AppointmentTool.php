<?php
/**
 * Naročanje na termin.
 *
 * Vhod:  { "action": "find", "from_date": "2027-01-11", "part_of_day": "popoldne" }
 *        { "action": "book", "starts_at": "...", "name": "...", "phone": "..." }
 *
 * from_date in part_of_day sta neobvezna; starejši agent pošlje samo "find".
 *
 * Možne ure določi UrnikSestankov, zasedene pa so v bazi. Vnaprej pripravljene tabele
 * ni: moral bi jo nekdo vzdrževati, in prvi teden, ko tega ne bi storil, bi asistent
 * ponudil termin, ki ga ni.
 */
final class AppointmentTool extends Tool
{
    private const ACTIONS = ['find', 'book'];

    public function name(): string
    {
        return 'appointment';
    }

    public function handle(array $input): ToolResponse
    {
        $action = $this->enumValue($input, 'action', self::ACTIONS, 'find');
        $zdaj   = new DateTimeImmutable('now');

        return $action === 'book' ? $this->book($input, $zdaj) : $this->find($input, $zdaj);
    }

    private function find(array $input, DateTimeImmutable $zdaj): ToolResponse
    {
        $del    = $this->enumValue($input, 'part_of_day', ['dopoldne', 'popoldne']);
        $zeleno = $this->optionalString($input, 'from_date', 10);
        $zeleno = $zeleno === '' ? null : $zeleno;
        if ($zeleno !== null) {
            $dan = DateTimeImmutable::createFromFormat('!Y-m-d', $zeleno);
            if ($dan === false || $dan->format('Y-m-d') !== $zeleno) {
                return ToolResponse::invalidInput('Želeni datum mora biti v obliki 2027-01-11.');
            }
            $zeleno = $dan;
        }

        $urnik  = UrnikSestankov::izNastavitev();
        $prosti = $this->adapter->findFreeSlots($urnik->zacetki($zdaj), $urnik->trajanje());

        if (!$prosti) {
            return ToolResponse::ok([
                'slots' => [],
                'note'  => 'V naslednjih ' . $urnik->dniNaprej() . ' dneh ni prostega termina. '
                    . 'Ne izmišljaj si ga; ponudi, da zabeležiš povpraševanje in da se javimo.',
            ]);
        }

        $opombe = [];
        $prvi   = $urnik->prviDan($zdaj);
        if ($zeleno !== null && $zeleno < $prvi) {
            $opombe[] = 'Sestanek pred dnem ' . SlovenianDate::longDate($prvi) . ' ni mogoč, tudi izjemoma ne. '
                . 'Povej to in ponudi te termine. Če stranki ne ustrezajo, ponudi klic sodelavca in zabeleži povpraševanje.';
        }

        $odZelenega = array_values(array_filter($prosti, static fn($t) => $zeleno === null || $t >= $zeleno));
        $izbor      = $urnik->izbor($odZelenega, $del);
        if (!$izbor) {
            $izbor    = $urnik->izbor($odZelenega ?: $prosti);
            $opombe[] = 'V želenem času ni prostega termina. Povej to in ponudi te. Če stranki ne ustrezajo, '
                . 'zabeleži povpraševanje z željenim časom.';
        } elseif ($zeleno !== null && $zeleno >= $prvi && $izbor[0][0]->format('Y-m-d') !== $zeleno->format('Y-m-d')) {
            $opombe[] = 'Na želeni dan ni primernega termina. To so prvi po njem.';
        }

        return ToolResponse::ok([
            'duration_min' => $urnik->trajanje(),
            'slots'        => array_map(fn(array $par): array => [
                'starts_at'   => $par[0]->format('Y-m-d H:i'),
                // Model naj pove datum tako, kot ga povedo ljudje: "torek, 29. decembra
                // ob desetih", ne "2026-12-29 10:00".
                'spoken'      => $this->povedano($par[0], $zdaj),
                // Za vprašanje "kaj pa ob enajstih?". Samo ure, ker model dan že ima.
                'other_times' => array_map(static fn($t) => $t->format('H:i'), $par[1]),
            ], $izbor),
        ] + ($opombe ? ['note' => implode(' ', $opombe)] : []));
    }

    private function povedano(DateTimeImmutable $termin, DateTimeImmutable $zdaj): string
    {
        // "Čez štiri dni" mora stranka prešteti sama, zato dlje od pojutrišnjem
        // povemo dan in datum.
        $relativno = $termin < $zdaj->modify('midnight +3 days')
            ? SlovenianDate::relativeDay($termin, $zdaj)
            : null;
        $dan = $relativno ?? SlovenianDate::longDate($termin);

        return $dan . ' ob ' . $termin->format('G:i');
    }

    private function book(array $input, DateTimeImmutable $zdaj): ToolResponse
    {
        $kdaj  = $this->requireString($input, 'starts_at', 20);
        $ime   = $this->requireString($input, 'name', 160);
        $tel   = $this->requireString($input, 'phone', 40);

        $termin = DateTimeImmutable::createFromFormat('Y-m-d H:i', $kdaj)
            ?: DateTimeImmutable::createFromFormat('Y-m-d H:i:s', $kdaj);

        if ($termin === false) {
            return ToolResponse::invalidInput('Termin mora biti v obliki 2026-09-27 10:00.');
        }

        // Uro pošlje model, zato pravila ne smejo veljati samo ob ponudbi.
        $urnik = UrnikSestankov::izNastavitev();
        if (!$urnik->dovoljen($termin, $zdaj)) {
            return ToolResponse::ok([
                'booked' => false,
                'note'   => 'Ob tej uri sestanek ni mogoč in ni zabeležen. Povej to, znova poišči proste termine '
                    . 'in ponudi samo tiste, ki jih dobiš.',
            ]);
        }

        $stevke = (string) preg_replace('/\D+/', '', $tel);
        if (strlen($stevke) < 8) {
            return ToolResponse::invalidInput('Telefonska številka ni videti popolna.');
        }

        $eposta = trim((string) ($input['email'] ?? ''));
        if ($eposta !== '' && !filter_var($eposta, FILTER_VALIDATE_EMAIL)) {
            return ToolResponse::invalidInput('E-poštni naslov ni veljaven.');
        }

        $opomba = trim((string) ($input['note'] ?? ''));
        $id     = $this->adapter->createAppointment([
            'starts_at'    => $termin->format('Y-m-d H:i:s'),
            'duration_min' => $urnik->trajanje(),
            'name'         => $ime,
            'phone'        => $tel,
            'email'        => $eposta,
            'note'         => $opomba,
        ]);

        if ($id === 0) {
            // Nekdo je termin vzel med pogovorom. To ni napaka sistema in model
            // se ne sme opravicevati kot za okvaro - ponuditi mora drugega.
            return ToolResponse::ok([
                'booked' => false,
                'note'   => 'Ta termin je bil pravkar zaseden. Povej to in ponudi drugega s seznama.',
            ]);
        }

        // Termin, za katerega nihče ne ve, je slabši od nobenega.
        $kdajBo = SlovenianDate::longDate($termin) . ' ob ' . $termin->format('G:i');
        $this->obvestiPodjetje("Nov sestanek #{$id}: {$kdajBo}", [
            'Nov sestanek, dogovorjen po telefonu.',
            '',
            'Številka:  ' . $id,
            'Kdaj:      ' . $kdajBo . ' (' . $termin->format('d.m.Y') . ', ' . $urnik->trajanje() . ' minut)',
            'Ime:       ' . $ime,
            'Telefon:   ' . $tel,
            'E-pošta:   ' . ($eposta === '' ? '-' : $eposta),
            'Opomba:    ' . ($opomba === '' ? '-' : $opomba),
            '',
            'Prejeto:   ' . date('d.m.Y H:i'),
        ]);

        return ToolResponse::ok([
            'booked'       => true,
            'id'           => $id,
            'starts_at'    => $termin->format('Y-m-d H:i'),
            'spoken'       => $this->povedano($termin, $zdaj),
            'duration_min' => $urnik->trajanje(),
        ]);
    }
}
