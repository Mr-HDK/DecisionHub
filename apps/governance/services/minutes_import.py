import re
import unicodedata
from datetime import date, datetime, time, timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.utils import timezone
from docx import Document


FRENCH_MONTHS = {
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
}


def _normalize(value):
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(char for char in value if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _clean(value):
    return re.sub(r"\s+", " ", value or "").strip()


def _parse_french_date(value, fallback=None):
    normalized = _normalize(value)
    match = re.search(r"\b(\d{1,2})\s+([a-z]+)\s+(20\d{2})\b", normalized)
    if match and match.group(2) in FRENCH_MONTHS:
        return date(int(match.group(3)), FRENCH_MONTHS[match.group(2)], int(match.group(1)))
    numeric = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2})\b", normalized)
    if numeric:
        return date(int(numeric.group(3)), int(numeric.group(2)), int(numeric.group(1)))
    return fallback or timezone.localdate()


def _parse_time_range(value):
    matches = re.findall(r"\b(\d{1,2})[:h](\d{2})\b", value or "", flags=re.IGNORECASE)
    if len(matches) >= 2:
        return time(int(matches[0][0]), int(matches[0][1])), time(int(matches[1][0]), int(matches[1][1]))
    return time(9, 0), time(10, 0)


def _section_after(rows, heading):
    target = _normalize(heading)
    for index, row in enumerate(rows[:-1]):
        if row and target in _normalize(row[0]):
            return _clean(rows[index + 1][0])
    return ""


def _decision_title(action_title):
    value = _normalize(action_title)
    if any(term in value for term in ("coline", "benin")):
        return "Finaliser l’initiative initiative terrain au Bénin"
    if "yobe" in value:
        return "Finaliser le dossier programme régional"
    if any(term in value for term in ("adswac", "dress", "wasag")):
        return "Finaliser les propositions FAO/réseau partenaire"
    if any(term in value for term in ("plateforme collaborative", "documents du governance")):
        return "Renforcer la gouvernance et la collaboration du GOVERNANCE"
    return "Structurer et soumettre la proposition programme partenaire"


def _due_date_from_title(title, meeting_date):
    parsed = _parse_french_date(title, fallback=None)
    if re.search(r"\b(\d{1,2})\s+[A-Za-zÀ-ÿ]+\s+20\d{2}\b", title or ""):
        return parsed.isoformat()
    return ""


def _committee_users(committee):
    return list(get_user_model().objects.filter(
        committee_memberships__committee=committee,
        committee_memberships__is_active=True,
    ).distinct().order_by("last_name", "first_name"))


def _user_matches(text, users):
    haystack = _normalize(text)
    matches = []
    for user in users:
        full_name = _normalize(user.get_full_name() or user.username)
        tokens = [token for token in full_name.split() if len(token) > 1]
        if tokens and all(token in haystack for token in tokens):
            matches.append(user)
    return sorted(matches, key=lambda user: haystack.find(_normalize(user.get_full_name() or user.username)))


def _participant_role(user, source):
    name = _normalize(user.get_full_name() or user.username)
    source_normalized = _normalize(source)
    position = source_normalized.find(name)
    markers = {
        "president": "Président",
        "membres du governance": "Membre du GOVERNANCE",
        "expert technique ad hoc": "Expert technique ad hoc",
        "experte en communication ad hoc": "Experte en communication ad hoc",
        "rapporteuse": "Rapporteuse",
    }
    positions = [(source_normalized.rfind(marker, 0, position), role) for marker, role in markers.items()]
    matched_position, matched_role = max(positions, default=(-1, "Membre du GOVERNANCE"))
    return matched_role if matched_position >= 0 else "Membre du GOVERNANCE"


def _draft_from_content(*, title, location, metadata, agenda, participants_text, summary, action_rows, committee, warnings=None):
    meeting_date = _parse_french_date(metadata)
    start_time, end_time = _parse_time_range(metadata)
    tz = timezone.get_current_timezone()
    starts_at = timezone.make_aware(datetime.combine(meeting_date, start_time), tz)
    ends_at = timezone.make_aware(datetime.combine(meeting_date, end_time), tz)
    if ends_at <= starts_at:
        ends_at = starts_at + timedelta(hours=1)

    users = _committee_users(committee)
    participants = [{
        "user_id": user.pk,
        "name": user.get_full_name() or user.username,
        "role": _participant_role(user, participants_text),
    } for user in _user_matches(participants_text, users)]

    actions = []
    for action_title, owner_text in action_rows:
        action_title = _clean(action_title)
        if not action_title:
            continue
        owners = _user_matches(owner_text, users)
        actions.append({
            "title": action_title,
            "owner_text": _clean(owner_text),
            "assignee_id": owners[0].pk if owners else None,
            "contributor_ids": [user.pk for user in owners[1:]],
            "decision_title": _decision_title(action_title),
            "due_date": _due_date_from_title(action_title, meeting_date),
        })

    result_warnings = list(warnings or [])
    if not actions:
        result_warnings.append("Aucune action structurée n’a été détectée ; vous pourrez créer la réunion puis compléter ses décisions.")
    if actions and any(not item["assignee_id"] for item in actions):
        result_warnings.append("Certains responsables n’ont pas été rapprochés d’un compte ; sélectionnez-les avant confirmation.")

    return {
        "title": _clean(title) or f"Réunion du comité du {committee.code.upper()}",
        "location": _clean(location),
        "starts_at": starts_at.isoformat(),
        "ends_at": ends_at.isoformat(),
        "agenda": agenda,
        "summary": summary,
        "conclusion": "",
        "participants": participants,
        "actions": actions,
        "warnings": result_warnings,
    }


def _extract_docx(upload, committee):
    document = Document(upload)
    paragraphs = [_clean(paragraph.text) for paragraph in document.paragraphs if _clean(paragraph.text)]
    tables = []
    for table in document.tables:
        rows = []
        for row in table.rows:
            values = [_clean(cell.text) for cell in row.cells]
            rows.append(values)
        tables.append(rows)

    first_table = tables[0] if tables else []
    metadata = " ".join(first_table[0]) if first_table else ""
    agenda = _section_after(first_table, "Objectifs de la réunion")
    participants_text = _section_after(first_table, "Participants")
    summary = _section_after(first_table, "Activités")
    action_rows = []
    for table in tables:
        if table and table[0] and "action" in _normalize(table[0][0]):
            action_rows.extend((row[0], row[1] if len(row) > 1 else "") for row in table[1:])

    return _draft_from_content(
        title=paragraphs[0] if paragraphs else "",
        location=paragraphs[1] if len(paragraphs) > 1 else "",
        metadata=metadata,
        agenda=agenda,
        participants_text=participants_text,
        summary=summary,
        action_rows=action_rows,
        committee=committee,
    )


def _extract_pdf(upload, committee):
    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise ValueError("L’import PDF nécessite le module pypdf.") from error
    reader = PdfReader(upload)
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    lines = [_clean(line) for line in text.splitlines() if _clean(line)]
    metadata = next((line for line in lines if "date" in _normalize(line) and "heure" in _normalize(line)), text[:500])
    return _draft_from_content(
        title=next((line for line in lines if "reunion" in _normalize(line)), ""),
        location=next((line for line in lines if "presentiel" in _normalize(line) or "visioconference" in _normalize(line)), ""),
        metadata=metadata,
        agenda="",
        participants_text=text,
        summary=text[:12000],
        action_rows=[],
        committee=committee,
        warnings=["Le PDF a été lu comme texte. Vérifiez particulièrement l’ordre du jour et les actions avant confirmation."],
    )


def extract_minutes(upload, committee):
    extension = Path(upload.name).suffix.lower()
    try:
        if extension == ".docx":
            return _extract_docx(upload, committee)
        if extension == ".pdf":
            return _extract_pdf(upload, committee)
    finally:
        upload.seek(0)
    raise ValueError("L’import intelligent accepte actuellement les fichiers DOCX et PDF.")
