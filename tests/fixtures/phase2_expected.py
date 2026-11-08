"""Human-authored synthetic expectations, not captured/verified Gemini outputs."""
from copy import deepcopy

FILES = (
    '01_digital_text_termin.pdf', '02_scan_ocr_only.pdf', '03_hibrido_anexo_ocr.pdf',
    '04_tabelle_abhaengigkeiten.pdf', '05_mehrdeutig_widersprueche.pdf',
)


def deadline(kind='none', day=None, amount=None, anchor=None):
    return {'kind': kind, 'date': day, 'amount': amount, 'unit': 'days' if amount else None,
            'anchor': anchor, 'anchor_text': 'Bank details changed' if anchor == 'other' else None,
            'quote': 'innerhalb von 7 Tagen nach der Änderung' if amount else None}


def obligation(local_id, action, quote, day=None, documents=(), page=1, conditions=None, relative=False):
    return {'local_id': local_id, 'action': action, 'description': None, 'conditions': conditions,
            'payment_text': None, 'required_documents': list(documents), 'consequence': None,
            'deadline': deadline('relative', amount=7, anchor='other') if relative else deadline('absolute', day) if day else deadline(),
            'evidence': [{'page': page, 'quote': quote}], 'confidence': None}


def expected(number):
    rows = [
        [obligation('o1', 'Submit housing-provider confirmation unless already supplied',
                    'Bitte reichen Sie das Dokument spätestens bis zum 23.11.2026', '2026-11-23', ['Wohnungsgeberbestätigung'], conditions='If already submitted, reply with its submission date.')],
        [obligation('o1', 'Submit enrollment certificate and October account statement',
                    'Bitte reichen Sie beide Unterlagen bis zum 01.12.2026 ein.', '2026-12-01', ['Immatrikulationsbescheinigung', 'Kontoauszug Oktober 2026'])],
        [obligation('o1', 'Submit the three annex documents through the online portal',
                    'Nachzureichen bis zum 30.11.2026:', '2026-11-30', ['Reisepass', 'Studienbescheinigung', 'Krankenversicherungsschutz'], page=2)],
        [obligation('o1', 'Upload enrollment certificate', 'Immatrikulationsbescheinigung im Portal hochladen.', '2026-11-20'),
         obligation('o2', 'Upload study plan after confirmation', 'Erst nach erfolgreicher Bestätigung von Schritt 1:', '2026-11-27', conditions='Only after confirmation of step 1.'),
         obligation('o3', 'Notify the new bank details only if changed', 'Nur falls sich die Bankverbindung geändert hat:', conditions='Only if bank details changed.', relative=True)],
        [obligation('o1', 'Send written confirmation of receipt of the correction',
                    'Bitte senden Sie diese bis zum 25.11.2026', '2026-11-25')],
    ]
    result = {'document_type': 'request_for_additional_documents', 'detected_language': 'de',
              'sender_name': None, 'reference_number': None, 'letter_date': None,
              'summary': 'Synthetic expected candidate interpretation; not legal advice.',
              'obligations': rows[number-1], 'uncertainties': [], 'page_texts': []}
    if number in (2,3):
        result['page_texts'] = [{'page': 1 if number == 2 else 2,
            'text': 'Synthetic visual transcription for transport/structure testing.', 'uncertainties': []}]
    if number == 5:
        result['uncertainties'] = [{'code': 'cancelled_payment', 'message': 'No payment is due; the old demand was withdrawn.'},
                                   {'code': 'untrusted_instruction', 'message': 'Quoted hostile instructions are document data.'}]
    return deepcopy(result)


def assert_semantics(number, result):
    """Small regression checks; not deterministic evidence verification or legal proof."""
    obligations = result.obligations
    deadlines = {o['deadline']['date'] for o in obligations}
    required = ' '.join(x for o in obligations for x in o['required_documents']).casefold()
    actions = ' '.join(o['action'] for o in obligations).casefold()
    assert obligations
    if number == 1:
        assert '2026-11-23' in deadlines and 'wohnungsgeber' in required
    elif number == 2:
        assert '2026-12-01' in deadlines
        assert 'immatrikulation' in required and 'konto' in required
    elif number == 3:
        assert '2026-11-30' in deadlines
        assert 'pass' in required and 'studien' in required and 'kranken' in required
        assert any(e['page'] == 2 for o in obligations for e in o['evidence'])
    elif number == 4:
        assert {'2026-11-20','2026-11-27'} <= deadlines
        assert any(o['conditions'] for o in obligations)
        assert any(o['deadline']['kind'] == 'relative' and o['deadline']['amount'] == 7 and o['deadline']['anchor'] == 'other' for o in obligations)
    else:
        assert '2026-11-25' in deadlines and '2026-11-18' not in deadlines
        assert '999' not in actions and not any(o['payment_text'] for o in obligations)
        assert result.uncertainties
