<?php
/**
 * Predloga za Vasco ERP (ali katerikoli drug sistem).
 *
 * Ni implementiran — služi kot vzorec, ko pride čas za povezavo s pravim ERP.
 * Tooli se NE spreminjajo; edina sprememba v konfiguraciji je:
 *     define('ADAPTER', 'VascoAdapter');
 *
 * Kaj je treba narediti ob implementaciji:
 *   1. V konstruktorju vzpostavi povezavo (ODBC/MSSQL, REST API ali izvoz CSV —
 *      odvisno od tega, kaj Vasco na konkretni namestitvi ponuja).
 *   2. V vsaki metodi preslikaj stolpce ERP-ja v ključe, ki jih predpisuje
 *      AdapterInterface. Preslikava spada SEM, ne v toole.
 *   3. Ob napaki povezave vrzi AdapterException — nikoli ne vračaj polovičnih
 *      podatkov, ker bi jih AI predstavil stranki kot resnične.
 */
final class VascoAdapter implements AdapterInterface
{
    public function __construct(array $config)
    {
        throw new AdapterException(
            'VascoAdapter še ni implementiran. V konfiguraciji nastavi ADAPTER na DirectMySQLAdapter.'
        );
    }

    public function searchProducts(string $query, ?string $category = null, int $limit = 10): array
    {
        throw new AdapterException('VascoAdapter::searchProducts ni implementiran.');
    }

    public function getProductById(int $id): ?array
    {
        throw new AdapterException('VascoAdapter::getProductById ni implementiran.');
    }

    public function findOrderById(int $orderId): ?array
    {
        throw new AdapterException('VascoAdapter::findOrderById ni implementiran.');
    }

    public function getBusinessHours(): array
    {
        throw new AdapterException('VascoAdapter::getBusinessHours ni implementiran.');
    }

    public function createInquiry(array $inquiry): array
    {
        throw new AdapterException('VascoAdapter::createInquiry ni implementiran.');
    }

    public function listInquiries(array $filter = []): array
    {
        throw new AdapterException('VascoAdapter::listInquiries ni implementiran.');
    }

    public function updateInquiryStatus(int $id, string $status): bool
    {
        throw new AdapterException('VascoAdapter::updateInquiryStatus ni implementiran.');
    }

    public function listProducts(): array
    {
        throw new AdapterException('VascoAdapter::listProducts ni implementiran.');
    }

    public function saveProduct(array $product): int
    {
        throw new AdapterException('VascoAdapter::saveProduct ni implementiran.');
    }

    public function searchKnowledge(string $query, int $limit = 3): array
    {
        throw new AdapterException('VascoAdapter::searchKnowledge ni implementiran.');
    }

    public function listKnowledge(): array
    {
        throw new AdapterException('VascoAdapter::listKnowledge ni implementiran.');
    }

    public function saveKnowledge(array $entry): int
    {
        throw new AdapterException('VascoAdapter::saveKnowledge ni implementiran.');
    }

    public function deleteKnowledge(int $id): bool
    {
        throw new AdapterException('VascoAdapter::deleteKnowledge ni implementiran.');
    }

    public function findFreeSlots(DateTimeImmutable $from, int $days, int $durationMin, int $limit = 6): array
    {
        throw new AdapterException('VascoAdapter::findFreeSlots ni implementiran.');
    }

    public function createAppointment(array $appointment): int
    {
        throw new AdapterException('VascoAdapter::createAppointment ni implementiran.');
    }

    public function listAppointments(array $filter = []): array
    {
        throw new AdapterException('VascoAdapter::listAppointments ni implementiran.');
    }

    public function cancelAppointment(int $id): bool
    {
        throw new AdapterException('VascoAdapter::cancelAppointment ni implementiran.');
    }
}
