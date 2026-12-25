-- ------------------------------------------------------------
-- Nadgradnja tabele povprasevanj (25. 12. 2026)
--
-- 1. request_key: ponovljena oddaja vrne isto stevilko.
--    Kadar odgovor streznika ne pride do agenta, agent ne ve, ali je povprasevanje
--    shranjeno, in ga odda se enkrat. Brez stolpca nastane drug zapis.
-- 2. note: 2000 znakov namesto 500.
--    Brez tega se daljsa opomba v bazi odreze; celo ima samo e-posta.
--
-- Koda dela pred to nadgradnjo in po njej. Obstojecih povprasevanj ne spremeni.
--
-- Vrstni red (phpMyAdmin, baza asistenta):
--   1. Tabela ai_inquiries, zavihek Izvozi, Izvedi. Shranjena datoteka je kopija.
--   2. Zavihek SQL, prilepi spodnji stavek, Izvedi. Samo enkrat: v drugo javi
--      "Duplicate column name" in ne spremeni nicesar.
--   3. Preveri: SHOW COLUMNS FROM ai_inquiries;
--
-- Nazaj (povprasevanja ostanejo; note pusti pri 2000, krajsanje bi rezalo opombe):
--   ALTER TABLE ai_inquiries DROP INDEX uq_inquiries_request, DROP COLUMN request_key;
--
-- Ce DB_PREFIX v config.php ni ai_, popravi ime tabele.
-- ------------------------------------------------------------

ALTER TABLE ai_inquiries
  MODIFY note VARCHAR(2000) NULL,
  ADD COLUMN request_key VARCHAR(64) NULL COMMENT 'ponovljena oddaja z istim kljucem je isto povprasevanje',
  ADD UNIQUE KEY uq_inquiries_request (request_key);
