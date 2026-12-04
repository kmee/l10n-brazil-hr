# Copyright 2026 KMEE
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).


def migrate(cr, version):
    """Move the foreign postal code out of cep_local.

    Before 18.0.1.0.1 an accident abroad (tpLocal 2) kept its codPostal in
    cep_local, the Brazilian CEP field. S-2210 forbids cep when tpLocal is 2,
    so the value moves to cod_postal_exterior and cep_local is cleared.
    """
    if not version:
        return
    cr.execute(
        """
        UPDATE l10n_br_sst_acidente
           SET cod_postal_exterior = cep_local,
               cep_local = NULL
         WHERE tp_local = '2'
           AND cep_local IS NOT NULL
           AND cod_postal_exterior IS NULL
        """
    )
