<?php
/**
 * Osnovni razred za vse toole.
 *
 * Tool prejme vhodne podatke kot polje in vrne ToolResponse. Ne ve, ali je
 * bil poklican prek HTTP ali neposredno iz chat sloja, in ne ve, od kod
 * adapter jemlje podatke.
 */
abstract class Tool
{
    /** @var AdapterInterface */
    protected $adapter;

    public function __construct(AdapterInterface $adapter)
    {
        $this->adapter = $adapter;
    }

    /** Ime toola, kot ga uporablja HTTP pot in AI definicija. */
    abstract public function name(): string;

    /**
     * @param array $input Dekodiran JSON zahtevka.
     * @throws ToolInputException ob neveljavnem vhodu
     */
    abstract public function handle(array $input): ToolResponse;

    // ----------------------------------------------------------------
    // Pomočniki za validacijo vhoda
    // ----------------------------------------------------------------

    /**
     * @throws ToolInputException
     */
    protected function requireString(array $input, string $key, int $maxLength = 200): string
    {
        $value = $this->optionalString($input, $key, $maxLength);
        if ($value === null || $value === '') {
            throw new ToolInputException("Manjka obvezen parameter '{$key}'.");
        }
        return $value;
    }

    /**
     * @throws ToolInputException
     */
    protected function optionalString(array $input, string $key, int $maxLength = 200): ?string
    {
        if (!array_key_exists($key, $input) || $input[$key] === null) {
            return null;
        }
        if (is_int($input[$key]) || is_float($input[$key])) {
            $input[$key] = (string) $input[$key];
        }
        if (!is_string($input[$key])) {
            throw new ToolInputException("Parameter '{$key}' mora biti besedilo.");
        }
        $value = trim($input[$key]);
        if (mb_strlen($value) > $maxLength) {
            throw new ToolInputException("Parameter '{$key}' je predolg (največ {$maxLength} znakov).");
        }
        return $value;
    }

    /**
     * Vrednost mora biti ena od naštetih — prepreči, da bi model izmislil akcijo.
     *
     * @throws ToolInputException
     */
    protected function enumValue(array $input, string $key, array $allowed, ?string $default = null): ?string
    {
        $value = $this->optionalString($input, $key, 40);
        if ($value === null || $value === '') {
            return $default;
        }
        if (!in_array($value, $allowed, true)) {
            throw new ToolInputException(
                "Neveljavna vrednost za '{$key}'. Dovoljeno: " . implode(', ', $allowed) . '.'
            );
        }
        return $value;
    }

    /**
     * @throws ToolInputException
     */
    protected function requireId(array $input, string $key): int
    {
        $raw = $this->requireString($input, $key, 20);
        // Dovolimo "10005", " 10005 " in "#10005" — stranke številke narekujejo različno.
        $digits = (string) preg_replace('/\D+/', '', $raw);
        if ($digits === '' || !ctype_digit($digits)) {
            throw new ToolInputException("Parameter '{$key}' mora biti številka.");
        }
        return (int) $digits;
    }

    // ----------------------------------------------------------------
    // Obvestilo podjetju
    // ----------------------------------------------------------------

    /**
     * Pošlje podjetju pošto, ko je odgovor stranki že oddan.
     *
     * Zapis je takrat v bazi, zato počasna ali neuspela pošta ne vpliva več nanj.
     * Vrednosti stranke spadajo v telo, nikoli v zadevo: znak za novo vrstico bi v
     * glavi omogočil zlorabo strežnika za pošiljanje neželene pošte.
     *
     * @param string[] $lines
     */
    protected function obvestiPodjetje(string $subject, array $lines): void
    {
        register_shutdown_function(static function () use ($subject, $lines): void {
            if (class_exists('Endpoint', false)) {
                Endpoint::oddajPredKoncem();
            }
            try {
                self::posljiPodjetju($subject, implode("\n", array_map('trim', $lines)));
            } catch (Throwable $e) {
                error_log(static::class . ": obvestila \"{$subject}\" ni bilo mogoce poslati: " . $e->getMessage());
            }
        });
    }

    private static function posljiPodjetju(string $subject, string $body): void
    {
        $to   = defined('INQUIRY_EMAIL_TO')   ? trim(INQUIRY_EMAIL_TO)   : '';
        $from = defined('INQUIRY_EMAIL_FROM') ? trim(INQUIRY_EMAIL_FROM) : '';

        if ($to === '' || !filter_var($to, FILTER_VALIDATE_EMAIL)) {
            return;
        }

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
            throw new RuntimeException('SMTP ni nastavljen, mail() pa na tem strezniku ni na voljo');
        }

        $headers = "MIME-Version: 1.0\r\n"
            . "Content-Type: text/plain; charset=UTF-8\r\n";
        if ($from !== '' && filter_var($from, FILTER_VALIDATE_EMAIL)) {
            $headers .= 'From: ' . $from . "\r\n";
        }

        if (!@mail($to, '=?UTF-8?B?' . base64_encode($subject) . '?=', $body, $headers)) {
            throw new RuntimeException('mail() je vrnil napako');
        }
    }
}

/**
 * Vhod ni veljaven. Endpoint to prevede v 400 s čistim sporočilom,
 * namesto da bi PHP vrnil 500.
 */
class ToolInputException extends InvalidArgumentException
{
}
