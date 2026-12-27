<?php
/**
 * Ponudba in rezervacija sestanka proti pravi bazi. Zagon: glej tests/pomoc-baza.php.
 */
require __DIR__ . '/pomoc-baza.php';
require __DIR__ . '/../tools/core/UrnikSestankov.php';

date_default_timezone_set('Europe/Ljubljana');

$n = new PreizkusnaNamestitev();
// Kot na živem strežniku 23. 12. 2026: podjetje odprto 24 ur, stara konstanta, novih ni.
$n->pozeni((string) file_get_contents(__DIR__ . '/../sql/delovni-cas-24-7.sql'));
$stari = ['ALLOWED_TOOLS' => ['appointment'], 'APPOINTMENT_MINUTES' => 30, 'APPOINTMENT_DAYS_AHEAD' => 14, 'APPOINTMENT_LEAD_MIN' => 120];
$n->nastavi($stari);
$naslov  = $n->streznik() . '/tools/appointment.php';
$klici   = static fn(array $vsebina) => poslji([[$naslov, $vsebina]])[0];
$najdi   = static fn(array $vsebina = []) => $klici(['action' => 'find'] + $vsebina)['json']['data'];
$stranka = ['action' => 'book', 'name' => 'Marko Zupan', 'phone' => '041 234 567', 'note' => 'Nova stran.'];

$urnik = new UrnikSestankov();
$zdaj  = new DateTimeImmutable('now');
$ure   = $urnik->zacetki($zdaj);
$prvi  = $urnik->prviDan($zdaj)->format('Y-m-d');

echo "Star agent pošlje samo find\n";
$ponudba = $najdi();
$termini = array_column($ponudba['slots'], 'starts_at');
preveri('tri ponudbe', count($termini), 3);
preveri('prva je na prvi možni dan ob desetih', $termini[0], "$prvi 10:00");
preveri('vsak dan drug', count(array_unique(array_map(static fn($t) => substr($t, 0, 10), $termini))), 3);
preveri('izmenično dopoldne in popoldne', array_map(static fn($t) => substr($t, 11), $termini), ['10:00', '14:00', '10:00']);
preveri('druge ure prvega dne', in_array('11:00', $ponudba['slots'][0]['other_times'], true), true);
preveri('dolžina ostane v odgovoru', $ponudba['duration_min'], 30);
preveri('brez opombe', isset($ponudba['note']), false);

echo "Želje stranke\n";
$jutri = $najdi(['from_date' => $zdaj->modify('+1 day')->format('Y-m-d')]);
preveri('prezgodnji datum: prvi možni termin', $jutri['slots'][0]['starts_at'], "$prvi 10:00");
preveri('prezgodnji datum: pove, da ni mogoče', str_contains($jutri['note'], 'ni mogoč'), true);
preveri('popoldne', substr($najdi(['part_of_day' => 'popoldne'])['slots'][0]['starts_at'], 11), '14:00');
$poznejsi = $ure[array_key_last($ure)]->format('Y-m-d');
preveri('poznejši datum', $najdi(['from_date' => $poznejsi])['slots'][0]['starts_at'], "$poznejsi 10:00");
$predalec = $najdi(['from_date' => $zdaj->modify('+90 days')->format('Y-m-d')]);
preveri('predaleč: ponudi, kar je, in to pove', [count($predalec['slots']), isset($predalec['note'])], [3, true]);
preveri('neveljaven datum ni okvara', $klici(['action' => 'find', 'from_date' => '2027-02-31'])['status'], 400);
preveri('prazna polja so kot brez njih', $najdi(['from_date' => '', 'part_of_day' => ''])['slots'], $ponudba['slots']);

echo "Rezervacija po istih pravilih\n";
$sobota = (new DateTimeImmutable('next saturday'))->modify('+7 days')->format('Y-m-d');
foreach ([
    'polnoč'             => "$prvi 00:00",
    'pred deveto'        => "$prvi 08:30",
    'konec po 16. uri'   => "$prvi 16:00",
    'med termini'        => "$prvi 10:10",
    'jutri'              => $zdaj->modify('+1 day')->format('Y-m-d') . ' 10:00',
    'sobota'             => "$sobota 10:00",
    'mimo'               => '2026-01-07 10:00',
    'čez dve leti'       => $zdaj->modify('+2 years')->format('Y-m-d') . ' 10:00',
] as $opis => $t) {
    preveri("$opis: ni zapisan", $klici(['starts_at' => $t] + $stranka)['json']['data']['booked'] ?? null, false);
}
preveri('v bazi ni ničesar', $n->stevilo('ai_appointments'), 0);

$izid = $klici(['starts_at' => "$prvi 10:00"] + $stranka)['json']['data'];
preveri('dovoljen termin je zapisan', [$izid['booked'], $n->stevilo('ai_appointments')], [true, 1]);
$enajsta = "$prvi 11:00";
preveri('ura iz other_times je zapisana', $klici(['starts_at' => $enajsta] + $stranka)['json']['data']['booked'], true);
$po = $najdi()['slots'][0];
preveri('zasedena ura ni več ponujena', [$po['starts_at'], in_array('11:00', $po['other_times'], true)], ["$prvi 09:30", false]);
$zaseden = $klici(['starts_at' => $enajsta] + $stranka)['json']['data'];
preveri('zaseden termin', [$zaseden['booked'], str_contains($zaseden['note'], 'zaseden')], [false, true]);

echo "Obvestilo podjetju\n";
$prosti = array_values(array_filter(
    array_map(static fn($t) => $t->format('Y-m-d H:i'), $ure),
    static fn($t) => !str_starts_with($t, $prvi)
));
[$posta, $dela] = $n->posta('dela');
$n->nastavi($dela + $stari);
$n->pdo->exec('DELETE FROM ai_appointments');
$dolga  = str_repeat('Prenova strani s katalogom. ', 40) . 'Konec.';
$izid   = $klici(['starts_at' => $prosti[0], 'note' => $dolga] + $stranka)['json']['data'];
preveri('dolga opomba rezervacije ne ustavi', $izid['booked'] ?? null, true);
[$zadeva, $telo] = prejetaPosta($posta, 1)[0];
$termin = new DateTimeImmutable($prosti[0]);
preveri('v zadevi sta številka in ura', [str_contains($zadeva, "#{$izid['id']}:"), str_ends_with($zadeva, 'ob ' . $termin->format('G:i'))], [true, true]);
foreach (['ime' => 'Marko Zupan', 'telefon' => '041 234 567', 'datum' => $termin->format('d.m.Y'), 'cela opomba' => $dolga] as $kaj => $vrednost) {
    preveri("v pošti je $kaj", str_contains($telo, $vrednost), true);
}
$klici(['starts_at' => $prosti[0]] + $stranka);
$klici(['starts_at' => "$prvi 00:00"] + $stranka);
$klici(['starts_at' => $prosti[1]] + $stranka);
preveri('zavrnjena rezervacija ne pošlje pošte', count(prejetaPosta($posta, 3)), 2);

[, $tiha] = $n->posta('tiho');
$n->nastavi($tiha + $stari);
$izid = $klici(['starts_at' => $prosti[2]] + $stranka);
preveri('poštni strežnik molči: termin je potrjen', $izid['json']['data']['booked'] ?? null, true);
preveri('poštni strežnik molči: odgovor ne čaka', $izid['sekund'] < 3, true);
$n->nastavi(['SMTP_PORT' => 9] + $dela + $stari);
$naslov = $n->streznik() . '/tools/appointment.php'; // prejšnji še čaka na pošto
$izid   = poslji([[$naslov, ['starts_at' => $prosti[3]] + $stranka]])[0];
preveri('pošta ne dela: termin je potrjen', $izid['json']['data']['booked'] ?? null, true);
preveri('vsi štirje termini so v bazi', $n->stevilo('ai_appointments'), 4);

echo "Hkratni klici\n";
$n->nastavi($stari);
$n->pdo->exec('DELETE FROM ai_appointments');
$strezniki = array_map(static fn() => $n->streznik() . '/tools/appointment.php', range(1, 8));
$dvojni = $brez = 0;
for ($i = 0; $i < 30; $i++) {
    $izidi = poslji(array_map(static fn($s) => [$s, ['starts_at' => $prosti[$i]] + $stranka], $strezniki));
    $uspelo = count(array_filter($izidi, static fn($i) => $i['json']['data']['booked'] ?? false));
    $dvojni += $uspelo > 1 ? 1 : 0;
    $brez   += $uspelo < 1 ? 1 : 0;
}
preveri('30-krat po 8 klicev na isti termin: dvojnih rezervacij', $dvojni, 0);
preveri('vsakič ga nekdo dobi', $brez, 0);
preveri('v bazi je po en zapis na termin', $n->stevilo('ai_appointments'), 30);

$n->pdo->exec('DELETE FROM ai_appointments');
$zahtevki = [];
foreach ($strezniki as $i => $s) {
    $zahtevki[] = [$s, ['starts_at' => $prosti[$i]] + $stranka];
}
$uspelo = count(array_filter(poslji($zahtevki), static fn($i) => $i['json']['data']['booked'] ?? false));
preveri('osem hkratnih klicev na različne termine: vsi dobijo svojega', $uspelo, 8);

echo "\nvse v redu\n";
