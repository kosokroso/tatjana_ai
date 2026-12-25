<?php
/**
 * Oddaja povpraševanja stranke.
 *
 * Vhod:  { "name": "Janez Novak", "phone": "041 234 567", "email": "janez@example.com",
 *          "product": "napredna spletna stran", "quantity": "1", "note": "..." }
 * Izhod: številka povpraševanja, ki jo asistent pove stranki.
 *
 * Ime, telefon IN e-pošta so obvezni: brez e-pošte podjetje ne more poslati
 * ponudbe, brez telefona pa ne more poklicati nazaj.
 *
 * Povpraševanje NI naročilo. Podjetje stranko pokliče nazaj, potrdi ceno in
 * termin. Asistent tega ne sme predstaviti kot potrjen posel.
 *
 * Zapis v bazo je vir resnice; e-pošta je samo obvestilo. Če pošiljanje ne uspe,
 * povpraševanje vseeno ostane shranjeno in odgovor stranki je enak — sicer bi
 * zaradi težave s poštnim strežnikom izgubili posel.
 */
final class InquiryTool extends Tool
{
    /** Krajša številka skoraj zagotovo pomeni, da je model kaj narobe slišal. */
    private const MIN_PHONE_DIGITS = 8;

    public function name(): string
    {
        return 'submit-inquiry';
    }

    /** Vrednosti, ki jih model vpise namesto manjkajocega podatka. */
    private const NADOMESTKI = [
        'ime', 'ime priimek', 'ime in priimek', 'neznano', 'ni podano', 'ni znano',
        'stranka', 'n/a', 'na', 'xxx', 'test', 'brez', '-', '--', '?', '...',
        'telefon', 'telefonska', 'telefonska stevilka', 'telefonska številka',
        'e-posta', 'e-pošta', 'email', 'aaa', 'abc',
        'example@example.com', 'test@test.com', 'info@example.com',
    ];

    private static function jeNadomestek(string $vrednost): bool
    {
        return in_array(mb_strtolower(trim($vrednost)), self::NADOMESTKI, true);
    }

    public function handle(array $input): ToolResponse
    {
        $name  = $this->requireString($input, 'name', 120);
        // Zapora velja za obe poti, telefon in klepet. Povzetek in potrditev sta
        // edino, kar loči zapisano povpraševanje od napačno slišanega, pravilo v
        // promptu pa je model kdaj preskočil in oddal takoj, ko je izvedel ime.
        if (empty($input['confirmed'])) {
            return ToolResponse::invalidInput(
                'Povpraševanje ni potrjeno. Preberi stranki nazaj ime, telefon, e-pošto in kaj '
                . 'potrebuje, počakaj na izrecno potrditev, nato pošlji znova s confirmed = true.'
            );
        }

        $phone = $this->requireString($input, 'phone', 40);
        $email = $this->requireString($input, 'email', 160);

        // Dolžina teh treh ni razlog za zavrnitev: opis orodja modelu veli, naj
        // zapiše vse, in zavrnjeno povpraševanje je izgubljena stranka. Baza shrani,
        // kolikor gre v stolpec, podjetje pa dobi celo besedilo po pošti.
        $product  = $this->optionalString($input, 'product', PHP_INT_MAX);
        $quantity = $this->optionalString($input, 'quantity', PHP_INT_MAX);
        $note     = $this->optionalString($input, 'note', PHP_INT_MAX);

        // Nadomestki, ki jih model vpise, kadar podatka nima. Zapisano
        // povprasevanje s takim poljem je slabse od nobenega: nekdo ga bo
        // poskusil poklicati. Telefonski agent to lovi ze pri sebi; tu velja
        // za obe poti, torej tudi za klepet na strani.
        foreach (['ime' => $name, 'telefonsko številko' => $phone, 'e-pošto' => $email] as $polje => $vrednost) {
            if (self::jeNadomestek($vrednost)) {
                return ToolResponse::invalidInput(
                    'Za ' . $polje . ' je vpisan nadomestek, ne pravi podatek. Vprašaj stranko '
                    . 'in ne vpisuj ničesar, česar nisi slišala.'
                );
            }
        }

        $digits = (string) preg_replace('/\D+/', '', $phone);
        if (strlen($digits) < self::MIN_PHONE_DIGITS) {
            return ToolResponse::invalidInput(
                'Telefonska številka ni videti popolna. Prosi stranko, naj jo pove še enkrat.'
            );
        }

        if (!filter_var($email, FILTER_VALIDATE_EMAIL)) {
            return ToolResponse::invalidInput(
                'E-poštni naslov ni veljaven. Prosi stranko, naj ga pove še enkrat, po črkah.'
            );
        }

        $inquiry = [
            'name'     => $name,
            'phone'    => $phone,
            'email'    => $email,
            'product'  => $product,
            'quantity' => $quantity,
            'note'     => $note,
            'source'   => 'voice', // klepeta od 17. 10. 2026 ni več, orodje kliče samo telefonski agent
        ];

        // Ključ, ki ga agent ob ponovnem poskusu pošlje enakega. Star agent ga nima.
        $kljuc = $this->optionalString($input, 'request_key', 64);
        $zapis = $this->adapter->createInquiry($inquiry + ['request_key' => $kljuc]);
        $id    = $zapis['id'];

        // Povpraševanje je shranjeno, zato pošta ne sme več vplivati na odgovor.
        // Do 25. 12. 2026 je stranka čakala nanjo: pri počasnem poštnem strežniku je
        // agent po šestih sekundah javil napako in povpraševanje oddal še enkrat.
        if ($zapis['change'] !== 'none') {
            register_shutdown_function(function () use ($id, $inquiry, $zapis): void {
                if (class_exists('Endpoint', false)) {
                    Endpoint::oddajPredKoncem();
                }
                try {
                    $this->notifyBusiness($id, $inquiry, $zapis['change'] === 'updated');
                } catch (Throwable $e) {
                    error_log("InquiryTool: obvestila za povprasevanje #{$id} ni bilo mogoce poslati: " . $e->getMessage());
                }
            });
        }

        return ToolResponse::ok([
            'id'      => $id,
            'message' => 'Povpraševanje je zabeleženo pod številko ' . $id
                . '. Podjetje pripravi ponudbo in jo pošlje na navedeni e-poštni naslov.',
        ]);
    }

    /**
     * Obvestilo podjetju. Vse vrednosti gredo v telo sporočila, nikoli v glave —
     * vrednost z znakom za novo vrstico bi sicer omogočila vrivanje glav
     * (header injection) in zlorabo strežnika za pošiljanje neželene pošte.
     */
    private function notifyBusiness(int $id, array $inquiry, bool $popravek): void
    {
        $to   = defined('INQUIRY_EMAIL_TO')   ? trim(INQUIRY_EMAIL_TO)   : '';
        $from = defined('INQUIRY_EMAIL_FROM') ? trim(INQUIRY_EMAIL_FROM) : '';

        if ($to === '' || !filter_var($to, FILTER_VALIDATE_EMAIL)) {
            return;
        }

        $lines = [
            $popravek
                ? 'Povpraševanje je bilo v istem klicu oddano še enkrat. Velja to sporočilo, ne prejšnje z isto številko.'
                : 'Novo povpraševanje po telefonu.',
            '',
            'Številka:  ' . $id,
            'Ime:       ' . $inquiry['name'],
            'Telefon:   ' . $inquiry['phone'],
            'E-pošta:   ' . ($inquiry['email'] ?? '-'),
            'Izdelek:   ' . ($inquiry['product'] ?? '-'),
            'Količina:  ' . ($inquiry['quantity'] ?? '-'),
            'Opomba:    ' . ($inquiry['note'] ?? '-'),
            '',
            'Prejeto:   ' . date('d.m.Y H:i'),
        ];

        $body    = implode("\n", array_map('trim', $lines));
        $subject = ($popravek ? 'Popravljeno' : 'Novo') . ' povpraševanje #' . $id;

        $mailer = new Mailer([
            'host'    => defined('SMTP_HOST')   ? SMTP_HOST   : '',
            'port'    => defined('SMTP_PORT')   ? SMTP_PORT   : 465,
            'secure'  => defined('SMTP_SECURE') ? SMTP_SECURE : 'ssl',
            'user'    => defined('SMTP_USER')   ? SMTP_USER   : '',
            'pass'    => defined('SMTP_PASS')   ? SMTP_PASS   : '',
        ]);

        if ($mailer->isConfigured()) {
            // Pošiljatelj mora biti naslov na lastni domeni, sicer ga prejemnikovi
            // strežniki zavrnejo zaradi SPF. Naslov stranke gre v telo, ne sem.
            $mailer->send(
                $to,
                $subject,
                $body,
                $from !== '' ? $from : (string) SMTP_USER,
                defined('BUSINESS_NAME') ? BUSINESS_NAME : ''
            );
            return;
        }

        if (!function_exists('mail')) {
            error_log('InquiryTool: SMTP ni nastavljen, mail() pa na tem strezniku ni na voljo');
            return;
        }

        $headers = "MIME-Version: 1.0\r\n"
            . "Content-Type: text/plain; charset=UTF-8\r\n";
        if ($from !== '' && filter_var($from, FILTER_VALIDATE_EMAIL)) {
            $headers .= 'From: ' . $from . "\r\n";
        }

        if (!@mail($to, '=?UTF-8?B?' . base64_encode($subject) . '?=', $body, $headers)) {
            error_log("InquiryTool: obvestila za povprasevanje #{$id} ni bilo mogoce poslati na {$to}");
        }
    }
}
