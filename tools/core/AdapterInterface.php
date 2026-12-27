<?php
/**
 * Vmesnik med tooli in virom podatkov.
 *
 * Tooli govorijo SAMO s tem vmesnikom — nikoli neposredno z bazo ali ERP-jem.
 * Ko podjetje zamenja sistem, napišeš nov adapter, tooli ostanejo enaki.
 *
 * Pravila za implementacije:
 *   - Metode vračajo navadna PHP polja (associative arrays), ne objektov baze.
 *   - Če zapisa ni, vrni null (oz. prazno polje pri seznamih) — ne meči izjem.
 *   - Za resnične napake (baza nedosegljiva) vrzi AdapterException.
 *   - Vrnjena polja imajo vedno enake ključe, ne glede na to, kako jih
 *     posamezen ERP poimenuje interno. Adapter je tisti, ki jih preslika.
 */
interface AdapterInterface
{
    /**
     * Išče izdelke po prostem besedilu (ime ali opis).
     *
     * @return array[] Vsak element: id, name, category, unit, price_per_unit,
     *                 stock_quantity, description
     */
    public function searchProducts(string $query, ?string $category = null, int $limit = 10): array;

    /**
     * @return array|null Enaki ključi kot pri searchProducts()
     */
    public function getProductById(int $id): ?array;

    /**
     * Naročilo skupaj s podatki stranke — tool sam odloči, kaj sme razkriti.
     *
     * @return array|null id, status, order_date, delivery_date, quantity, note,
     *                    product_name, product_unit, price_per_unit,
     *                    customer_id, customer_name, customer_phone, customer_email
     */
    public function findOrderById(int $orderId): ?array;

    /**
     * @return array[] Sedem vrstic, ključ day_of_week (1 = ponedeljek ... 7 = nedelja),
     *                 vsaka: day_of_week, opens_at, closes_at, closed
     */
    public function getBusinessHours(): array;

    /**
     * Shrani povpraševanje stranke in vrne njegovo številko.
     *
     * Edina metoda, ki piše. Pri drugem ERP-ju bo zapis pristal drugam (nov
     * dokument, REST klic), zato spada sem in ne v tool.
     *
     * Z istim request_key vrne isto številko in zapiše zadnje podatke: agent po
     * prekinjeni povezavi ne ve, ali je bila prva oddaja shranjena, in jo ponovi.
     *
     * @param array $inquiry name, phone, email, product, quantity, note, source,
     *                       request_key (neobvezno)
     * @return array{id: int, change: string} change: 'new', 'updated' (ponovitev z
     *               drugimi podatki) ali 'none' (enaka ponovitev)
     * @throws AdapterException če zapisa ni bilo mogoče shraniti
     */
    public function createInquiry(array $inquiry): array;

    /**
     * Povpraševanja za skrbniški pregled, od najnovejšega.
     *
     * @param array $filter status ('new'|'handled'|'discarded'), search (prosto besedilo),
     *                      limit, offset
     * @return array{items: array[], total: int}
     * @throws AdapterException
     */
    public function listInquiries(array $filter = []): array;

    /**
     * Spremeni stanje povpraševanja.
     *
     * @return bool false, kadar povpraševanja s to številko ni
     * @throws AdapterException
     */
    public function updateInquiryStatus(int $id, string $status): bool;

    /**
     * Vse storitve za skrbniško urejanje, vključno z neaktivnimi.
     *
     * Ločeno od searchProducts(), ki vrača samo aktivne in samo zadetke iskanja —
     * skrbnik mora videti tudi tisto, kar je umaknil iz ponudbe.
     *
     * @return array[]
     * @throws AdapterException
     */
    public function listProducts(): array;

    /**
     * Shrani storitev. Brez 'id' doda novo, z 'id' posodobi obstoječo.
     *
     * @param array $product id, name, category, unit, price_per_unit (sme biti null),
     *                       price_from, description, active
     * @return int številka storitve
     * @throws AdapterException
     */
    public function saveProduct(array $product): int;

    /**
     * Poišče odgovore na vprašanja, ki jih ni v katalogu.
     *
     * Katalog pove, kaj podjetje prodaja in po čem. Tu so odgovori na vse
     * drugo: pogoji, potek dela, omejitve, pogosta vprašanja.
     *
     * @return array[] question, answer
     * @throws AdapterException
     */
    public function searchKnowledge(string $query, int $limit = 3): array;

    /**
     * Vsi zapisi znanja za skrbniško urejanje, vključno z neaktivnimi.
     *
     * @return array[]
     * @throws AdapterException
     */
    public function listKnowledge(): array;

    /**
     * Shrani zapis znanja. Brez 'id' doda novega, z 'id' posodobi obstoječega.
     *
     * @param array $entry id, question, answer, keywords, active
     * @return int številka zapisa
     * @throws AdapterException
     */
    public function saveKnowledge(array $entry): int;

    /**
     * Izbriše zapis znanja.
     *
     * Za razliko od storitev se ti smejo brisati: nanje ne kaže noben projekt,
     * napačen odgovor pa je slabši od nobenega.
     *
     * @throws AdapterException
     */
    public function deleteKnowledge(int $id): bool;

    /**
     * Izmed možnih začetkov vrne tiste, ki še niso zasedeni.
     *
     * Kdaj so sestanki sploh mogoči, odloča UrnikSestankov in ne adapter: pravilo mora
     * biti za vse vire podatkov isto. Tabele prostih terminov ni, ker je nihče ne bi
     * vzdrževal.
     *
     * @param DateTimeImmutable[] $candidates po vrsti od prvega do zadnjega
     * @return DateTimeImmutable[]
     * @throws AdapterException
     */
    public function findFreeSlots(array $candidates, int $durationMin): array;

    /**
     * Rezervira termin. Vrne številko termina, ali 0, če je bil medtem zaseden.
     *
     * @param array $appointment starts_at, duration_min, name, phone, email, note
     * @throws AdapterException
     */
    public function createAppointment(array $appointment): int;

    /**
     * Termini za skrbniško stran.
     *
     * @param array $filter from (DateTimeImmutable), status
     * @return array[]
     * @throws AdapterException
     */
    public function listAppointments(array $filter = []): array;

    /**
     * Odpove termin. Vrstica ostane, da se vidi, kaj se je zgodilo.
     *
     * @throws AdapterException
     */
    public function cancelAppointment(int $id): bool;
}

/**
 * Vir podatkov ni dosegljiv ali je vrnil nekaj nepričakovanega.
 * Endpoint to prevede v čisto napako, AI pa stranko preusmeri na telefon.
 */
class AdapterException extends RuntimeException
{
}
