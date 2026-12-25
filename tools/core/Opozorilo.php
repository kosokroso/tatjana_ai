<?php
/**
 * Pošta skrbniku, kadar asistent ne dela, kot bi moral.
 *
 * Gre na ALERT_EMAIL, prazen pomeni INQUIRY_EMAIL_TO. Rabita jo dnevni pregled
 * (cron/opozorila.php) in vratar klicev (ai/call-guard.php).
 */
final class Opozorilo
{
    /** @return string|null razlog, zakaj pošta ni šla; null pomeni, da je poslana */
    public static function poslji(string $zadeva, string $telo): ?string
    {
        $prejemnik = defined('ALERT_EMAIL') ? trim((string) ALERT_EMAIL) : '';
        if ($prejemnik === '') {
            $prejemnik = defined('INQUIRY_EMAIL_TO') ? trim((string) INQUIRY_EMAIL_TO) : '';
        }
        if ($prejemnik === '') {
            return 'ALERT_EMAIL ni nastavljen.';
        }

        $posiljatelj = defined('SMTP_USER') ? (string) SMTP_USER : '';
        try {
            (new Mailer([
                'host'   => defined('SMTP_HOST')   ? SMTP_HOST   : '',
                'port'   => defined('SMTP_PORT')   ? SMTP_PORT   : 465,
                'secure' => defined('SMTP_SECURE') ? SMTP_SECURE : 'ssl',
                'user'   => $posiljatelj,
                'pass'   => defined('SMTP_PASS')   ? SMTP_PASS   : '',
            ]))->send($prejemnik, $zadeva, $telo, $posiljatelj, defined('BUSINESS_NAME') ? BUSINESS_NAME : '');
        } catch (Throwable $e) {
            return $e->getMessage();
        }
        return null;
    }
}
