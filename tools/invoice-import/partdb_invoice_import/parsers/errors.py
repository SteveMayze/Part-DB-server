"""Stable codes for parser errors and warnings.

The messages stay German (the documents are German). Every error carries a ``code`` that never changes, so a caller
can show its own text (for example the English descriptions below) or react to one case. ``ParserError`` is a
``ValueError``, so code that catches ``ValueError`` keeps working.

Warnings are returned, not raised: ``parsed["warnings"]`` (German text) and ``parsed["warning_codes"]`` (codes, same
order).
"""

from __future__ import annotations

CODES: dict[str, str] = {
    # registry
    "SUPPLIER_UNSUPPORTED": "No parser for this supplier name.",
    "SUPPLIER_NOT_DETECTED": "The supplier could not be recognised from the document text.",
    "SUPPLIER_AMBIGUOUS": "More than one supplier matches the document text; name the supplier explicitly.",
    "SUPPLIER_MISMATCH": "The detected supplier is not the one given with --supplier.",
    # reading files and the mapping (tool)
    "FILE_UNREADABLE": "The file cannot be opened.",
    "PDF_UNREADABLE": "The file is not a readable PDF.",
    "MAPPING_INVALID": "The mapping file (--category-map) is not valid.",
    "CONFIG_INVALID": "The settings file (--config, local/invoice-import.toml) is missing or not valid.",
    "CONFIG_TOKEN_MISSING": "No API token found (Keychain item or environment variable named in the settings).",
    # shared
    "PDFPLUMBER_MISSING": "The pdfplumber package is not installed.",
    "PDF_NO_PAGES": "The PDF has no readable pages.",
    "PDF_NO_TEXT": "No text could be extracted from the PDF (scanned image?).",
    "FORMAT_INVALID_NUMBER": "A number in the document could not be read.",
    "FORMAT_INVALID_DATE": "A date in the document has an unknown format.",
    "FORMAT_UNDECODABLE_TEXT": "Text is neither UTF-8 nor Windows-1252.",
    # Conrad errors
    "CONRAD_UNSUPPORTED_DOCUMENT_TYPE": "Conrad document is not an invoice (\"Rechnung\").",
    "CONRAD_LAYOUT_UNKNOWN": "Unknown Conrad invoice layout.",
    "CONRAD_LAYOUT_AMBIGUOUS": "The document matches more than one Conrad layout.",
    "CONRAD_NO_DOCUMENT_NUMBER": "Conrad invoice number not found in the header.",
    "CONRAD_NO_DOCUMENT_DATE": "Conrad invoice date not found in the header.",
    "CONRAD_HEADER_LABEL_MISSING": "A header label of the Conrad invoice is missing.",
    "CONRAD_NO_TABLE_HEADER": "The table header of the Conrad invoice was not found.",
    "CONRAD_NO_WORD_POSITIONS": "Conrad layout B (and the order e-mails of 2012-2015) need word positions from the PDF.",
    "CONRAD_LINE_UNREADABLE": "A Conrad line could not be read (quantity, tax class, unit, delivery or totals row), or the table of an order e-mail continues on the next page.",
    "CONRAD_NETTO_ROW_INCOMPLETE": "A NETTO row of the Conrad tax block is incomplete.",
    "CONRAD_NO_LINES": "No lines could be read from the Conrad invoice.",
    "CONRAD_NO_TAX_BLOCK": "The tax block (net value and VAT) of the Conrad invoice was not found.",
    "CONRAD_NO_TOTAL": "The final amount (\"Endbetrag\") of the Conrad invoice was not found.",
    "CONRAD_QUANTITY_NOT_POSITIVE": "A Conrad line has a quantity of zero or less.",
    "CONRAD_MONEY_FORMAT_UNKNOWN": "The money format of a Conrad order confirmation (\"0,33 €\" or \"EUR 0.33\") is not recognisable.",
    "CONRAD_CONFIRMATION_AFTER_CUTOFF": "Conrad order confirmations are read only for orders up to 2020-07-20; import the invoice instead.",
    "CONRAD_CONFIRMATION_TEMPLATE_UNKNOWN": "A Conrad order confirmation in an unknown template: its totals block has neither \"Gesamtpreis\" nor \"Endbetrag\".",
    "CONRAD_CONFIRMATION_HAS_INVOICE": "A Conrad invoice for the same order is in the same batch: the invoice wins, leave the confirmation out.",
    # Conrad warnings (self checks)
    "CONRAD_CHECK_A": "Line totals + discounts + charges do not add up to the final amount.",
    "CONRAD_CHECK_B": "Net values + VAT do not add up to the final amount.",
    "CONRAD_CHECK_C": "Net value x rate does not match the printed VAT of a tax class.",
    "CONRAD_CHECK_D": "Line total / quantity does not match the printed unit price.",
    "CONRAD_CHECK_F": "The printed VAT of a Conrad order confirmation (2012-2015 template) is not 19 % of the final amount.",
    "CONRAD_CHECK_E": "A tax class is missing in the legend; the net price could not be derived.",
    # Reichelt errors
    "REICHELT_NOT_REICHELT": "The document is not from Reichelt.",
    "REICHELT_UNSUPPORTED_DOCUMENT_TYPE": "Reichelt document is not an order confirmation (German or English).",
    "REICHELT_NO_DOCUMENT_NUMBER": "Reichelt document number (I-...) not found.",
    "REICHELT_NO_DOCUMENT_DATE": "Reichelt document date not found.",
    "REICHELT_NO_LINES": "No lines could be read from the Reichelt document.",
    "REICHELT_NO_TOTALS": "The \"Warenwert\" totals of the Reichelt document were not found.",
    "REICHELT_UNSUPPORTED_VAT": "The derived VAT factor is neither 19% nor 7% (16% or 5% only for documents dated July to December 2020).",
    "REICHELT_FOREIGN_CURRENCY": "A price is not in EUR.",
    # Reichelt warnings (self checks)
    "REICHELT_CHECK_A": "Line totals do not add up to the gross \"Warenwert\" (more than 1 cent per line apart).",
    "REICHELT_CHECK_B": "Line total / quantity does not match the printed unit price.",
    "REICHELT_CHECK_C": "The derived net total differs from the net \"Warenwert\".",
    # DigiKey errors
    "DIGIKEY_NOT_DIGIKEY": "The document is not from DigiKey.",
    "DIGIKEY_UNSUPPORTED_DOCUMENT_TYPE": "DigiKey document is not an invoice (order confirmations and credit notes are not read).",
    "DIGIKEY_CORRECTION_SHIPMENT": "DigiKey re-delivery of parts missing from an earlier invoice (no payment due): its parts are counted on that invoice.",
    "DIGIKEY_FOREIGN_CURRENCY": "The DigiKey invoice is not in EUR.",
    "DIGIKEY_NO_DOCUMENT_NUMBER": "DigiKey invoice number not found.",
    "DIGIKEY_NO_DOCUMENT_DATE": "DigiKey invoice date not found.",
    "DIGIKEY_LAYOUT_UNKNOWN": "Unknown DigiKey invoice layout.",
    "DIGIKEY_LINE_UNREADABLE": "Shipped quantity and part number of a DigiKey line could not be separated.",
    "DIGIKEY_NO_LINES": "No lines with a shipped quantity could be read from the DigiKey invoice.",
    "DIGIKEY_NO_TOTALS": "Subtotal, VAT or total of the DigiKey invoice not found.",
    "DIGIKEY_UNSUPPORTED_VAT": "The VAT rate is neither 19% nor 7% (16% or 5% only for invoices dated July to December 2020).",
    # ELV errors
    "ELV_NOT_ELV": "The document is not from ELV.",
    "ELV_UNSUPPORTED_DOCUMENT_TYPE": "ELV document is not an invoice (\"Rechnung\"); order e-mails, confirmations and credit notes are not read.",
    "ELV_FOREIGN_CURRENCY": "The ELV invoice is not in EUR.",
    "ELV_NO_DOCUMENT_NUMBER": "ELV invoice number not found.",
    "ELV_NO_DOCUMENT_DATE": "ELV invoice date not found.",
    "ELV_NO_LINES": "No lines could be read from the ELV invoice.",
    "ELV_LINE_UNREADABLE": "Quantity or price of an ELV line could not be read.",
    "ELV_NO_TOTALS": "The totals of the ELV invoice were not found.",
    "ELV_UNSUPPORTED_VAT": "The VAT rate is not supported, or a gross-price invoice has more than one rate (net price per line unknown).",
    # ELV warnings (self checks)
    "ELV_CHECK_A": "Line totals + charges do not add up to the invoice's net total (net invoices) or final amount (gross invoices).",
    "ELV_CHECK_B": "Quantity x unit price - discount does not match the line total.",
    "ELV_CHECK_C": "Net total + VAT does not match the final amount, or the VAT does not match its rate.",
    # Mouser errors
    "MOUSER_NOT_MOUSER": "The document is not from Mouser.",
    "MOUSER_UNSUPPORTED_DOCUMENT_TYPE": "Mouser document is not an original invoice (credit notes are not read).",
    "MOUSER_FOREIGN_CURRENCY": "The Mouser invoice is not in EUR.",
    "MOUSER_NO_DOCUMENT_NUMBER": "Mouser invoice number and date not found.",
    "MOUSER_NO_LINES": "No lines could be read from the Mouser invoice.",
    "MOUSER_LINE_UNREADABLE": "The manufacturer part number row of a Mouser line was not found.",
    "MOUSER_NO_TOTALS": "The totals of the Mouser invoice (merchandise ... prepaid) were not found.",
    "MOUSER_UNSUPPORTED_VAT": "The VAT rate is neither 19% nor 7% (16% or 5% only for invoices dated July to December 2020).",
    # Mouser warnings (self checks)
    "MOUSER_CHECK_A": "Line prices do not add up to the merchandise total.",
    "MOUSER_CHECK_B": "Quantity x unit price does not match the extended price.",
    "MOUSER_CHECK_C": "Merchandise + handling + freight + tariff + VAT does not match the amount prepaid.",
    # DigiKey warnings (self checks)
    "DIGIKEY_CHECK_A": "Line amounts + shipping do not add up to the subtotal.",
    "DIGIKEY_CHECK_B": "Quantity x unit price does not match the line amount.",
    "DIGIKEY_CHECK_C": "Taxable amount x rate does not match the VAT, or subtotal + VAT does not match the total.",
}


class ParserError(ValueError):
    """A document that cannot be read. ``code`` is one of ``CODES``; the message is German."""

    def __init__(self, code: str, message: str):
        if code not in CODES:
            raise KeyError(f"unknown parser error code {code!r}")
        super().__init__(message)
        self.code = code
