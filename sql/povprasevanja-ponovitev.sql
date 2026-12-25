-- ------------------------------------------------------------
-- Povprasevanja: ponovljena oddaja vrne isto stevilko
--
-- Kadar odgovor streznika ne pride do agenta, agent ne ve, ali je povprasevanje
-- shranjeno, in ga odda se enkrat. Z enakim request_key streznik zdaj vrne isto
-- stevilko. Brez tega stolpca koda dela po starem: nastane drug zapis.
--
-- Obstojecih povprasevanj ne spremeni, stolpec je pri njih prazen.
--
-- Vrstni red (phpMyAdmin, baza asistenta):
--   1. Tabela ai_inquiries, zavihek Izvozi, Izvedi. Shranjena datoteka je kopija.
--   2. Zavihek SQL, prilepi spodnji stavek, Izvedi. Samo enkrat: v drugo javi
--      "Duplicate column name" in ne spremeni nicesar.
--   3. Preveri: SHOW COLUMNS FROM ai_inquiries;
--
-- Nazaj (povprasevanja ostanejo):
--   ALTER TABLE ai_inquiries DROP INDEX uq_inquiries_request, DROP COLUMN request_key;
--
-- Ce DB_PREFIX v config.php ni ai_, popravi ime tabele.
-- ------------------------------------------------------------

ALTER TABLE ai_inquiries
  ADD COLUMN request_key VARCHAR(64) NULL COMMENT 'ponovljena oddaja z istim kljucem je isto povprasevanje',
  ADD UNIQUE KEY uq_inquiries_request (request_key);
